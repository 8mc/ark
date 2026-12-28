"""Tests for graph, search index, genesis corpus and end-to-end ARK sealing."""

import tempfile
import unittest
from pathlib import Path

from ark.core.ark import ArkBuilder, ArkReader, ArkVolume
from ark.core.graph import Edge, Entity, KnowledgeGraph
from ark.core.index import Document, SearchIndex, tokenize
from ark.knowledge.genesis import genesis_volume, load_documents, load_graph
from ark.web.export import export_html


class TestGraph(unittest.TestCase):
    def setUp(self):
        self.graph = KnowledgeGraph(
            [Entity(i, i) for i in ("a", "b", "c", "d")],
            [Edge("a", "b", "derives"), Edge("b", "c", "derives"),
             Edge("c", "d", "applies"), Edge("a", "d", "inspires")],
        )

    def test_traversal_and_paths(self):
        self.assertEqual(self.graph.paths("a", "d"), [["a", "d"]])
        self.assertEqual(self.graph.paths("a", "c"), [["a", "b", "c"]])
        self.assertEqual(len(self.graph.neighbors("b", direction="in")), 1)
        self.assertEqual(len(self.graph.subgraph("b", 1).entities), 3)

    def test_pagerank_and_dot(self):
        ranks = self.graph.pagerank()
        self.assertAlmostEqual(sum(ranks.values()), 1.0, places=5)
        self.assertGreater(ranks["d"], ranks["a"])
        self.assertIn("digraph ARK", self.graph.to_dot())


class TestIndex(unittest.TestCase):
    def test_tokenize_chinese_and_english(self):
        tokens = tokenize("熵与时间之箭 entropy arrow")
        self.assertIn("熵与", tokens)
        self.assertIn("时间", tokens)
        self.assertIn("entropy", tokens)

    def test_bm25_ranking_and_similarity(self):
        docs = [
            Document("d1", "热力学第二定律", "熵增决定了时间之箭，热量不会自发从低温流向高温"),
            Document("d2", "信息论", "香农熵度量不确定性，比特是信息的单位"),
            Document("d3", "农业革命", "驯化小麦与稻米带来粮食剩余与定居城市"),
        ]
        idx = SearchIndex(docs)
        hits = idx.search("熵")
        self.assertEqual({h.doc_id for h in hits[:2]}, {"d1", "d2"})
        self.assertEqual(idx.similar("d1")[0].doc_id, "d2")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "index.json"
            idx.save(p)
            self.assertEqual(SearchIndex.load(p).search("熵")[0].doc_id, hits[0].doc_id)


class TestGenesisAndVolume(unittest.TestCase):
    def test_genesis_corpus_shape(self):
        docs = load_documents()
        graph = load_graph()
        self.assertGreaterEqual(len(docs), 48)
        self.assertGreaterEqual(len(graph.entities), 70)
        self.assertGreaterEqual(len(graph.edges), 140)
        self.assertEqual(set(d.id for d in docs),
                         {e.attributes["doc"] for e in graph.entities.values() if "doc" in e.attributes})

    def test_end_to_end_seal_verify_recover_export(self):
        volume = genesis_volume()
        with tempfile.TemporaryDirectory() as tmp:
            ark_dir = Path(tmp) / "ark"
            manifest = ArkBuilder(8, 12).build(volume, ark_dir)
            reader = ArkReader(ark_dir)
            report = reader.verify()
            self.assertTrue(report["ok"], report["errors"])
            self.assertEqual(report["checks"]["genesis_seal"], True)
            self.assertEqual(reader.chronicle.tip, manifest["chronicle_tip"])

            # Search works offline
            self.assertTrue(reader.search("相对论"))
            # Any 8 of 12 shards recover the exact volume
            restored = reader.restore_payload(keep=[2, 3, 5, 7, 8, 9, 10, 11])
            self.assertEqual(len(restored["documents"]), len(volume.documents))
            self.assertEqual(len(restored["graph"]["edges"]), len(volume.graph.edges))

            # Portable copy with only k shards is still verifiable
            portable = Path(tmp) / "portable"
            reader.export_copy(portable, keep=[0, 1, 2, 3, 4, 5, 6, 7])
            self.assertTrue(ArkReader(portable).verify()["ok"])

            # Single-file HTML reader embeds everything
            html_path = export_html(ark_dir, Path(tmp) / "reader.html")
            html = html_path.read_text(encoding="utf-8")
            self.assertIn("window.__ARK_DATA__", html)
            self.assertIn(manifest["genesis_seal"], html)
            self.assertNotIn("/*__ARK_DATA__*/", html)

    def test_tampering_invalidates_seal(self):
        volume = ArkVolume(name="TEST", documents=[Document("d", "标题", "正文")])
        with tempfile.TemporaryDirectory() as tmp:
            ark_dir = Path(tmp) / "ark"
            ArkBuilder(2, 3).build(volume, ark_dir)
            manifest_path = ark_dir / "manifest.json"
            import json
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["name"] = "FORGED"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            report = ArkReader(ark_dir).verify()
            self.assertFalse(report["ok"])
            self.assertFalse(report["checks"]["genesis_seal"])


if __name__ == "__main__":
    unittest.main()
