"""Isolated worker: baseline and candidate see the same frozen original corpus."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--variant", choices=["baseline", "full", "no_criteria", "no_synonyms", "no_level"])
ap.add_argument("--out", required=True)
ap.add_argument("--dataset", default=str(ROOT/"experiments/datasets/regression.json"))
args = ap.parse_args()
os.environ["TARGET_RAG_EMBED"] = "off"
sys.path.insert(0, str(ROOT/"experiments/baseline_v1" if args.variant=="baseline" else ROOT))
from rag import store as store_module
from rag.qa import answer
store_module.CORPUS_DIR = ROOT/"experiments/baseline_v1/corpus"
dataset = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
stores = {}
def get(key):
    if key not in stores:
        kw = {} if args.variant=="baseline" else {"use_vector":False, "use_synonyms":args.variant!="no_synonyms", "level_weight":0 if args.variant=="no_level" else .05}
        stores[key]=store_module.EvidenceStore(key, **kw)
    return stores[key]

qa=[]
for case in dataset["qa"]:
    s=get(case["target"])
    kw={"enforce_criteria":False} if args.variant=="no_criteria" else {}
    t=time.perf_counter(); r=answer(s, case["question"], **kw); elapsed=(time.perf_counter()-t)*1000
    refused=r["mode"]=="insufficient"
    if case["expected"]=="refused": ok=refused
    else:
        ok=not refused and set(case["refs"])<=set(r.get("refs",[])) and all(x in r["a"] for x in case.get("contains",[]))
        if case["expected"]=="partial": ok=ok and r["mode"]=="partial" and bool(r.get("missing"))
    qa.append({**case,"ok":bool(ok),"mode":r["mode"],"answer":r["a"],"actual_refs":r.get("refs",[]),"latency_ms":elapsed})
retrieval=[]
for case in dataset["retrieval"]:
    hits=get(case["target"]).retrieve(case["question"],top_k=10000,min_score=0,max_per_eid=1)
    ranked=list(dict.fromkeys(h["eid"] for h in hits)); gold=set(case["refs"])
    row={**case,"ranked":ranked[:10]}
    for k in [1,3,5]:
        row[f"recall@{k}"]=len(set(ranked[:k])&gold)/len(gold)
        row[f"precision@{k}"]=len(set(ranked[:k])&gold)/k
    row["rr"]=next((1/(i+1) for i,e in enumerate(ranked) if e in gold),0)
    import math
    dcg=sum((1/math.log2(i+2)) for i,e in enumerate(ranked[:5]) if e in gold)
    idcg=sum(1/math.log2(i+2) for i in range(min(5,len(gold))))
    row["ndcg@5"]=dcg/idcg
    retrieval.append(row)
identity=[{**c,"actual":store_module.resolve_target(c["query"])} for c in dataset["identity"]]
for c in identity:c["ok"]=c["actual"]==c["expected"]
Path(args.out).write_text(json.dumps({"variant":args.variant,"qa":qa,"retrieval":retrieval,"identity":identity},ensure_ascii=False,indent=2),encoding="utf-8")
