"""Tests for the deterministic cross-epoch knowledge graph projection."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ark.core.ark import ArkBuilder, ArkReader, ArkVolume
from ark.core.epochs import EpochArchivist
from ark.core.graph import Edge, Entity, KnowledgeGraph
from ark.core.index import Document
from ark.core.unified import BRIDGE_RELATION, build_unified_graph
from ark.web.export import export_html


REPO = Path(__file__).resolve().parents[1]


class TestUnifiedGraph(unittest.TestCase):
    def test_live_genesis_and_echo_share_one_ranked_graph(self):
        projection = build_unified_graph(ArkReader(REPO / "genesis"))
        stats = projection.stats()
        self.assertEqual(stats["entities"], 81)
        self.assertEqual(stats["edges"], 158)
        self.assertEqual(stats["native_edges"], 156)
        self.assertEqual(stats["bridge_edges"], 2)
        self.assertEqual(stats["epochs"], 2)
        self.assertAlmostEqual(sum(projection.pagerank.values()), 1.0, places=6)
        self.assertEqual(
            projection.graph.paths("echo-redundancy", "cs-errorcorrection", max_depth=1),
            [["echo-redundancy", "cs-errorcorrection"]],
        )
        self.assertTrue(all(e.relation == BRIDGE_RELATION for e in projection.graph.edges[-2:]))

    def test_collisions_are_namespaced_and_provenance_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            genesis = ArkVolume(
                name="GENESIS",
                documents=[Document("d1", "原文", "正文", tags=("shared", "alpha"))],
                graph=KnowledgeGraph(
                    [Entity("same", "同名", attributes={"doc": "d1"})],
                ),
                fixed_timestamp="2026-12-28T00:00:00+00:00",
            )
            ArkBuilder(2, 3).build(genesis, root)
            echo = ArkVolume(
                name="ECHO",
                documents=[Document("d1", "回响", "正文", tags=("shared", "beta"))],
                graph=KnowledgeGraph(
                    [Entity("same", "同名回响", attributes={"doc": "d1"})],
                    [Edge("same", "same", "自指")],
                ),
                fixed_timestamp="2026-12-29T00:00:00+00:00",
            )
            EpochArchivist(root).append(echo, data_shards=2, total_shards=3)

            projection = build_unified_graph(ArkReader(root))
            self.assertEqual(set(projection.graph.entities), {"same", "epoch-1:same"})
            original = projection.graph.entities["same"]
            merged = projection.graph.entities["epoch-1:same"]
            self.assertEqual(original.attributes["_ark_epoch_seq"], 0)
            self.assertEqual(original.attributes["_ark_doc_key"], "d1")
            self.assertEqual(merged.attributes["_ark_epoch"], "ECHO")
            self.assertEqual(merged.attributes["_ark_original_id"], "same")
            self.assertEqual(merged.attributes["_ark_doc_key"], "epoch-1:d1")
            self.assertTrue(any(e.relation == BRIDGE_RELATION for e in projection.graph.edges))
            self.assertTrue(any(e.source == "epoch-1:same" and e.target == "epoch-1:same"
                                for e in projection.graph.edges))

    def test_projection_is_deterministic(self):
        reader = ArkReader(REPO / "genesis")
        first = build_unified_graph(reader)
        second = build_unified_graph(reader)
        self.assertEqual(first.graph_cid, second.graph_cid)
        self.assertEqual(first.graph.to_dict(), second.graph.to_dict())
        self.assertEqual(first.pagerank, second.pagerank)

    def test_projection_rejects_a_tampered_epoch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            ArkBuilder(2, 3).build(ArkVolume(name="GENESIS"), root)
            receipt = EpochArchivist(root).append(
                ArkVolume(name="ECHO", fixed_timestamp="2026-12-29T00:00:00+00:00"),
                data_shards=2,
                total_shards=3,
            )
            manifest_path = root / receipt.path / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["name"] = "FORGED"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unverified Ark"):
                build_unified_graph(ArkReader(root))

    def test_volume_without_epochs_is_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            volume = ArkVolume(
                name="SOLO",
                documents=[Document("d", "孤独卷", "正文")],
                graph=KnowledgeGraph([Entity("d", "孤独卷", attributes={"doc": "d"})]),
                fixed_timestamp="2026-12-28T00:00:00+00:00",
            )
            ArkBuilder(2, 3).build(volume, root)
            projection = build_unified_graph(ArkReader(root))
            self.assertEqual(projection.stats()["entities"], 1)
            self.assertEqual(projection.stats()["edges"], 0)
            self.assertEqual(projection.stats()["epochs"], 1)
            self.assertEqual(projection.bridges, ())

    def test_cli_all_finds_cross_epoch_path(self):
        proc = subprocess.run(
            [sys.executable, "-m", "ark", "graph", "genesis", "--all", "--paths",
             "echo-redundancy", "cs-errorcorrection", "--max-depth", "1"],
            cwd=REPO,
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertEqual(json.loads(proc.stdout), [["echo-redundancy", "cs-errorcorrection"]])

    def test_exported_reader_embeds_unified_projection(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = export_html(REPO / "genesis", Path(tmp) / "reader.html")
            html = output.read_text(encoding="utf-8")
            payload = html.split("window.__ARK_DATA__ = ", 1)[1].split("\n(function", 1)[0]
            data = json.loads(payload.rstrip().rstrip(";"))
            self.assertEqual(len(data["graph"]["entities"]), 81)
            self.assertEqual(len(data["graph"]["edges"]), 158)
            self.assertEqual(data["unified"]["stats"]["bridge_edges"], 2)
            self.assertEqual(data["epochs"][0]["documents"][0]["_doc_key"],
                             "epoch-1:echo-redundancy")
            self.assertIn("跨纪元共享标签", html)
            self.assertNotIn("/*__ARK_DATA__*/", html)


if __name__ == "__main__":
    unittest.main()
