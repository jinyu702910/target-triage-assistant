# -*- coding: utf-8 -*-
"""LangGraph Agent CLI：
  python -m agent.run "CLDN18.2"                          # 卡片模式
  python -m agent.run "SHP2" "TNO155单药疗效如何"          # 问答模式
  python -m agent.run "EGFR" "xxx"                        # 边界：未知靶点
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.graph import run  # noqa: E402


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    target = sys.argv[1]
    question = sys.argv[2] if len(sys.argv) > 2 else None

    state = run(target, question)

    print("=" * 60)
    print("节点轨迹:")
    for t in state.get("trace", []):
        print(f"  {t}")
    print("=" * 60)

    if "refusal" in state:
        print(f"[终止] {state['refusal']}")
        return

    if question:
        a = state["answer"]
        print(f"模式: {a['mode']}  引用: {a.get('refs', [])}")
        print(f"回答: {a['a']}")
    else:
        card = state["card"]
        print(f"靶点卡片: {card['target']}（数据截至 {card['cutoff']}）")
        print(f"一句话判断: {card['verdict']}")
        for sec in card["sections"]:
            print(f"\n## {sec['title']}")
            print(sec["body"][:300] + ("..." if len(sec["body"]) > 300 else ""))

    dropped = state.get("dropped", [])
    print(f"\n引用核验: 剔除 {len(dropped)} 句" + (f" -> {dropped}" if dropped else "（全部通过）"))
    print("候选追问:")
    for q in state.get("followups", []):
        print(f"  - {q}？")

    out = Path(__file__).resolve().parent.parent / "out" / "agent_last_run.json"
    out.parent.mkdir(exist_ok=True)
    serializable = {k: v for k, v in state.items() if k != "card"}
    if "card" in state:
        serializable["card"] = {k: v for k, v in state["card"].items()
                                if k != "evidences"}
    out.write_text(json.dumps(serializable, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"\n完整状态已保存: {out}")


if __name__ == "__main__":
    main()
