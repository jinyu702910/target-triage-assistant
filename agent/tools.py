# -*- coding: utf-8 -*-
"""类型化工具注册表：把 rag/ 各能力封装为带 schema 的工具，供 LangGraph 节点
（以及未来接入的 LLM function-calling）统一调用。

设计约定（target_v2 风格）：
- 每个工具声明 name / description / args（JSON-schema 风格 dict）/ func；
- 工具返回结构化 dict，不抛异常——业务失败以 {"ok": False, "reason": ...} 表达；
- 能力缺口显式上报（如向量后端不可用时的 capability_note），不静默。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag.store import EvidenceStore, load_meta, resolve_target as _resolve  # noqa: E402
from rag.qa import answer as _answer                                        # noqa: E402
from rag.pipeline import generate_card as _generate_card                    # noqa: E402

_STORES: dict[str, EvidenceStore] = {}


def _store(target_key: str) -> EvidenceStore:
    """按靶点缓存 EvidenceStore（索引构建含向量编码，复用避免重复加载）。"""
    if target_key not in _STORES:
        _STORES[target_key] = EvidenceStore(target_key)
    return _STORES[target_key]


# ---------------------------------------------------------------- 工具实现
def t_list_targets() -> dict:
    """列出知识库中全部靶点及其一句话判断。"""
    meta = load_meta()
    return {"ok": True, "targets": [
        {"key": k, "name": m["name"], "cutoff": m["cutoff"], "verdict": m["verdict"]}
        for k, m in meta.items()]}


def t_resolve_target(query: str) -> dict:
    """把用户输入的靶点名/别名/药物名解析为知识库靶点 key；解析不到返回 ok=False。"""
    key = _resolve(query)
    if key is None:
        return {"ok": False, "reason": f"知识库未收录靶点: {query}",
                "available": list(load_meta())}
    return {"ok": True, "target_key": key, "name": load_meta()[key]["name"]}


def t_retrieve(target_key: str, query: str, top_k: int = 6,
               section: str | None = None) -> dict:
    """混合检索（BM25+向量）返回 claim 级命中；向量不可用时报能力缺口。"""
    try:
        store = _store(target_key)
    except KeyError as e:
        return {"ok": False, "reason": str(e)}
    hits = store.retrieve(query, section=section, top_k=top_k,
                          min_score=1.0, max_per_eid=1)
    out = {"ok": True, "retrieval_mode": "hybrid" if store.vector is not None else "bm25", "hits": [
        {"eid": h["eid"], "level": h["level"], "title": h["title"],
         "text": h["text"], "bm25": h["score"], "hybrid": h["hybrid"]}
        for h in hits]}
    from rag.vector import capability_note
    note = capability_note()
    if note:
        out["capability_gap"] = note  # 显式上报：本次为纯 BM25 排序
    return out


def t_answer(target_key: str, question: str) -> dict:
    """追问式问答：bank / rag / insufficient 三模式（含未知概念闸门）。"""
    try:
        store = _store(target_key)
    except KeyError as e:
        return {"ok": False, "reason": str(e)}
    r = _answer(store, question)
    return {"ok": True, **r}


def t_generate_card(target_key: str) -> dict:
    """按 SOP 八段式生成靶点卡片（模板组装，claim 逐字+逐句引用）。"""
    try:
        store = _store(target_key)
    except KeyError as e:
        return {"ok": False, "reason": str(e)}
    return {"ok": True, "card": _generate_card(store)}


def t_get_evidence(target_key: str, eid: str) -> dict:
    """取单条证据原文（标题/来源/claims），供核验引用真实性。"""
    try:
        store = _store(target_key)
    except KeyError as e:
        return {"ok": False, "reason": str(e)}
    e = store.by_id.get(eid)
    if not e:
        return {"ok": False, "reason": f"证据不存在: {eid}"}
    return {"ok": True, "evidence": e}


# ---------------------------------------------------------------- 注册表
TOOLS = {
    "list_targets": {
        "description": "列出知识库全部靶点及一句话判断",
        "args": {"type": "object", "properties": {}, "required": []},
        "func": t_list_targets,
    },
    "resolve_target": {
        "description": "把靶点名/别名/药物名解析为知识库靶点 key",
        "args": {"type": "object",
                 "properties": {"query": {"type": "string", "description": "用户输入的靶点或药物名"}},
                 "required": ["query"]},
        "func": t_resolve_target,
    },
    "retrieve": {
        "description": "对指定靶点做混合检索，返回 claim 级命中（含 bm25 与 hybrid 分）",
        "args": {"type": "object",
                 "properties": {"target_key": {"type": "string"},
                                "query": {"type": "string"},
                                "top_k": {"type": "integer", "default": 6},
                                "section": {"type": ["string", "null"], "default": None}},
                 "required": ["target_key", "query"]},
        "func": t_retrieve,
    },
    "answer": {
        "description": "追问式问答：bank（已核验库）/ rag（检索组装）/ insufficient（拒答）",
        "args": {"type": "object",
                 "properties": {"target_key": {"type": "string"},
                                "question": {"type": "string"}},
                 "required": ["target_key", "question"]},
        "func": t_answer,
    },
    "generate_card": {
        "description": "按 SOP 八段式生成靶点卡片（逐句引用，不足则明示待验证）",
        "args": {"type": "object",
                 "properties": {"target_key": {"type": "string"}},
                 "required": ["target_key"]},
        "func": t_generate_card,
    },
    "get_evidence": {
        "description": "按证据编号取原文，核验引用真实性",
        "args": {"type": "object",
                 "properties": {"target_key": {"type": "string"},
                                "eid": {"type": "string"}},
                 "required": ["target_key", "eid"]},
        "func": t_get_evidence,
    },
}


def call_tool(name: str, **kwargs) -> dict:
    """统一调用入口：未知工具返回 ok=False 而非抛异常。"""
    tool = TOOLS.get(name)
    if tool is None:
        return {"ok": False, "reason": f"未知工具: {name}",
                "available": sorted(TOOLS)}
    return tool["func"](**kwargs)
