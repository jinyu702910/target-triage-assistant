"""申请新靶点：预检规则、增量入库幂等性与离线阻断。

联网用例不在本文件（见 tests/ui_checks.py 的浏览器验证与手动演示记录）；
这里只测不依赖外部服务的确定性行为。
"""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("TARGET_RAG_EMBED", "off")
R = Path(__file__).resolve().parents[1]

from platform_core import target_expand
from platform_core.governance import ACTIVE
from db.gen_corpus_db import add_one


class PrecheckTests(unittest.TestCase):
    def test_existing_target_by_name(self):
        r = target_expand.precheck("MUC1")
        self.assertEqual(r["status"], "exists")
        self.assertEqual(r["key"], "muc1")

    def test_empty_and_gene_level_input(self):
        self.assertEqual(target_expand.precheck("  ")["status"], "empty")
        self.assertEqual(target_expand.precheck("KRAS")["status"], "ambiguous_gene")
        self.assertEqual(target_expand.precheck("CLDN18")["status"], "ambiguous_gene")

    def test_variant_mismatch_points_to_existing_card(self):
        r = target_expand.precheck("KRAS G12V")
        self.assertEqual(r["status"], "variant_mismatch")
        self.assertEqual(r["existing_key"], "kras_g12c")

    def test_unknown_target_reports_not_found(self):
        r = target_expand.precheck("ZZZFAKETARGET999")
        self.assertEqual(r["status"], "not_found")
        self.assertEqual(r["near"], [])


class AddOneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "corpus" / "db").mkdir(parents=True)
        (root / "db").mkdir()
        (root / "corpus" / "meta.json").write_text("{}", encoding="utf-8")
        con = sqlite3.connect(root / "db" / "targets.db")
        con.execute("""CREATE TABLE targets(
            symbol TEXT PRIMARY KEY, ensembl TEXT, name TEXT, biotype TEXT,
            function TEXT, subcell_json TEXT, tractability_json TEXT,
            drugs_count INTEGER, drugs_json TEXT,
            diseases_count INTEGER, diseases_json TEXT, fetched_at TEXT)""")
        con.execute("INSERT INTO targets VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (
            "FAKE1", "ENSG00000000001", "fake target 1", "protein_coding",
            "Fake function annotation.", '["nucleus"]',
            '[{"modality":"SM","label":"Small molecule","value":true}]', 1,
            '[{"name":"FakeDrug","type":"Small molecule","stage":"PHASE_2","moa":"FAKE1 inhibitor","diseases":["Fake Cancer"]}]',
            2, '[{"name":"Fake Cancer","score":0.9}]', "2026-09-12T00:00:00+00:00"))
        con.commit()
        con.close()
        self.root = root

    def tearDown(self):
        self.tmp.cleanup()

    def test_incremental_add_is_idempotent_and_logged(self):
        key, meta = add_one("FAKE1", ["fake1", "FAKE-1"], "其他", root=self.root)
        self.assertEqual(key, "fake1")
        self.assertTrue(meta["auto"])
        self.assertIn("未经人工", meta["verdict"])
        self.assertTrue((self.root / "corpus" / "db" / "fake1.jsonl").exists())
        before = (self.root / "corpus" / "meta_db.json").read_text(encoding="utf-8")
        key2, _ = add_one("FAKE1", root=self.root)  # 第二次不重复生成
        self.assertEqual(key2, key)
        after = (self.root / "corpus" / "meta_db.json").read_text(encoding="utf-8")
        self.assertEqual(before, after)
        log = (self.root / "corpus" / "corpus_changelog.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(log), 1)
        self.assertEqual(json.loads(log[0])["key"], "fake1")

    def test_missing_symbol_and_manual_target_refused(self):
        with self.assertRaises(ValueError):
            add_one("NOSUCH", root=self.root)
        with self.assertRaises(ValueError):
            add_one("KRAS", root=self.root)  # 深度挖掘语料不能被自动画像覆盖


class OfflineBlockTests(unittest.TestCase):
    def tearDown(self):
        ACTIVE.set(None)

    def test_offline_policy_blocks_candidate_search(self):
        class _G:
            def log(self, *a, **k):
                pass
        ACTIVE.set((_G(), "proj", {"network": False, "llm": False}))
        with self.assertRaises(ValueError) as ctx:
            target_expand.search_candidates("NECTIN4")
        self.assertIn("离线", str(ctx.exception))

    def test_invalid_symbol_rejected_before_network(self):
        with self.assertRaises(ValueError):
            target_expand.fetch_and_add("bad symbol!")  # 格式校验先于任何联网


if __name__ == "__main__":
    unittest.main()
