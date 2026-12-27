"""Reproducible engineering evaluation; no claim of independent clinical validation."""
import argparse
import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0,str(ROOT/"experiments"))
from eval_stats import rate, bootstrap_mean, mcnemar_exact, holm, quantile
from rag.store import load_meta, EvidenceStore
from rag.pipeline import generate_card
from rag.verification import check_card


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--dataset",type=Path,default=ROOT/"experiments/datasets/regression.json")
    ap.add_argument("--outdir",type=Path,default=ROOT/"experiments/results_v2")
    args=ap.parse_args()
    dataset=json.loads(args.dataset.read_text(encoding="utf-8"))
    if not dataset.get("qa"):
        raise ValueError("Empty QA dataset: no accuracy estimate or publication claim is permitted")
    if len({c["id"] for c in dataset["qa"]}) != len(dataset["qa"]):
        raise ValueError("Duplicate case IDs")
    if args.dataset.resolve()!=(ROOT/"experiments/datasets/regression.json").resolve() and args.outdir.resolve()==(ROOT/"experiments/results_v2").resolve():
        raise ValueError("Use a separate --outdir for external evaluation; preserve regression outputs")
    out=args.outdir;out.mkdir(parents=True,exist_ok=True)
    variants=["baseline","full","no_criteria","no_synonyms","no_level"]
    runs={}
    for variant in variants:
        f=out/(variant+".json")
        subprocess.run([sys.executable,str(ROOT/"experiments/worker.py"),"--variant",variant,"--out",str(f),"--dataset",str(args.dataset)],check=True)
        runs[variant]=json.loads(f.read_text(encoding="utf-8"))
    summaries={}
    for v,r in runs.items():
        qa=r["qa"]
        strata={s:rate([x["ok"] for x in qa if x["stratum"]==s]) for s in sorted({x["stratum"] for x in qa})}
        summaries[v]={"qa_behavior":rate([x["ok"] for x in qa]),"strata":strata,
                      "qa_cluster_interval":bootstrap_mean(qa,"ok"),
                      "answerable":rate([x["ok"] for x in qa if x["expected"]!="refused"]),
                      "refusal":rate([x["ok"] for x in qa if x["expected"]=="refused"]),
                      "identity":rate([x["ok"] for x in r["identity"]]),
                      "retrieval":{m:bootstrap_mean(r["retrieval"],m) for m in ["recall@1","recall@3","recall@5","precision@5","rr","ndcg@5"]},
                      "latency_ms":{"median":quantile([x["latency_ms"] for x in qa],.5),"p95":quantile([x["latency_ms"] for x in qa],.95),"scope":"warm_store_one_pass_CPU; not deployment latency"}}
    comparisons=[]
    for v in variants:
        if v=="full":continue
        a=runs[v]["qa"];b=runs["full"]["qa"]
        diffs=[{"target":x["target"],"difference":int(y["ok"])-int(x["ok"])} for x,y in zip(a,b)]
        comparisons.append({"comparator":v,"candidate":"full","paired_difference":bootstrap_mean(diffs,"difference"),**mcnemar_exact([x["ok"] for x in a],[x["ok"] for x in b])})
    for r,p in zip(comparisons,holm([c["p_two_sided"] for c in comparisons])):r["holm_p"]=p
    audits=[]
    os.environ["TARGET_RAG_EMBED"]="off"
    for key in load_meta():
        s=EvidenceStore(key,use_vector=False);c=generate_card(s);a=check_card(c,s.entries)
        audits.append({"target":key,"ok":a["ok"],"missing_refs":a["missing_refs"],"numeric_records":c["quantitative"]["numeric_record_count"]})
    hashes={}
    for f in sorted((ROOT/"experiments/datasets").glob("*.json")):hashes[str(f.relative_to(ROOT))]=hashlib.sha256(f.read_bytes()).hexdigest()
    corpus_hash=hashlib.sha256()
    for f in sorted((ROOT/"experiments/baseline_v1/corpus").rglob("*.json*")):
        corpus_hash.update(str(f.relative_to(ROOT/"experiments/baseline_v1/corpus")).encode());corpus_hash.update(f.read_bytes())
    result={"schema":"2.0","created_at":datetime.now(timezone.utc).isoformat(),
            "environment":{"python":sys.version,"platform":platform.platform(),"vector_backend":"disabled_in_all_controlled_arms","seed":42},
            "dataset_hashes":hashes,"shared_frozen_corpus_sha256":corpus_hash.hexdigest(),
            "evaluation_scope":dataset.get("status","unverified_dataset_status"),
            "evaluated_dataset_sha256":hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
            "summaries":summaries,"comparisons":comparisons,"product_integrity":audits,
            "publication_readiness":{"ready":False,"missing":["independent blinded domain-expert labels","external target/source/time holdout","formal sample-size plan","inter-rater agreement and adjudication","clinical claim and correction verification","independent quantitative extraction benchmark","external LLM/RAG baseline with matched evidence and cost"]},
            "statistical_limitations":["few target clusters; exploratory intervals","Wilson assumes independent cases","McNemar/Holm are descriptive exploratory checks, not confirmatory inference","no model superiority or zero-hallucination claim","not all relevant evidence is labeled: retrieval precision is relative to supplied gold only"]}
    (out/"summary.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    with (out/"case_results.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=["variant","id","target","stratum","question","expected","mode","ok","latency_ms"]);w.writeheader()
        for v,r in runs.items():
            for c in r["qa"]:w.writerow({k:(v if k=="variant" else c[k]) for k in w.fieldnames})
    print(json.dumps({v:{"qa":s["qa_behavior"],"identity":s["identity"]} for v,s in summaries.items()},ensure_ascii=False))
    print("Publication readiness: NOT READY (independent validation outstanding)")
    return 0 if all(a["ok"] for a in audits) else 1


if __name__=="__main__":raise SystemExit(main())
