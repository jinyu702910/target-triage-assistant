# -*- coding: utf-8 -*-
"""RAG 生成管线：输入靶点 → 按 SOP 八段式输出靶点卡片。
原则（与 SOP 一致）：
- 每个事实句末尾挂载证据编号 [En]；
- 检索不足以支撑的字段输出「证据不足，待验证」，禁止推测补全；
- 卡片标注数据截至日期；疗效数字直接引用 claim 原文，不改写。
生成器为模板组装模式（可插拔替换为 LLM，见 llm.py）。
"""
from .store import EvidenceStore

# 每个字段的检索 query（SOP Step 1：按六层清单分层检索的字段化表达）
SECTIONS = [
    ("biology",   "② 生物学功能", "生物学功能", "信号通路 分子开关 突变 激活 构象 磷酸酶 调节域 PD-1 功能"),
    ("epi",       "③ 肿瘤表达与流行病学", "流行病学", "突变频率 流行病学 患者 比例 人群 综合征 白血病"),
    ("logic",     "④ 成药逻辑", "成药逻辑", "不可成药 变构 口袋 共价 催化位点 选择性 结构 抑制剂"),
    ("drugs",     "⑤ 代表药物与关键数据", "代表药物", "获批 ORR PFS 试验 抑制剂 批准 临床"),
    ("risk",      "⑥ 临床进展与失败风险", "失败风险", "耐药 失败 毒性 不良事件 终止 撤退 无缓解 进展"),
    ("strategy",  "⑦ 差异化立项建议", "差异化", "联合 差异化 竞争 专利 权益 授权 下一代 模态 机会"),
]


def _cite(u) -> str:
    return f"{u['text']} [{u['eid']}]"


def generate_card(store: EvidenceStore) -> dict:
    meta = store.meta
    sections = []
    trace = []  # 生成轨迹：每个字段检到了什么

    for key, title, tag, query in SECTIONS:
        if key == "epi" and meta.get("auto"):
            tag, title, query = "疾病关联", "③ 疾病关联（不等同于流行病学）", "疾病 关联 评分"
        hits = store.retrieve(query, section=tag, top_k=6)
        trace.append({"section": title, "hits": [(h["eid"], h["score"]) for h in hits]})
        if not hits:
            body = "证据不足，待验证。"
        else:
            body = "；".join(_cite(h) for h in hits) + "。"
        sections.append({"key": key, "title": title, "body": body, "hits": hits})

    # 追问集：候选问题来自该靶点证据最密集的字段（SOP Step 5）
    followups = [q["q"] for q in meta["qa"]]
    return {
        "target": meta["name"],
        "quantitative": __import__("rag.quantitative", fromlist=["summarize"]).summarize(store.entries),
        "objective_metrics": meta.get("objective_metrics", {}),
        "verification_status": "内部引用检查；外部事实待独立核验",
        "cutoff": meta["cutoff"],
        "verdict": meta["verdict"],
        "scores": meta["scores"],
        "score_rationale": meta["score_rationale"],
        "go_nogo": meta["go_nogo"],
        "sections": sections,
        "drugs": meta["drugs"],
        "followups": followups,
        "evidences": store.entries,
        "trace": trace,
    }


def card_to_markdown(card: dict) -> str:
    s = card["scores"]
    stars = lambda n: "暂不评分" if n is None else str(n)
    lines = [
        f"# 靶点卡片｜{card['target']}",
        "",
        f"> RAG 演示版生成 · 数据截至 {card['cutoff']} · 正文引用内部语料；外部事实尚需独立核验，见文末证据列表",
        "",
        "## ① 一分钟速览",
        f"**一句话判断**：{card['verdict']}",
        "",
        f"**判断依据完整度（不输出未经校准的立项分数）**：临床需求 {stars(s['need'])} ｜ 靶点验证度 {stars(s['validation'])} ｜ 差异化空间 {stars(s['space'])}",
        f"- 临床需求：{card['score_rationale']['need']}",
        f"- 靶点验证度：{card['score_rationale']['validation']}",
        f"- 差异化空间：{card['score_rationale']['space']}",
        "",
    ]
    for sec in card["sections"]:
        lines.append(f"## {sec['title']}")
        if sec["key"] == "drugs" and card["drugs"]:
            lines.append("| 药物 | 企业 | 监管状态 | 关键数据 | 证据 |")
            lines.append("|---|---|---|---|---|")
            for d in card["drugs"]:
                refs = "".join(f"[{r}]" for r in d["refs"])
                lines.append(f"| {d['name']} | {d['company']} | {d['status']} | {d['data']} | {refs} |")
            lines.append("")
            lines.append(sec["body"])
        else:
            lines.append(sec["body"])
        lines.append("")
    lines.append("## ⑧ 追问式学习（候选问题）")
    for q in card["followups"]:
        lines.append(f"- {q}？")
    lines += ["", "## 证据列表"]
    for e in card["evidences"]:
        lines.append(f"- [{e['id']}]（{e['level']}·{e['kind']}）{e['title']} — {e['ref']}")
    return "\n".join(lines)
