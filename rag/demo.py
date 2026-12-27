# -*- coding: utf-8 -*-
"""CLI demo：
  python -m rag.demo "KRAS G12C"            # 生成靶点卡片（打印 SOP 五步轨迹 + 卡片）
  python -m rag.demo "SHP2" --qa "为什么单药无效"
  python -m rag.demo --list                 # 列出知识库内靶点
"""
import argparse
import sys
from pathlib import Path

from .pipeline import generate_card, card_to_markdown
from .qa import answer
from .store import EvidenceStore, load_meta, resolve_target

OUT = Path(__file__).resolve().parent.parent / "out"

STEPS = ["Step 1 检索：按六层清单检索，原始材料入证据池",
         "Step 2 证据分级：按优先级排序去重",
         "Step 3 字段填充：八段式模板驱动生成卡片初稿",
         "Step 4 内部核验：数字回链语料摘编；外部核验另行完成",
         "Step 5 追问集生成：产出候选追问并归档"]


def run_target(store: EvidenceStore, save: bool = True) -> dict:
    card = generate_card(store)
    print(f"\n=== 「靶点梳理助手」RAG 生成轨迹 · {card['target']} ===")
    for s, t in zip(STEPS, card["trace"]):
        print(f"  {s}")
        print(f"      └ {t['section']}: 命中证据 {[e for e, _ in t['hits']] or '无 → 证据不足，待验证'}")
    print(f"\n知识单元：{len(store.units)} 条 claim / {len(store.entries)} 条证据 · 数据截至 {card['cutoff']}")
    if save:
        OUT.mkdir(exist_ok=True)
        p = OUT / f"card_{store.key}.md"
        p.write_text(card_to_markdown(card), encoding="utf-8")
        print(f"卡片已保存: {p}")
    return card


def main():
    ap = argparse.ArgumentParser(description="靶点梳理助手 · RAG 演示版")
    ap.add_argument("target", nargs="?", help="靶点名称（如 KRAS G12C / SHP2）")
    ap.add_argument("--qa", help="对指定靶点发起追问")
    ap.add_argument("--list", action="store_true", help="列出知识库内靶点")
    args = ap.parse_args()

    if args.list:
        meta = load_meta()
        hand = [(k, m) for k, m in meta.items() if not m.get("auto")]
        auto = [(k, m) for k, m in meta.items() if m.get("auto")]
        print(f"深度挖掘靶点（{len(hand)} 个，含 verdict/评分/问答库）：")
        for k, m in hand:
            print(f"- {m['name']}（{k}，数据截至 {m['cutoff']}）")
        print(f"\n数据库自动画像靶点（{len(auto)} 个，来源 Open Targets，未经人工 SOP 核验）：")
        line = []
        for k, m in auto:
            line.append(m["name"])
            if len(line) == 8:
                print("  " + "、".join(line))
                line = []
        if line:
            print("  " + "、".join(line))
        return
    if not args.target:
        ap.print_help()
        return
    key = resolve_target(args.target)
    if not key:
        meta = load_meta()
        hand = [m["name"] for m in meta.values() if not m.get("auto")]
        print(f"「{args.target}」未在靶点库中。深度挖掘靶点：{'、'.join(hand)}；"
              f"另有 {sum(1 for m in meta.values() if m.get('auto'))} 个数据库自动画像靶点（--list 查看）")
        print("（正式系统中此处将触发六层数据源的实时采集与卡片生成）")
        sys.exit(1)

    store = EvidenceStore(key)
    if args.qa:
        r = answer(store, args.qa)
        print(f"\nQ：{args.qa}\nA：{r['a']}")
        if r.get("refs"):
            print(f"证据：{' '.join('[' + x + ']' for x in r['refs'])}（{r['mode']} 模式）")
        return
    card = run_target(store)
    print("\n" + card_to_markdown(card))


if __name__ == "__main__":
    main()
