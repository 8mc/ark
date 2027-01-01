"""Tests for ARK-DASHBOARD/1 coverage, citation decay and language balance."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ark.core.ark import ArkBuilder, ArkReader, ArkVolume
from ark.core.dashboard import (
    DEFAULT_HALF_LIFE_YEARS,
    FORMAT,
    build_dashboard,
    cohort_for_year,
    parse_era_points,
    verify_dashboard_report,
)
from ark.core.graph import Entity, KnowledgeGraph
from ark.core.hashing import CID_PREFIX, canonical_json, hash_bytes
from ark.core.index import Document
from ark.web.export import export_html


REPO = Path(__file__).resolve().parents[1]


class TestEraParsing(unittest.TestCase):
    def test_numeric_and_range_eras(self):
        self.assertEqual(parse_era_points("约公元前300年"), [-300])
        self.assertEqual(parse_era_points("约公元5世纪"), [401])
        self.assertEqual(parse_era_points("17—20世纪"), [1601, 1901])
        self.assertEqual(parse_era_points("1905 / 1915年"), [1905, 1915])
        self.assertEqual(parse_era_points("约公元前800—前200年"), [-800, -200])
        self.assertEqual(parse_era_points("20世纪下半叶"), [1951])
        self.assertEqual(parse_era_points("1712—19世纪"), [1712, 1801])
        self.assertEqual(parse_era_points("约30亿年前至今"), [-3_000_000_000])
        self.assertEqual(parse_era_points("公元前2世纪—15世纪"), [-200, 1401])
        self.assertEqual(parse_era_points("1928—1940年代"), [1928, 1940])

    def test_named_eras_are_not_silently_numeric(self):
        for raw in ("春秋战国", "轴心时代至今", "古罗马至今", "自古至今"):
            self.assertEqual(parse_era_points(raw), [])
            self.assertEqual(cohort_for_year(None), "非数值年代")
        self.assertEqual(cohort_for_year(-300), "古代")
        self.assertEqual(cohort_for_year(1865), "近代")
        self.assertEqual(cohort_for_year(1953), "现代")
        self.assertEqual(cohort_for_year(2001), "当代")


class TestDashboardReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader = ArkReader(REPO / "genesis")
        cls.report = build_dashboard(cls.reader)

    def test_format_bindings_and_report_id(self):
        self.assertEqual(self.report["format"], FORMAT)
        bindings = self.report["bindings"]
        self.assertEqual(bindings["genesis_seal"], self.reader.seal)
        self.assertEqual(bindings["root_cid"], self.reader.manifest["root_cid"])
        self.assertTrue(bindings["graph_cid"].startswith(CID_PREFIX))
        self.assertTrue(bindings["corpus_seal"].startswith(CID_PREFIX))
        core = {key: value for key, value in self.report.items() if key != "report_id"}
        self.assertEqual(
            self.report["report_id"],
            CID_PREFIX + hash_bytes(canonical_json(core)).hex(),
        )

    def test_deterministic_default_as_of_from_chronicle(self):
        self.assertEqual(self.report["parameters"]["as_of"], "2026-12-28")
        self.assertEqual(self.report["parameters"]["half_life_years"], DEFAULT_HALF_LIFE_YEARS)
        self.assertEqual(self.report, build_dashboard(self.reader))

    def test_headline_matches_sealed_cross_epoch_data(self):
        head = self.report["metrics"]["headline"]
        self.assertEqual(head["documents"], 54)
        self.assertEqual(head["categories"], 9)
        self.assertEqual(head["entities"], 81)
        self.assertEqual(head["edges"], 158)
        self.assertEqual(head["cross_epoch_bridges"], 2)
        self.assertGreater(head["evidenced_edge_ratio"], 0)
        self.assertLess(head["evidenced_edge_ratio"], 1)
        self.assertEqual(head["untranslated_count"], 6)

    def test_coverage_decomposes_to_raw_sealed_ids(self):
        coverage = self.report["metrics"]["coverage"]
        categories = coverage["categories"]
        self.assertEqual(sum(row["documents"] for row in categories), 54)
        self.assertEqual(sum(len(row["document_ids"]) for row in categories), 54)
        for row in categories:
            self.assertLessEqual(row["evidenced_edges"], row["incident_edges"])
            self.assertLessEqual(row["internal_evidenced_edges"], row["evidenced_edges"])
            self.assertLessEqual(row["cross_category_evidenced_edges"], row["evidenced_edges"])
            self.assertGreaterEqual(row["evidence_ratio"], 0.0)
            self.assertLessEqual(row["evidence_ratio"], 1.0)
        documents = {doc["_doc_key"] for doc in self._all_documents()}
        for key in coverage["unlinked_documents"]:
            self.assertIn(key, documents)
        for spot in coverage["blind_spots"]:
            self.assertTrue(spot["evidence"])
            self.assertIn(spot["severity"], ("warn", "info"))
            if spot["code"] == "ORPHAN_TAG":
                continue
            for item in spot["evidence"]:
                self.assertIn(item, documents)
        self.assertIn("思想与伦理", [s["scope"] for s in coverage["blind_spots"]])

    def _all_documents(self):
        docs = [dict(d, _doc_key=d["id"]) for d in self.reader.restore_payload()["documents"]]
        for entry in self.reader.manifest["epochs"]:
            sub = ArkReader(REPO / "genesis" / entry["path"])
            docs.extend(dict(d, _doc_key=f"epoch-{entry['seq']}:{d['id']}")
                        for d in sub.restore_payload()["documents"])
        return docs

    def test_citation_decay_respects_half_life_and_cohorts(self):
        decay = self.report["metrics"]["citation_decay"]
        self.assertEqual(decay["parsed_years"], 50)
        self.assertEqual(decay["undated_documents"], 4)
        self.assertEqual(sum(row["documents"] for row in decay["cohorts"]), 54)
        self.assertEqual(len(decay["documents"]), 54)
        for row in decay["documents"]:
            self.assertEqual(row["reference_reach"],
                             row["inbound_evidenced"] + row["tag_citations"])
            if row["decay_weight"] is not None:
                self.assertGreaterEqual(row["decay_weight"], 0.0)
                self.assertLessEqual(row["decay_weight"], 1.0)
                self.assertEqual(row["weighted_reach"],
                                 round(row["reference_reach"] * row["decay_weight"], 4))
        by_cohort = {row["cohort"]: row for row in decay["cohorts"]}
        self.assertLess(by_cohort["古代"]["mean_decay_weight"],
                        by_cohort["近代"]["mean_decay_weight"])
        self.assertLess(by_cohort["近代"]["mean_decay_weight"],
                        by_cohort["当代"]["mean_decay_weight"])
        self.assertIsNone(by_cohort["非数值年代"]["mean_decay_weight"])

        slow = build_dashboard(self.reader, half_life_years=400)
        self.assertLess(slow["metrics"]["citation_decay"]["decay_index"],
                        decay["decay_index"])

    def test_language_balance_identifies_untranslated_epoch(self):
        balance = self.report["metrics"]["language_balance"]
        self.assertEqual(balance["source_language"], "zh")
        self.assertEqual(balance["corpus_verified"], True)
        self.assertEqual(balance["balance_index"], 0.9975)
        self.assertEqual(balance["min_translation_coverage"], 0.8889)
        self.assertEqual(balance["language_health"], 88.67)
        self.assertEqual(balance["total_documents"], 54)
        self.assertEqual([row["documents"] for row in balance["languages"]], [54, 48])
        self.assertEqual(len(balance["untranslated"]), 6)
        self.assertTrue(all(item["doc"].startswith("epoch-1:") for item in balance["untranslated"]))

    def test_verify_accepts_valid_report_and_rejects_tampering(self):
        ok = verify_dashboard_report(self.report, self.reader)
        self.assertTrue(ok["ok"], ok["errors"])
        self.assertEqual(ok["report_id"], self.report["report_id"])

        mutated = copy.deepcopy(self.report)
        mutated["metrics"]["headline"]["coverage_score"] = 100.0
        bad = verify_dashboard_report(mutated, self.reader)
        self.assertFalse(bad["ok"])
        self.assertIn("metrics mismatch", bad["errors"])
        self.assertIn("core digest mismatch", bad["errors"])

        mutated = copy.deepcopy(self.report)
        mutated["report_id"] = CID_PREFIX + "0" * 64
        self.assertFalse(verify_dashboard_report(mutated, self.reader)["ok"])

    def test_verify_rejects_different_parameters_and_other_ark(self):
        other = build_dashboard(self.reader, as_of="2030-01-01")
        self.assertTrue(verify_dashboard_report(other, self.reader)["ok"])
        self.assertFalse(verify_dashboard_report(
            other, self.reader, expected_as_of="2026-12-28")["ok"])
        self.assertFalse(verify_dashboard_report(
            self.report, self.reader, expected_half_life_years=400)["ok"])

        with tempfile.TemporaryDirectory() as tmp:
            volume = ArkVolume(
                name="TINY",
                documents=[Document("d", "小卷", "正文", tags=["唯一"],
                                    metadata={"category": "测试", "era": "20世纪",
                                              "sources": ["A", "B"]})],
                graph=KnowledgeGraph([Entity("d", "小卷", attributes={"doc": "d"})]),
                fixed_timestamp="2026-12-28T00:00:00+00:00",
            )
            root = Path(tmp) / "tiny"
            ArkBuilder(2, 3).build(volume, root)
            self.assertFalse(verify_dashboard_report(self.report, ArkReader(root))["ok"])

    def test_invalid_parameters_are_rejected(self):
        with self.assertRaises(ValueError):
            build_dashboard(self.reader, as_of="2026/12/28")
        with self.assertRaises(ValueError):
            build_dashboard(self.reader, half_life_years=0)
        with self.assertRaises(ValueError):
            build_dashboard(self.reader, half_life_years=float("nan"))


class TestDashboardCLIAndReader(unittest.TestCase):
    def test_cli_report_verify_and_text_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "dashboard.json"
            proc = subprocess.run(
                [sys.executable, "-m", "ark", "dashboard", "report", "genesis", "--out", str(out)],
                cwd=REPO, check=True, capture_output=True, text=True,
            )
            report = json.loads(proc.stdout)
            self.assertEqual(report, json.loads(out.read_text(encoding="utf-8")))
            verify = subprocess.run(
                [sys.executable, "-m", "ark", "dashboard", "verify", str(out), "--path", "genesis"],
                cwd=REPO, check=True, capture_output=True, text=True,
            )
            self.assertTrue(json.loads(verify.stdout)["ok"])
            text = subprocess.run(
                [sys.executable, "-m", "ark", "dashboard", "report", "genesis", "--text"],
                cwd=REPO, check=True, capture_output=True, text=True,
            )
            self.assertIn("ARK-DASHBOARD/1", text.stdout)
            self.assertIn("思想与伦理", text.stdout)
            self.assertIn("88.67", text.stdout)

    def test_cli_verify_fails_on_tampered_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "tampered.json"
            report = build_dashboard(ArkReader(REPO / "genesis"))
            report["metrics"]["language_balance"]["untranslated_count"] = 0
            out.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "ark", "dashboard", "verify", str(out), "--path", "genesis"],
                cwd=REPO, capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertFalse(json.loads(proc.stdout)["ok"])

    def test_export_and_showcase_embed_dashboard(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = export_html(REPO / "genesis", Path(tmp) / "reader.html")
            html = output.read_text(encoding="utf-8")
            payload = html.split("window.__ARK_DATA__ = ", 1)[1].split("\n(function", 1)[0]
            data = json.loads(payload.rstrip().rstrip(";"))
            self.assertEqual(data["dashboard"]["report_id"],
                             build_dashboard(ArkReader(REPO / "genesis"), verify=False)["report_id"])
            self.assertIn('data-tab="dash"', html)
            self.assertIn("ARK-DASHBOARD/1", html)
            self.assertNotIn("/*__ARK_DATA__*/", html)
            self.assertNotIn("https://", html.lower())
            self.assertNotIn("<link", html.lower())


if __name__ == "__main__":
    unittest.main()
