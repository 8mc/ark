import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from ark.core.ark import ArkBuilder, ArkReader, ArkVolume
from ark.core.index import Document
from ark.core.optic import (
    FORMAT,
    PRESETS,
    Degradation,
    OpticError,
    Raster,
    _png_chunk,
    capture_optical_plates,
    decode_raster,
    degrade_raster,
    detect_alignment,
    load_png,
    optical_notice,
    render_plate_raster,
    save_png,
    verify_optical_plates,
)
from ark.etch import parse_plate_svg, render_plate
from ark.cli import main as cli_main


def _small_ark(root: Path, k: int = 3, n: int = 5) -> dict:
    docs = [
        Document(f"d{i}", f"标题 {i}", "一段用于光学回读验证的正文。" * (30 + i * 3), tags=("光学",))
        for i in range(4)
    ]
    return ArkBuilder(k, n).build(ArkVolume(name="OPTIC", documents=docs), root)


class TestOptic(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # One shared Genesis capture for the heavier integration tests.
        cls.tmp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.tmp.name)
        cls.genesis_capture = cls.base / "genesis-optic"
        cls.genesis_report = capture_optical_plates(
            "genesis", cls.genesis_capture, ppm=3.0, degradation="light",
            cols=80, rows=80, cell_mm=2.0, seed=20261228,
        )
        cls.genesis_manifest = json.loads(
            Path("genesis/manifest.json").read_text(encoding="utf-8")
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def _plate_subset(self, shards: list[int]) -> list[Path]:
        files = []
        for item in self.genesis_report["files"]:
            if item["shard"] in shards:
                files.append(self.genesis_capture / item["file"])
        return files

    # ------------------------------------------------------------------
    # PNG codec
    # ------------------------------------------------------------------
    def test_png_roundtrip_and_all_filters(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gray.png"
            raster = Raster(17, 9, bytes((x * 13 + y * 7) % 256 for y in range(9) for x in range(17)))
            save_png(raster, path)
            loaded = load_png(path)
            self.assertEqual((loaded.width, loaded.height, loaded.pixels),
                             (raster.width, raster.height, raster.pixels))

            # Hand-build an RGB PNG using each of the five PNG scanline filters.
            w, h = 7, 5
            rgb = bytes((x * 31 + y * 11 + c * 17) % 256
                        for y in range(h) for x in range(w) for c in range(3))
            stride = w * 3
            for filt in range(5):
                raw = bytearray()
                for y in range(h):
                    orig = rgb[y * stride:(y + 1) * stride]
                    prev = rgb[(y - 1) * stride:y * stride] if y else bytes(stride)
                    line = bytearray(stride)
                    for i in range(stride):
                        left = orig[i - 3] if i >= 3 else 0
                        up = prev[i]
                        ul = prev[i - 3] if i >= 3 else 0
                        if filt == 1:
                            pred = left
                        elif filt == 2:
                            pred = up
                        elif filt == 3:
                            pred = (left + up) >> 1
                        elif filt == 4:
                            p = left + up - ul
                            pa, pb, pc = abs(p - left), abs(p - up), abs(p - ul)
                            pred = left if pa <= pb and pa <= pc else (up if pb <= pc else ul)
                        else:
                            pred = 0
                        line[i] = (orig[i] - pred) & 0xFF
                    raw.append(filt)
                    raw.extend(line)
                png = (b"\x89PNG\r\n\x1a\n"
                       + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                       + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
                       + _png_chunk(b"IEND", b""))
                out = Path(tmp) / f"rgb-{filt}.png"
                out.write_bytes(png)
                got = load_png(out)
                expected = bytes(
                    (rgb[i] * 299 + rgb[i + 1] * 587 + rgb[i + 2] * 114) // 1000
                    for i in range(0, len(rgb), 3)
                )
                self.assertEqual(got.pixels, expected)

    def test_png_rejects_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.png"
            save_png(Raster(4, 4, bytes([255] * 16)), path)
            data = bytearray(path.read_bytes())
            data[-6] ^= 1  # corrupt IEND CRC
            path.write_bytes(data)
            with self.assertRaises(OpticError):
                load_png(path)
            path.write_bytes(b"NOT A PNG")
            with self.assertRaises(OpticError):
                load_png(path)

    # ------------------------------------------------------------------
    # Geometry-only rasterisation and alignment
    # ------------------------------------------------------------------
    def test_rasterisation_ignores_metadata_and_matches_svg_geometry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            _small_ark(root)
            reader = ArkReader(root)
            raw = (root / "shards" / "shard-00.ark").read_bytes()
            svg = render_plate(raw, reader.seal, 0, 0, 3, cols=48, rows=48, cell_mm=2.0)
            stripped = svg.replace(f'data-seal="{reader.seal}"', 'data-seal="FORGED"')
            r1 = render_plate_raster(svg, 2.0)
            r2 = render_plate_raster(stripped, 2.0)
            self.assertEqual(r1.pixels, r2.pixels)
            align, chunk = decode_raster(r1, 48, 48, 2.0)
            self.assertAlmostEqual(align.cell_mm, 2.0, delta=0.05)
            plate = Path(tmp) / "p.svg"
            plate.write_text(svg, encoding="utf-8")
            _, expected = parse_plate_svg(plate)
            self.assertEqual(chunk, expected)

    def test_fiducial_alignment_tracks_scanner_shift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            _small_ark(root)
            raw = (root / "shards" / "shard-00.ark").read_bytes()
            svg = render_plate(raw, "ark1:test", 0, 0, 3, cols=48, rows=48, cell_mm=2.0)
            base = render_plate_raster(svg, 2.0)
            a0 = detect_alignment(base, 48, 48, 2.0)
            shifted = degrade_raster(base, Degradation(shift=(5, -3)), 7)
            a1 = detect_alignment(shifted, 48, 48, 2.0)
            self.assertAlmostEqual(a1.x0 - a0.x0, 5.0, delta=0.6)
            self.assertAlmostEqual(a1.y0 - a0.y0, -3.0, delta=0.6)
            self.assertAlmostEqual(a1.cell_mm, 2.0, delta=0.05)

    def test_degradation_tolerance_on_small_plate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            _small_ark(root)
            raw = (root / "shards" / "shard-00.ark").read_bytes()
            svg = render_plate(raw, "ark1:test", 0, 0, 3, cols=48, rows=48, cell_mm=2.0)
            plate = Path(tmp) / "p.svg"
            plate.write_text(svg, encoding="utf-8")
            _, expected = parse_plate_svg(plate)
            base = render_plate_raster(svg, 4.0)
            for name in ("none", "light", "heavy"):
                deg = degrade_raster(base, PRESETS[name], 42)
                _, chunk = decode_raster(deg, 48, 48, 2.0)
                self.assertEqual(chunk, expected, f"preset {name} lost bits")

    def test_corroded_preset_detects_unreadable_plate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            _small_ark(root)
            raw = (root / "shards" / "shard-00.ark").read_bytes()
            svg = render_plate(raw, "ark1:test", 0, 0, 3, cols=48, rows=48, cell_mm=2.0)
            plate = Path(tmp) / "p.svg"
            plate.write_text(svg, encoding="utf-8")
            _, expected = parse_plate_svg(plate)
            deg = degrade_raster(render_plate_raster(svg, 3.0), PRESETS["corroded"], 42)
            try:
                _, chunk = decode_raster(deg, 48, 48, 2.0)
                errors = sum((a ^ b).bit_count() for a, b in zip(chunk, expected))
            except OpticError:
                errors = -1  # alignment itself refused the corroded plate
            self.assertNotEqual(errors, 0)

    def test_invalid_parameters_and_blank_raster(self):
        with self.assertRaises(OpticError):
            Degradation(noise=999)
        with self.assertRaises(OpticError):
            Degradation(illumination=2.0)
        with self.assertRaises(OpticError):
            render_plate_raster("<svg/>", -1)
        blank = Raster(200, 200, bytes([255] * 40000), 2.0)
        with self.assertRaises(OpticError):
            detect_alignment(blank, 48, 48, 2.0)

    # ------------------------------------------------------------------
    # End-to-end optical capture / verify
    # ------------------------------------------------------------------
    def test_small_ark_optical_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            manifest = _small_ark(root)
            cap = capture_optical_plates(
                root, Path(tmp) / "scans", ppm=3.0, degradation="light",
                cols=48, rows=48, cell_mm=2.0, seed=99,
            )
            self.assertEqual(cap["format"], FORMAT)
            self.assertEqual(cap["seal"], manifest["genesis_seal"])
            report = verify_optical_plates(Path(tmp) / "scans", ppm=3.0,
                                           cols=48, rows=48, cell_mm=2.0)
            self.assertTrue(report["ok"], report.get("error"))
            self.assertEqual(report["payload_digest"], manifest["payload_digest"])
            self.assertEqual(report["bit_errors_total"], 0)
            self.assertEqual(report["shards_used"], 5)

    def test_genesis_optical_roundtrip_from_ten_shards(self):
        files = self._plate_subset([0, 2, 3, 5, 7, 8, 9, 11, 12, 14])
        report = verify_optical_plates(
            self.genesis_capture, ppm=3.0, cols=80, rows=80, cell_mm=2.0, plates=files
        )
        self.assertTrue(report["ok"], report.get("error"))
        self.assertEqual(report["payload_digest"], self.genesis_manifest["payload_digest"])
        self.assertEqual(report["payload_bytes"], self.genesis_manifest["shards"]["original_size"])
        self.assertEqual(report["bit_errors_total"], 0)
        self.assertEqual(report["shards_used"], 10)
        self.assertIn("ARK-OPTIC/1", optical_notice(report))

    def test_capture_is_byte_reproducible(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "a"
            b = Path(tmp) / "b"
            capture_optical_plates("genesis", a, ppm=1.0, degradation="light",
                                   cols=48, rows=48, cell_mm=2.0, seed=77)
            capture_optical_plates("genesis", b, ppm=1.0, degradation="light",
                                   cols=48, rows=48, cell_mm=2.0, seed=77)
            self.assertEqual((a / "shard-00-plate-01.png").read_bytes(),
                             (b / "shard-00-plate-01.png").read_bytes())

    def test_tampered_plate_fails_reconstruction(self):
        files = self._plate_subset(list(range(10)))
        tampered = self.base / "tampered"
        tampered.mkdir(exist_ok=True)
        ref_dir = tampered / "reference"
        ref_dir.mkdir(exist_ok=True)
        for src in files:
            (tampered / src.name).write_bytes(src.read_bytes())
            ref = self.genesis_capture / "reference" / src.name.replace(".png", ".svg")
            (ref_dir / ref.name).write_bytes(ref.read_bytes())
        victim = tampered / files[0].name
        r = load_png(victim)
        # Repaint a single data cell square (centre of cell (10, 10)) to white.
        ppm = 3.0
        align = detect_alignment(Raster(r.width, r.height, r.pixels, ppm), 80, 80, 2.0)
        px = bytearray(r.pixels)
        cx = round(align.x0 + 10.5 * align.cell_px)
        cy = round(align.y0 + 10.5 * align.cell_px)
        # Flip cell (10, 10) to the opposite of its true bit (diagnostic only).
        _, truth = parse_plate_svg(self.genesis_capture / "reference" / files[0].name.replace(".png", ".svg"))
        bit_index = 10 * 80 + 10
        true_bit = (truth[bit_index // 8] >> (7 - bit_index % 8)) & 1
        value = 255 if true_bit else 0  # dark pixel = 1, white = 0
        for y in range(cy - 3, cy + 4):
            for x in range(cx - 3, cx + 4):
                px[y * r.width + x] = value
        save_png(Raster(r.width, r.height, bytes(px), ppm), victim)
        report = verify_optical_plates(tampered, ppm=ppm, cols=80, rows=80,
                                       cell_mm=2.0, plates=[tampered / f.name for f in files])
        self.assertFalse(report["ok"])
        self.assertGreater(report["bit_errors_total"], 0)
        self.assertIn("FAILED", optical_notice(report))

    def test_mislabelled_plate_is_rejected(self):
        files = self._plate_subset(list(range(10)))
        mislabelled = self.base / "mislabelled"
        mislabelled.mkdir(exist_ok=True)
        for src in files:
            name = src.name
            if name == "shard-00-plate-01.png":
                name = "shard-15-plate-01.png"
            (mislabelled / name).write_bytes(src.read_bytes())
        subset = [mislabelled / (f.name if f.name != "shard-00-plate-01.png" else "shard-15-plate-01.png")
                  for f in files]
        with self.assertRaises(OpticError) as ctx:
            verify_optical_plates(mislabelled, ppm=3.0, cols=80, rows=80,
                                  cell_mm=2.0, plates=subset)
        self.assertIn("contradicts embedded shard", str(ctx.exception))

    def test_cli_capture_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ark"
            _small_ark(root)
            out = Path(tmp) / "scans"
            self.assertEqual(cli_main(["optic", "capture", str(root), str(out),
                                       "--ppm", "3.0", "--degrade", "none",
                                       "--cols", "48", "--rows", "48", "--cell", "2.0"]), 0)
            self.assertEqual(cli_main(["optic", "verify", str(out),
                                       "--ppm", "3.0", "--cols", "48", "--rows", "48",
                                       "--cell", "2.0", "--text"]), 0)
            self.assertEqual(cli_main(["optic", "verify", str(out), "--ppm", "3.0",
                                       "--cols", "48", "--rows", "48", "--cell", "2.0"]), 0)


if __name__ == "__main__":
    unittest.main()
