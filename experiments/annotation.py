"""Prospective annotation agreement. Missing labels never become successes."""
import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path


def cohens_kappa(a,b):
    if len(a)!=len(b):raise ValueError("paired labels must have equal lengths")
    if not a:return {"n":0,"agreement":None,"kappa":None}
    n=len(a);ca,cb=Counter(a),Counter(b)
    observed=sum(x==y for x,y in zip(a,b))/n
    expected=sum(ca[k]*cb[k] for k in set(ca)|set(cb))/(n*n)
    return {"n":n,"agreement":observed,"kappa":(observed-expected)/(1-expected) if expected<1 else None,
            "caveat":"kappa undefined when expected agreement is one; review category imbalance"}


if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("csv");args=ap.parse_args()
    rows=list(csv.DictReader(Path(args.csv).open(encoding="utf-8-sig")))
    complete=[r for r in rows if r.get("annotator_a") and r.get("annotator_b")]
    print(json.dumps({**cohens_kappa([r["annotator_a"] for r in complete],[r["annotator_b"] for r in complete]),
                      "unannotated":len(rows)-len(complete)},ensure_ascii=False,indent=2))
