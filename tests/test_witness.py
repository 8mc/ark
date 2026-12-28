"""Tests for pure-Python Ed25519 and threshold witness attestations."""

import tempfile
import unittest
from pathlib import Path

from ark.core.witness import (
    Ed25519KeyPair,
    WitnessStatement,
    threshold_verify,
    verify_signature,
)

# RFC 8032 Section 7.1 test vectors
RFC_VECTORS = [
    (
        "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
        "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
        "",
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
        "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
    ),
    (
        "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
        "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
        "72",
        "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
        "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00",
    ),
    (
        "c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
        "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
        "af82",
        "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac"
        "18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a",
    ),
]


class TestEd25519(unittest.TestCase):
    def test_rfc8032_vectors(self):
        for seed, pub, msg, sig in RFC_VECTORS:
            kp = Ed25519KeyPair(bytes.fromhex(seed))
            self.assertEqual(kp.public_key.hex(), pub)
            self.assertEqual(kp.sign(bytes.fromhex(msg)).hex(), sig)
            self.assertTrue(verify_signature(bytes.fromhex(pub), bytes.fromhex(msg), bytes.fromhex(sig)))
            self.assertFalse(verify_signature(bytes.fromhex(pub), bytes.fromhex(msg) + b"x", bytes.fromhex(sig)))
            self.assertFalse(verify_signature(bytes.fromhex(pub), bytes.fromhex(msg), b"\x00" * 64))

    def test_malformed_inputs_do_not_raise(self):
        self.assertFalse(verify_signature(b"short", b"msg", b"x" * 64))
        self.assertFalse(verify_signature(b"\xff" * 32, b"msg", b"\x00" * 64))


class TestWitnessStatement(unittest.TestCase):
    def setUp(self):
        self.keys = {
            "alpha": Ed25519KeyPair(bytes.fromhex(RFC_VECTORS[0][0])),
            "beta": Ed25519KeyPair(bytes.fromhex(RFC_VECTORS[1][0])),
            "gamma": Ed25519KeyPair(bytes.fromhex(RFC_VECTORS[2][0])),
        }
        self.statement = WitnessStatement(
            subject="GENESIS",
            seal="ark1:" + "ab" * 32,
            epoch_hash="cd" * 32,
            threshold=2,
            witnesses={name: kp.public_key.hex() for name, kp in self.keys.items()},
            note="测试见证",
        )

    def test_threshold_quorum(self):
        self.assertFalse(self.statement.verify()["ok"])
        self.statement.add_signature(self.keys["alpha"], "alpha")
        self.assertFalse(self.statement.verify()["ok"])
        self.statement.add_signature(self.keys["beta"], "beta")
        report = self.statement.verify()
        self.assertTrue(report["ok"])
        self.assertEqual(report["valid_signers"], ["alpha", "beta"])
        self.assertTrue(threshold_verify(self.statement, 2))

    def test_tampering_and_unauthorized_signer(self):
        self.statement.add_signature(self.keys["alpha"], "alpha")
        self.statement.add_signature(self.keys["gamma"], "gamma")
        self.assertTrue(self.statement.verify()["ok"])
        self.statement.seal = "ark1:" + "00" * 32
        self.assertFalse(self.statement.verify()["ok"])
        with self.assertRaises(ValueError):
            self.statement.add_signature(self.keys["alpha"], "stranger")

    def test_persistence(self):
        self.statement.add_signature(self.keys["alpha"], "alpha")
        self.statement.add_signature(self.keys["beta"], "beta")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "attestation.json"
            self.statement.save(p)
            loaded = WitnessStatement.load(p)
            self.assertTrue(loaded.verify()["ok"])
            self.assertEqual(loaded.seal, self.statement.seal)


if __name__ == "__main__":
    unittest.main()
