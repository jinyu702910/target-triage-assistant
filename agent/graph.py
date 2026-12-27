# -*- coding: utf-8 -*-
"""LangGraph 状态图：把「线性流水线」重构为可观测的节点-边编排。

图结构（两种入口模式共用主干）：

    resolve_target ──失败──> END（边界拒答）
        │ 成功
        ├─ question 模式: retrieve → grade → assemble_answer → verify → followups
        └─ card 模式:     generate_card → verify → followups

节点职责（与 SOP 对齐）：
- resolve_target：靶点解析，未知靶点在此终止并给出可用列表（F 套件边界行为）；
- retrieve / grade：混合检索 + 充分性判定（证据不足则不组装、直接拒答）；
- assemble_answer：claim 逐字引用组装，禁止改写；
- verify：输出核验——每个 [Eid] 必须真实存在且其 claim 与原文逐字一致；
  核验不过的句子被剔除并显式记录（能力缺口上报，不静默通过）；
- followups：挂载该靶点的候选追问（SOP Step 5）。

状态（AgentState）沿边流动，每个节点只读/写自己负责的字段，
这就是 LangGraph 相比线性脚本的核心价值：节点可单独替换（如 grade 换 LLM）、
执行轨迹天然可记录（trace 字段）。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import TypedDict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langgraph.graph import END, StateGraph  # noqa: E402

from .tools import call_tool                                                  # noqa: E402


class AgentState(TypedDict, total=False):
    target_input: str        # 用户输入的靶点名/别名
    question: str | None     # None = 卡片模式；否则问答模式
    target_key: str
    hits: list               # retrieve 命中
    sufficient: bool         # grade 判定
    answer: dict             # assemble 产物（问答模式）
    card: dict               # generate_card 产物（卡片模式）
    dropped: list            # verify 剔除的未过核验句子
    followups: list
    refusal: str             # 终止原因（边界/证据不足）
    trace: list              # 节点执行轨迹


# ---------------------------------------------------------------- 节点
def n_resolve(state: AgentState) -> AgentState:
    r = call_tool("resolve_target", query=state["target_input"])
    trace = state.get("trace", []) + [{"node": "resolve_target", "ok": r["ok"]}]
    if not r["ok"]:
        return {"refusal": f"{r['reason']}；可用靶点: {', '.join(r['available'])}",
                "trace": trace}
    return {"target_key": r["target_key"], "trace": trace}


def n_retrieve(state: AgentState) -> AgentState:
    r = call_tool("retrieve", target_key=state["target_key"],
                  query=state["question"], top_k=8)
    return {"hits": r.get("hits", []),
            "trace": state["trace"] + [{"node": "retrieve",
                                        "n_hits": len(r.get("hits", [])),
                                        **({"capability_gap": r["capability_gap"]}
                                           if "capability_gap" in r else {})}]}


def n_grade(state: AgentState) -> AgentState:
    r = call_tool("answer", target_key=state["target_key"], question=state["question"])
    sufficient = r.get("mode") not in {None, "insufficient"}
    return {"sufficient": sufficient, "answer": r,
            "trace": state["trace"] + [{"node": "grade", "sufficient": sufficient}]}


def n_assemble_answer(state: AgentState) -> AgentState:
    return {"answer": state["answer"],
            "trace": state["trace"] + [{"node": "assemble_answer", "mode": state["answer"].get("mode")}]}


def n_generate_card(state: AgentState) -> AgentState:
    r = call_tool("generate_card", target_key=state["target_key"])
    return {"card": r["card"],
            "trace": state["trace"] + [{"node": "generate_card",
                                        "n_sections": len(r["card"]["sections"])}]}


def n_verify(state: AgentState) -> AgentState:
    from copy import deepcopy
    from rag.store import EvidenceStore
    from rag.verification import check_text, check_card
    entries = EvidenceStore(state["target_key"], use_vector=False).entries
    out, dropped = {}, []
    if "card" in state:
        card = deepcopy(state["card"])
        for sec in card["sections"]:
            if sec.get("hits") and not check_text(sec["body"], entries)["ok"]:
                dropped.append({"where": sec["title"], "reason": "internal_fidelity_failed"})
                sec.update(body="证据不足，待验证。引用核验未通过。", hits=[])
        audit = check_card(card, entries)
        if audit["missing_refs"]:
            out["refusal"] = "卡片存在无效引用，已阻断输出"
            out["card"] = {"sections": [], "followups": [], "target": card["target"]}
        else:
            out["card"] = card
    elif "answer" in state:
        result = deepcopy(state["answer"])
        if result.get("mode") != "insufficient" and not check_text(result.get("a", ""), entries)["ok"]:
            dropped.append({"where": "answer", "reason": "internal_fidelity_failed"})
            result.update(mode="insufficient", a="证据不足，待验证。引用核验未通过，答案已阻断。", refs=[])
        out["answer"] = result
    return {**out, "dropped": dropped,
            "trace": state["trace"] + [{"node": "verify", "dropped": len(dropped)}]}


def n_followups(state: AgentState) -> AgentState:
    r = call_tool("list_targets")
    name = next(t for t in r["targets"] if t["key"] == state["target_key"])
    # 候选追问取该靶点问答库 + 卡片模式自带 followups
    if "card" in state:
        followups = state["card"]["followups"]
    else:
        from rag.store import load_meta
        followups = [q["q"] for q in load_meta()[state["target_key"]]["qa"]]
    return {"followups": followups,
            "trace": state["trace"] + [{"node": "followups", "n": len(followups)}]}


# ---------------------------------------------------------------- 路由
def _route_after_resolve(state: AgentState) -> str:
    if "refusal" in state:
        return END
    return "retrieve" if state.get("question") else "generate_card"


def _route_after_grade(state: AgentState) -> str:
    return "assemble_answer" if state["sufficient"] else "verify"
    # 注：证据不足时 assemble_answer 内部（tools.answer）会输出 insufficient 拒答，
    # 图层不提前终止——拒答也是一种需要 verify/followups 的正式输出


def build_graph():
    g = StateGraph(AgentState)
    g.add_node("resolve_target", n_resolve)
    g.add_node("retrieve", n_retrieve)
    g.add_node("grade", n_grade)
    g.add_node("assemble_answer", n_assemble_answer)
    g.add_node("generate_card", n_generate_card)
    g.add_node("verify", n_verify)
    g.add_node("followups", n_followups)

    g.set_entry_point("resolve_target")
    g.add_conditional_edges("resolve_target", _route_after_resolve,
                            {"retrieve": "retrieve", "generate_card": "generate_card",
                             END: END})
    g.add_edge("retrieve", "grade")
    g.add_conditional_edges("grade", _route_after_grade,
                            {"assemble_answer": "assemble_answer", "verify": "verify"})
    g.add_edge("assemble_answer", "verify")
    g.add_edge("generate_card", "verify")
    g.add_edge("verify", "followups")
    g.add_edge("followups", END)
    return g.compile()


def run(target_input: str, question: str | None = None) -> AgentState:
    app = build_graph()
    return app.invoke({"target_input": target_input, "question": question,
                       "trace": []})
