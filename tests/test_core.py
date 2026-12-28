"""Tests for hashing, Merkle proofs, CAS and the Chronicle."""

import json
import tempfile
import unittest
from pathlib import Path

from ark.core.cas import ContentAddressableStore, DagNode, NodeKind, copy_store
from ark.core.chronicle import Chronicle, ChronicleEntry
from ark.core.hashing import CID_PREFIX, MerkleTree, canonical_json, cid, hash_bytes, verify_cid


class TestHashing(unittest.TestCase):
    def test_cid_is_deterministic_and_content_sensitive(self):
        data = b"civilization"
        self.assertEqual(cid(data), cid(data))
        self.assertTrue(verify_cid(data, cid(data)))
        self.assertFalse(verify_cid(b"civilizatioN", cid(data)))

    def test_canonical_json_ignores_key_order(self):
        self.assertEqual(canonical_json({"b": 2, "a": 1}), canonical_json({"a": 1, "b": 2}))

    def test_merkle_proofs_even_and_odd(self):
        for count in (1, 2, 3, 5, 8, 17):
            items = [f"record-{i}".encode() for i in range(count)]
            tree = MerkleTree.from_items(items)
            for i, item in enumerate(items):
                proof = tree.proof(i)
                self.assertTrue(proof.verify())
                self.assertTrue(tree.verify_proof(proof))
                tampered = type(proof)(
                    bytes([proof.leaf[0] ^ 1]) + proof.leaf[1:],
                    proof.index, proof.total, proof.siblings, proof.root,
                )
                self.assertFalse(tampered.verify())
                self.assertEqual(proof, type(proof).from_dict(json.loads(json.dumps(proof.to_dict()))))


class TestCAS(unittest.TestCase):
    def test_dag_and_gc(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ContentAddressableStore(Path(tmp) / "cas")
            a = store.put_blob(b"alpha")
            b = store.put_blob(b"beta")
            tree = store.put_tree({"a": a.cid, "b": b.cid})
            commit = store.put_commit(tree.cid, [], {"msg": "genesis"})
            self.assertEqual(store.get(commit.cid).kind, NodeKind.COMMIT)
            self.assertEqual(len(store.reachable(commit.cid)), 4)
            self.assertEqual(store.verify(), [])
            self.assertEqual(store.gc([tree.cid]), 1)  # commit is unreachable
            self.assertFalse(store.has(commit.cid))

            # tampering with an object's payload (keeping valid JSON) is detected
            path = store._path(a.cid)
            raw = path.read_bytes()
            self.assertIn(b"YWxwaGE=", raw)  # base64("alpha")
            path.write_bytes(raw.replace(b"YWxwaGE=", b"YWxwaGX="))
            self.assertTrue(store.verify())

    def test_copy_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = ContentAddressableStore(Path(tmp) / "src")
            dst = ContentAddressableStore(Path(tmp) / "dst")
            node = src.put_blob(b"seed")
            copy_store(src, dst, node.cid)
            self.assertEqual(dst.get(node.cid).payload, b"seed")


class TestChronicle(unittest.TestCase):
    def test_chain_and_tamper_detection(self):
        root = CID_PREFIX + hash_bytes(b"one").hex()
        root2 = CID_PREFIX + hash_bytes(b"two").hex()
        chain = Chronicle()
        chain.append("GENESIS", root, {"documents": 1})
        chain.append("EPOCH 2", root2, {"documents": 2})
        self.assertEqual(len(chain), 2)
        self.assertEqual(chain.verify(), [])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "chronicle.json"
            chain.save(p)
            self.assertEqual(Chronicle.load(p).tip, chain.tip)

        # rewrite a historical title
        tampered = Chronicle([
            ChronicleEntry(e.seq, e.prev_hash, e.timestamp,
                           "FORGED" if e.seq == 0 else e.title,
                           e.root_cid, e.metadata, e.witness)
            for e in chain.entries
        ])
        self.assertTrue(any("digest mismatch" in x or "broken chain" in x for x in tampered.verify()))


if __name__ == "__main__":
    unittest.main()
