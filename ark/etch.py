"""Metal / film etching blueprints: ARK-ETCH/1 dot-matrix physical encoding.

While ``ark.print`` encodes shards as QR codes on paper, this module encodes
the very same shards as a geometric dot matrix intended for laser etching on
stainless steel, anodized aluminium, or perforation onto archival film.

Design rules for century-scale survival:
  * One bit per cell, MSB first; a filled square means 1, blank means 0.
  * Only geometric filled squares carry data — no fonts, no barcodes, no ink.
  * Four corner fiducials and 10-cell ruler ticks allow optical alignment
    even after corrosion, scratching or partial loss of a plate.
  * A plate can be read back purely from the SVG geometry (``x``/``y`` of
    ``class="bit"`` rectangles) and reconstructed into the original payload.

Units are millimetres, so the SVG can be sent directly to a laser etcher.
"""

from __future__ import annotations

import html
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from ark.core.ark import ArkReader
from ark.core.erasure import ReedSolomon, Shard
from ark.core.hashing import hash_bytes

FORMAT = "ARK-ETCH/1"
DEFAULT_COLS = 160
DEFAULT_ROWS = 160
DEFAULT_CELL_MM = 3.0
MARGIN_MM = 20.0
HEADER_MM = 48.0
BIT_RE = re.compile(
    r'<rect\s+class="bit"\s+x="([\d.]+)"\s+y="([\d.]+)"\s+'
    r'width="([\d.]+)"\s+height="([\d.]+)"\s*/>'
)
ATTR_RE = re.compile(r'data-([a-z0-9-]+)="([^"]*)"')


@dataclass(frozen=True)
class PlateMeta:
    shard_index: int
    page_index: int
    total_pages: int
    cols: int
    rows: int
    x0: float
    y0: float
    cell: float
    seal: str
    shard_digest: str
    shard_byte_length: int
    data_shards: int
    total_shards: int


def _bits(data: bytes) -> list[int]:
    return [(b >> shift) & 1 for b in data for shift in range(7, -1, -1)]


def _bytes(bits: list[int]) -> bytes:
    out = bytearray()
    for i in range(0, len(bits), 8):
        byte = 0
        for bit in bits[i:i + 8]:
            byte = (byte << 1) | bit
        out.append(byte)
    return bytes(out)


