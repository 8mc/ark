import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from ark.core.anchor import (
    ANCHOR_VERSION,
    AnchorReceipt,
    _sha256d,
    anchor_notice,
    anchor_preimage,
    anchor_request,
    anchor_summary,
    attested_receipt,
    bitcoin_merkle_path,
    bitcoin_merkle_root,
    bitcoin_receipt,
    rfc6962_inclusion_path,
    rfc6962_leaf_hash,
    rfc6962_merkle_root,
    rfc6962_receipt,
    verify_bitcoin_inclusion,
    verify_receipt,
    verify_rfc6962_inclusion,
)
from ark.core.hashing import canonical_json
from ark.core.witness import Ed25519KeyPair

SEAL = "ark1:" + "ab" * 32
OTHER_SEAL = "ark1:" + "cd" * 32


class AnchorPreimageTests(unittest.TestCase):
    def test_preimage_is_canonical_and_seal_bound(self):
        pre = anchor_preimage(SEAL)
        self.assertEqual(pre, canonical_json({"ark": ANCHOR_VERSION, "seal": SEAL}))
        self.assertEqual(pre, anchor_preimage(SEAL))
        self.assertNotEqual(pre, anchor_preimage(OTHER_SEAL))
        self.assertIn(SEAL.encode(), pre)

    def test_preimage_rejects_malformed_seal(self):
        for bad in ("", "ark1:", "ark1:zz", "deadbeef" * 8, "ark1:" + "a" * 63):
            with self.assertRaises(ValueError):
                anchor_preimage(bad)

    def test_request_exposes_every_commitment(self):
        req = anchor_request(SEAL)
        pre = anchor_preimage(SEAL)
        self.assertEqual(req["version"], ANCHOR_VERSION)
        self.assertEqual(req["seal"], SEAL)
        self.assertEqual(req["preimage_hex"], pre.hex())
        self.assertEqual(req["sha256"], hashlib.sha256(pre).hexdigest())
        self.assertEqual(req["sha256d"], _sha256d(pre).hex())
        self.assertEqual(req["rfc6962_leaf_hash"], rfc6962_leaf_hash(pre).hex())
        self.assertEqual(req["blake2b"], hashlib.blake2b(pre, digest_size=32).hexdigest())

    def test_notice_is_human_readable(self):
        text = anchor_notice(SEAL)
        self.assertIn("ARK-ANCHOR/1", text)
        self.assertIn(SEAL, text)
        self.assertIn(anchor_preimage(SEAL).hex(), text)

    def test_sha256d_matches_well_known_reference(self):
        self.assertEqual(
            _sha256d(b"hello").hex(),
            "9595c9df90075148eb06860365df33584b75bff782a510c6cd4883a419833d50",
        )


