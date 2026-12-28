"""Physical paper archive: encode ARK shards into scannable QR code books.

Every QR payload is pure ASCII (``ARK1:shard:chunk/total:base64``), so any
offline barcode scanner returns lossless, copyable text. Collecting any k
complete shards reconstructs the entire civilization archive — no network,
no computer, no cloud required.
"""

from __future__ import annotations

import base64
import html
from collections import defaultdict
from pathlib import Path
from typing import Iterable

from ark.core.ark import ArkReader
from ark.core.erasure import Shard, ShardSet
from ark.core.qr import encode as qr_encode, matrix_to_svg

PREFIX = "ARK1"


def chunk_shard(shard_bytes: bytes, shard_index: int, chunk_size: int = 620) -> list[str]:
    """Split one shard into numbered, ASCII-safe QR payloads."""
    chunks = [shard_bytes[i:i + chunk_size]
              for i in range(0, len(shard_bytes), chunk_size)] or [b""]
    total = len(chunks)
    return [
        f"{PREFIX}:{shard_index:02d}:{i:02d}/{total:02d}:"
        + base64.b64encode(chunk).decode("ascii")
        for i, chunk in enumerate(chunks)
    ]


def parse_qr_payload(text: str) -> tuple[int, int, int, bytes] | None:
    """Parse a scanned QR string; return (shard, chunk, total, bytes) or None."""
    text = text.strip()
    parts = text.split(":")
    if len(parts) != 4 or parts[0] != PREFIX:
        return None
    try:
        shard_index = int(parts[1])
        chunk_index, total = (int(x) for x in parts[2].split("/"))
        raw = base64.b64decode(parts[3], validate=True)
    except (ValueError, TypeError):
        return None
    if not (0 <= shard_index < 256 and 0 <= chunk_index < total <= 256):
        return None
    return shard_index, chunk_index, total, raw


def reassemble_shards(payloads: Iterable[str]) -> dict[int, bytes]:
    """Reassemble complete shard bytes from scanned QR payload strings."""
    groups: dict[int, dict[int, tuple[int, bytes]]] = defaultdict(dict)
    for text in payloads:
        parsed = parse_qr_payload(text)
        if parsed is None:
            continue
        shard_index, chunk_index, total, raw = parsed
        groups[shard_index][chunk_index] = (total, raw)
    result: dict[int, bytes] = {}
    for shard_index, chunks in groups.items():
        totals = {t for t, _ in chunks.values()}
        if len(totals) != 1 or len(chunks) != totals.pop():
            continue  # incomplete shard
        result[shard_index] = b"".join(chunks[i][1] for i in range(len(chunks)))
    return result


def restore_from_qr_payloads(payloads: Iterable[str]) -> bytes:
    """Reconstruct the original ARK volume payload from QR scans."""
    shards = reassemble_shards(payloads)
    decoded = {i: Shard.decode(raw) for i, raw in shards.items()}
    return ShardSet(decoded).restore()


def _escape(text: str) -> str:
    return html.escape(text, quote=True)


def make_printable_book(ark_root: Path | str, output: Path | str,
                        chunk_size: int = 620, ec: str = "L",
                        qr_per_page: int = 4) -> dict:
    """Generate a self-contained, print-ready A4 HTML book of QR shards."""
    reader = ArkReader(ark_root)
    manifest = reader.manifest
    shard_set = reader.load_shards()
    shard_dir = reader.root / "shards"

    pages: list[str] = []
    total_qr = 0
    max_version = 0
    for shard_index in sorted(shard_set.shards):
        shard = shard_set.shards[shard_index]
        raw = (shard_dir / f"shard-{shard_index:02d}.ark").read_bytes()
        payloads = chunk_shard(raw, shard_index, chunk_size)
        cells: list[str] = []
        for item in payloads:
            version, matrix = qr_encode(item.encode("ascii"), ec=ec, mask=0)
            max_version = max(max_version, version)
            total_qr += 1
            cells.append(
                '<div class="cell">'
                + matrix_to_svg(matrix, cell=4, quiet=3)
                + f'<div class="cap">S{shard_index:02d} · C{item.split(":")[2]}</div>'
                + "</div>"
            )
        for start in range(0, len(cells), qr_per_page):
            group = cells[start:start + qr_per_page]
            digest = shard.payload_digest.hex()[:16]
            pages.append(f"""
<section class="page">
  <header>
    <div><b>ARK · 人类知识永续方舟</b><br><span>创世纪元 · 纸质分片档案</span></div>
    <div class="seal">创世封印<br><code>{_escape(manifest['genesis_seal'])}</code></div>
  </header>
  <div class="banner">
    <b>分片 {shard_index:02d} / {manifest['shards']['total_shards']:02d}</b>
    &nbsp;·&nbsp; 重建阈值 k = {manifest['shards']['data_shards']}
    &nbsp;·&nbsp; 载荷摘要 {digest}
    &nbsp;·&nbsp; 本页二维码 {start // qr_per_page + 1}/{(len(cells) + qr_per_page - 1) // qr_per_page}
  </div>
  <div class="grid">{''.join(group)}</div>
  <footer>
    任意 {manifest['shards']['data_shards']} 枚完整分片即可还原全部 {manifest['stats']['documents']} 篇典籍。
    扫描全部二维码，按 <code>ARK1:分片:块/总数:BASE64</code> 重组分片，
    再运行 <code>python3 -m ark restore --keep ...</code> 或 <code>ark.print.restore_from_qr_payloads</code> 验证封印。
  </footer>
</section>""")

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>ARK 纸质方舟 · 创世纪元</title>
<style>
@page {{ size: A4; margin: 12mm; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #e5e7eb; color: #111827;
  font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; }}
.page {{ width: 210mm; min-height: 297mm; margin: 12px auto; padding: 12mm;
  background: #fff; display: flex; flex-direction: column; }}
header {{ display: flex; justify-content: space-between; align-items: flex-start;
  border-bottom: 2px solid #111827; padding-bottom: 8px; font-size: 13px; }}
header span {{ color: #6b7280; font-size: 11px; }}
.seal {{ text-align: right; font-size: 10px; color: #6b7280; }}
.seal code {{ font-size: 9px; color: #111827; word-break: break-all; }}
.banner {{ margin: 10px 0; padding: 8px 10px; background: #f3f4f6;
  border-left: 4px solid #111827; font-size: 11px; }}
.grid {{ flex: 1; display: grid; grid-template-columns: 1fr 1fr;
  gap: 14px; align-content: start; }}
.cell {{ text-align: center; border: 1px solid #d1d5db; padding: 8px; border-radius: 4px; }}
.cell svg {{ width: 100%; height: auto; max-width: 78mm; }}
.cap {{ font-family: monospace; font-size: 10px; color: #4b5563; margin-top: 4px; }}
footer {{ border-top: 1px solid #d1d5db; padding-top: 8px; font-size: 9px;
  color: #4b5563; line-height: 1.6; }}
footer code {{ background: #f3f4f6; padding: 1px 3px; }}
@media print {{
  body {{ background: #fff; }}
  .page {{ margin: 0; page-break-after: always; min-height: 273mm; }}
  .page:last-child {{ page-break-after: auto; }}
}}
</style>
</head>
<body>
{''.join(pages)}
</body>
</html>"""
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")
    return {
        "output": str(out.resolve()),
        "pages": len(pages),
        "qr_codes": total_qr,
        "max_qr_version": max_version,
        "ec": ec,
        "threshold": f"{manifest['shards']['data_shards']}/{manifest['shards']['total_shards']}",
    }
