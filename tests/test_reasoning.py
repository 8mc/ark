"""Tests for ARK-REASON/1 evidence paths, replayable reports and conflicts."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ark.core.ark import ArkReader
from ark.core.graph import Edge, Entity, KnowledgeGraph
from ark.core.reasoning import (
    FORMAT,
    answer_question,
    build_report,
    detect_contradictions,
    evidence_paths,
    resolve_question_entities,
    verify_report,
)
from ark.core.unified import build_unified_graph
from ark.web.export import export_html


REPO = Path(__file__).resolve().parents[1]


def sample_graph() -> KnowledgeGraph:
    return KnowledgeGraph(
        [
            Entity("a", "冗余与自证", aliases=("redundancy",), attributes={
                "_ark_epoch": "ECHO", "_ark_epoch_seq": 1, "_ark_seal": "ark1:echo",
            }),
            Entity("b", "纠错码", aliases=("error correction",)),
            Entity("c", "耐久介质"),
            Entity("x", "主张甲", attributes={"claim": "知识必须可验证", "polarity": "affirm"}),
            Entity("y", "主张乙", attributes={"claim": "知识必须可验证", "polarity": "deny"}),
            Entity("t1", "张力甲"),
            Entity("t2", "张力乙"),
        ],
        [
            Edge("a", "b", "支撑", 1.5, "受控冗余提供可重建的独立副本"),
            Edge("b", "c", "应用", 1.2, "纠错码把冗余写入物理介质"),
            Edge("a", "c", "关联", 9.0, ""),
            Edge("c", "a", "回指", 0.5, "介质可读性反过来要求自证"),
            Edge("t1", "t2", "对抗", 1.0, "两种方案存在竞争关系"),
        ],
    )


class TestEvidencePaths(unittest.TestCase):
    def test_shortest_path_requires_evidence_on_every_hop(self):
        paths = evidence_paths(sample_graph(), "a", "c")
        self.assertEqual(len(paths), 1)
        self.assertEqual(paths[0]["nodes"], ["a", "b", "c"])
        self.assertEqual(paths[0]["hops"], 2)
        self.assertTrue(paths[0]["evidence_complete"])
        self.assertEqual([step["relation"] for step in paths[0]["steps"]], ["支撑", "应用"])
        self.assertEqual(paths[0]["steps"][0]["source_provenance"]["epoch"], "ECHO")

    def test_empty_evidence_can_be_explicitly_allowed(self):
        paths = evidence_paths(sample_graph(), "a", "c", require_evidence=False)
        self.assertEqual(paths[0]["nodes"], ["a", "c"])
        self.assertFalse(paths[0]["evidence_complete"])

    def test_equal_paths_have_deterministic_tie_breaking(self):
        graph = KnowledgeGraph(
            [Entity(node, node) for node in ("p", "q", "r", "s")],
            [
                Edge("p", "q", "支撑", 1.0, "pq"),
                Edge("p", "r", "支撑", 1.0, "pr"),
                Edge("q", "s", "应用", 1.0, "qs"),
                Edge("r", "s", "应用", 1.0, "rs"),
            ],
        )
        first = evidence_paths(graph, "p", "s", max_paths=2)
        second = evidence_paths(graph, "p", "s", max_paths=2)
        self.assertEqual([path["nodes"] for path in first], [["p", "q", "s"], ["p", "r", "s"]])
        self.assertEqual(first, second)

    def test_cycles_unknown_and_same_entity_are_safe(self):
        graph = sample_graph()
        self.assertEqual(evidence_paths(graph, "a", "a"), [])
        self.assertEqual(evidence_paths(graph, "a", "missing"), [])
        self.assertEqual(evidence_paths(graph, "c", "a")[0]["nodes"], ["c", "a"])
        with self.assertRaises(ValueError):
            evidence_paths(graph, "a", "b", max_depth=0)

    def test_question_terms_resolve_in_question_order(self):
        graph = sample_graph()
        resolved = resolve_question_entities(graph, "冗余如何帮助纠错？")
        self.assertEqual([item["id"] for item in resolved], ["a", "b"])
        result = answer_question(graph, "冗余如何帮助纠错？")
        self.assertEqual(result["status"], "answered")
        self.assertEqual(result["paths"][0]["nodes"], ["a", "b"])

    def test_question_without_two_entities_is_not_guessed(self):
        result = answer_question(sample_graph(), "什么是冗余？")
        self.assertEqual(result["status"], "insufficient_entities")
        self.assertEqual(result["paths"], [])
        with self.assertRaises(ValueError):
            answer_question(sample_graph(), "冗余与纠错", start="a")


class TestContradictions(unittest.TestCase):
    def test_explicit_contradiction_and_claim_polarity_are_detected(self):
        graph = sample_graph()
        graph.add_edge(Edge("a", "c", "矛盾", 1.0, "两项主张不能同时成立"))
        result = detect_contradictions(graph)
        self.assertEqual(result["counts"], {"contradictions": 2, "tensions": 1})
        self.assertEqual({item["kind"] for item in result["contradictions"]},
                         {"explicit_relation", "claim_polarity"})
        self.assertEqual(result["tensions"][0]["relation"], "对抗")
        self.assertEqual(len({item["pair_id"] for item in result["contradictions"]}), 2)

    def test_tension_is_not_silently_promoted_to_contradiction(self):
        result = detect_contradictions(sample_graph())
        self.assertEqual(result["counts"]["contradictions"], 1)
        self.assertEqual(result["contradictions"][0]["kind"], "claim_polarity")
        self.assertEqual(result["counts"]["tensions"], 1)
        self.assertIn("未发现不等于全局一致", result["note"])

    def test_contradiction_order_is_reproducible(self):
        graph = sample_graph()
        graph.add_edge(Edge("a", "c", "矛盾", 1.0, "冲突证据"))
        self.assertEqual(detect_contradictions(graph), detect_contradictions(graph))


class TestReportsAndCli(unittest.TestCase):
    def test_report_is_reproducible_and_replayable(self):
        graph = sample_graph()
        first = build_report(graph, mode="ask", question="冗余如何帮助纠错？",
                             seal="ark1:seal", scope="unified")
        second = build_report(graph, mode="ask", question="冗余如何帮助纠错？",
                              seal="ark1:seal", scope="unified")
        self.assertEqual(first, second)
        self.assertEqual(first["format"], FORMAT)
        self.assertTrue(verify_report(first, graph, expected_seal="ark1:seal")["ok"])

    def test_tampered_report_or_wrong_graph_is_rejected(self):
        graph = sample_graph()
        report = build_report(graph, mode="path", start="a", end="b", seal="ark1:seal")
        tampered = json.loads(json.dumps(report))
        tampered["result"]["paths"][0]["steps"][0]["evidence"] = "伪造证据"
        verification = verify_report(tampered, graph, expected_seal="ark1:seal")
        self.assertFalse(verification["ok"])
        self.assertTrue(any("replayed field differs" in error for error in verification["errors"]))
        other = KnowledgeGraph([Entity("a", "改写后的冗余")])
        self.assertFalse(verify_report(report, other, expected_seal="ark1:seal")["ok"])

    def test_live_unified_graph_answers_cross_epoch_question(self):
        projection = build_unified_graph(ArkReader(REPO / "genesis"))
        report = build_report(
            projection.graph,
            mode="ask",
            question="冗余如何帮助纠错？",
            seal=projection.sources[0]["seal"],
            scope="unified",
        )
        self.assertEqual(report["result"]["status"], "answered")
        self.assertEqual(report["result"]["paths"][0]["nodes"],
                         ["echo-redundancy", "cs-errorcorrection"])
        self.assertTrue(verify_report(report, projection.graph)["ok"])
        conflicts = detect_contradictions(projection.graph)
        self.assertEqual(conflicts["counts"]["contradictions"], 0)
        self.assertGreaterEqual(conflicts["counts"]["tensions"], 1)

    def test_cli_ask_write_and_verify_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "reason.json"
            ask = subprocess.run(
                [sys.executable, "-m", "ark", "reason", "ask", "genesis",
                 "冗余如何帮助纠错？", "--all", "--out", str(output)],
                cwd=REPO, check=True, capture_output=True, text=True,
            )
            self.assertEqual(json.loads(ask.stdout)["result"]["status"], "answered")
            verify = subprocess.run(
                [sys.executable, "-m", "ark", "reason", "verify", str(output),
                 "--path", "genesis"],
                cwd=REPO, check=True, capture_output=True, text=True,
            )
            self.assertTrue(json.loads(verify.stdout)["ok"])

    def test_exported_reader_embeds_reasoning_tab_and_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = export_html(REPO / "genesis", Path(tmp) / "reader.html")
            html = output.read_text(encoding="utf-8")
            payload = html.split("window.__ARK_DATA__ = ", 1)[1].split("\n(function", 1)[0]
            data = json.loads(payload.rstrip().rstrip(";"))
            self.assertEqual(data["reasoning"]["sample"]["format"], FORMAT)
            self.assertEqual(data["reasoning"]["sample"]["result"]["status"], "answered")
            self.assertEqual(data["reasoning"]["contradictions"]["counts"]["contradictions"], 0)
            self.assertIn('data-tab="reason"', html)
            self.assertIn("ARK-REASON/1", html)
            self.assertNotIn("/*__ARK_DATA__*/", html)


if __name__ == "__main__":
    unittest.main()
