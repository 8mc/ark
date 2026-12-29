"""ARK-OPTIC/1 — offline optical readback and media degradation simulation.

Etching plates (``ARK-ETCH/1``) are meant to survive as laser-etched metal or
perforated film, to be photographed or scanned decades later. This module
closes the loop between the physical world and the sealed Ark without any
third-party imaging library:

  * A pure-Python PNG encoder/decoder (stdlib ``zlib`` + ``struct`` only),
    supporting 8-bit grayscale and RGB, all five PNG filters, and CRC checks.
  * ``render_plate_raster``: rasterise an etching plate **purely from its SVG
    geometry** (filled rectangles), never from its ``data-*`` attributes.
  * ``degrade_raster``: deterministic corrosion / grain / illumination /
    scratch / translation simulation for offline stress testing.
  * ``decode_raster``: locate the four corner fiducials in a raster image,
    derive the cell grid from their positions, and sample every cell with an
    Otsu threshold. The raster alone yields the bit stream; no metadata, OCR
    or hidden payload is consulted.
  * ``capture_optical_plates`` / ``verify_optical_plates``: end-to-end
    capture-and-reconstruct harness that feeds decoded shards into the same
    Cauchy Reed-Solomon + BLAKE2b digest verification as the rest of ARK.

Shard/page identity for multi-page plates comes from the filename convention
``shard-NN-plate-PP.png`` (the same labels engraved on the plate header); the
embedded 44-byte shard header inside page 0 is independently checked against
that label, so a mislabelled plate is rejected. Optional ``reference/*.svg``
files are used *only* to report bit-error statistics, never to decode.
"""

from __future__ import annotations

import random
import re
import struct
import zlib
from array import array
from dataclasses import dataclass
from pathlib import Path

from ark.core.erasure import HEADER, Shard, ShardSet
from ark.core.hashing import hash_bytes
from ark.etch import (
    DEFAULT_CELL_MM,
    DEFAULT_COLS,
    DEFAULT_ROWS,
    HEADER_MM,
    MARGIN_MM,
    make_etching_set,
    parse_plate_svg,
    render_plate,
)

FORMAT = "ARK-OPTIC/1"
PNG_SIG = b"\x89PNG\r\n\x1a\n"
PLATE_NAME_RE = re.compile(r"^shard-(\d{2})-plate-(\d{2})\.png$")
VIEWBOX_RE = re.compile(r'viewBox="0 0 ([\d.]+) ([\d.]+)"')
RECT_RE = re.compile(
    r'<rect\s+class="(bit|fiducial|fiducial-hole)"\s+'
    r'x="([\d.]+)"\s+y="([\d.]+)"\s+width="([\d.]+)"\s+height="([\d.]+)"'
    r'(?:\s+fill="([^"]+)")?\s*/>'
)


class OpticError(ValueError):
    """Raised when a raster cannot be aligned, decoded or verified."""


@dataclass(frozen=True)
class Raster:
    """8-bit grayscale image, width × height, pixels in row-major order."""

    width: int
    height: int
    pixels: bytes
    px_per_mm: float = 2.0

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise OpticError("Raster dimensions must be positive")
        if len(self.pixels) != self.width * self.height:
            raise OpticError("Raster pixel buffer has the wrong size")
        if self.px_per_mm <= 0:
            raise OpticError("px_per_mm must be positive")


