# -*- coding: utf-8 -*-
"""在库靶点数据库画像一键刷新（Level A）：重抓 → diff → 确认 → 归档落库。

用法：
    python -m db.refresh_targets            # 全库预览（联网，约 2-3 分钟），只 diff 不落库
    python -m db.refresh_targets --apply    # 把上次预览的暂存结果落库（归档旧版后写入）
    python -m db.refresh_targets --symbol NECTIN4   # 只预览一个靶点

设计要点：
1. 两段式：preview 把新抓取写入 db/raw_staging/（暂存区）并返回 diff 汇总，
   用户确认后 apply 才归档旧版、替换 raw、重建 SQLite、重生成画像——
   与前端确认卡配合，一次点击不会直接改库。
2. 联网一律走 governance.network_open：离线模式阻断并记审计，与申请新靶点同口径。
3. 归档优先：apply 先把旧 raw 移入 db/raw/history/、旧 jsonl 移入 corpus/db/history/，
   再写新版；corpus_changelog.jsonl 只追加，任何刷新可回滚、可复现。
4. 单个靶点失败不拖垮全量：记入 failed 列表继续，与全量抓取容错一致。
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "db" / "raw"
STAGING_DIR = ROOT / "db" / "raw_staging"
RAW_HISTORY = RAW_DIR / "history"

_SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,19}$")


def _governed_post(query: str, variables: dict) -> dict:
    """受治理的 Open Targets GraphQL 调用（离线阻断 + 审计）。"""
    sys.path.insert(0, str(ROOT))
    from db.build_target_db import API
    from platform_core.governance import network_open
    req = urllib.request.Request(
        API, data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Content-Type": "application/json"})
    with network_open(req, timeout=40) as r:
        payload = json.loads(r.read())
    if payload.get("errors"):
        raise ValueError("Open Targets 查询失败：" + str(payload["errors"][0]["message"])[:200])
    return payload["data"]


def fetch_governed(symbol: str) -> dict:
    """governance 版的单靶点抓取（与 build_target_db.fetch_symbol 同口径，但走审计）。"""
    from db.build_target_db import _SEARCH_Q, _DETAIL_Q
    hits = _governed_post(_SEARCH_Q, {"q": symbol})["search"]["hits"]
    hit = next((h for h in hits if h["entity"] == "target"), None)
    if not hit:
        raise ValueError(f"未解析到靶点: {symbol}")
    t = _governed_post(_DETAIL_Q, {"id": hit["id"]})["target"]
    if t is None:
        raise ValueError(f"详情为空: {symbol} ({hit['id']})")
    from datetime import datetime, timezone
    t["_retrieved_at"] = datetime.now(timezone.utc).isoformat()
    t["_provenance_status"] = "network_retrieval_timestamp"
    return t


def _drug_map(t: dict) -> dict:
    """{药物名: 最高阶段}"""
    out = {}
    for r in ((t.get("drugAndClinicalCandidates") or {}).get("rows") or []):
        d = r.get("drug") or {}
        if d.get("name"):
            out[d["name"]] = r.get("maxClinicalStage") or ""
    return out


def _tract_set(t: dict) -> set:
    return {(x.get("modality"), x.get("label"))
            for x in (t.get("tractability") or []) if x.get("value")}


def diff_raw(old: dict, new: dict) -> dict:
    """两条 raw 记录 → 结构化 diff（机器可读 + 中文摘要）。"""
    do, dn = _drug_map(old), _drug_map(new)
    added = sorted(set(dn) - set(do))
    removed = sorted(set(do) - set(dn))
    transitions = [{"drug": k, "from": do[k], "to": dn[k]}
                   for k in sorted(set(do) & set(dn)) if do[k] != dn[k]]
    co = (old.get("associatedDiseases") or {}).get("count") or 0
    cn = (new.get("associatedDiseases") or {}).get("count") or 0
    fo = (old.get("functionDescriptions") or [""])[0]
    fn = (new.get("functionDescriptions") or [""])[0]
    to, tn = _tract_set(old), _tract_set(new)
    changed = bool(added or removed or transitions or co != cn
                   or fo != fn or to != tn)
    parts = []
    if added:
        parts.append(f"新增药物 {len(added)} 款（{', '.join(added[:3])}{'…' if len(added) > 3 else ''}）")
    if removed:
        parts.append(f"移除药物 {len(removed)} 款（{', '.join(removed[:3])}{'…' if len(removed) > 3 else ''}）")
    for tr in transitions:
        parts.append(f"{tr['drug']} 阶段 {tr['from'] or '?'}→{tr['to'] or '?'}")
    if co != cn:
        parts.append(f"疾病关联 {co}→{cn}")
    if fo != fn:
        parts.append("功能注释有更新")
    if to != tn:
        parts.append("可成药性评估有更新")
    return {
        "changed": changed,
        "drugs_added": added, "drugs_removed": removed,
        "stage_transitions": transitions,
        "diseases_count": [co, cn],
        "function_changed": fo != fn,
        "tractability_changed": to != tn,
        "summary": "；".join(parts) if parts else "无变化",
    }


def list_symbols(root: Path | None = None) -> list:
    raw = (Path(root) / "db" / "raw") if root else RAW_DIR
    return sorted(p.stem for p in raw.glob("*.json"))


def refresh_preview(symbols: list | None = None, root: Path | None = None,
                    fetcher=None, sleep: float = 0.25) -> dict:
    """重抓并 diff，把有变化的新记录写入暂存区。返回可 JSON 序列化的汇总。"""
    raw = (Path(root) / "db" / "raw") if root else RAW_DIR
    staging = (Path(root) / "db" / "raw_staging") if root else STAGING_DIR
    fetch = fetcher or fetch_governed
    syms = [s.strip().upper() for s in symbols] if symbols else list_symbols(root)
    for s in syms:
        if not _SYMBOL_RE.fullmatch(s):
            raise ValueError(f"靶点名称格式不合法：{s}")
    staging.mkdir(parents=True, exist_ok=True)
    changed, unchanged, failed = [], [], []
    manifest = {}
    for i, sym in enumerate(syms, 1):
        old_path = raw / f"{sym}.json"
        try:
            if not old_path.exists():
                raise ValueError("本地无 raw 缓存（不是自动画像靶点？）")
            old = json.loads(old_path.read_text(encoding="utf-8"))
            new = fetch(sym)
            d = diff_raw(old, new)
            d["symbol"] = sym
            if d["changed"]:
                (staging / f"{sym}.json").write_text(
                    json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
                manifest[sym] = d["summary"]
                changed.append(d)
            else:
                unchanged.append(sym)
        except Exception as e:
            failed.append({"symbol": sym, "error": str(e)[:200]})
        if sleep and i < len(syms):
            time.sleep(sleep)
    (staging / "_manifest.json").write_text(
        json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "summaries": manifest},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    return {"changed": changed, "unchanged": unchanged, "failed": failed,
            "total": len(syms),
            "note": "预览未落库；确认后调用 apply 才归档并写入。"}


def refresh_apply(root: Path | None = None) -> dict:
    """把暂存区的新记录落库：归档旧 raw → 替换 → 重建 SQLite → 逐靶点 update_one。"""
    sys.path.insert(0, str(ROOT))
    from db.build_target_db import rebuild_from_cache
    from db.gen_corpus_db import update_one
    raw = (Path(root) / "db" / "raw") if root else RAW_DIR
    staging = (Path(root) / "db" / "raw_staging") if root else STAGING_DIR
    history = raw / "history"
    staged = sorted(p for p in staging.glob("*.json")
                    if p.name != "_manifest.json") if staging.exists() else []
    if not staged:
        return {"applied": [], "note": "暂存区为空：没有待落库的刷新（先运行 preview）。"}
    summaries = {}
    manifest_path = staging / "_manifest.json"
    if manifest_path.exists():
        try:
            summaries = json.loads(manifest_path.read_text(encoding="utf-8")).get("summaries", {})
        except Exception:
            summaries = {}
    history.mkdir(parents=True, exist_ok=True)
    moved = []
    for fp in staged:
        sym = fp.stem
        old_path = raw / f"{sym}.json"
        if old_path.exists():
            old = json.loads(old_path.read_text(encoding="utf-8"))
            stamp = str(old.get("_retrieved_at") or "unknown")[:10]
            old_path.replace(history / f"{sym}_{stamp}.json")
        fp.replace(old_path)
        moved.append(sym)
    n = rebuild_from_cache(root)
    applied, failed = [], []
    for sym in moved:
        try:
            key, _ = update_one(sym, diff_summary=summaries.get(sym, ""), root=root)
            applied.append({"symbol": sym, "key": key})
        except Exception as e:
            failed.append({"symbol": sym, "error": str(e)[:200]})
    if manifest_path.exists():
        manifest_path.unlink()
    return {"applied": applied, "failed": failed, "sqlite_rows": n,
            "note": "旧版已归档 db/raw/history/ 与 corpus/db/history/；changelog 已追加。"}


def main() -> None:
    args = sys.argv[1:]
    if "--apply" in args:
        r = refresh_apply()
        print(f"落库 {len(r['applied'])} 个靶点，失败 {len(r['failed'])}，SQLite {r.get('sqlite_rows')} 行")
        return
    symbols = None
    if "--symbol" in args:
        symbols = [args[args.index("--symbol") + 1]]
    r = refresh_preview(symbols)
    print(f"预览完成：{r['total']} 个靶点，{len(r['changed'])} 个有变化，"
          f"{len(r['unchanged'])} 个无变化，{len(r['failed'])} 个失败")
    for d in r["changed"]:
        print(f"  {d['symbol']}: {d['summary']}")
    for f in r["failed"]:
        print(f"  ✗ {f['symbol']}: {f['error']}")
    if r["changed"]:
        print("确认后运行：python -m db.refresh_targets --apply")


if __name__ == "__main__":
    main()