def render_plate(shard_bytes: bytes, seal: str, shard_index: int,
                 page_index: int, total_pages: int, cols: int = DEFAULT_COLS,
                 rows: int = DEFAULT_ROWS, cell_mm: float = DEFAULT_CELL_MM) -> str:
    """Render one etching plate as a self-contained, millimetre-scaled SVG."""
    capacity = cols * rows // 8
    start = page_index * capacity
    chunk = shard_bytes[start:start + capacity]
    bits = _bits(chunk) + [0] * (cols * rows - len(chunk) * 8)
    shard = Shard.decode(shard_bytes)
    x0 = MARGIN_MM + 4.0
    y0 = HEADER_MM + 4.0
    width = x0 * 2 + cols * cell_mm
    height = y0 + rows * cell_mm + MARGIN_MM
    sq = round(cell_mm * 0.82, 4)
    attrs = {
        "format": FORMAT,
        "seal": seal,
        "shard": str(shard_index),
        "page": str(page_index),
        "pages": str(total_pages),
        "shard-digest": shard.payload_digest.hex(),
        "byte-length": str(len(shard_bytes)),
        "k": str(shard.data_shards),
        "total": str(shard.total),
        "cols": str(cols),
        "rows": str(rows),
        "x0": str(x0),
        "y0": str(y0),
        "cell": str(cell_mm),
    }
    attr_str = " ".join(f'data-{k}="{html.escape(v, quote=True)}"' for k, v in attrs.items())
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}mm" height="{height}mm" '
        f'viewBox="0 0 {width} {height}" {attr_str}>',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="{MARGIN_MM}" y="16" font-family="monospace" font-size="7" fill="#111">'
        f'ARK · PERENNIAL KNOWLEDGE ARK · {FORMAT}</text>',
        f'<text x="{MARGIN_MM}" y="26" font-family="monospace" font-size="4.6" fill="#222">'
        f'SEAL {html.escape(seal)}</text>',
        f'<text x="{MARGIN_MM}" y="34" font-family="monospace" font-size="4.6" fill="#222">'
        f'SHARD {shard_index:02d} · PLATE {page_index + 1}/{total_pages} · '
        f'BYTES {start}-{start + len(chunk) - 1} · DIGEST {shard.payload_digest.hex()}</text>',
        f'<text x="{MARGIN_MM}" y="41" font-family="monospace" font-size="3.2" fill="#555">'
        f'Filled cell = 1, blank = 0 · MSB first · cell {cell_mm}mm · '
        f'etch filled squares only · fiducials at corners</text>',
    ]
    # Corner fiducials (solid 8 mm square with 3 mm hollow centre)
    for fx, fy in ((x0 - 8, y0 - 8), (x0 + cols * cell_mm + 2, y0 - 8),
                   (x0 - 8, y0 + rows * cell_mm + 2),
                   (x0 + cols * cell_mm + 2, y0 + rows * cell_mm + 2)):
        parts.append(f'<rect class="fiducial" x="{fx:.3f}" y="{fy:.3f}" width="8" height="8" fill="#111"/>')
        parts.append(f'<rect class="fiducial-hole" x="{fx + 2.5:.3f}" y="{fy + 2.5:.3f}" '
                     f'width="3" height="3" fill="#fff"/>')
    # 10-cell ruler ticks along top and left edges
    for c in range(0, cols + 1, 10):
        tx = x0 + c * cell_mm
        parts.append(f'<line class="tick" x1="{tx:.3f}" y1="{y0 - 3:.3f}" '
                     f'x2="{tx:.3f}" y2="{y0 - 0.6:.3f}" stroke="#333" stroke-width="0.25"/>')
    for r in range(0, rows + 1, 10):
        ty = y0 + r * cell_mm
        parts.append(f'<line class="tick" x1="{x0 - 3:.3f}" y1="{ty:.3f}" '
                     f'x2="{x0 - 0.6:.3f}" y2="{ty:.3f}" stroke="#333" stroke-width="0.25"/>')
    # Data cells: only filled squares are emitted; empty cells are negative space.
    for idx, bit in enumerate(bits):
        if bit:
            row, col = divmod(idx, cols)
            x = x0 + col * cell_mm
            y = y0 + row * cell_mm
            parts.append(f'<rect class="bit" x="{x:.4f}" y="{y:.4f}" '
                         f'width="{sq}" height="{sq}"/>')
    parts.append('<rect width="100%" height="100%" fill="none" stroke="#111" stroke-width="0.3"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def parse_plate_svg(path: Path | str) -> tuple[PlateMeta, bytes]:
    """Read a plate purely from its geometric filled squares (no hidden payload)."""
    text = Path(path).read_text(encoding="utf-8")
    attrs = dict(ATTR_RE.findall(text[:text.find(">")]))
    if attrs.get("format") != FORMAT:
        raise ValueError("Not an ARK-ETCH/1 plate")
    meta = PlateMeta(
        shard_index=int(attrs["shard"]),
        page_index=int(attrs["page"]),
        total_pages=int(attrs["pages"]),
        cols=int(attrs["cols"]),
        rows=int(attrs["rows"]),
        x0=float(attrs["x0"]),
        y0=float(attrs["y0"]),
        cell=float(attrs["cell"]),
        seal=attrs["seal"],
        shard_digest=attrs["shard-digest"],
        shard_byte_length=int(attrs["byte-length"]),
        data_shards=int(attrs["k"]),
        total_shards=int(attrs["total"]),
    )
    bits = [0] * (meta.cols * meta.rows)
    for xs, ys, ws, _ in BIT_RE.findall(text):
        col = round((float(xs) - meta.x0) / meta.cell)
        row = round((float(ys) - meta.y0) / meta.cell)
        if 0 <= col < meta.cols and 0 <= row < meta.rows and float(ws) > 0:
            bits[row * meta.cols + col] = 1
    return meta, _bytes(bits)


def make_etching_set(ark_root: Path | str, output: Path | str,
                     cols: int = DEFAULT_COLS, rows: int = DEFAULT_ROWS,
                     cell_mm: float = DEFAULT_CELL_MM) -> dict:
    """Generate every etching plate for an ARK volume; return a manifest."""
    reader = ArkReader(ark_root)
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    capacity = cols * rows // 8
    plates = []
    for path in sorted((reader.root / "shards").glob("shard-*.ark")):
        raw = path.read_bytes()
        shard = Shard.decode(raw)
        total_pages = (len(raw) + capacity - 1) // capacity
        for page in range(total_pages):
            name = f"shard-{shard.index:02d}-plate-{page + 1:02d}.svg"
            (out / name).write_text(
                render_plate(raw, reader.seal, shard.index, page, total_pages,
                             cols, rows, cell_mm),
                encoding="utf-8",
            )
            plates.append({
                "file": name,
                "shard": shard.index,
                "page": page,
                "bytes": len(raw[page * capacity:(page + 1) * capacity]),
            })
    manifest = {
        "format": FORMAT,
        "seal": reader.seal,
        "payload_digest": reader.manifest["payload_digest"],
        "cols": cols,
        "rows": rows,
        "cell_mm": cell_mm,
        "total_plates": len(plates),
        "plates": plates,
    }
    (out / "etch-manifest.json").write_text(
        __import__("json").dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def restore_from_plate_svgs(paths: list[Path | str]) -> dict:
    """Reconstruct the founding payload from a sufficient set of etched plates."""
    groups: dict[int, dict[int, bytes]] = defaultdict(dict)
    metas: dict[int, PlateMeta] = {}
    for path in paths:
        meta, chunk = parse_plate_svg(path)
        metas[meta.shard_index] = meta
        groups[meta.shard_index][meta.page_index] = chunk
    shard_map: dict[int, Shard] = {}
    for index, pages in groups.items():
        meta = metas[index]
        if len(pages) != meta.total_pages:
            continue  # incomplete shard
        raw = b"".join(pages[i] for i in range(meta.total_pages))[:meta.shard_byte_length]
        shard_map[index] = Shard.decode(raw)
    first = next(iter(metas.values()))
    if len(shard_map) < first.data_shards:
        raise ValueError(f"Need at least {first.data_shards} complete etched shards")
    codec = ReedSolomon(first.data_shards, first.total_shards)
    payload = codec.join({i: s.payload for i, s in shard_map.items()},
                         shard_map[next(iter(shard_map))].original_size)
    digest = hash_bytes(payload).hex()
    if digest != first.shard_digest:
        raise ValueError("Recovered payload digest does not match the etched plates")
    return {
        "payload_digest": digest,
        "shards_used": len(shard_map),
        "payload": payload,
    }
