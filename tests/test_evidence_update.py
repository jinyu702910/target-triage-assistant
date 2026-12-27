"""文献证据增量更新（Level B）：cutoff 基准、去重、候选隔离、转正、AI 审核。

联网与真实模型不在本文件；searcher 与 providers 一律注入假实现，
root 一律用临时目录，不触碰正式 corpus。
"""
import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("TARGET_RAG_EMBED", "off")
R = Path(__file__).resolve().parents[1]

from platform_core import evidence_update as eu

ABSTRACT = "In a phase 2 trial of 120 patients with FAKE1-mutant NSCLC, the ORR was 45% and mPFS was 8.5 months."


def fake_searcher(results, record):
    def _search(query, year):
        record["query"] = query
        record["year"] = year
        return {"results": results}
    return _search


def result_item(doi="10.1000/new.1", pmid="12345678", title="FAKE1 inhibitor phase 2",
                abstract=ABSTRACT):
    return {"id": f"MED:{pmid}", "title": title, "authors": "Zhang A, et al.",
            "year": "2026", "journal": "Fake Oncol", "abstract": abstract,
            "doi": doi, "url": f"https://europepmc.org/article/MED/{pmid}"}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "corpus" / "db").mkdir(parents=True)
        (root / "corpus" / "meta.json").write_text("{}", encoding="utf-8")
        meta_db = {
            "fake1": {"name": "FAKE1", "aliases": ["fake1"], "corpus": "db/fake1.jsonl",
                      "cutoff": "2026-01", "auto": True},
            "fake2": {"name": "FAKE2", "aliases": ["fake2"], "corpus": "db/fake2.jsonl",
                      "cutoff": "2026-01", "auto": True},
        }
        (root / "corpus" / "meta_db.json").write_text(
            json.dumps(meta_db, ensure_ascii=False), encoding="utf-8")
        (root / "corpus" / "db" / "fake1.jsonl").write_text(json.dumps({
            "id": "E1", "level": "L3", "kind": "数据库", "title": "旧条目",
            "ref": "Fake J 2025. DOI:10.1000/old.9", "sections": ["生物学功能"],
            "claims": ["旧 claim"]}, ensure_ascii=False) + "\n", encoding="utf-8")
        (root / "corpus" / "db" / "fake2.jsonl").write_text(json.dumps({
            "id": "E1", "level": "L3", "kind": "数据库", "title": "fake2 旧条目",
            "ref": "ref", "sections": ["生物学功能"], "claims": ["旧 claim"]},
            ensure_ascii=False) + "\n", encoding="utf-8")
        self.root = root

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, results, today="2026-09-13"):
        rec = {}
        r = eu.check_updates("fake1", root=self.root,
                             searcher=fake_searcher(results, rec), today=today)
        return r, rec


class CheckTests(Base):
    def test_cutoff_year_passed_to_searcher(self):
        r, rec = self.check([result_item()])
        self.assertEqual(rec["year"], "2026")  # cutoff 2026-01 → 检索下界 2026
        self.assertIn('"FAKE1"', rec["query"])
        self.assertEqual(r["new_candidates"], 1)

    def test_dedup_against_existing_corpus(self):
        # 语料 E1 的 ref 已含 DOI:10.1000/old.9 → 同 DOI 文献不再进候选
        r, _ = self.check([result_item(doi="10.1000/old.9", pmid="999")])
        self.assertEqual(r["new_candidates"], 0)

    def test_candidates_isolated_from_formal_corpus(self):
        before = (self.root / "corpus" / "db" / "fake1.jsonl").read_bytes()
        self.check([result_item()])
        self.assertEqual((self.root / "corpus" / "db" / "fake1.jsonl").read_bytes(), before)
        cands = eu.list_candidates("fake1", root=self.root)
        self.assertEqual(cands["count"], 1)
        self.assertEqual(cands["candidates"][0]["status"], "candidate")

    def test_cutoff_rolls_forward_only(self):
        r, _ = self.check([], today="2026-09-13")
        self.assertEqual(r["cutoff"], "2026-09-13")
        meta = eu.load_all_meta(self.root)
        self.assertEqual(meta["fake1"]["cutoff"], "2026-09-13")
        with self.assertRaises(ValueError):
            eu._roll_cutoff(self.root, "fake1", meta, "2026-09-13", "2026-01-01")
        self.assertEqual(meta["fake2"]["cutoff"], "2026-01")  # 他靶点不动


