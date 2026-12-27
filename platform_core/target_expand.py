"""申请新靶点：本地预检 → Open Targets 候选确认 → 增量入库。

设计边界（与全局口径一致）：
1. 联网调用一律走 governance.network_open——离线模式自动阻断并记入审计，
   前端一次点击不能绕过项目的网络开关；
2. 新靶点只生成「数据库自动画像（未经人工 SOP 核验）」，与深度挖掘语料严格区分；
3. 增量追加不重排既有语料，新靶点不进入任何已冻结的评测题集（见 corpus_changelog.jsonl）。
"""
import json
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,19}$")


def _ot_post(query: str, variables: dict) -> dict:
    """受治理的 Open Targets GraphQL 调用：离线模式在 network_open 处被阻断并记录。"""
    from db.build_target_db import API
    from .governance import network_open
    req = urllib.request.Request(
        API, data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Content-Type": "application/json"})
    with network_open(req, timeout=40) as r:
        payload = json.loads(r.read())
    if payload.get("errors"):
        raise ValueError("Open Targets 查询失败：" + str(payload["errors"][0]["message"])[:200])
    return payload["data"]


def precheck(query: str) -> dict:
    """本地预检（无网络）：判断输入是否已在库、是否为基因级模糊名、是否变体不匹配。"""
    import sys
    sys.path.insert(0, str(ROOT))
    from rag.identity import normalize
    from rag.store import load_meta
    q = normalize(query)
    if not q:
        return {"status": "empty", "message": "请输入靶点名称。"}
    meta = load_meta()
    exact = [k for k, m in meta.items()
             if q in {normalize(v) for v in [m["name"], k, *m["aliases"]]}]
    if len(exact) == 1:
        return {"status": "exists", "key": exact[0], "name": meta[exact[0]]["name"],
                "message": f"该靶点已在库中：{meta[exact[0]]['name']}"}
    if len(exact) > 1:
        return {"status": "ambiguous",
                "matches": [{"key": k, "name": meta[k]["name"]} for k in exact],
                "message": "该名称对应多个库内靶点，请进一步明确。"}
    if q in {"kras", "cldn18", "claudin18"}:
        return {"status": "ambiguous_gene",
                "message": "这是基因级名称。KRAS 不自动映射为 G12C，CLDN18 不自动映射为 18.2；"
                           "请明确变体或亚型后再申请（如 KRAS G12D、CLDN18.1）。"}
    # 变体/亚型不匹配：输入带变体写法，且库内已有同基因其他变体
    variant = re.findall(r"(?:p\.)?([a-z]\d{1,4}[a-z])", q)
    isoform = re.findall(r"(?:cldn|claudin)18[.\-]?(\d+)", q)
    if variant or isoform:
        gene = re.match(r"([a-z]+\d*)", q)
        base = gene.group(1) if gene else ""
        related = [k for k, m in meta.items()
                   if base and normalize(m["name"]).startswith(base)]
        if related:
            k = related[0]
            return {"status": "variant_mismatch", "existing_key": k,
                    "existing_name": meta[k]["name"],
                    "message": f"库内已有 {meta[k]['name']}，与你输入的变体/亚型不同。"
                               "可以查看现有卡片，或按新条目申请（证据将来自基因级画像，"
                               "变体层面内容需另行补充）。"}
    # 近似提示（你可能想找）：双向子串，至少 3 个字符，最多 5 条
    near = []
    if len(q) >= 3:
        for k, m in meta.items():
            forms = {normalize(v) for v in [m["name"], k, *m["aliases"]]}
            if any(q in f or f in q for f in forms if len(f) >= 3):
                near.append({"key": k, "name": m["name"]})
            if len(near) >= 5:
                break
    return {"status": "not_found", "near": near,
            "message": "库中未收录该靶点。可以联网检索 Open Targets 候选并申请添加。"}


def search_candidates(query: str, size: int = 5) -> list:
    """Open Targets 靶点搜索候选：symbol / 全名 / Ensembl ID，供用户确认是哪一个。"""
    from db.build_target_db import _SEARCH_Q
    q = re.sub(r'\s+', " ", str(query).strip())[:60]
    if not q:
        raise ValueError("请输入要检索的靶点名称")
    search_q = _SEARCH_Q.replace("size:1", f"size:{int(size)}")
    hits = _ot_post(search_q, {"q": q})["search"]["hits"]
    return [{"symbol": h.get("name") or h.get("id"), "name": h.get("name") or "",
             "ensembl": h.get("id") or "", "entity": h.get("entity") or ""}
            for h in hits if h.get("entity") == "target"]


def fetch_and_add(symbol: str, aliases: list | None = None, category: str = "其他") -> tuple[str, dict]:
    """抓取详情 → 写 raw 缓存 → 重建 SQLite → 增量生成画像。返回 (key, meta)。"""
    import sys
    sys.path.insert(0, str(ROOT))
    from db.build_target_db import _DETAIL_Q, RAW_DIR, rebuild_from_cache
    from db.gen_corpus_db import add_one
    sym = str(symbol).strip().upper()
    if not _SYMBOL_RE.fullmatch(sym):
        raise ValueError("靶点名称格式不合法（仅限字母、数字、点和短横线）")
    hits = _ot_post(
        """query s($q:String!){
          search(queryString:$q, entityNames:["target"], page:{index:0,size:1}){
            hits{ id entity name }
          }
        }""", {"q": sym})["search"]["hits"]
    hit = next((h for h in hits if h["entity"] == "target"), None)
    if not hit:
        raise ValueError(f"Open Targets 未解析到靶点：{sym}。请核对拼写或换一个官方名称。")
    t = _ot_post(_DETAIL_Q, {"id": hit["id"]})["target"]
    if t is None:
        raise ValueError(f"Open Targets 返回空详情：{sym} ({hit['id']})")
    from datetime import datetime, timezone
    t["_retrieved_at"] = datetime.now(timezone.utc).isoformat()
    t["_provenance_status"] = "network_retrieval_timestamp"
    RAW_DIR.mkdir(exist_ok=True)
    (RAW_DIR / f"{t['approvedSymbol']}.json").write_text(
        json.dumps(t, ensure_ascii=False, indent=1), encoding="utf-8")
    rebuild_from_cache()
    clean_aliases = [a.strip() for a in (aliases or []) if isinstance(a, str) and a.strip()][:8]
    return add_one(t["approvedSymbol"], clean_aliases or [t["approvedSymbol"].lower()], category)


def card_payload(key: str) -> dict:
    """生成与前端 DATA.targets[key] 同构的卡片数据，供运行时注入页面。"""
    import sys
    sys.path.insert(0, str(ROOT))
    from rag.store import EvidenceStore, load_meta
    from rag.pipeline import generate_card
    from rag.verification import check_card
    meta = load_meta()
    if key not in meta:
        raise ValueError(f"未知靶点：{key}")
    store = EvidenceStore(key, use_vector=False)
    card = generate_card(store)
    return {"key": key, "target": {
        "name": meta[key]["name"], "aliases": [key, *meta[key]["aliases"]],
        "auto": meta[key].get("auto", False), "card": card,
        "audit": check_card(card, store.entries), "examples": [], "cached_qa": {}}}
