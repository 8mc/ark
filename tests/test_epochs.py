"""Tests for incremental epochs and multi-volume anchoring."""

import json
import tempfile
import unittest
from pathlib import Path

from ark.core.ark import ArkBuilder, ArkReader, ArkVolume
from ark.core.epochs import EpochArchivist
from ark.core.graph import Edge, Entity, KnowledgeGraph
from ark.core.index import Document
from ark.knowledge.genesis import genesis_volume


class TestEpochs(unittest.TestCase):
    def test_append_preserves_genesis_seal_and_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            ArkBuilder(4, 6).build(genesis_volume(), root)
            reader = ArkReader(root)
            genesis_seal = reader.seal
            genesis_digest = reader.manifest["payload_digest"]

            v1 = ArkVolume(
                name="ECHO", description="第二纪元",
                documents=[Document("echo", "回声", "记忆使文明得以延续")],
                graph=KnowledgeGraph([Entity("echo", "回声"), Entity("memory", "记忆")],
                                     [Edge("echo", "memory", "承载")]),
                fixed_timestamp="2026-12-29T00:00:00+00:00",
            )
            receipt = EpochArchivist(root).append(v1, data_shards=3, total_shards=5)
            self.assertEqual(receipt.seq, 1)
            self.assertEqual(receipt.documents, 1)

            reader = ArkReader(root)
            self.assertEqual(reader.seal, genesis_seal)
            self.assertEqual(reader.manifest["payload_digest"], genesis_digest)
            self.assertEqual(len(reader.chronicle), 2)
            self.assertEqual(reader.chronicle.tip, receipt.chronicle_hash)
            self.assertTrue(reader.verify()["ok"], reader.verify()["errors"])
            self.assertEqual(len(reader.epochs()), 1)
            self.assertEqual(reader.epochs()[0].seal, receipt.seal)
            self.assertTrue(any(h["doc_id"] == "echo" for h in reader.search_all("记忆")))

            # A second epoch chains onto the first
            v2 = ArkVolume(
                name="ECHO-II", description="第三纪元",
                documents=[Document("echo2", "回响", "回响穿过时间")],
                fixed_timestamp="2026-12-30T00:00:00+00:00",
            )
            receipt2 = EpochArchivist(root).append(v2)
            self.assertEqual(receipt2.seq, 2)
            self.assertEqual(len(ArkReader(root).chronicle), 3)
            self.assertTrue(ArkReader(root).verify()["ok"])

            # Tampering with an attached epoch breaks the whole Ark
            epoch_manifest = root / receipt.path / "manifest.json"
            data = json.loads(epoch_manifest.read_text(encoding="utf-8"))
            data["name"] = "FORGED"
            epoch_manifest.write_text(json.dumps(data), encoding="utf-8")
            report = ArkReader(root).verify()
            self.assertFalse(report["ok"])
            self.assertFalse(report["checks"]["epochs"])


if __name__ == "__main__":
    unittest.main()
