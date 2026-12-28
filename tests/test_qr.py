"""Tests for the zero-dependency QR encoder and paper archive."""

import tempfile
import unittest
from pathlib import Path

from ark.core.ark import ArkBuilder, ArkReader
from ark.core.index import Document
from ark.core.qr import encode, matrix_to_svg, _format_bits
from ark.print import (
    chunk_shard,
    make_printable_book,
    parse_qr_payload,
    reassemble_shards,
    restore_from_qr_payloads,
)
from ark.knowledge.genesis import genesis_volume


class TestQR(unittest.TestCase):
    def test_finder_and_timing_geometry(self):
        for version in (1, 7, 20, 40):
            _, m = encode(b"ARK", ec="M", mask=0, version=version)
            size = len(m)
            self.assertEqual(size, 4 * version + 17)
            for r0, c0 in ((0, 0), (0, size - 7), (size - 7, 0)):
                self.assertEqual(m[r0][c0], 1)
                self.assertEqual(m[r0 + 3][c0 + 3], 1)
                self.assertEqual(m[r0 + 2][c0 + 2], 1)  # inner 3x3 core
                self.assertEqual(m[r0 + 1][c0 + 1], 0)  # white ring
                self.assertEqual(m[r0 + 5][c0 + 5], 0)
            self.assertEqual(m[size - 8][8], 1)  # dark module
            for i in range(8, size - 8):
                self.assertEqual(m[6][i], 1 if i % 2 == 0 else 0)
                self.assertEqual(m[i][6], 1 if i % 2 == 0 else 0)

    def test_all_ec_levels_and_masks(self):
        for ec in ("L", "M", "Q", "H"):
            for mask in range(8):
                v, m = encode("人类知识永续方舟".encode(), ec=ec, mask=mask)
                self.assertGreaterEqual(v, 1)
                self.assertEqual(len(m), len(m[0]))
                self.assertIn("<svg", matrix_to_svg(m))
                self.assertNotEqual(_format_bits(ec, 0), _format_bits(ec, 1))

    def test_capacity_boundaries(self):
        data = b"X" * 100
        small, _ = encode(data, ec="L")
        large, _ = encode(data, ec="H")
        self.assertLessEqual(small, large)

    def test_payload_chunking_roundtrip(self):
        raw = bytes(range(256)) * 17
        payloads = chunk_shard(raw, 7, chunk_size=120)
        self.assertEqual(len(payloads), 37)
        for i, item in enumerate(payloads):
            parsed = parse_qr_payload(item)
            self.assertIsNotNone(parsed)
            self.assertEqual(parsed[:3], (7, i, 37))
        self.assertEqual(reassemble_shards(payloads)[7], raw)
        self.assertEqual(parse_qr_payload("garbage"), None)
        self.assertEqual(reassemble_shards(payloads[:-1]), {})


class TestPaperArchive(unittest.TestCase):
    def test_printable_book_and_qr_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            ArkBuilder(3, 5).build(genesis_volume(), root)
            reader = ArkReader(root)
            raw = (root / "shards/shard-00.ark").read_bytes()
            all_payloads = []
            for i in range(5):
                shard_bytes = (root / f"shards/shard-{i:02d}.ark").read_bytes()
                all_payloads.extend(chunk_shard(shard_bytes, i, 620))
            surviving = [p for p in all_payloads if int(p.split(":")[1]) in (0, 1, 2)]
            self.assertEqual(restore_from_qr_payloads(surviving), reader.load_shards().restore())

            book = make_printable_book(root, Path(tmp) / "book.html", chunk_size=620)
            self.assertGreater(book["pages"], 0)
            self.assertGreater(book["qr_codes"], 0)
            html = (Path(tmp) / "book.html").read_text(encoding="utf-8")
            self.assertIn(reader.seal, html)
            self.assertIn("@media print", html)
            self.assertEqual(html.count("<svg"), book["qr_codes"])


if __name__ == "__main__":
    unittest.main()
