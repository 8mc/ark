"""ARK-SEED/1 — deterministic offline disk images and seed distribution.

A sealed Ark is more than a directory: it must be able to travel on a USB
stick, a library shelf, a LAN peer or a mail-order optical disc without
losing its identity.  This module packs an Ark directory into a single
self-describing, byte-reproducible image and emits:

  * a piece-level integrity certificate (SHA-256 per piece + BLAKE2b CID),
  * a standard BitTorrent v1 metainfo file (BEP 3, zero announce/trackers),
  * a magnet URI whose info-hash is derived from that metainfo,

so that any peer or offline machine can verify individual pieces as they
arrive, and can reject a corrupted copy without trusting the sender.

Nothing here performs network I/O: the image and torrent are inert files
that remain useful decades after any tracker or swarm has disappeared.
"""

from __future__ import annotations

import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from urllib.parse import quote

from ark.core.hashing import CID_PREFIX, MerkleTree, canonical_json, cid, hash_bytes

MAGIC = b"ARKSEED1"
VERSION = 1
HEADER_PREFIX = struct.pack(">8sHI", MAGIC, VERSION, 0)
MIN_PIECE = 4096
MAX_PIECE = 1048576
SKIP_DIRS = {"__pycache__", ".git", ".codebuddy"}
SKIP_NAMES = {".DS_Store"}


class SeedError(ValueError):
    """Raised when an image or certificate violates ARK-SEED/1."""


def sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def sha1(data: bytes) -> bytes:
    return hashlib.sha1(data).digest()


def bencode(obj: object) -> bytes:
    """BEP 3 bencode for int / bytes / str / list / dict (canonical key order)."""
    if isinstance(obj, int):
        return b"i" + str(obj).encode("ascii") + b"e"
    if isinstance(obj, (bytes, bytearray)):
        raw = bytes(obj)
        return str(len(raw)).encode("ascii") + b":" + raw
    if isinstance(obj, str):
        return bencode(obj.encode("utf-8"))
    if isinstance(obj, (list, tuple)):
        return b"l" + b"".join(bencode(item) for item in obj) + b"e"
    if isinstance(obj, dict):
        items = sorted(
            ((k.encode("utf-8") if isinstance(k, str) else bytes(k), v)
             for k, v in obj.items()),
            key=lambda pair: pair[0],
        )
        return b"d" + b"".join(bencode(k) + bencode(v) for k, v in items) + b"e"
    raise TypeError(f"cannot bencode {type(obj).__name__}")


def bdecode(data: bytes, pos: int = 0) -> tuple[object, int]:
    """Decode one bencoded value; returns (value, next_position)."""
    if pos >= len(data):
        raise SeedError("bencode: unexpected end of input")
    ch = data[pos : pos + 1]
    if ch == b"i":
        end = data.find(b"e", pos + 1)
        if end < 0:
            raise SeedError("bencode: unterminated integer")
        raw = data[pos + 1 : end]
        if not raw or raw == b"-0" or (raw.startswith(b"0") and len(raw) > 1):
            raise SeedError("bencode: non-canonical integer")
        try:
            return int(raw.decode("ascii")), end + 1
        except ValueError as exc:
            raise SeedError("bencode: invalid integer") from exc
    if ch in b"0123456789":
        sep = data.find(b":", pos)
        if sep < 0:
            raise SeedError("bencode: missing string length separator")
        length_raw = data[pos:sep]
        if length_raw.startswith(b"0") and len(length_raw) > 1:
            raise SeedError("bencode: non-canonical string length")
        try:
            length = int(length_raw.decode("ascii"))
        except ValueError as exc:
            raise SeedError("bencode: invalid string length") from exc
        start = sep + 1
        end = start + length
        if end > len(data):
            raise SeedError("bencode: truncated string")
        return data[start:end], end
    if ch == b"l":
        pos += 1
        out: list[object] = []
        while pos < len(data) and data[pos : pos + 1] != b"e":
            value, pos = bdecode(data, pos)
            out.append(value)
        if pos >= len(data):
            raise SeedError("bencode: unterminated list")
        return out, pos + 1
    if ch == b"d":
        pos += 1
        out_dict: dict[bytes, object] = {}
        last_key: bytes | None = None
        while pos < len(data) and data[pos : pos + 1] != b"e":
            key, pos = bdecode(data, pos)
            if not isinstance(key, bytes):
                raise SeedError("bencode: dictionary key must be a byte string")
            if last_key is not None and key <= last_key:
                raise SeedError("bencode: dictionary keys not strictly sorted")
            last_key = key
            value, pos = bdecode(data, pos)
            out_dict[key] = value
        if pos >= len(data):
            raise SeedError("bencode: unterminated dictionary")
        return out_dict, pos + 1
    raise SeedError(f"bencode: unexpected token {ch!r}")


