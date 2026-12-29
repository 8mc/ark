"""Tests for ARK-SEED/1 deterministic images and offline seed distribution."""

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from ark.core.ark import ArkReader
from ark.core.hashing import canonical_json, cid
from ark.core.seed import (
    HEADER_PREFIX,
    MAGIC,
    SeedError,
    bdecode,
    bencode,
    build_seed,
    collect_files,
    extract_image,
    magnet_uri,
    parse_header,
    seed_notice,
    sha1,
    sha256,
    split_pieces,
    torrent_for_image,
    verify_certificate,
    verify_image,
    verify_piece,
)

REPO = Path(__file__).resolve().parents[1]
GENESIS = REPO / "genesis"


class BencodeTests(unittest.TestCase):
    def test_canonical_roundtrip(self):
        obj = {"b": 42, "a": [b"\x00\xff", "中文", -3], "c": {"z": b"", "a": True if False else 0}}
        raw = bencode(obj)
        self.assertEqual(bdecode(raw), ({
            b"a": [b"\x00\xff", "中文".encode("utf-8"), -3],
            b"b": 42,
            b"c": {b"a": 0, b"z": b""},
        }, len(raw)))
        self.assertEqual(bencode({"b": 1, "a": 2}), b"d1:ai2e1:bi1ee")

    def test_rejects_noncanonical_and_truncated(self):
        for bad in (b"i-0e", b"i01e", b"d1:ai1e1:ai2ee", b"l1:a", b"5:abc", b"i12"):
            with self.assertRaises(SeedError):
                bdecode(bad)

    def test_piece_length_validation(self):
        with self.assertRaises(SeedError):
            split_pieces(b"x" * 5000, 1024)
        with self.assertRaises(SeedError):
            split_pieces(b"x" * 5000, 6000)
        with self.assertRaises(SeedError):
            split_pieces(b"", 4096)
        pieces = split_pieces(b"x" * 9000, 4096)
        self.assertEqual([len(p) for p in pieces], [4096, 4096, 808])


class SeedImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.bundle = build_seed(GENESIS, piece_length=16384,
                                extra=[("reader.html", REPO / "reader.html")])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_reproducible_bytes(self):
        again = build_seed(GENESIS, piece_length=16384,
                           extra=[("reader.html", REPO / "reader.html")])
        self.assertEqual(self.bundle.image, again.image)
        self.assertEqual(self.bundle.torrent, again.torrent)
        self.assertEqual(self.bundle.certificate, again.certificate)
        self.assertEqual(self.bundle.seed_id, again.seed_id)

    def test_header_structure_and_alignment(self):
        parsed = parse_header(self.bundle.image)
        header = parsed["header"]
        self.assertEqual(header["format"], "ARK-SEED/1")
        self.assertEqual(header["ark"], json.loads((GENESIS / "manifest.json")
                                                   .read_text(encoding="utf-8"))["genesis_seal"])
        self.assertEqual(header["piece_length"], 16384)
        self.assertEqual(parsed["data_offset"] % 16384, 0)
        self.assertGreaterEqual(parsed["data_offset"], 16384)
        self.assertEqual(self.bundle.image[:8], MAGIC)
        self.assertEqual(parsed["header_end"], len(HEADER_PREFIX) + len(parsed["header_bytes"]))
        self.assertEqual(len(self.bundle.image) % 16384, 0)

    def test_verify_image_ok(self):
        report = verify_image(self.bundle.image, self.bundle.certificate)
        self.assertTrue(report["ok"], report["errors"])
        self.assertTrue(all(report["checks"].values()))
        self.assertEqual(report["bad_pieces"], [])
        self.assertTrue(report["magnet"].startswith("magnet:?"))

    def test_certificate_self_binding(self):
        self.assertEqual(verify_certificate(self.bundle.certificate), [])
        tampered = json.loads(json.dumps(self.bundle.certificate))
        tampered["image"]["file_count"] += 1
        errors = verify_certificate(tampered)
        self.assertTrue(any("seed_id" in e for e in errors))

    def test_tamper_one_piece_is_located(self):
        raw = bytearray(self.bundle.image)
        index = 3
        pos = index * 16384 + 500
        raw[pos] ^= 0x01
        report = verify_image(bytes(raw), self.bundle.certificate)
        self.assertFalse(report["ok"])
        self.assertEqual(report["bad_pieces"], [index])
        self.assertFalse(report["checks"]["image_cid"])
        self.assertFalse(report["checks"]["torrent"])

    def test_verify_individual_piece(self):
        pieces = split_pieces(self.bundle.image, 16384)
        self.assertTrue(verify_piece(pieces[0], 0, self.bundle.certificate))
        self.assertFalse(verify_piece(pieces[0], 1, self.bundle.certificate))
        self.assertFalse(verify_piece(pieces[0][:-1], 0, self.bundle.certificate))
        self.assertFalse(verify_piece(pieces[0], -1, self.bundle.certificate))
        self.assertFalse(verify_piece(pieces[0], 99999, self.bundle.certificate))

    def test_tamper_certificate_piece_hash(self):
        cert = json.loads(json.dumps(self.bundle.certificate))
        cert["pieces"]["sha256"][2] = "00" * 32
        report = verify_image(self.bundle.image, cert)
        self.assertFalse(report["ok"])
        self.assertFalse(report["checks"]["certificate"])
        self.assertEqual(report["bad_pieces"], [])
        # Re-sign the tampered core: piece-level check must still catch it.
        from ark.core.hashing import MerkleTree
        cert["pieces"]["merkle_root"] = MerkleTree(
            [bytes.fromhex(h) for h in cert["pieces"]["sha256"]]
        ).root_cid
        core = {k: v for k, v in cert.items() if k != "seed_id"}
        cert["seed_id"] = "ark1:" + hashlib.blake2b(
            canonical_json(core), digest_size=32).hexdigest()
        report = verify_image(self.bundle.image, cert)
        self.assertFalse(report["ok"])
        self.assertTrue(report["checks"]["certificate"])
        self.assertIn(2, report["bad_pieces"])

    def test_tamper_certificate_file_cid(self):
        cert = json.loads(json.dumps(self.bundle.certificate))
        cert["image"]["files"][0]["cid"] = "ark1:" + "11" * 32
        report = verify_image(self.bundle.image, cert)
        self.assertFalse(report["ok"])
        self.assertFalse(report["checks"]["files"])

    def test_torrent_is_bep3_and_trackerless(self):
        decoded, end = bdecode(self.bundle.torrent)
        self.assertEqual(end, len(self.bundle.torrent))
        self.assertNotIn(b"announce", decoded)
        info = decoded[b"info"]
        self.assertEqual(info[b"name"], b"ark-genesis-seed")
        self.assertEqual(info[b"piece length"], 16384)
        self.assertEqual(info[b"length"], len(self.bundle.image))
        pieces = split_pieces(self.bundle.image, 16384)
        self.assertEqual(info[b"pieces"], b"".join(sha1(p) for p in pieces))
        self.assertEqual(sha1(bencode(info)).hex(),
                         self.bundle.certificate["torrent"]["info_hash"])
        self.assertEqual(cid(self.bundle.torrent),
                         self.bundle.certificate["torrent"]["torrent_cid"])

    def test_magnet_uri_and_notice(self):
        cert = self.bundle.certificate
        self.assertIn(f"xt=urn:btih:{cert['torrent']['info_hash']}", self.bundle.magnet)
        from urllib.parse import quote
        self.assertIn(f"x.ark={quote(cert['ark'], safe='')}", self.bundle.magnet)
        self.assertIn(f"x.ark-seed={quote(cert['seed_id'], safe='')}", self.bundle.magnet)
        self.assertIn(f"xl={cert['image']['size']}", self.bundle.magnet)
        notice = seed_notice(cert)
        self.assertIn("ARK-SEED/1", notice)
        self.assertIn(cert["ark"], notice)
        self.assertIn(cert["pieces"]["merkle_root"], notice)

    def test_extract_and_verify_embedded_ark(self):
        dest = self.dir / "extracted"
        written = extract_image(self.bundle.image, dest, certificate=self.bundle.certificate)
        self.assertIn("manifest.json", written)
        self.assertIn("reader.html", written)
        self.assertEqual((dest / "reader.html").read_bytes(), (REPO / "reader.html").read_bytes())
        report = ArkReader(dest).verify()
        self.assertTrue(report["ok"], report["errors"])

    def test_extract_rejects_corrupt_image(self):
        raw = bytearray(self.bundle.image)
        raw[20000] ^= 0x80
        with self.assertRaises(SeedError):
            extract_image(bytes(raw), self.dir / "should-not-exist",
                          certificate=self.bundle.certificate)

    def test_unsafe_path_rejected(self):
        cert = json.loads(json.dumps(self.bundle.certificate))
        cert["image"]["files"][0]["path"] = "../escape.txt"
        with self.assertRaises(SeedError):
            extract_image(self.bundle.image, self.dir / "escape", certificate=cert)

    def test_header_rejects_bad_magic_and_truncation(self):
        with self.assertRaises(SeedError):
            parse_header(b"NOTARK!!" + self.bundle.image[8:])
        with self.assertRaises(SeedError):
            parse_header(self.bundle.image[:10])
        bad_pad = bytearray(self.bundle.image)
        bad_pad[100] = 0xFF
        with self.assertRaises(SeedError):
            parse_header(bytes(bad_pad))

    def test_different_piece_sizes(self):
        for size in (4096, 32768, 65536):
            bundle = build_seed(GENESIS, piece_length=size)
            self.assertEqual(bundle.certificate["pieces"]["length"], size)
            report = verify_image(bundle.image, bundle.certificate)
            self.assertTrue(report["ok"], (size, report["errors"]))
            self.assertNotEqual(bundle.seed_id, self.bundle.seed_id)

    def test_name_changes_torrent_but_not_image_bytes(self):
        other = build_seed(GENESIS, piece_length=16384, name="library-copy-01",
                           extra=[("reader.html", REPO / "reader.html")])
        self.assertEqual(other.image, self.bundle.image)
        self.assertNotEqual(other.torrent, self.bundle.torrent)
        self.assertNotEqual(other.seed_id, self.bundle.seed_id)
        self.assertTrue(verify_image(other.image, other.certificate)["ok"])

    def test_genesis_corpus_seal_anchor(self):
        catalog = json.loads((GENESIS / "translations" / "catalog.json")
                             .read_text(encoding="utf-8"))
        self.assertEqual(self.bundle.certificate["corpus_seal"], catalog["corpus_seal"])
        self.assertEqual(self.bundle.certificate["root_cid"],
                         json.loads((GENESIS / "manifest.json")
                                    .read_text(encoding="utf-8"))["root_cid"])

    def test_collect_files_skips_pycache_and_is_sorted(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            (root / "b.txt").write_text("B", encoding="utf-8")
            (root / "a.txt").write_text("A", encoding="utf-8")
            (root / "__pycache__").mkdir()
            (root / "__pycache__" / "x.pyc").write_bytes(b"junk")
            files = collect_files(root)
            self.assertEqual([name for name, _ in files], ["a.txt", "b.txt"])
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
