# -*- coding: utf-8 -*-
"""靶点数据库构建器：Open Targets Platform GraphQL API → 本地 SQLite。

用法：
    python -m db.build_target_db            # 全量抓取（联网，约 2-3 分钟）
    python -m db.build_target_db --offline  # 只用 db/raw/*.json 缓存重建 SQLite（断网可用）
    python -m db.build_target_db --symbol NECTIN4  # 只抓取一个靶点，再连同全部缓存重建 SQLite

设计要点（教学注释）：
1. 事实与派生分离：API 返回的原始 JSON 先落盘到 db/raw/（一次抓取、永久可复现），
   SQLite 是从原始 JSON 派生的查询层——断网时可用 --offline 从缓存无损重建。
2. 一行一靶点，宽字段用 JSON 文本列：这是「文档型」数据（变长列表），
   用关系表范式化反而增加复杂度；SQLite 的 json_extract 已够用。
3. 限速 sleep 0.25s：公共 API 礼仪，避免触发限流。
"""
import argparse
import json
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path
from datetime import datetime, timezone
from contextlib import closing

ROOT = Path(__file__).resolve().parent.parent
DB_DIR = ROOT / "db"
RAW_DIR = DB_DIR / "raw"
SQLITE_PATH = DB_DIR / "targets.db"

API = "https://api.platform.opentargets.org/api/v4/graphql"

_SEARCH_Q = """query s($q:String!){
  search(queryString:$q, entityNames:["target"], page:{index:0,size:1}){
    hits{ id entity name }
  }
}"""

_DETAIL_Q = """query t($id:String!){
  target(ensemblId:$id){
    id approvedSymbol approvedName biotype
    functionDescriptions
    subcellularLocations{ location }
    tractability{ modality label value }
    drugAndClinicalCandidates{
      count
      rows{ id maxClinicalStage
        drug{ name drugType maximumClinicalStage
              mechanismsOfAction{ rows{ mechanismOfAction } } }
        diseases{ disease{ name } } }
    }
    associatedDiseases(page:{index:0,size:8}){
      count rows{ disease{ name } score }
    }
  }
}"""


def _post(query: str, variables: dict) -> dict:
    req = urllib.request.Request(
        API, data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        payload = json.loads(r.read())
    if payload.get("errors"):
        raise RuntimeError(payload["errors"][0]["message"][:300])
    return payload["data"]


def fetch_symbol(symbol: str) -> dict:
    """symbol → Ensembl ID → 详情。返回规整后的原始记录。"""
    hits = _post(_SEARCH_Q, {"q": symbol})["search"]["hits"]
    hit = next((h for h in hits if h["entity"] == "target"), None)
    if not hit:
        raise RuntimeError(f"未解析到靶点: {symbol}")
    t = _post(_DETAIL_Q, {"id": hit["id"]})["target"]
    if t is None:
        raise RuntimeError(f"详情为空: {symbol} ({hit['id']})")
    t["_retrieved_at"] = datetime.now(timezone.utc).isoformat()
    t["_provenance_status"] = "network_retrieval_timestamp"
    return t


def build_sqlite(records: list[dict], path=None) -> None:
    sqlite_path = Path(path) if path else SQLITE_PATH
    sqlite_path.parent.mkdir(exist_ok=True)
    previous_dates = {}
    if sqlite_path.exists():
        with closing(sqlite3.connect(sqlite_path)) as previous:
            previous_dates = dict(previous.execute("SELECT symbol,fetched_at FROM targets"))
    temporary_path = sqlite_path.with_suffix(".building.db")
    if temporary_path.exists():
        temporary_path.unlink()
    con = sqlite3.connect(temporary_path)
    con.execute("""CREATE TABLE targets(
        symbol TEXT PRIMARY KEY, ensembl TEXT, name TEXT, biotype TEXT,
        function TEXT, subcell_json TEXT, tractability_json TEXT,
        drugs_count INTEGER, drugs_json TEXT,
        diseases_count INTEGER, diseases_json TEXT, fetched_at TEXT)""")
    con.execute("""CREATE TABLE db_meta(key TEXT PRIMARY KEY, value TEXT)""")
    for t in records:
        drugs = (t.get("drugAndClinicalCandidates") or {})
        rows = []
        for r in (drugs.get("rows") or []):
            d = r.get("drug") or {}
            moa = (d.get("mechanismsOfAction") or {}).get("rows") or []
            dis = [x["disease"]["name"] for x in (r.get("diseases") or []) if x.get("disease")]
            # F1 修复：不再按字母序截断（sorted(set(dis))[:6] 会把获批适应症
            # 截掉，如 NECTIN4 的 urothelial carcinoma 被 adenoid 等字母靠前项挤掉）。
            # 保留 API 返回顺序（Open Targets 按相关性排序），去重后最多留 10 个。
            seen = set()
            dis_ordered = [x for x in dis if not (x in seen or seen.add(x))][:10]
            rows.append({
                "name": d.get("name"), "type": d.get("drugType"),
                "stage": r.get("maxClinicalStage"),
                "moa": moa[0]["mechanismOfAction"] if moa else "",
                "diseases": dis_ordered,
            })
        ad = t.get("associatedDiseases") or {}
        con.execute("INSERT OR REPLACE INTO targets VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (
            t.get("approvedSymbol"), t.get("id"), t.get("approvedName"), t.get("biotype"),
            (t.get("functionDescriptions") or [""])[0],
            json.dumps([x["location"] for x in (t.get("subcellularLocations") or [])],
                       ensure_ascii=False),
            json.dumps(t.get("tractability") or [], ensure_ascii=False),
            drugs.get("count") or 0, json.dumps(rows, ensure_ascii=False),
            ad.get("count") or 0,
            json.dumps([{"name": x["disease"]["name"], "score": round(x["score"], 3)}
                        for x in (ad.get("rows") or []) if x.get("disease")],
                       ensure_ascii=False),
            t.get("_retrieved_at") or previous_dates.get(t.get("approvedSymbol")) or "unknown",
        ))
    con.execute("INSERT OR REPLACE INTO db_meta VALUES('built_at', ?)",
                (time.strftime("%Y-%m-%d %H:%M:%S"),))
    con.execute("INSERT OR REPLACE INTO db_meta VALUES('n_targets', ?)", (str(len(records)),))
    con.commit()
    con.close()
    temporary_path.replace(sqlite_path)