@dataclass(frozen=True)
class Degradation:
    """Deterministic physical/scan degradation parameters (all optional)."""

    noise: int = 0            # uniform additive noise amplitude (±)
    blur: int = 0             # 3-tap separable [1,2,1] passes
    illumination: float = 0.0  # vertical brightness gradient amplitude (0..1)
    speckles: float = 0.0     # salt-and-pepper pixel probability (0..1)
    scratches: int = 0        # thin scratch strokes
    shift: tuple[int, int] = (0, 0)  # integer scanner offset (dx, dy)

    def __post_init__(self) -> None:
        if not 0 <= self.noise <= 200:
            raise OpticError("noise must be in 0..200")
        if not 0 <= self.blur <= 5:
            raise OpticError("blur must be in 0..5")
        if not 0.0 <= self.illumination <= 0.9:
            raise OpticError("illumination must be in 0..0.9")
        if not 0.0 <= self.speckles <= 0.5:
            raise OpticError("speckles must be in 0..0.5")
        if not 0 <= self.scratches <= 200:
            raise OpticError("scratches must be in 0..200")
        if len(self.shift) != 2:
            raise OpticError("shift must be a (dx, dy) pair")

    def to_dict(self) -> dict:
        return {
            "noise": self.noise,
            "blur": self.blur,
            "illumination": self.illumination,
            "speckles": self.speckles,
            "scratches": self.scratches,
            "shift": list(self.shift),
        }


PRESETS: dict[str, Degradation] = {
    "none": Degradation(),
    # A clean scan of a lightly aged plate: grain, illumination gradient and
    # scanner offset, but no surface scratches, so every cell stays bit-exact.
    "light": Degradation(noise=18, blur=0, illumination=0.10, speckles=0.002,
                         scratches=0, shift=(3, -2)),
    "heavy": Degradation(noise=42, blur=1, illumination=0.22, speckles=0.010,
                         scratches=8, shift=(-5, 4)),
    "corroded": Degradation(noise=60, blur=2, illumination=0.30, speckles=0.025,
                            scratches=18, shift=(7, 6)),
}


# ---------------------------------------------------------------------------
# Minimal PNG codec (8-bit grayscale / RGB, non-interlaced, all 5 filters)
# ---------------------------------------------------------------------------

def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    return (struct.pack(">I", len(payload)) + tag + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))


def save_png(raster: Raster, path: Path | str) -> None:
    """Write an 8-bit grayscale PNG without any imaging library."""
    w, h = raster.width, raster.height
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)
    raw = bytearray()
    stride = w
    for y in range(h):
        raw.append(0)  # filter type 0 (None)
        raw.extend(raster.pixels[y * stride:(y + 1) * stride])
    data = PNG_SIG + _png_chunk(b"IHDR", ihdr)
    data += _png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
    data += _png_chunk(b"IEND", b"")
    Path(path).write_bytes(data)


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def load_png(path: Path | str) -> Raster:
    """Load an 8-bit grayscale or RGB PNG, undoing all standard scanline filters."""
    data = Path(path).read_bytes()
    if not data.startswith(PNG_SIG):
        raise OpticError("Not a PNG file")
    pos = 8
    ihdr: tuple[int, int, int, int, int] | None = None
    idat = bytearray()
    while pos + 8 <= len(data):
        length, = struct.unpack_from(">I", data, pos)
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        if pos + 12 + length > len(data):
            raise OpticError("Truncated PNG chunk")
        crc, = struct.unpack_from(">I", data, pos + 8 + length)
        if (zlib.crc32(tag + body) & 0xFFFFFFFF) != crc:
            raise OpticError(f"PNG CRC mismatch in {tag.decode('ascii', 'replace')}")
        if tag == b"IHDR":
            w, h, depth, color, interlace = struct.unpack_from(">IIBBB", body)
            ihdr = (w, h, depth, color, interlace)
        elif tag == b"IDAT":
            idat.extend(body)
        elif tag == b"IEND":
            break
        pos += 12 + length
    if ihdr is None:
        raise OpticError("PNG missing IHDR")
    w, h, depth, color, interlace = ihdr
    if depth != 8 or interlace != 0 or color not in (0, 2):
        raise OpticError("Only 8-bit non-interlaced grayscale/RGB PNG is supported")
    channels = 1 if color == 0 else 3
    stride = w * channels
    raw = zlib.decompress(bytes(idat))
    if len(raw) != h * (stride + 1):
        raise OpticError("Invalid PNG scanline data")
    out = bytearray(h * stride)
    for y in range(h):
        row_start = y * (stride + 1)
        filt = raw[row_start]
        line = bytearray(raw[row_start + 1:row_start + 1 + stride])
        prev = out[(y - 1) * stride:y * stride] if y else bytes(stride)
        if filt == 0:
            pass
        elif filt == 1:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + left) & 0xFF
        elif filt == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                ul = prev[i - channels] if i >= channels else 0
                line[i] = (line[i] + _paeth(left, prev[i], ul)) & 0xFF
        else:
            raise OpticError(f"Unknown PNG filter {filt}")
        out[y * stride:(y + 1) * stride] = line
    if channels == 1:
        pixels = bytes(out)
    else:
        pixels = bytes((out[i] * 299 + out[i + 1] * 587 + out[i + 2] * 114) // 1000
                       for i in range(0, len(out), 3))
    return Raster(w, h, pixels)