class ApproveRejectTests(Base):
    DRAFT = {"title": "Zhang A, et al. Fake Oncol 2026", "ref": "Fake Oncol 2026. DOI:10.1000/new.1",
             "level": "L1", "kind": "文献", "sections": ["代表药物"],
             "claims": ["II 期研究纳入 120 例 FAKE1 突变 NSCLC，ORR 45%，mPFS 8.5 个月"]}

    def test_approve_appends_entry_and_archives_primary(self):
        self.check([result_item()])
        cid = eu.list_candidates("fake1", root=self.root)["candidates"][0]["cid"]
        r = eu.approve_candidate("fake1", cid, root=self.root, entry=self.DRAFT, via="ai")
        self.assertEqual(r["entry_id"], "E2")
        entries = [json.loads(x) for x in
                   (self.root / "corpus" / "db" / "fake1.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[1]["source_verification"],
                         "ai_pipeline_generated; human_review_pending")
        primary = json.loads((self.root / "corpus" / "primary" / "12345678.json").read_text(encoding="utf-8"))
        import hashlib
        self.assertEqual(primary["sha256"], hashlib.sha256(ABSTRACT.encode()).hexdigest())
        log = [json.loads(x) for x in
               (self.root / "corpus" / "corpus_changelog.jsonl").read_text(encoding="utf-8").splitlines()]
        actions = [x["action"] for x in log]
        self.assertIn("literature_candidate", actions)
        self.assertIn("literature_update", actions)
        self.assertIn("cutoff_roll", actions)
        # 重复转正被拒
        with self.assertRaises(ValueError):
            eu.approve_candidate("fake1", cid, root=self.root, entry=self.DRAFT)

    def test_numbers_must_appear_in_abstract(self):
        self.check([result_item()])
        cid = eu.list_candidates("fake1", root=self.root)["candidates"][0]["cid"]
        bad = {**self.DRAFT, "claims": ["纳入 999 例患者，ORR 99%"]}
        with self.assertRaises(ValueError) as ctx:
            eu.approve_candidate("fake1", cid, root=self.root, entry=bad)
        self.assertIn("数字未在摘要原句中找到", str(ctx.exception))

    def test_reject_persists_and_dedupes(self):
        self.check([result_item()])
        cid = eu.list_candidates("fake1", root=self.root)["candidates"][0]["cid"]
        eu.reject_candidate("fake1", cid, "与靶点无关", root=self.root)
        cands = eu.list_candidates("fake1", root=self.root)
        self.assertEqual(cands["candidates"][0]["status"], "rejected")
        self.assertEqual(cands["candidates"][0]["reject_reason"], "与靶点无关")
        # 再次检查：已驳回文献不重复进候选
        r, _ = self.check([result_item()])
        self.assertEqual(r["new_candidates"], 0)

    def test_other_target_untouched(self):
        before = (self.root / "corpus" / "db" / "fake2.jsonl").read_bytes()
        self.check([result_item()])
        cid = eu.list_candidates("fake1", root=self.root)["candidates"][0]["cid"]
        eu.approve_candidate("fake1", cid, root=self.root, entry=self.DRAFT)
        self.assertEqual((self.root / "corpus" / "db" / "fake2.jsonl").read_bytes(), before)


class JsonlRobustnessTests(Base):
    def test_append_after_file_without_trailing_newline(self):
        # 回归：生成器写 jsonl 不带末尾换行，追加不得与前一行粘连
        f = self.root / "corpus" / "db" / "fake1.jsonl"
        f.write_text(f.read_text(encoding="utf-8").rstrip("\n"), encoding="utf-8")
        eu._append_jsonl(f, {"id": "E2", "title": "追加", "ref": "r",
                             "sections": ["代表药物"], "claims": ["c"]})
        lines = [json.loads(x) for x in f.read_text(encoding="utf-8").split("\n") if x.strip()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1]["id"], "E2")

    def test_unicode_line_separator_in_candidate_text(self):
        # 回归：Europe PMC 文本含 U+2028/U+2029 时，写入与读回都不得劈裂记录
        item = result_item(title="前半 后半 结尾")
        r, _ = self.check([item])
        self.assertEqual(r["new_candidates"], 1)
        cands = eu.list_candidates("fake1", root=self.root)["candidates"]
        self.assertEqual(len(cands), 1)
        self.assertIn("前半", cands[0]["title"])


class AiReviewTests(Base):
    class FakeProviders:
        def __init__(self, verdict):
            self.verdict = verdict
            self.calls = 0

        def complete(self, messages, stage="review"):
            self.calls += 1
            assert stage == "review"
            return json.dumps(self.verdict, ensure_ascii=False)

    def test_high_confidence_relevant_auto_approved(self):
        self.check([result_item()])
        verdict = {"relevant": True, "confidence": "high", "reason": "直接报告 FAKE1 抑制剂疗效",
                   "draft_entry": ApproveRejectTests.DRAFT}
        p = self.FakeProviders(verdict)
        r = eu.ai_review("fake1", p, root=self.root)
        self.assertEqual(p.calls, 1)
        self.assertEqual(len(r["approved"]), 1)
        self.assertEqual(r["approved"][0]["entry_id"], "E2")
        entries = (self.root / "corpus" / "db" / "fake1.jsonl").read_text(encoding="utf-8")
        self.assertIn("ORR 45%", entries)

    def test_irrelevant_held_with_reason(self):
        self.check([result_item()])
        verdict = {"relevant": False, "confidence": "high",
                   "reason": "仅涉及遗传病，与肿瘤研发无关", "draft_entry": None}
        r = eu.ai_review("fake1", self.FakeProviders(verdict), root=self.root)
        self.assertEqual(len(r["approved"]), 0)
        self.assertEqual(len(r["held"]), 1)
        cand = eu.list_candidates("fake1", root=self.root)["candidates"][0]
        self.assertEqual(cand["status"], "candidate")  # 留候选区，不自动驳回
        self.assertFalse(cand["ai_verdict"]["relevant"])


if __name__ == "__main__":
    unittest.main()