class Rfc6962Tests(unittest.TestCase):
    def test_root_and_path_structure_for_small_trees(self):
        a, b, c = b"a", b"b", b"c"
        self.assertEqual(rfc6962_merkle_root([a]), rfc6962_leaf_hash(a))
        self.assertEqual(
            rfc6962_merkle_root([a, b]),
            hashlib.sha256(b"\x01" + rfc6962_leaf_hash(a) + rfc6962_leaf_hash(b)).digest(),
        )
        # RFC 6962 split: 3 leaves = node(node(l(a), l(b)), l(c))
        left = hashlib.sha256(b"\x01" + rfc6962_leaf_hash(a) + rfc6962_leaf_hash(b)).digest()
        expected = hashlib.sha256(b"\x01" + left + rfc6962_leaf_hash(c)).digest()
        self.assertEqual(rfc6962_merkle_root([a, b, c]), expected)
        self.assertEqual(len(rfc6962_inclusion_path([a], 0)), 0)
        self.assertEqual(len(rfc6962_inclusion_path([a, b, c], 0)), 2)

    def test_receipt_verifies_for_every_leaf_and_tree_size(self):
        pre = anchor_preimage(SEAL)
        for size in range(1, 11):
            for index in range(size):
                leaves = [f"log-entry-{i}".encode() for i in range(size)]
                leaves[index] = pre
                receipt = rfc6962_receipt(SEAL, leaves, index, log="demo-log")
                report = receipt.verify()
                self.assertTrue(report["ok"], f"size={size} index={index}: {report}")
                self.assertEqual(report["kind"], "rfc6962")
                # Round trip through JSON must keep verifying.
                again = AnchorReceipt.from_dict(json.loads(json.dumps(receipt.to_dict())))
                self.assertTrue(again.verify(seal=SEAL)["ok"])

    def test_wrong_seal_and_wrong_index_fail(self):
        pre = anchor_preimage(SEAL)
        leaves = [b"x", pre, b"y"]
        receipt = rfc6962_receipt(SEAL, leaves, 1)
        self.assertFalse(receipt.verify(seal=OTHER_SEAL)["ok"])
        # The same proof claimed for another position must fail.
        bad = AnchorReceipt.from_dict(receipt.to_dict())
        forged = AnchorReceipt(kind=bad.kind, seal=bad.seal,
                               proof={**bad.proof, "leaf_index": 0})
        self.assertFalse(forged.verify()["ok"])

    def test_tampered_fields_are_detected(self):
        pre = anchor_preimage(SEAL)
        leaves = [pre] + [f"e{i}".encode() for i in range(6)]
        base = rfc6962_receipt(SEAL, leaves, 0)
        for field, value in (
            ("root_hash", "00" * 32),
            ("tree_size", 3),
            ("leaf_index", 3),
            ("preimage_hex", anchor_preimage(OTHER_SEAL).hex()),
        ):
            forged = AnchorReceipt(kind="rfc6962", seal=SEAL,
                                   proof={**base.proof, field: value})
            self.assertFalse(forged.verify()["ok"], field)
        path = list(base.proof["audit_path"])
        path[0] = "ff" * 32
        forged = AnchorReceipt(kind="rfc6962", seal=SEAL,
                               proof={**base.proof, "audit_path": path})
        self.assertFalse(forged.verify()["ok"])

    def test_builder_rejects_wrong_leaf(self):
        with self.assertRaises(ValueError):
            rfc6962_receipt(SEAL, [b"a", b"b"], 0)
        with self.assertRaises(IndexError):
            rfc6962_inclusion_path([b"a"], 5)

    def test_verify_function_handles_garbage(self):
        self.assertFalse(verify_rfc6962_inclusion(b"x", 0, 1, [b"short"], b"\x00" * 32))
        self.assertFalse(verify_rfc6962_inclusion(b"x", 5, 1, [], b"\x00" * 31))


class BitcoinMerkleTests(unittest.TestCase):
    def test_receipt_verifies_for_every_position(self):
        pre = anchor_preimage(SEAL)
        txid = _sha256d(pre)
        for size in range(1, 12):
            for index in range(size):
                txids = [hashlib.sha256(f"tx-{i}".encode()).digest() for i in range(size)]
                txids[index] = txid
                receipt = bitcoin_receipt(SEAL, txids, index, block_height=900000,
                                          block_hash="00" * 32)
                report = receipt.verify()
                self.assertTrue(report["ok"], f"size={size} index={index}: {report}")
                self.assertEqual(report["kind"], "bitcoin")

    def test_merkle_root_matches_manual_doubling(self):
        a, b, c = (hashlib.sha256(x).digest() for x in (b"a", b"b", b"c"))
        left = _sha256d(a + b)
        right = _sha256d(c + c)
        self.assertEqual(bitcoin_merkle_root([a, b, c]), _sha256d(left + right))
        self.assertEqual(bitcoin_merkle_path([a, b, c], 2), [c, left])

    def test_tampering_and_wrong_seal_fail(self):
        pre = anchor_preimage(SEAL)
        txid = _sha256d(pre)
        txids = [txid, b"\x01" * 32, b"\x02" * 32, b"\x03" * 32, b"\x04" * 32]
        base = bitcoin_receipt(SEAL, txids, 0)
        self.assertTrue(base.verify()["ok"])
        self.assertFalse(base.verify(seal=OTHER_SEAL)["ok"])
        for field, value in (
            ("merkle_root", "00" * 32),
            ("index", 1),
            ("tx_count", 4),
            ("tx_count", 9),
            ("txid", "11" * 32),
            ("preimage_hex", anchor_preimage(OTHER_SEAL).hex()),
            ("merkle_path", ["ff" * 32] + base.proof["merkle_path"][1:]),
        ):
            forged = AnchorReceipt(kind="bitcoin", seal=SEAL,
                                   proof={**base.proof, field: value})
            self.assertFalse(forged.verify()["ok"], field)

    def test_inclusion_algorithm_edge_cases(self):
        self.assertFalse(verify_bitcoin_inclusion(b"\x00" * 32, 0, 0, [], b"\x00" * 32))
        self.assertFalse(verify_bitcoin_inclusion(b"\x00" * 32, 0, 1, [b"\x00" * 32], b"\x00" * 32))
        self.assertTrue(verify_bitcoin_inclusion(b"\x00" * 32, 0, 1, [], b"\x00" * 32))