# ---------------------------------------------------------------------------
# Geometry-only SVG rasterisation and deterministic degradation
# ---------------------------------------------------------------------------

def _fill_rect(pixels: bytearray, width: int, height: int,
               x0: int, y0: int, x1: int, y1: int, value: int) -> None:
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(width, x1), min(height, y1)
    if x0 >= x1 or y0 >= y1:
        return
    run = bytes([value]) * (x1 - x0)
    for y in range(y0, y1):
        off = y * width
        pixels[off + x0:off + x1] = run


def render_plate_raster(svg_text: str, px_per_mm: float = 2.0) -> Raster:
    """Rasterise an ``ARK-ETCH/1`` plate using only its geometric shapes."""
    if px_per_mm <= 0:
        raise OpticError("px_per_mm must be positive")
    vb = VIEWBOX_RE.search(svg_text[:svg_text.find(">")])
    if not vb:
        raise OpticError("SVG viewBox not found")
    mm_w, mm_h = float(vb.group(1)), float(vb.group(2))
    width, height = max(1, round(mm_w * px_per_mm)), max(1, round(mm_h * px_per_mm))
    pixels = bytearray([255]) * (width * height)
    for cls, xs, ys, ws, hs, fill in RECT_RE.findall(svg_text):
        x0 = round(float(xs) * px_per_mm)
        y0 = round(float(ys) * px_per_mm)
        x1 = round((float(xs) + float(ws)) * px_per_mm)
        y1 = round((float(ys) + float(hs)) * px_per_mm)
        value = 255 if (fill or "").lower() in ("#fff", "#ffffff", "white") else 0
        _fill_rect(pixels, width, height, x0, y0, x1, y1, value)
    return Raster(width, height, bytes(pixels), px_per_mm)


