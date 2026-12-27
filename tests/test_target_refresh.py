"""数据库画像刷新（Level A）：diff 器、归档、容错、离线阻断、幂等性。

联网用例不在本文件；fetcher 一律注入假数据，root 一律用临时目录，
不触碰正式 db/raw、targets.db 与 corpus。
"""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("TARGET_RAG_EMBED", "off")
R = Path(__file__).resolve().parents[1]

from db.build_target_db import build_sqlite
from db.refresh_targets import diff_raw, refresh_preview, refresh_apply
from platform_core.governance import ACTIVE


def raw_record(symbol="FAKE1", drugs=None, dis_count=2, func="Fake function annotation.",
               retrieved="2026-09-13T00:00:00+00:00"):
    rows = []
    for name, stage in (drugs or {"FakeDrug": "PHASE_2"}).items():
        rows.append({"id": name, "maxClinicalStage": stage,
                     "drug": {"name": name, "drugType": "Small molecule",
                              "mechanismsOfAction": {"rows": [{"mechanismOfAction": "x inhibitor"}]}},
                     "diseases": [{"disease": {"name": "Fake Cancer"}}]})
    return {"approvedSymbol": symbol, "id": "ENSG00000000001",
            "approvedName": "fake target", "biotype": "protein_coding",
            "functionDescriptions": [func],
            "subcellularLocations": [{"location": "nucleus"}],
            "tractability": [{"modality": "SM", "label": "Small molecule", "value": True}],
            "drugAndClinicalCandidates": {"count": len(rows), "rows": rows},
            "associatedDiseases": {"count": dis_count,
                                   "rows": [{"disease": {"name": "Fake Cancer"}, "score": 0.9}]},
            "_retrieved_at": retrieved}


class FixtureMixin:
    """临时 root：raw 缓存 + targets.db + corpus（meta.json/meta_db/jsonl）。"""

    def make_root(self, symbols=("FAKE1",)):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        (root / "db" / "raw").mkdir(parents=True)
        (root / "corpus" / "db").mkdir(parents=True)
        (root / "corpus" / "meta.json").write_text("{}", encoding="utf-8")
        meta_db = {}
        for sym in symbols:
            rec = raw_record(sym)
            (root / "db" / "raw" / f"{sym}.json").write_text(
                json.dumps(rec, ensure_ascii=False), encoding="utf-8")
            key = sym.lower()
            (root / "corpus" / "db" / f"{key}.jsonl").write_text(
                json.dumps({"id": "E1", "level": "L3", "kind": "数据库",
                            "title": f"旧画像 {sym}", "ref": "old", "sections": ["生物学功能"],
                            "claims": ["旧版内容"]}, ensure_ascii=False),
                encoding="utf-8")
            meta_db[key] = {"name": sym, "aliases": [key], "corpus": f"db/{key}.jsonl",
                            "cutoff": "2026-09-12", "auto": True}
        (root / "corpus" / "meta_db.json").write_text(
            json.dumps(meta_db, ensure_ascii=False), encoding="utf-8")
        records = [json.loads(p.read_text(encoding="utf-8"))
                   for p in sorted((root / "db" / "raw").glob("*.json"))]
        build_sqlite(records, path=root / "db" / "targets.db")
        self.addCleanup(tmp.cleanup)
        return root


class DiffTests(unittest.TestCase):
    def test_diff_detects_add_remove_transition(self):
        old = raw_record(drugs={"DrugA": "PHASE_2", "DrugB": "PHASE_1"}, dis_count=10)
        new = raw_record(drugs={"DrugA": "PHASE_3", "DrugC": "PHASE_1"}, dis_count=12)
        d = diff_raw(old, new)
        self.assertTrue(d["changed"])
        self.assertEqual(d["drugs_added"], ["DrugC"])
        self.assertEqual(d["drugs_removed"], ["DrugB"])
        self.assertEqual(d["stage_transitions"],
                         [{"drug": "DrugA", "from": "PHASE_2", "to": "PHASE_3"}])
        self.assertEqual(d["diseases_count"], [10, 12])
        self.assertIn("DrugC", d["summary"])

    def test_no_change_diff_is_empty(self):
        d = diff_raw(raw_record(), raw_record())
        self.assertFalse(d["changed"])
        self.assertEqual(d["summary"], "无变化")


