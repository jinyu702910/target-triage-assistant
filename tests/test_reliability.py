import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from contextlib import closing
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/"experiments"))
os.environ["TARGET_RAG_EMBED"]="off"
from rag.store import EvidenceStore, resolve_target, load_meta
from rag.qa import answer
from rag.pipeline import generate_card
from rag.verification import check_text, check_card
from rag.quantitative import extract
from eval_stats import wilson,mcnemar_exact,holm,bootstrap_mean


class ReliabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.s=EvidenceStore("cldn18_2",use_vector=False)

    def test_variant_boundaries(self):
        for q in ["","KRAS","KRAS G12D","KRAS G13D","CLDN18","CLDN18.1","EGFR和HER2"]:
            with self.subTest(q=q):self.assertIsNone(resolve_target(q))

    def test_known_aliases(self):
        for q,k in [("KRAS G12C","kras_g12c"),("HER2","erbb2"),("CD20","ms4a1"),("PTPN11","shp2")]:
            self.assertEqual(resolve_target(q),k)

    def test_wrong_cancer_refused(self):
        self.assertEqual(answer(self.s,"佐妥昔单抗治疗肺癌的数据")["mode"],"insufficient")

    def test_wrong_drug_metric_refused(self):
        self.assertEqual(answer(self.s,"佐妥昔单抗的半衰期是多少")["mode"],"insufficient")

    def test_sample_size_semantics(self):
        r=answer(self.s,"SPOTLIGHT的样本量是多少")
        self.assertEqual(r["mode"],"quantitative");self.assertIn("565",r["a"])
        self.assertEqual(r["numeric_records"][0]["metric"],"sample_size")

    def test_partial_answer(self):
        r=answer(self.s,"SPOTLIGHT的PFS和半衰期是多少")
        self.assertEqual(r["mode"],"partial");self.assertIn("half_life",r["missing"])

    def test_missing_entity_is_not_guessed(self):
        self.assertEqual(answer(self.s,"样本量是多少")["mode"],"insufficient")

    def test_forged_citation_blocked(self):
        self.assertFalse(check_text("治愈率100% [E999]",self.s.entries)["ok"])

    def test_suffix_match_cannot_hide_fabrication(self):
        c=self.s.entries[0]["claims"][0]
        self.assertFalse(check_text("所有患者均治愈；"+c+" [E1]",self.s.entries)["ok"])

    def test_changed_number_rejected(self):
        e=self.s.by_id["E4"];c=e["claims"][0]
        self.assertTrue(check_text(c+" [E4]",self.s.entries)["ok"])
        self.assertFalse(check_text(c.replace("565","999")+" [E4]",self.s.entries)["ok"])

    def test_zero_supported_text_not_scored_perfect(self):
        self.assertFalse(check_text("",self.s.entries)["ok"])

    def test_full_card_missing_ref(self):
        c=generate_card(self.s);c["verdict"]="不成立 [E999]"
        self.assertFalse(check_card(c,self.s.entries)["ok"])

    def test_all_product_cards(self):
        for k in load_meta():
            with self.subTest(k=k):
                s=EvidenceStore(k,use_vector=False);c=generate_card(s)
                self.assertTrue(check_card(c,s.entries)["ok"])
                self.assertTrue(all(v is None for v in c["scores"].values()))

    def test_db_epidemiology_label(self):
        c=generate_card(EvidenceStore("erbb2",use_vector=False))
        self.assertIn("不等同于流行病学",c["sections"][1]["title"])

    def test_mixed_ranking_does_not_break(self):
        s=EvidenceStore.__new__(EvidenceStore)
        s.index=SimpleNamespace(score=lambda q:[0,3]);s.vector=SimpleNamespace(score=lambda q:[1,0]);s.level_weight=0
        s.units=[{"eid":"E1","level":"L3","sections":[]},{"eid":"E2","level":"L3","sections":[]}]
        self.assertEqual([h["eid"] for h in s.retrieve("x",min_score=1)],["E2"])

    def test_numeric_spans_reconstruct_exactly(self):
        for row in extract(self.s.entries):
            self.assertEqual(row["context"][row["start"]:row["end"]],row["quote"])
            self.assertIsNone(row["ci95"])

    def test_no_effect_inference_from_unpaired_medians(self):
        es=[{"id":"E1","title":"Study","ref":"source","claims":["mPFS 5.1个月","mOS 9.3个月"]}]
        self.assertTrue(all("descriptive_difference" not in r for r in extract(es)))

    def test_paired_difference_is_descriptive(self):
        rows=[r for r in extract(self.s.entries) if r["eid"]=="E4" and r["metric"]=="pfs"]
        self.assertAlmostEqual(rows[0]["descriptive_difference"],1.9)

    def test_source_quote_is_in_downloaded_abstract(self):
        rows=json.loads((ROOT/"corpus/primary/clinical_trials.json").read_text(encoding="utf-8"))
        for row in rows:
            source=json.loads((ROOT/"corpus/primary"/(row["pmid"]+".json")).read_text(encoding="utf-8"))
            normalize=lambda s:re.sub(r"\s+"," ",s.replace("·",".")).strip()
            # Multi-sentence quote may omit intervening sentences; each part
            # must occur verbatim in order in the source.
            parts=re.split(r"(?<=[.!?])\s+(?=[A-Z])",row["source_quote"])
            self.assertTrue(parts and all(normalize(x) in normalize(source["abstract"]) for x in parts))
            for value in [row["hr"],*row["hr_ci95"],row["p"]]:
                self.assertRegex(normalize(row["source_quote"]),re.escape(str(value))+r"0*(?!\d)")

    def test_missing_primary_os_not_filled(self):
        rows=json.loads((ROOT/"corpus/primary/clinical_trials.json").read_text(encoding="utf-8"))
        r=next(r for r in rows if r["trial"]=="SPOTLIGHT" and r["endpoint"]=="OS")
        self.assertEqual(r["median"],[None,None]);self.assertTrue(r["correction_notice"])

    def test_offline_timestamp_preserved(self):
        from db import build_target_db as db
        with tempfile.TemporaryDirectory() as tmp, patch.object(db,"SQLITE_PATH",Path(tmp)/"test.db"):
            record={"approvedSymbol":"TEST","_retrieved_at":"2020-01-02T00:00:00Z"}
            db.build_sqlite([record]);db.build_sqlite([{"approvedSymbol":"TEST"}])
            with closing(sqlite3.connect(db.SQLITE_PATH)) as con:
                self.assertEqual(con.execute("SELECT fetched_at FROM targets").fetchone()[0],record["_retrieved_at"])

    def test_unknown_timestamp_stays_unknown(self):
        from db import build_target_db as db
        with tempfile.TemporaryDirectory() as tmp, patch.object(db,"SQLITE_PATH",Path(tmp)/"test.db"):
            db.build_sqlite([{"approvedSymbol":"TEST"}])
            with closing(sqlite3.connect(db.SQLITE_PATH)) as con:self.assertEqual(con.execute("SELECT fetched_at FROM targets").fetchone()[0],"unknown")

    def test_statistics_known_values(self):
        self.assertIsNone(wilson(0,0));self.assertAlmostEqual(wilson(10,10)[0],.7224672,places=6)
        self.assertEqual(mcnemar_exact([False]*5,[True]*5)["p_two_sided"],.0625)
        self.assertEqual(holm([.01,.04,.03]),[.03,.06,.06])

    def test_bootstrap_reproducible(self):
        rows=[{"target":"a","x":0},{"target":"b","x":1}]
        self.assertEqual(bootstrap_mean(rows,"x",n_boot=100),bootstrap_mean(rows,"x",n_boot=100))

    def test_agreement_requires_real_labels(self):
        from annotation import cohens_kappa
        self.assertIsNone(cohens_kappa([],[])["kappa"])
        self.assertAlmostEqual(cohens_kappa(["a","a","a","b"],["a","b","b","b"])["kappa"],.2)

    def test_external_validation_template_has_no_results(self):
        data=json.loads((ROOT/"experiments/datasets/external_blind_template.json").read_text(encoding="utf-8"))
        self.assertEqual(data["qa"],[])
        self.assertEqual(data["status"],"not_collected")

    def test_graph_actually_removes_unverified_answer(self):
        try:from agent.graph import n_verify
        except ImportError:self.skipTest("langgraph optional; install requirements for this check")
        r=n_verify({"target_key":"cldn18_2","trace":[],"answer":{"mode":"rag","a":"所有患者治愈 [E999]","refs":["E999"]}})
        self.assertEqual(r["answer"]["mode"],"insufficient");self.assertNotIn("治愈",r["answer"]["a"])

    def test_graph_end_to_end(self):
        try:from agent.graph import run
        except ImportError:self.skipTest("langgraph optional")
        r=run("CLDN18.2","SPOTLIGHT的样本量是多少")
        self.assertIn("565",r["answer"]["a"]);self.assertEqual(r["dropped"],[])


if __name__=="__main__":unittest.main()
