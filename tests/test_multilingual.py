import shutil
import tempfile
import unittest
from pathlib import Path

from ark.core.ark import ArkBuilder, ArkReader
from ark.core.index import Document
from ark.core.multilingual import (
    ParallelCorpus,
    Translation,
    build_parallel_corpus,
    document_cid,
)
from ark.knowledge.genesis import genesis_volume, load_documents
from ark.knowledge.multilingual import attach_english_corpus, load_english_translations


class TestParallelCorpus(unittest.TestCase):
    def test_english_corpus_aligns_every_genesis_document(self):
        docs = load_documents()
        translations = load_english_translations()
        self.assertEqual(len(docs), 48)
        self.assertEqual(len(translations), 48)
        self.assertEqual({d.id for d in docs}, {r.id for r in translations})
        corpus = build_parallel_corpus(list(docs), list(translations), volume_digest="digest")
        report = corpus.verify(source_docs=list(docs), volume_digest="digest")
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["languages"], ["en"])
        self.assertEqual(report["counts"], {"en": 48})
        self.assertEqual(report["aligned_documents"], 48)

    def test_every_translation_is_anchored_to_source_cid(self):
        docs = {d.id: d for d in load_documents()}
        corpus = build_parallel_corpus(list(docs.values()), list(load_english_translations()))
        for rec in corpus.records:
            self.assertEqual(rec.source_cid, document_cid(docs[rec.id]))
            self.assertEqual(rec.source_era, docs[rec.id].metadata["era"])
            self.assertEqual(list(rec.source_sources), docs[rec.id].metadata["sources"])

    def test_unknown_source_is_rejected(self):
        with self.assertRaises(ValueError):
            build_parallel_corpus(
                [Document("x", "标题", "正文")],
                [Translation("y", "en", "T", "B", "c", "e", (), (), "missing")],
            )

    def test_tampered_translation_breaks_anchor_check(self):
        volume = genesis_volume()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            ArkBuilder(6, 10).build(volume, root)
            attach_english_corpus(root)
            self.assertTrue(ArkReader(root).verify()["ok"])

            target = root / "translations" / "en" / "phys-entropy.json"
            original = target.read_text(encoding="utf-8")
            target.write_text(original.replace("arrow of time", "arrow of light"), encoding="utf-8")
            report = ArkReader(root).verify()
            self.assertFalse(report["ok"])
            self.assertFalse(report["checks"]["corpus"])
            self.assertTrue(report["checks"]["genesis_seal"])

            target.write_text(original, encoding="utf-8")
            self.assertTrue(ArkReader(root).verify()["ok"])

    def test_source_modification_breaks_anchor_without_touching_translation(self):
        docs = [Document("d1", "熵", "熵是微观排列数的对数", tags=("熵",),
                         metadata={"category": "物理", "era": "19世纪", "sources": ["S"]})]
        corpus = build_parallel_corpus(
            docs,
            [Translation("d1", "en", "Entropy", "Entropy is the log of microstates",
                         "Physics", "19th century", ("entropy",), ("S",), "d1")],
            volume_digest="v1",
        )
        self.assertTrue(corpus.verify(source_docs=docs)["ok"])
        mutated = [Document("d1", "熵", "熵是微观排列数的对数。", tags=("熵",),
                            metadata={"category": "物理", "era": "19世纪", "sources": ["S"]})]
        report = corpus.verify(source_docs=mutated)
        self.assertFalse(report["ok"])
        self.assertTrue(any("Broken source anchor" in e for e in report["errors"]))

    def test_corpus_search_by_language(self):
        corpus = build_parallel_corpus(list(load_documents()), list(load_english_translations()))
        en_hits = corpus.search("entropy", lang="en", limit=3)
        self.assertTrue(en_hits)
        self.assertTrue(all(h["doc_id"].startswith("en:") for h in en_hits))
        zh_hits = corpus.search("熵", lang="zh", limit=3)
        self.assertEqual(zh_hits, [])
        mixed = corpus.search("entropy", limit=5)
        self.assertTrue(mixed)

    def test_corpus_saves_and_reloads(self):
        corpus = build_parallel_corpus(list(load_documents()), list(load_english_translations()),
                                       volume_digest="d")
        with tempfile.TemporaryDirectory() as tmp:
            corpus.save(tmp)
            loaded = ParallelCorpus.load(tmp)
            self.assertEqual(loaded.seal, corpus.seal)
            self.assertEqual(len(loaded.records), 48)
            self.assertTrue((Path(tmp) / "translations" / "catalog.json").exists())


if __name__ == "__main__":
    unittest.main()