def _align_up(value: int, unit: int) -> int:
    return ((value + unit - 1) // unit) * unit


def _safe_relpath(raw: str) -> Path:
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts or "\\" in raw or raw.startswith("/"):
        raise SeedError(f"unsafe path in seed image: {raw!r}")
    return path


def collect_files(root: Path | str,
                  extra: Iterable[tuple[str, Path]] = ()) -> list[tuple[str, bytes]]:
    """Read every portable file of an Ark directory in deterministic order."""
    base = Path(root)
    if not base.is_dir():
        raise SeedError(f"方舟目录不存在：{base}")
    entries: dict[str, bytes] = {}
    for path in sorted(base.rglob("*"), key=lambda p: p.relative_to(base).as_posix()):
        if not path.is_file():
            continue
        rel = path.relative_to(base)
        if any(part in SKIP_DIRS for part in rel.parts) or path.name in SKIP_NAMES:
            continue
        name = rel.as_posix()
        if name.endswith(".pyc"):
            continue
        entries[name] = path.read_bytes()
    for target, source in extra:
        rel_name = str(target).lstrip("/")
        _safe_relpath(rel_name)
        src = Path(source)
        if not src.is_file():
            raise SeedError(f"附加文件不存在：{src}")
        entries[rel_name] = src.read_bytes()
    return sorted(entries.items(), key=lambda pair: pair[0])


def split_pieces(data: bytes, piece_length: int) -> list[bytes]:
    if piece_length < MIN_PIECE or piece_length > MAX_PIECE or (piece_length & (piece_length - 1)):
        raise SeedError("piece_length 必须是 4096 到 1048576 之间的 2 的幂")
    if not data:
        raise SeedError("镜像为空")
    return [data[i : i + piece_length] for i in range(0, len(data), piece_length)]


def torrent_for_image(image: bytes, name: str, piece_length: int) -> tuple[bytes, str]:
    """Build a trackerless BEP 3 metainfo file and its v1 info-hash."""
    pieces = split_pieces(image, piece_length)
    info = {
        "name": name,
        "piece length": piece_length,
        "length": len(image),
        "pieces": b"".join(sha1(piece) for piece in pieces),
    }
    info_hash = sha1(bencode(info)).hex()
    metainfo = bencode({"info": info, "created by": "ARK-SEED/1"})
    return metainfo, info_hash


def magnet_uri(name: str, info_hash: str, seal: str, seed_id: str,
               size: int | None = None) -> str:
    """Compose a trackerless magnet link carrying the Ark's own identity."""
    parts = [f"xt=urn:btih:{info_hash}", f"dn={quote(name, safe='')}",
             f"x.ark={quote(seal, safe='')}", f"x.ark-seed={quote(seed_id, safe='')}"]
    if size is not None:
        parts.append(f"xl={size}")
    return "magnet:?" + "&".join(parts)


@dataclass(frozen=True)
class SeedBundle:
    image: bytes
    torrent: bytes
    certificate: dict
    magnet: str

    @property
    def seed_id(self) -> str:
        return self.certificate["seed_id"]


def build_seed(root: Path | str, *, name: str = "ark-genesis-seed",
               piece_length: int = 16384,
               extra: Iterable[tuple[str, Path]] = ()) -> SeedBundle:
    """Pack an Ark directory into a deterministic ARK-SEED/1 bundle."""
    files = collect_files(root, extra)
    if not files:
        raise SeedError("方舟目录中没有可打包的文件")
    manifest_path = Path(root) / "manifest.json"
    if not manifest_path.is_file():
        raise SeedError("缺少 manifest.json，无法绑定创世封印")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    seal = manifest["genesis_seal"]

    header = {
        "format": "ARK-SEED/1",
        "ark": seal,
        "piece_length": piece_length,
        "files": [
            {"path": rel, "size": len(raw), "cid": cid(raw)}
            for rel, raw in files
        ],
    }
    header_json = canonical_json(header)
    prefix_len = len(HEADER_PREFIX) + len(header_json)
    data_offset = _align_up(prefix_len, piece_length)
    header_pad = data_offset - prefix_len
    payload = b"".join(raw for _, raw in files)
    image = (struct.pack(">8sHI", MAGIC, VERSION, len(header_json))
             + header_json + b"\x00" * header_pad + payload)
    image = image + b"\x00" * ((-len(image)) % piece_length)

    pieces = split_pieces(image, piece_length)
    piece_hashes = [sha256(p).hex() for p in pieces]
    piece_root = MerkleTree([bytes.fromhex(h) for h in piece_hashes]).root_cid
    file_tree_root = MerkleTree.from_items(
        canonical_json({"path": rel, "size": len(raw), "cid": cid(raw)})
        for rel, raw in files
    ).root_cid
    torrent, info_hash = torrent_for_image(image, name, piece_length)

    core = {
        "format": "ARK-SEED/1",
        "name": name,
        "ark": seal,
        "root_cid": manifest["root_cid"],
        "payload_digest": manifest["payload_digest"],
        "corpus_seal": (json.loads((Path(root) / "translations" / "catalog.json")
                                   .read_text(encoding="utf-8"))["corpus_seal"]
                        if (Path(root) / "translations" / "catalog.json").is_file()
                        else None),
        "image": {
            "size": len(image),
            "cid": cid(image),
            "header_cid": cid(header_json),
            "data_offset": data_offset,
            "file_count": len(files),
            "file_tree_root": file_tree_root,
            "files": header["files"],
        },
        "pieces": {
            "length": piece_length,
            "count": len(pieces),
            "sha256": piece_hashes,
            "merkle_root": piece_root,
        },
        "torrent": {
            "info_hash": info_hash,
            "piece_length": piece_length,
            "torrent_cid": cid(torrent),
        },
    }
    seed_id = CID_PREFIX + hash_bytes(canonical_json(core)).hex()
    certificate = dict(core, seed_id=seed_id)
    return SeedBundle(
        image=image,
        torrent=torrent,
        certificate=certificate,
        magnet=magnet_uri(name, info_hash, seal, seed_id, len(image)),
    )


def verify_certificate(certificate: dict) -> list[str]:
    """Check the certificate's own self-binding and structural invariants."""
    errors: list[str] = []
    if certificate.get("format") != "ARK-SEED/1":
        errors.append("Unsupported seed certificate format")
        return errors
    core = {k: v for k, v in certificate.items() if k != "seed_id"}
    expected = CID_PREFIX + hash_bytes(canonical_json(core)).hex()
    if certificate.get("seed_id") != expected:
        errors.append("seed_id does not match certificate core")
    pieces = certificate.get("pieces", {})
    image = certificate.get("image", {})
    piece_length = pieces.get("length")
    try:
        if (not isinstance(piece_length, int) or piece_length < MIN_PIECE
                or piece_length > MAX_PIECE or (piece_length & (piece_length - 1))):
            raise SeedError("invalid piece length")
    except SeedError as exc:
        errors.append(str(exc))
    else:
        if image.get("data_offset") != _align_up(
                len(HEADER_PREFIX) + len(canonical_json({
                    "format": "ARK-SEED/1",
                    "ark": certificate.get("ark"),
                    "piece_length": piece_length,
                    "files": image.get("files", []),
                })), piece_length):
            errors.append("data_offset is not aligned to piece_length")
        if pieces.get("count") != len(pieces.get("sha256", [])):
            errors.append("piece count does not match hash list")
        if pieces.get("sha256") and MerkleTree(
                [bytes.fromhex(h) for h in pieces["sha256"]]
        ).root_cid != pieces.get("merkle_root"):
            errors.append("piece Merkle root mismatch")
    return errors


def parse_header(image: bytes) -> dict:
    """Parse and sanity-check the ARK-SEED/1 image header."""
    if len(image) < len(HEADER_PREFIX):
        raise SeedError("镜像过短，缺少文件头")
    magic, version, header_len = struct.unpack(">8sHI", image[: len(HEADER_PREFIX)])
    if magic != MAGIC or version != VERSION:
        raise SeedError("不是 ARK-SEED/1 镜像或版本不受支持")
    end = len(HEADER_PREFIX) + header_len
    if end > len(image):
        raise SeedError("文件头长度超出镜像范围")
    try:
        header = json.loads(image[len(HEADER_PREFIX) : end].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SeedError("文件头 JSON 损坏") from exc
    if header.get("format") != "ARK-SEED/1":
        raise SeedError("文件头格式标记不符")
    piece_length = header.get("piece_length")
    if (not isinstance(piece_length, int) or piece_length < MIN_PIECE
            or piece_length > MAX_PIECE or (piece_length & (piece_length - 1))):
        raise SeedError("文件头中的 piece_length 无效")
    data_offset = _align_up(end, piece_length)
    if data_offset > len(image):
        raise SeedError("数据区起点超出镜像范围")
    if any(image[end:data_offset]):
        raise SeedError("文件头填充区必须为全零")
    return {"header": header, "header_bytes": image[len(HEADER_PREFIX) : end],
            "header_end": end, "data_offset": data_offset}


def verify_piece(data: bytes, index: int, certificate: dict) -> bool:
    """Verify one independently received piece against the certificate."""
    pieces = certificate.get("pieces", {})
    length = pieces.get("length")
    hashes = pieces.get("sha256", [])
    if not isinstance(index, int) or index < 0 or index >= len(hashes):
        return False
    if not isinstance(length, int) or len(data) != length:
        return False
    expected = hashes[index]
    return isinstance(expected, str) and sha256(data).hex() == expected


def verify_image(image: bytes, certificate: dict, *,
                 check_torrent: bool = True) -> dict:
    """Verify the whole image: header, pieces, files, CID and torrent link."""
    errors = verify_certificate(certificate)
    checks: dict[str, bool] = {
        "certificate": not errors,
        "header": False,
        "image_cid": False,
        "pieces": False,
        "files": False,
        "torrent": False,
    }
    bad_pieces: list[int] = []
    if errors:
        return {"ok": False, "checks": checks, "errors": errors, "bad_pieces": bad_pieces}

    try:
        parsed = parse_header(image)
    except SeedError as exc:
        errors.append(str(exc))
        return {"ok": False, "checks": checks, "errors": errors, "bad_pieces": bad_pieces}

    header = parsed["header"]
    meta = certificate["image"]
    piece_meta = certificate["pieces"]
    checks["header"] = (
        cid(parsed["header_bytes"]) == meta["header_cid"]
        and header == {
            "format": "ARK-SEED/1",
            "ark": certificate["ark"],
            "piece_length": piece_meta["length"],
            "files": meta["files"],
        }
        and parsed["data_offset"] == meta["data_offset"]
    )
    if not checks["header"]:
        errors.append("Image header does not match certificate")

    checks["image_cid"] = (
        len(image) == meta["size"] and cid(image) == meta["cid"]
    )
    if not checks["image_cid"]:
        errors.append("Image size or BLAKE2b CID mismatch")

    pieces = split_pieces(image, piece_meta["length"])
    expected_hashes = piece_meta["sha256"]
    checks["pieces"] = len(pieces) == piece_meta["count"] == len(expected_hashes)
    if not checks["pieces"]:
        errors.append("Piece count mismatch")
    for index, piece in enumerate(pieces):
        if index >= len(expected_hashes) or not verify_piece(piece, index, certificate):
            bad_pieces.append(index)
    if bad_pieces:
        checks["pieces"] = False
        errors.append(f"Corrupt pieces: {bad_pieces[:16]}")

    offset = parsed["data_offset"]
    files_ok = True
    for rec in meta["files"]:
        try:
            _safe_relpath(rec["path"])
        except SeedError as exc:
            files_ok = False
            errors.append(str(exc))
            continue
        size = rec["size"]
        raw = image[offset : offset + size]
        if len(raw) != size or cid(raw) != rec["cid"]:
            files_ok = False
            errors.append(f"File content mismatch: {rec['path']}")
        offset += size
    tail = image[offset:]
    checks["files"] = (files_ok and len(tail) < piece_meta["length"]
                       and not any(tail))
    if not checks["files"]:
        errors.append("Trailing bytes after last file are not zero padding")

    if check_torrent:
        metainfo, info_hash = torrent_for_image(
            image, certificate["name"], piece_meta["length"]
        )
        checks["torrent"] = (
            info_hash == certificate["torrent"]["info_hash"]
            and cid(metainfo) == certificate["torrent"]["torrent_cid"]
            and bdecode(metainfo)[1] == len(metainfo)
        )
        if not checks["torrent"]:
            errors.append("BitTorrent info-hash or metainfo mismatch")
    else:
        checks["torrent"] = True

    return {
        "ok": not errors and all(checks.values()),
        "checks": checks,
        "errors": errors,
        "bad_pieces": bad_pieces,
        "seed_id": certificate["seed_id"],
        "magnet": magnet_uri(
            certificate["name"],
            certificate["torrent"]["info_hash"],
            certificate["ark"],
            certificate["seed_id"],
            len(image),
        ),
    }


def extract_image(image: bytes, destination: Path | str, *,
                  certificate: dict | None = None) -> list[str]:
    """Extract an ARK-SEED/1 image into *destination*, verifying every file."""
    parsed = parse_header(image)
    if certificate is None:
        report = {
            "header": parsed["header"],
            "image": {"files": parsed["header"]["files"],
                      "data_offset": parsed["data_offset"]},
        }
    else:
        report = verify_image(image, certificate)
        if not report["ok"]:
            raise SeedError("镜像未通过校验，拒绝解包：" + "; ".join(report["errors"]))
        report = certificate

    dest = Path(destination)
    dest.mkdir(parents=True, exist_ok=True)
    offset = report["image"]["data_offset"]
    written: list[str] = []
    for rec in report["image"]["files"]:
        rel = _safe_relpath(rec["path"])
        size = rec["size"]
        raw = image[offset : offset + size]
        if len(raw) != size or cid(raw) != rec["cid"]:
            raise SeedError(f"文件内容与 CID 不符：{rec['path']}")
        offset += size
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        written.append(rel.as_posix())
    return written


def seed_notice(certificate: dict) -> str:
    """A human-readable, printable seed catalogue notice for libraries."""
    return "\n".join([
        "ARK-SEED/1 · 离线种子分发声明",
        f"  方舟封印  : {certificate['ark']}",
        f"  种子标识  : {certificate['seed_id']}",
        f"  镜像 CID   : {certificate['image']['cid']} ({certificate['image']['size']} bytes)",
        f"  校验块     : {certificate['pieces']['length']} bytes × {certificate['pieces']['count']}"
        f" · 根 {certificate['pieces']['merkle_root']}",
        f"  BitTorrent : btih:{certificate['torrent']['info_hash']}（无 tracker，纯离线）",
        "  校验命令   : python3 -m ark seed verify <image> --cert <seed.json>",
        "  独立验证   : python3 -m ark verify <解包目录>",
    ])