class PreviewApplyTests(FixtureMixin, unittest.TestCase):
    def test_preview_no_change_stages_nothing(self):
        root = self.make_root()
        r = refresh_preview(["FAKE1"], root=root, fetcher=lambda s: raw_record(), sleep=0)
        self.assertEqual(r["changed"], [])
        self.assertEqual(r["unchanged"], ["FAKE1"])
        staged = [p.name for p in (root / "db" / "raw_staging").glob("*.json")
                  if p.name != "_manifest.json"]
        self.assertEqual(staged, [])
        self.assertFalse((root / "corpus" / "corpus_changelog.jsonl").exists())

    def test_apply_archives_old_versions_and_rolls_cutoff(self):
        root = self.make_root()
        new = raw_record(drugs={"FakeDrug": "APPROVAL"})  # 阶段迁移
        refresh_preview(["FAKE1"], root=root, fetcher=lambda s: new, sleep=0)
        old_raw_bytes = (root / "db" / "raw" / "FAKE1.json").read_bytes()
        old_jsonl_bytes = (root / "corpus" / "db" / "fake1.jsonl").read_bytes()
        r = refresh_apply(root=root)
        self.assertEqual([a["symbol"] for a in r["applied"]], ["FAKE1"])
        # 旧 raw 与旧 jsonl 均归档且字节一致
        archived_raw = list((root / "db" / "raw" / "history").glob("FAKE1_*.json"))
        self.assertEqual(len(archived_raw), 1)
        self.assertEqual(archived_raw[0].read_bytes(), old_raw_bytes)
        archived_jsonl = list((root / "corpus" / "db" / "history").glob("fake1_*.jsonl"))
        self.assertEqual(len(archived_jsonl), 1)
        self.assertEqual(archived_jsonl[0].read_bytes(), old_jsonl_bytes)
        # 新画像已写入且 cutoff 滚动到新抓取日期
        meta_db = json.loads((root / "corpus" / "meta_db.json").read_text(encoding="utf-8"))
        self.assertEqual(meta_db["fake1"]["cutoff"], "2026-09-13")
        self.assertIn("已获批", (root / "corpus" / "db" / "fake1.jsonl").read_text(encoding="utf-8"))
        log = [json.loads(x) for x in
               (root / "corpus" / "corpus_changelog.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(log[0]["action"], "refresh_auto_profile")
        self.assertIn("APPROVAL", log[0]["diff_summary"])

    def test_single_failure_does_not_abort_batch(self):
        root = self.make_root(("FAKE1", "FAKE2"))
        def fetcher(sym):
            if sym == "FAKE2":
                raise RuntimeError("模拟网络错误")
            return raw_record(sym, drugs={"FakeDrug": "APPROVAL"})
        r = refresh_preview(root=root, fetcher=fetcher, sleep=0)
        self.assertEqual([d["symbol"] for d in r["changed"]], ["FAKE1"])
        self.assertEqual(len(r["failed"]), 1)
        self.assertEqual(r["failed"][0]["symbol"], "FAKE2")
        self.assertIn("模拟网络错误", r["failed"][0]["error"])

    def test_second_preview_after_apply_is_noop(self):
        root = self.make_root()
        new = raw_record(drugs={"FakeDrug": "APPROVAL"})
        refresh_preview(["FAKE1"], root=root, fetcher=lambda s: new, sleep=0)
        refresh_apply(root=root)
        r = refresh_preview(["FAKE1"], root=root, fetcher=lambda s: new, sleep=0)
        self.assertEqual(r["changed"], [])
        self.assertEqual(r["unchanged"], ["FAKE1"])

    def test_update_leaves_other_targets_untouched(self):
        root = self.make_root(("FAKE1", "FAKE2"))
        before_jsonl = (root / "corpus" / "db" / "fake2.jsonl").read_bytes()
        new = raw_record("FAKE1", drugs={"FakeDrug": "APPROVAL"})
        refresh_preview(["FAKE1"], root=root, fetcher=lambda s: new, sleep=0)
        refresh_apply(root=root)
        self.assertEqual((root / "corpus" / "db" / "fake2.jsonl").read_bytes(), before_jsonl)
        meta_db = json.loads((root / "corpus" / "meta_db.json").read_text(encoding="utf-8"))
        self.assertEqual(meta_db["fake2"]["cutoff"], "2026-09-12")  # 未滚动


class GovernanceAndF1Tests(unittest.TestCase):
    def tearDown(self):
        ACTIVE.set(None)

    def test_offline_blocks_preview_per_target(self):
        class _G:
            def log(self, *a, **k):
                pass
        ACTIVE.set((_G(), "proj", {"network": False, "llm": False}))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "db" / "raw").mkdir(parents=True)
            (root / "db" / "raw" / "FAKE1.json").write_text(
                json.dumps(raw_record()), encoding="utf-8")
            r = refresh_preview(["FAKE1"], root=root, sleep=0)  # 默认 fetcher 走治理
        self.assertEqual(len(r["failed"]), 1)
        self.assertIn("离线", r["failed"][0]["error"])
        self.assertEqual(r["changed"], [])

    def test_f1_disease_order_follows_api_not_alphabet(self):
        # API 相关性顺序：urothelial 在前；旧代码按字母序会把 adenoid 排第一
        rec = raw_record()
        rec["drugAndClinicalCandidates"]["rows"][0]["diseases"] = [
            {"disease": {"name": "urothelial carcinoma"}},
            {"disease": {"name": "adenoid cystic carcinoma"}},
            {"disease": {"name": "breast cancer"}}]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "targets.db"
            build_sqlite([rec], path=path)
            con = sqlite3.connect(path)
            drugs = json.loads(con.execute(
                "SELECT drugs_json FROM targets WHERE symbol='FAKE1'").fetchone()[0])
            con.close()
        self.assertEqual(drugs[0]["diseases"][0], "urothelial carcinoma")
        self.assertEqual(drugs[0]["diseases"],
                         ["urothelial carcinoma", "adenoid cystic carcinoma", "breast cancer"])


if __name__ == "__main__":
    unittest.main()