def degrade_raster(raster: Raster, deg: Degradation, seed: int = 20261228) -> Raster:
    """Apply deterministic corrosion / scan artefacts to a raster."""
    rng = random.Random(seed)
    w, h = raster.width, raster.height
    px = bytearray(raster.pixels)

    if deg.illumination:
        for y in range(h):
            factor = 1.0 - deg.illumination * (0.25 + 0.75 * y / max(1, h - 1))
            lut = bytes(min(255, int(v * factor)) for v in range(256))
            start = y * w
            px[start:start + w] = px[start:start + w].translate(lut)

    if deg.noise:
        amp = deg.noise
        deltas = [(b % (2 * amp + 1)) - amp for b in range(256)]
        noise = rng.randbytes(len(px))
        px = bytearray(min(255, max(0, p + deltas[n])) for p, n in zip(px, noise))

    for _ in range(deg.blur):
        horiz = bytearray(len(px))
        for y in range(h):
            row = y * w
            for x in range(w):
                left = px[row + max(0, x - 1)]
                right = px[row + min(w - 1, x + 1)]
                horiz[row + x] = (left + 2 * px[row + x] + right) >> 2
        vert = bytearray(len(px))
        for y in range(h):
            up = (y - 1) * w if y else 0
            down = (y + 1) * w if y + 1 < h else (h - 1) * w
            row = y * w
            for x in range(w):
                vert[row + x] = (horiz[up + x] + 2 * horiz[row + x] + horiz[down + x]) >> 2
        px = vert

    if deg.speckles:
        threshold = int(deg.speckles * 256)
        rnd = rng.randbytes(len(px))
        for i, b in enumerate(rnd):
            if b < threshold:
                px[i] = 0 if b & 1 else 255

    for _ in range(deg.scratches):
        x = rng.randrange(w)
        y = rng.randrange(h)
        length = rng.randrange(max(4, w // 8), max(8, w // 2))
        value = 0 if rng.random() < 0.65 else 255
        dx = rng.choice((-1, 0, 1))
        for step in range(length):
            nx, ny = x + dx * step, y + step
            if 0 <= nx < w and 0 <= ny < h:
                _fill_rect(px, w, h, nx, ny, nx + 1, ny + 1, value)

    dx, dy = deg.shift
    if dx or dy:
        shifted = bytearray([255]) * len(px)
        for y in range(h):
            src_y = y - dy
            if not 0 <= src_y < h:
                continue
            src = src_y * w
            dst = y * w
            if dx >= 0:
                if dx < w:
                    shifted[dst + dx:dst + w] = px[src:src + w - dx]
            else:
                if -dx < w:
                    shifted[dst:dst + w + dx] = px[src - dx:src + w]
        px = shifted

    return Raster(w, h, bytes(px), raster.px_per_mm)


# ---------------------------------------------------------------------------
# Fiducial alignment and grid sampling (raster-only)
# ---------------------------------------------------------------------------

def _integral_image(dark: bytes, w: int, h: int) -> array:
    stride = w + 1
    sat = array("I", [0]) * ((h + 1) * stride)
    for y in range(h):
        row_acc = 0
        base = y * w
        prev_row = y * stride
        curr_row = (y + 1) * stride
        for x in range(w):
            row_acc += dark[base + x]
            sat[curr_row + x + 1] = sat[prev_row + x + 1] + row_acc
    return sat


def _box_sum(sat: array, stride: int, x: int, y: int, size: int) -> int:
    x2, y2 = x + size, y + size
    return (sat[y2 * stride + x2] - sat[y * stride + x2]
            - sat[y2 * stride + x] + sat[y * stride + x])


def _otsu(values: list[int]) -> int:
    hist = [0] * 256
    for v in values:
        hist[v] += 1
    total = len(values)
    sum_all = sum(i * c for i, c in enumerate(hist))
    sum_b = w_b = 0
    best = -1.0
    threshold = 128
    for t in range(256):
        w_b += hist[t]
        if not w_b:
            continue
        w_f = total - w_b
        if not w_f:
            break
        sum_b += t * hist[t]
        mean_b = sum_b / w_b
        mean_f = (sum_all - sum_b) / w_f
        score = w_b * w_f * (mean_b - mean_f) ** 2
        if score > best:
            best = score
            threshold = t
    return threshold


@dataclass(frozen=True)
class Alignment:
    """Fiducial-derived geometry of a scanned plate."""

    fiducials: tuple[tuple[float, float], ...]  # TL, TR, BL, BR hole centres (px)
    scores: tuple[float, float, float, float]
    x0: float
    y0: float
    cell_px: float
    cell_mm: float
    threshold: int


def detect_alignment(raster: Raster, cols: int = DEFAULT_COLS,
                     rows: int = DEFAULT_ROWS,
                     cell_mm: float = DEFAULT_CELL_MM) -> Alignment:
    """Find the four corner fiducials and derive the cell grid from the image.

    The ``ARK-ETCH/1`` layout fixes the nominal fiducial positions from
    ``cols``, ``rows`` and ``cell_mm``; each corner is searched at full pixel
    resolution inside a ±16 mm window, which tolerates scanner offsets and
    modest scale error without ever reading SVG metadata.
    """
    if cols <= 0 or rows <= 0 or cell_mm <= 0:
        raise OpticError("cols, rows and cell_mm must be positive")
    w, h = raster.width, raster.height
    ppm = raster.px_per_mm
    fid = max(4, round(8 * ppm))
    hole_off = round(2.5 * ppm)
    hole = max(2, round(3 * ppm))
    if fid + 2 > w or fid + 2 > h:
        raise OpticError("Raster is too small for fiducial detection")
    dark = bytes(255 - p for p in raster.pixels)
    sat = _integral_image(dark, w, h)
    stride = w + 1
    outer_area = fid * fid
    inner_area = hole * hole

    def _score(x: int, y: int) -> tuple[float, float, float]:
        outer = _box_sum(sat, stride, x, y, fid) / outer_area
        inner = _box_sum(sat, stride, x + hole_off, y + hole_off, hole) / inner_area
        return outer - inner, outer, inner

    def _candidate(x: int, y: int) -> tuple[float, float, float] | None:
        delta, outer, inner = _score(x, y)
        # Under an illumination gradient the absolute contrast drops toward
        # the bottom of the plate, so require both absolute and relative
        # dark-ring / bright-hole contrast.
        if outer >= 70 and delta >= 55 and delta >= 0.35 * outer:
            return delta, outer, inner
        return None

    x0_mm = MARGIN_MM + 4.0
    y0_mm = HEADER_MM + 4.0
    grid_w_mm = cols * cell_mm
    grid_h_mm = rows * cell_mm
    expected = (
        (x0_mm - 8.0, y0_mm - 8.0),
        (x0_mm + grid_w_mm + 2.0, y0_mm - 8.0),
        (x0_mm - 8.0, y0_mm + grid_h_mm + 2.0),
        (x0_mm + grid_w_mm + 2.0, y0_mm + grid_h_mm + 2.0),
    )
    half = max(8, round(16 * ppm))
    found: list[tuple[float, float, float]] = []
    for ex, ey in expected:
        cx, cy = round(ex * ppm), round(ey * ppm)
        best = (-1e9, cx, cy)
        for y in range(max(0, cy - half), min(h - fid - 1, cy + half) + 1):
            for x in range(max(0, cx - half), min(w - fid - 1, cx + half) + 1):
                cand = _candidate(x, y)
                if cand is not None and cand[0] > best[0]:
                    best = (cand[0], x, y)
        score, bx, by = best
        if score < 0:
            raise OpticError("Fiducial not found near corner")
        found.append((bx + hole_off + hole / 2, by + hole_off + hole / 2, score))
    tl, tr, bl, br = found  # already in canonical order
    # Fiducial hole centres are (x0-4, y0-4) and (x0+cols*cell+6, y0+rows*cell+6).
    cell_x = ((tr[0] - tl[0]) - 10 * ppm) / (cols * ppm)
    cell_y = ((bl[1] - tl[1]) - 10 * ppm) / (rows * ppm)
    if cell_x <= 0 or cell_y <= 0:
        raise OpticError("Invalid fiducial geometry")
    if abs(cell_x - cell_y) > 0.05 * max(cell_x, cell_y):
        raise OpticError("Fiducial grid is anisotropic")
    derived_cell = (cell_x + cell_y) / 2
    x0 = tl[0] + 4 * ppm
    y0 = tl[1] + 4 * ppm
    if x0 < 0 or y0 < 0 or x0 + cols * derived_cell * ppm > w or y0 + rows * derived_cell * ppm > h:
        raise OpticError("Decoded grid extends outside the raster")
    return Alignment(
        fiducials=((tl[0], tl[1]), (tr[0], tr[1]), (bl[0], bl[1]), (br[0], br[1])),
        scores=(tl[2], tr[2], bl[2], br[2]),
        x0=x0, y0=y0, cell_px=derived_cell * ppm, cell_mm=derived_cell, threshold=0,
    )


def _bits_to_bytes(bits: list[int]) -> bytes:
    out = bytearray()
    for i in range(0, len(bits), 8):
        byte = 0
        for bit in bits[i:i + 8]:
            byte = (byte << 1) | bit
        out.append(byte)
    return bytes(out)


def decode_raster(raster: Raster, cols: int = DEFAULT_COLS,
                  rows: int = DEFAULT_ROWS,
                  cell_mm: float = DEFAULT_CELL_MM) -> tuple[Alignment, bytes]:
    """Sample a raster into ``cols × rows`` bits and return the chunk bytes.

    Only the raster pixels and the ARK-ETCH/1 grid dimensions are used; no
    SVG metadata or hidden payload is read.
    """
    align = detect_alignment(raster, cols, rows, cell_mm)
    w, h = raster.width, raster.height
    px = raster.pixels
    # Filled squares cover 0.82 × cell; keep the sampling window strictly
    # inside that square so partial edge coverage never skews Otsu's threshold.
    rad = max(0, int(round(align.cell_px * 0.18)))
    levels: list[int] = []
    for r in range(rows):
        cy = round(align.y0 + (r + 0.5) * align.cell_px)
        for c in range(cols):
            cx = round(align.x0 + (c + 0.5) * align.cell_px)
            xs = max(0, cx - rad)
            xe = min(w, cx + rad + 1)
            ys = max(0, cy - rad)
            ye = min(h, cy + rad + 1)
            total = count = 0
            for y in range(ys, ye):
                off = y * w
                for x in range(xs, xe):
                    total += 255 - px[off + x]
                    count += 1
            levels.append(total // count)
    threshold = _otsu(levels)
    bits = [1 if m > threshold else 0 for m in levels]
    return Alignment(
        fiducials=align.fiducials, scores=align.scores,
        x0=align.x0, y0=align.y0, cell_px=align.cell_px,
        cell_mm=align.cell_mm, threshold=threshold,
    ), _bits_to_bytes(bits)


# ---------------------------------------------------------------------------
# End-to-end capture and verification
# ---------------------------------------------------------------------------

def capture_optical_plates(ark_root: Path | str, output: Path | str,
                           ppm: float = 2.0, degradation: Degradation | str = "light",
                           seed: int = 20261228, cols: int = DEFAULT_COLS,
                           rows: int = DEFAULT_ROWS,
                           cell_mm: float = 3.0) -> dict:
    """Render etching plates to degraded PNG scans and save a capture report."""
    if isinstance(degradation, str):
        if degradation not in PRESETS:
            raise OpticError(f"Unknown degradation preset: {degradation}")
        deg = PRESETS[degradation]
    else:
        deg = degradation
    from ark.core.ark import ArkReader

    reader = ArkReader(ark_root)
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    ref_dir = out / "reference"
    ref_dir.mkdir(parents=True, exist_ok=True)
    etching = make_etching_set(ark_root, ref_dir, cols=cols, rows=rows, cell_mm=cell_mm)
    files = []
    for item in etching["plates"]:
        name = item["file"].replace(".svg", ".png")
        svg = (ref_dir / item["file"]).read_text(encoding="utf-8")
        raster = render_plate_raster(svg, ppm)
        if deg != PRESETS["none"]:
            raster = degrade_raster(raster, deg, seed=seed + item["shard"] * 31 + item["page"])
        save_png(raster, out / name)
        files.append({"file": name, "shard": item["shard"], "page": item["page"],
                      "width": raster.width, "height": raster.height})
    report = {
        "format": FORMAT,
        "seal": reader.seal,
        "payload_digest": etching["payload_digest"],
        "ppm": ppm,
        "cols": cols,
        "rows": rows,
        "cell_mm": cell_mm,
        "preset": degradation if isinstance(degradation, str) else "custom",
        "degradation": deg.to_dict(),
        "seed": seed,
        "total_plates": len(files),
        "reference_dir": "reference",
        "files": files,
    }
    (out / "optic-capture.json").write_text(
        __import__("json").dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def verify_optical_plates(directory: Path | str, ppm: float = 2.0,
                          cols: int = DEFAULT_COLS, rows: int = DEFAULT_ROWS,
                          cell_mm: float = DEFAULT_CELL_MM,
                          plates: list[Path | str] | None = None) -> dict:
    """Decode PNG scans by geometry, reconstruct shards and verify the Ark digest."""
    if ppm <= 0:
        raise OpticError("ppm must be positive")
    root = Path(directory)
    if plates is None:
        files = sorted(root.glob("shard-*-plate-*.png"))
    else:
        files = [Path(p) for p in plates]
    if not files:
        raise OpticError("No optical plate PNGs found")
    groups: dict[int, dict[int, bytes]] = {}
    plate_reports: list[dict] = []
    capacity = cols * rows // 8
    for path in files:
        match = PLATE_NAME_RE.match(path.name)
        if not match:
            raise OpticError(f"Unexpected plate name: {path.name}")
        # Plate filenames are 1-based (plate-01 is page index 0).
        label_shard, label_page = int(match.group(1)), int(match.group(2)) - 1
        raster = load_png(path)
        raster = Raster(raster.width, raster.height, raster.pixels, ppm)
        align, chunk = decode_raster(raster, cols, rows, cell_mm)
        item: dict = {
            "file": path.name,
            "shard": label_shard,
            "page": label_page,
            "threshold": align.threshold,
            "cell_mm": round(align.cell_mm, 4),
        }
        ref = root / "reference" / path.name.replace(".png", ".svg")
        if ref.exists():
            _, expected = parse_plate_svg(ref)
            item["bit_errors"] = sum(
                (a ^ b).bit_count() for a, b in zip(chunk, expected)
            ) + (abs(len(chunk) - len(expected)) * 8 if len(chunk) != len(expected) else 0)
        plate_reports.append(item)
        if label_page in groups.get(label_shard, {}):
            raise OpticError(f"Duplicate plate label: {path.name}")
        groups.setdefault(label_shard, {})[label_page] = chunk

    shards: dict[int, Shard] = {}
    incomplete: list[int] = []
    for index, pages in sorted(groups.items()):
        if 0 not in pages:
            incomplete.append(index)
            continue
        header = Shard.decode(pages[0][:HEADER.size])
        if header.index != index:
            raise OpticError(f"Plate label shard-{index:02d} contradicts embedded shard {header.index}")
        payload_len = (header.original_size + header.data_shards - 1) // header.data_shards
        needed = (HEADER.size + payload_len + capacity - 1) // capacity
        if set(pages) != set(range(needed)) or any(len(pages[p]) != capacity for p in range(needed)):
            incomplete.append(index)
            continue
        raw = b"".join(pages[p] for p in range(needed))[:HEADER.size + payload_len]
        shard = Shard.decode(raw)
        if len(shard.payload) != payload_len:
            raise OpticError(f"Shard {index} has unexpected payload length")
        shards[index] = shard
    diagnostics = {
        "format": FORMAT,
        "plates_read": len(files),
        "shards_used": len(shards),
        "incomplete_shards": incomplete,
        "bit_errors_total": sum(p["bit_errors"] for p in plate_reports if "bit_errors" in p),
        "plates": plate_reports,
    }
    try:
        recovered = ShardSet(shards).restore()
    except ValueError as exc:
        return {"ok": False, "error": f"Optical reconstruction failed: {exc}", **diagnostics}
    return {
        "ok": True,
        **diagnostics,
        "payload_digest": hash_bytes(recovered).hex(),
        "payload_bytes": len(recovered),
        "shard_digest": shards[next(iter(shards))].payload_digest.hex(),
    }


def optical_notice(report: dict) -> str:
    """Human-readable offline acceptance notice for a scan verification."""
    errors = report.get("bit_errors_total")
    err_text = f"{errors} bit errors across reference-comparable plates" if errors is not None else "no reference SVGs"
    seal_line = f"  seal:  {report['seal']}\n" if report.get("seal") else ""
    error_line = f"  status: FAILED — {report['error']}\n" if not report.get("ok", True) else ""
    return (
        f"ARK-OPTIC/1 · 光学回读验收\n"
        f"{seal_line}"
        f"  digest: {report.get('payload_digest', 'n/a')}\n"
        f"  plates: {report.get('plates_read', 0)} → shards: {report.get('shards_used', 0)}\n"
        f"  diagnostics: {err_text}\n"
        f"{error_line}"
    )