class AttestedReceiptTests(unittest.TestCase):
    def setUp(self):
        self.kp = Ed25519KeyPair(bytes(range(32)))
        self.other = Ed25519KeyPair(bytes(range(1, 33)))
        self.receipt = attested_receipt(
            SEAL, self.kp, "2026-12-29T12:00:00+00:00", "newspaper", "The Daily Ark, No. 1",
            note="于头版刊登锚定启事",
        )

    def test_signed_receipt_verifies(self):
        report = self.receipt.verify(seal=SEAL)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["kind"], "attested")
        self.assertFalse(self.receipt.verify(seal=OTHER_SEAL)["ok"])

    def test_tampered_statement_invalidates_signature(self):
        stmt = dict(self.receipt.proof["statement"])
        stmt["anchored_at"] = "2020-01-01T00:00:00+00:00"
        forged = AnchorReceipt(kind="attested", seal=SEAL,
                               proof={**self.receipt.proof, "statement": stmt})
        self.assertFalse(forged.verify()["ok"])

    def test_signature_from_another_key_is_rejected(self):
        forged = AnchorReceipt(kind="attested", seal=SEAL,
                               proof={**self.receipt.proof, "public_key": self.other.public_key.hex()})
        self.assertFalse(forged.verify()["ok"])

    def test_missing_external_reference_is_rejected(self):
        for field in ("medium", "reference", "anchored_at"):
            stmt = dict(self.receipt.proof["statement"])
            stmt[field] = ""
            sig = self.kp.sign(canonical_json(stmt))
            forged = AnchorReceipt(kind="attested", seal=SEAL, proof={
                "statement": stmt, "public_key": self.kp.public_key.hex(),
                "signature": sig.hex(),
            })
            self.assertFalse(forged.verify()["ok"], field)

    def test_seal_substitution_in_receipt_is_detected(self):
        forged = AnchorReceipt(kind="attested", seal=OTHER_SEAL, proof=self.receipt.proof)
        self.assertFalse(forged.verify()["ok"])


class ReceiptContainerTests(unittest.TestCase):
    def test_save_load_and_summary(self):
        kp = Ed25519KeyPair(bytes(range(32)))
        receipt = attested_receipt(SEAL, kp, "2026-12-29T12:00:00+00:00",
                                   "notary", "Notary Public Reg. 42")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "receipt.json"
            receipt.save(path)
            loaded = AnchorReceipt.load(path)
            self.assertEqual(loaded, receipt)
            self.assertTrue(loaded.verify()["ok"])
        summary = anchor_summary(receipt)
        self.assertEqual(summary["kind"], "attested")
        self.assertEqual(summary["reference"], "Notary Public Reg. 42")

    def test_verify_receipt_accepts_dicts_and_rejects_malformed(self):
        pre = anchor_preimage(SEAL)
        receipt = rfc6962_receipt(SEAL, [pre], 0)
        self.assertTrue(verify_receipt(receipt.to_dict(), seal=SEAL)["ok"])
        self.assertFalse(verify_receipt({"kind": "carrier-pigeon"}, seal=SEAL)["ok"])
        self.assertFalse(verify_receipt({"version": "ARK-ANCHOR/9", "kind": "rfc6962"})["ok"])
        self.assertFalse(verify_receipt({"kind": "rfc6962", "seal": "not-a-seal",
                                         "proof": {}})["ok"])

    def test_from_dict_rejects_unknown_kind_and_version(self):
        with self.assertRaises(ValueError):
            AnchorReceipt.from_dict({"kind": "oracle", "seal": SEAL, "proof": {}})
        with self.assertRaises(ValueError):
            AnchorReceipt.from_dict({"version": "v0", "kind": "bitcoin", "seal": SEAL})


if __name__ == "__main__":
    unittest.main()
