"""Record unit-test results and a publication gate separately."""
import argparse
import json
import sys
import unittest
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    ap=argparse.ArgumentParser();ap.add_argument("--require-publication",action="store_true");args=ap.parse_args()
    suite=unittest.defaultTestLoader.discover(str(ROOT/"tests"))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    report={"timestamp":datetime.now(timezone.utc).isoformat(),"python":sys.version,
            "tests_run":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),
            "skipped":[reason for _,reason in result.skipped],"engineering_checks_pass":result.wasSuccessful(),
            "publication_ready":False,"publication_reason":"Independent external validation has not been collected."}
    out=ROOT/"experiments/results_v2";out.mkdir(exist_ok=True)
    (out/"release_checks.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    if not result.wasSuccessful():return 1
    return 2 if args.require_publication else 0


if __name__=="__main__":raise SystemExit(main())
