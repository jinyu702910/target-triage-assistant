# -*- coding: utf-8 -*-
"""一次性对比脚本：自动画像工作流 vs 深度挖掘语料（KRAS / KRAS G12C）。

只做对比演示：抓取结果写入 work_compare/ 临时目录，
不触碰 db/raw/、targets.db 与 corpus/ 任何正式文件。
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from db.build_target_db import fetch_symbol  # 复用正式抓取逻辑
from db.gen_corpus_db import build_one       # 复用正式画像生成逻辑

OUT = ROOT / "work_compare"
OUT.mkdir(exist_ok=True)

SYMBOL = "KRAS"

print(f"[1/3] 联网抓取 {SYMBOL}（Open Targets GraphQL）...")
t = fetch_symbol(SYMBOL)
fetched = t["_retrieved_at"]
(OUT / f"{SYMBOL}_raw.json").write_text(
    json.dumps(t, ensure_ascii=False, indent=1), encoding="utf-8")

# 按 build_sqlite 的同样逻辑把原始记录转成 SQLite 行，再交给 build_one
drugs = (t.get("drugAndClinicalCandidates") or {})
rows = []
for r in (drugs.get("rows") or []):
    d = r.get("drug") or {}
    moa = (d.get("mechanismsOfAction") or {}).get("rows") or []
    dis = [x["disease"]["name"] for x in (r.get("diseases") or []) if x.get("disease")]
    rows.append({
        "name": d.get("name"), "type": d.get("drugType"),
        "stage": r.get("maxClinicalStage"),
        "moa": moa[0]["mechanismOfAction"] if moa else "",
        "diseases": sorted(set(dis))[:6],
    })
ad = t.get("associatedDiseases") or {}
row = (
    t.get("approvedSymbol"), t.get("id"), t.get("approvedName"), t.get("biotype"),
    (t.get("functionDescriptions") or [""])[0],
    json.dumps([x["location"] for x in (t.get("subcellularLocations") or [])], ensure_ascii=False),
    json.dumps(t.get("tractability") or [], ensure_ascii=False),
    drugs.get("count") or 0, json.dumps(rows, ensure_ascii=False),
    ad.get("count") or 0,
    json.dumps([{"name": x["disease"]["name"], "score": round(x["score"], 3)}
                for x in (ad.get("rows") or []) if x.get("disease")], ensure_ascii=False),
    fetched,
)

print("[2/3] 用正式 build_one 生成自动画像...")
entries, meta = build_one(SYMBOL, row, [SYMBOL.lower()], "GTP酶", fetched)
(OUT / f"{SYMBOL}_auto_profile.json").write_text(
    json.dumps({"entries": entries, "meta": meta}, ensure_ascii=False, indent=1),
    encoding="utf-8")

print("[3/3] 读入深度挖掘语料对比...")
hand_corpus = (ROOT / "corpus" / "kras_g12c.jsonl").read_text(encoding="utf-8")
hand_entries = [json.loads(l) for l in hand_corpus.strip().splitlines()]
hand_meta = json.loads((ROOT / "corpus" / "meta.json").read_text(encoding="utf-8"))["kras_g12c"]

print("\n===== 自动画像（基因级 KRAS）=====")
print(f"证据条目 {len(entries)} 条：")
for e in entries:
    print(f"  {e['id']} [{e['level']}/{e['kind']}] {e['title']} → {len(e['claims'])} 条 claims")
print(f"meta.verdict: {meta['verdict'][:120]}...")
print(f"meta.drugs: {len(meta['drugs'])} 款（仅名称/阶段/机制，无企业无数值）")

print("\n===== 深度挖掘语料（变体级 KRAS G12C）=====")
print(f"证据条目 {len(hand_entries)} 条：")
for e in hand_entries:
    print(f"  {e['id']} [{e['level']}/{e['kind']}] {e['title']} → {len(e['claims'])} 条 claims")
print(f"meta.drugs: {len(hand_meta['drugs'])} 款（含企业/状态/临床数值/引用）")
print(f"meta.qa: {len(hand_meta.get('qa', []))} 条预置问答")
print(f"语料总字符数：自动 {sum(len(json.dumps(e, ensure_ascii=False)) for e in entries)} "
      f"vs 人工 {len(hand_corpus)}")
