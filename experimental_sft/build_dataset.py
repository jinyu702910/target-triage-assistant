# -*- coding: utf-8 -*-
"""SFT 数据集构建：从知识库（语料 claims + 已核验问答库）规则化生成指令微调样本。

为什么是「从知识库生成」而不是「用 LLM 造数据」：
- 训练目标的每一句话都必须可追溯——output 中的事实句逐字来自语料 claim 并挂 [En]，
  与线上 RAG 的输出分布完全一致（模型学的是「带引用的回答风格」，事实仍由检索供给）；
- 零幻觉风险：不用任何模型生成训练目标，不存在把错误事实蒸进权重的问题。

三类样本（对应系统三种行为模式）：
1. cited_qa      —— 事实问答：output = claim 原文 + [Eid]（对应 rag 模式）
2. bank_qa       —— 已核验问答库原样转指令对（对应 bank 模式）
3. refusal       —— 未知概念问题 → 标准拒答（对应 insufficient 模式，教模型「不知道」）
4. card_section  —— 卡片字段生成：给定字段，输出该字段的 claim 组装（对应卡片模式）

输出：experimental_sft/data/sft_train.jsonl（{"messages": [...]} 对话格式，可直接喂 chat template）
"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rag.store import CORPUS_DIR, load_meta                     # noqa: E402

OUT_DIR = Path(__file__).resolve().parent / "data"

SYSTEM = ("你是靶点梳理助手。规则：只依据给定证据回答，每个事实句末尾挂载证据编号[En]；"
          "证据不足时回答「证据不足，待验证」，禁止推测补全。")

# 事实问答的问法模板（围绕证据标题/类型生成自然问题）
QA_TEMPLATES = [
    "{title}的核心结论是什么",
    "请介绍{title}的关键数据",
    "{title}给出了什么信息",
]

# 拒答样本：知识库明确未覆盖的概念（跨靶点通用）
REFUSAL_QUESTIONS = [
    "这个药的半衰期是多少",
    "这个药对心血管有什么影响",
    "III期临床的入组标准是什么",
    "这个药在日本的获批情况",
    "和化疗相比哪个更便宜",

]
REFUSAL_ANSWER = ("证据不足，待验证。当前知识库中没有支撑该问题的证据"
                  "（按 SOP 规范禁止推测补全）。")


def build() -> list:
    meta = load_meta()
    samples = []
    for key, m in meta.items():
        if m.get("auto"):
            continue  # do not expand unreviewed database portraits into training labels
        entries = [json.loads(line) for line in
                   (CORPUS_DIR / m["corpus"]).read_text(encoding="utf-8").splitlines()
                   if line.strip()]
        target_name = m["name"]

        # 1. cited_qa：每条 claim 一条样本，证据上下文模拟检索结果
        for e in entries:
            for c in e["claims"]:
                ctx = f"[{e['id']}] {e['title']}：{'；'.join(e['claims'])}"
                q = random.choice(QA_TEMPLATES).format(title=e["title"])
                samples.append({"messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user",
                     "content": f"靶点：{target_name}\n检索到的证据：\n{ctx}\n\n问题：{q}"},
                    {"role": "assistant", "content": f"{c} [{e['id']}]"},
                ], "kind": "cited_qa", "target": key})

        # 2. bank_qa：已核验问答库（answer 中已含 [En] 引用）
        from rag.qa import answer
        from rag.store import EvidenceStore
        qa_store = EvidenceStore(key, use_vector=False)
        for qa in m["qa"]:
            result = answer(qa_store, qa["q"])
            if result["mode"] == "insufficient":
                continue
            context = "\n".join(f"[{e['id']}] " + "；".join(e["claims"]) for e in entries if e["id"] in result["refs"])
            samples.append({"messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"靶点：{target_name}\n证据：{context}\n问题：{qa['q']}"},
                {"role": "assistant", "content": result["a"]},
            ], "kind": "bank_qa", "target": key, "label_status": "internal_extract_not_expert_gold"})

        # 3. refusal：未覆盖概念 → 标准拒答
        from rag.qa import answer
        from rag.store import EvidenceStore
        refusal_store = EvidenceStore(key, use_vector=False)
        for q in REFUSAL_QUESTIONS:
            if answer(refusal_store, q)["mode"] != "insufficient":
                continue
            samples.append({"messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"靶点：{target_name}\n问题：{q}"},
                {"role": "assistant", "content": REFUSAL_ANSWER},
            ], "kind": "refusal", "target": key})

        # 4. card_section：按字段组装（与 rag/pipeline.SECTIONS 对齐）
        from rag.pipeline import SECTIONS
        from rag.store import EvidenceStore
        store = EvidenceStore(key)
        for _, title, tag, query in SECTIONS:
            hits = store.retrieve(query, section=tag, top_k=6)
            body = ("证据不足，待验证。" if not hits else
                    "；".join(f"{h['text']} [{h['eid']}]" for h in hits) + "。")
            samples.append({"messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user",
                 "content": f"靶点：{target_name}\n证据：{body}\n请根据给定证据整理「{title}」字段。"},
                {"role": "assistant", "content": body},
            ], "kind": "card_section", "target": key})

    random.shuffle(samples)
    return samples


def main():
    random.seed(42)  # 数据集可复现（E 套件确定性原则同样适用于数据构建）
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    samples = build()
    out = OUT_DIR / "sft_train.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for s in samples:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    from collections import Counter
    stats = Counter(s["kind"] for s in samples)
    print(f"样本总数: {len(samples)}")
    for k, n in sorted(stats.items()):
        print(f"  {k}: {n}")
    print(f"已保存: {out}")


if __name__ == "__main__":
    main()