def fetch_one(symbol: str) -> dict:
    """抓取单个靶点并写入 db/raw/ 缓存；随后可用 rebuild_from_cache() 并入 SQLite。"""
    RAW_DIR.mkdir(exist_ok=True)
    t = fetch_symbol(symbol.strip().upper())
    (RAW_DIR / f"{t['approvedSymbol']}.json").write_text(
        json.dumps(t, ensure_ascii=False, indent=1), encoding="utf-8")
    return t


def rebuild_from_cache(root=None) -> int:
    """用 db/raw/*.json 全量重建 SQLite（raw 缓存是事实源，SQLite 是派生查询层）。

    root 参数供测试与刷新流程指定替代根目录；缺省用正式目录。"""
    raw = (Path(root) / "db" / "raw") if root else RAW_DIR
    records = [json.loads(fp.read_text(encoding="utf-8")) for fp in sorted(raw.glob("*.json"))]
    if records:
        build_sqlite(records, path=(Path(root) / "db" / "targets.db") if root else None)
    return len(records)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="只用 db/raw/ 缓存重建 SQLite")
    ap.add_argument("--symbol", help="只抓取一个靶点（联网），写入缓存后重建 SQLite")
    args = ap.parse_args()
    sys.path.insert(0, str(ROOT))
    from db.target_list import SYMBOLS

    if args.symbol:
        t = fetch_one(args.symbol)
        print(f"[single] {t['approvedSymbol']} → {t['id']}  "
              f"drugs={(t.get('drugAndClinicalCandidates') or {}).get('count', 0)}")
        n = rebuild_from_cache()
        print(f"SQLite 已重建（{n} 行，含新靶点）: {SQLITE_PATH}")
        return

    records = []
    if args.offline:
        for fp in sorted(RAW_DIR.glob("*.json")):
            records.append(json.loads(fp.read_text(encoding="utf-8")))
        print(f"[offline] 从缓存载入 {len(records)} 个靶点")
    else:
        RAW_DIR.mkdir(exist_ok=True)
        ok, fail = 0, []
        for i, sym in enumerate(SYMBOLS, 1):
            cache = RAW_DIR / f"{sym}.json"
            try:
                t = fetch_symbol(sym)
                cache.write_text(json.dumps(t, ensure_ascii=False, indent=1), encoding="utf-8")
                records.append(t)
                ok += 1
                print(f"[{i:>3}/{len(SYMBOLS)}] {sym:<10} → {t['id']}  "
                      f"drugs={ (t.get('drugAndClinicalCandidates') or {}).get('count', 0)}")
            except Exception as e:  # 单个失败不拖垮全量：记录后继续
                fail.append((sym, str(e)[:120]))
                print(f"[{i:>3}/{len(SYMBOLS)}] {sym:<10} ✗ {e}")
            time.sleep(0.25)
        if fail:
            print(f"\n失败 {len(fail)} 个：{fail}")
        print(f"\n成功抓取 {ok}/{len(SYMBOLS)} 个靶点")
    if records:
        build_sqlite(records)
        print(f"SQLite 已写入: {SQLITE_PATH}（{len(records)} 行）")


if __name__ == "__main__":
    main()
