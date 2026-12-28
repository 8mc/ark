"""Pure-Python Ed25519 (RFC 8032) and threshold witness attestations.

Content hashes prove that an archive has not changed. Witnesses add a second,
independent claim: that the seal existed at a particular point in time and was
seen by other parties. ARK's availability never depends on them surviving.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from ark.core.hashing import CID_PREFIX, canonical_json

# Ed25519 field and group constants
P = 2 ** 255 - 19
D = (-121665 * pow(121666, P - 2, P)) % P
L = 2 ** 252 + 27742317777372353535851937790883648493
I = pow(2, (P - 1) // 4, P)  # sqrt(-1) mod p


def _recover_x(y: int, sign: int) -> int:
    if y >= P:
        raise ValueError("y coordinate out of field")
    xx = (y * y - 1) * pow(D * y * y + 1, P - 2, P) % P
    x = pow(xx, (P + 3) // 8, P)
    if (x * x - xx) % P != 0:
        x = (x * I) % P
    if (x * x - xx) % P != 0:
        raise ValueError("point is not on the curve")
    if (x & 1) != sign:
        x = P - x
    return x


BASE_Y = (4 * pow(5, P - 2, P)) % P
BASE_X = _recover_x(BASE_Y, 0)  # RFC 8032 basepoint has even x
BASE = (BASE_X, BASE_Y, 1, BASE_X * BASE_Y % P)
IDENTITY = (0, 1, 1, 0)

Point = tuple[int, int, int, int]


def _add(p: Point, q: Point) -> Point:
    """Complete extended-coordinate addition on the twisted Edwards curve a=-1."""
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = (y1 - x1) * (y2 - x2) % P
    b = (y1 + x1) * (y2 + x2) % P
    c = (2 * D * t1 * t2) % P
    d = (2 * z1 * z2) % P
    e = (b - a) % P
    f = (d - c) % P
    g = (d + c) % P
    h = (b + a) % P
    return (e * f % P, g * h % P, f * g % P, e * h % P)


def _mul(point: Point, scalar: int) -> Point:
    result = IDENTITY
    acc = point
    while scalar > 0:
        if scalar & 1:
            result = _add(result, acc)
        acc = _add(acc, acc)
        scalar >>= 1
    return result


def _encode(point: Point) -> bytes:
    x, y, z, _ = point
    zi = pow(z, P - 2, P)
    x = x * zi % P
    y = y * zi % P
    out = bytearray(y.to_bytes(32, "little"))
    out[31] |= (x & 1) << 7
    return bytes(out)


def _decode(raw: bytes) -> Point:
    if len(raw) != 32:
        raise ValueError("compressed point must be 32 bytes")
    sign = raw[31] >> 7
    y = int.from_bytes(raw[:32], "little") & ((1 << 255) - 1)
    x = _recover_x(y, sign)
    return (x, y, 1, x * y % P)


class Ed25519KeyPair:
    """An RFC 8032 Ed25519 signing key derived from a 32-byte seed."""

    def __init__(self, seed: bytes) -> None:
        if len(seed) != 32:
            raise ValueError("Ed25519 seed must be 32 bytes")
        self.seed = seed
        digest = hashlib.sha512(seed).digest()
        # RFC 8032 clamping: clear lowest 3 bits, set bit 254, clear bit 255
        a = int.from_bytes(digest[:32], "little")
        a &= ~(1 << 255)
        a |= 1 << 254
        a &= ~7
        self._a = a
        self._prefix = digest[32:]
        self.public_key = _encode(_mul(BASE, self._a))

    @classmethod
    def generate(cls, entropy: bytes | None = None) -> Ed25519KeyPair:
        seed = entropy if entropy is not None else hashlib.sha512(
            (datetime.now(timezone.utc).isoformat() + "ARK-WITNESS").encode()
        ).digest()[:32]
        return cls(seed[:32] if len(seed) >= 32 else seed.ljust(32, b"\x00"))

    def sign(self, message: bytes) -> bytes:
        r = int.from_bytes(hashlib.sha512(self._prefix + message).digest(), "little") % L
        enc_r = _encode(_mul(BASE, r))
        k = int.from_bytes(hashlib.sha512(enc_r + self.public_key + message).digest(), "little") % L
        s = (r + k * self._a) % L
        return enc_r + s.to_bytes(32, "little")


def verify_signature(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """Verify an Ed25519 signature; never raises on malformed input."""
    try:
        if len(public_key) != 32 or len(signature) != 64:
            return False
        s = int.from_bytes(signature[32:], "little")
        if s >= L:
            return False
        a_point = _decode(public_key)
        r_point = _decode(signature[:32])
        k = int.from_bytes(hashlib.sha512(signature[:32] + public_key + message).digest(), "little") % L
        lhs = _mul(BASE, s)
        rhs = _add(r_point, _mul(a_point, k))
        # Compare projective points via cross-multiplication
        x1, y1, z1, _ = lhs
        x2, y2, z2, _ = rhs
        return (x1 * z2 - x2 * z1) % P == 0 and (y1 * z2 - y2 * z1) % P == 0
    except (ValueError, ZeroDivisionError):
        return False


@dataclass(frozen=True)
class WitnessSignature:
    signer: str
    public_key: str
    signature: str
    signed_at: str

    def verify(self, message: bytes) -> bool:
        try:
            return verify_signature(
                bytes.fromhex(self.public_key), message, bytes.fromhex(self.signature)
            )
        except ValueError:
            return False

    def to_dict(self) -> dict:
        return {
            "signer": self.signer, "public_key": self.public_key,
            "signature": self.signature, "signed_at": self.signed_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> WitnessSignature:
        return cls(
            signer=data["signer"], public_key=data["public_key"],
            signature=data["signature"], signed_at=data["signed_at"],
        )


@dataclass
class WitnessStatement:
    """A threshold-signed attestation binding a seal to a set of witnesses."""

    subject: str
    seal: str
    epoch_hash: str
    threshold: int
    witnesses: dict[str, str] = field(default_factory=dict)  # name -> pubkey hex
    signatures: list[WitnessSignature] = field(default_factory=list)
    note: str = ""

    def body(self) -> bytes:
        return canonical_json({
            "subject": self.subject,
            "seal": self.seal,
            "epoch_hash": self.epoch_hash,
            "threshold": self.threshold,
            "witnesses": self.witnesses,
            "note": self.note,
        })

    def add_signature(self, keypair: Ed25519KeyPair, signer: str,
                      timestamp: str | None = None) -> WitnessSignature:
        pub = keypair.public_key.hex()
        if self.witnesses.get(signer) != pub:
            raise ValueError(f"Unknown or unauthorized witness: {signer}")
        sig = WitnessSignature(
            signer=signer, public_key=pub,
            signature=keypair.sign(self.body()).hex(),
            signed_at=timestamp or datetime.now(timezone.utc).isoformat(),
        )
        self.signatures = [s for s in self.signatures if s.signer != signer]
        self.signatures.append(sig)
        return sig

    def verify(self) -> dict:
        body = self.body()
        issues: list[str] = []
        if not self.seal.startswith(CID_PREFIX):
            issues.append("Invalid seal format")
        if self.threshold < 1 or self.threshold > len(self.witnesses):
            issues.append("Invalid threshold")
        valid: set[str] = set()
        seen: set[str] = set()
        for sig in self.signatures:
            if sig.signer in seen:
                issues.append(f"Duplicate signature from {sig.signer}")
                continue
            seen.add(sig.signer)
            if self.witnesses.get(sig.signer) != sig.public_key:
                issues.append(f"Unauthorized witness: {sig.signer}")
            elif not sig.verify(body):
                issues.append(f"Invalid signature from {sig.signer}")
            else:
                valid.add(sig.signer)
        if len(valid) < self.threshold:
            issues.append(f"Threshold not met: {len(valid)}/{self.threshold}")
        return {
            "ok": not issues,
            "valid_signers": sorted(valid),
            "threshold": self.threshold,
            "issues": issues,
        }

    def to_dict(self) -> dict:
        return {
            "subject": self.subject, "seal": self.seal,
            "epoch_hash": self.epoch_hash, "threshold": self.threshold,
            "witnesses": self.witnesses,
            "signatures": [s.to_dict() for s in self.signatures],
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: dict) -> WitnessStatement:
        return cls(
            subject=data["subject"], seal=data["seal"],
            epoch_hash=data["epoch_hash"], threshold=int(data["threshold"]),
            witnesses=data.get("witnesses", {}),
            signatures=[WitnessSignature.from_dict(s) for s in data.get("signatures", [])],
            note=data.get("note", ""),
        )

    def save(self, path: Path | str) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @classmethod
    def load(cls, path: Path | str) -> WitnessStatement:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def threshold_verify(statement: WitnessStatement, required: int | None = None) -> bool:
    """Convenience wrapper for checking a witness statement's quorum."""
    report = statement.verify()
    if required is not None and report["threshold"] != required:
        return False
    return report["ok"]
