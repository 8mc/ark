import tempfile
import unittest
from pathlib import Path

from ark.core.ark import ArkBuilder, ArkReader
from ark.core.erasure import Shard
from ark.core.index import Document
from ark.etch import (
    FORMAT,
    make_etching_set,
    parse_plate_svg,
    render_plate,
    restore_from_plate_svgs,
)


def _small_ark(root: Path, k: int = 3, n: int = 5) -> dict:
    docs = [
        Document(f"d{i}", f"标题 {i}", ("一段用于验证蚀刻板的正文。" * (40 + i * 7)), tags=("测试",))
        for i in range(4)
    ]
    from ark.core.ark import ArkVolume

    return ArkBuilder(k, n).build(ArkVolume(name="ETCH", documents=docs), root)


class TestEtch(unittest.TestCase):
    def test_plate_geometry_roundtrip(self):
        payload = bytes(range(256)) * 9
        # Pad to a shard-like blob large enough for a 64x64 page (512 bytes/page)
        raw = payload
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            _small_ark(root)
            reader = ArkReader(root)
            shard_raw = (reader.root / "shards" / "shard-00.ark").read_bytes()
            total_pages = (len(shard_raw) + 511) // 512
            svg = render_plate(shard_raw, reader.seal, 0, 0, total_pages,
                               cols=64, rows=64, cell_mm=2.0)
            self.assertIn(FORMAT, svg)
            self.assertIn('class="fiducial"', svg)
            self.assertIn('class="tick"', svg)
            self.assertIn("ARK", svg)
            plate = Path(tmp) / "plate.svg"
            plate.write_text(svg, encoding="utf-8")
            meta, chunk = parse_plate_svg(plate)
            self.assertEqual(meta.shard_index, 0)
            self.assertEqual(meta.total_pages, total_pages)
            self.assertEqual(meta.cols, 64)
            self.assertEqual(chunk, shard_raw[:512])
            self.assertEqual(meta.seal, reader.seal)

    def test_make_etching_set_and_restore_from_any_k_shards(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            out = Path(tmp) / "plates"
            manifest = _small_ark(root, k=3, n=5)
            self.assertEqual(manifest["stats"]["documents"], 4)
            # Small 48x48 grid => 288 bytes per plate, several plates per shard
            result = make_etching_set(root, out, cols=48, rows=48, cell_mm=2.0)
            self.assertEqual(result["format"], FORMAT)
            self.assertEqual(result["seal"], manifest["genesis_seal"])
            self.assertGreater(result["total_plates"], 5)
            self.assertTrue((out / "etch-manifest.json").exists())

            by_shard: dict[int, list[Path]] = {}
            for item in result["plates"]:
                by_shard.setdefault(item["shard"], []).append(out / item["file"])

            expected = manifest["payload_digest"]
            for keep in ([0, 1, 2], [2, 3, 4], [0, 2, 4]):
                files = [p for s in keep for p in by_shard[s]]
                restored = restore_from_plate_svgs(files)
                self.assertEqual(restored["payload_digest"], expected)
                self.assertEqual(restored["shards_used"], 3)

    def test_incomplete_shard_is_ignored_but_k_others_suffice(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            out = Path(tmp) / "plates"
            _small_ark(root, k=3, n=5)
            result = make_etching_set(root, out, cols=48, rows=48, cell_mm=2.0)
            by_shard: dict[int, list[Path]] = {}
            for item in result["plates"]:
                by_shard.setdefault(item["shard"], []).append(out / item["file"])
            # Drop one page of shard 0; shards 1,2,3 are complete => still recoverable
            files = by_shard[0][1:] + by_shard[1] + by_shard[2] + by_shard[3]
            restored = restore_from_plate_svgs(files)
            self.assertEqual(restored["shards_used"], 3)

    def test_non_plate_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.svg"
            bad.write_text("<svg></svg>", encoding="utf-8")
            with self.assertRaises(ValueError):
                parse_plate_svg(bad)

    def test_manifest_matches_shard_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            out = Path(tmp) / "plates"
            manifest = _small_ark(root, k=3, n=5)
            result = make_etching_set(root, out, cols=48, rows=48, cell_mm=2.0)
            shard0 = Shard.decode((root / "shards" / "shard-00.ark").read_bytes())
            first = next(p for p in result["plates"] if p["shard"] == 0 and p["page"] == 0)
            meta, _ = parse_plate_svg(out / first["file"])
            self.assertEqual(meta.shard_digest, shard0.payload_digest.hex())
            self.assertEqual(meta.data_shards, 3)
            self.assertEqual(meta.total_shards, 5)
            self.assertEqual(meta.shard_byte_length, len((root / "shards" / "shard-00.ark").read_bytes()))


if __name__ == "__main__":
    unittest.main()
