"""Systematic Cauchy Reed-Solomon erasure coding over GF(2^8).

An ARK volume can be shattered into ``total`` shards; *any* ``data_shards``
of them suffice to reconstitute the exact original bytes. The generator
matrix is [I_k ; Cauchy], which is MDS: every k x k submatrix is invertible.

Primitive polynomial: x^8 + x^4 + x^3 + x^2 + 1 (0x11D).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from ark.core.hashing import hash_bytes

PRIMITIVE = 0x11D
EXP = [0] * 512
LOG = [0] * 256
_x = 1
for _i in range(255):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= PRIMITIVE
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return EXP[LOG[a] + LOG[b]]


def gf_inv(a: int) -> int:
    if a == 0:
        raise ZeroDivisionError("0 has no inverse in GF(2^8)")
    return EXP[255 - LOG[a]]


def gf_div(a: int, b: int) -> int:
    return 0 if a == 0 else gf_mul(a, gf_inv(b))


def _invert_matrix(matrix: list[list[int]]) -> list[list[int]]:
    n = len(matrix)
    aug = [row[:] + [int(i == j) for j in range(n)] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = next((r for r in range(col, n) if aug[r][col] != 0), None)
        if pivot is None:
            raise ValueError("Singular submatrix: insufficient or corrupt shards")
        aug[col], aug[pivot] = aug[pivot], aug[col]
        factor = gf_inv(aug[col][col])
        aug[col] = [gf_mul(v, factor) for v in aug[col]]
        for r in range(n):
            if r != col and aug[r][col] != 0:
                f = aug[r][col]
                aug[r] = [aug[r][c] ^ gf_mul(f, aug[col][c]) for c in range(2 * n)]
    return [row[n:] for row in aug]


def _generator_row(index: int, k: int) -> list[int]:
    """Row *index* of the systematic generator matrix G (n x k)."""
    if index < k:
        return [int(j == index) for j in range(k)]
    t = index - k
    # Cauchy entry: 1 / (x_t XOR y_j), with x_t = k + t, y_j = j
    return [gf_inv((k + t) ^ j) for j in range(k)]


class ReedSolomon:
    """Encode and restore byte streams with configurable redundancy."""

    def __init__(self, data_shards: int, total_shards: int) -> None:
        if not (1 <= data_shards <= total_shards <= 254):
            raise ValueError("Require 1 <= data_shards <= total_shards <= 254")
        self.k = data_shards
        self.n = total_shards
        self.m = total_shards - data_shards
        self._matrix = [_generator_row(i, self.k) for i in range(self.n)]

    def split(self, payload: bytes) -> list[bytes]:
        """Split *payload* into ``n`` equal-length shards."""
        chunk = (len(payload) + self.k - 1) // self.k or 1
        blocks = [payload[i * chunk:(i + 1) * chunk].ljust(chunk, b"\x00")
                  for i in range(self.k)]
        shards: list[bytes] = []
        for row in self._matrix:
            out = bytearray(chunk)
            for j, coeff in enumerate(row):
                if coeff == 0:
                    continue
                block = blocks[j]
                for pos in range(chunk):
                    out[pos] ^= gf_mul(coeff, block[pos])
            shards.append(bytes(out))
        return shards

    def join(self, shards: dict[int, bytes], original_size: int) -> bytes:
        """Reconstruct the original payload from any ``k`` distinct shards."""
        if len(shards) < self.k:
            raise ValueError(f"Need at least {self.k} shards, got {len(shards)}")
        indices = sorted(shards.keys())
        if any(not (0 <= i < self.n) for i in indices):
            raise ValueError("Shard index out of range")
        subset = indices[:self.k]
        lengths = {len(shards[i]) for i in subset}
        if len(lengths) != 1:
            raise ValueError("Shard sizes differ")
        chunk = lengths.pop()
        submatrix = [self._matrix[i] for i in subset]
        inverse = _invert_matrix(submatrix)
        codewords = [shards[i] for i in subset]
        blocks = [bytearray(chunk) for _ in range(self.k)]
        for j in range(self.k):
            inv_row = inverse[j]
            out = blocks[j]
            for r in range(self.k):
                coeff = inv_row[r]
                if coeff == 0:
                    continue
                cw = codewords[r]
                for pos in range(chunk):
                    out[pos] ^= gf_mul(coeff, cw[pos])
        return b"".join(blocks)[:original_size]


HEADER = struct.Struct(">IHHI32s")


@dataclass(frozen=True)
class Shard:
    """A self-describing, independently verifiable ARK shard."""

    index: int
    total: int
    data_shards: int
    original_size: int
    payload_digest: bytes
    payload: bytes

    def encode(self) -> bytes:
        return HEADER.pack(
            self.index, self.total, self.data_shards,
            self.original_size, self.payload_digest,
        ) + self.payload

    @classmethod
    def decode(cls, raw: bytes) -> Shard:
        if len(raw) < HEADER.size:
            raise ValueError("Truncated shard")
        index, total, k, size, digest = HEADER.unpack_from(raw)
        return cls(
            index=index, total=total, data_shards=k,
            original_size=size, payload_digest=digest,
            payload=raw[HEADER.size:],
        )

    def to_dict(self) -> dict:
        import base64

        return {
            "index": self.index,
            "total": self.total,
            "data_shards": self.data_shards,
            "original_size": self.original_size,
            "digest": self.payload_digest.hex(),
            "payload": base64.b64encode(self.encode()).decode("ascii"),
        }


@dataclass
class ShardSet:
    """A collection of shards belonging to one sealed ARK volume."""

    shards: dict[int, Shard]

    @classmethod
    def from_payload(cls, payload: bytes, data_shards: int, total_shards: int) -> ShardSet:
        codec = ReedSolomon(data_shards, total_shards)
        digest = hash_bytes(payload)
        pieces = codec.split(payload)
        return cls({
            i: Shard(i, total_shards, data_shards, len(payload), digest, piece)
            for i, piece in enumerate(pieces)
        })

    def subset(self, indices: list[int]) -> ShardSet:
        return ShardSet({i: self.shards[i] for i in indices})

    def restore(self) -> bytes:
        if not self.shards:
            raise ValueError("No shards available")
        specs = {(s.total, s.data_shards, s.original_size, s.payload_digest)
                 for s in self.shards.values()}
        if len(specs) != 1:
            raise ValueError("Shards belong to different volumes")
        total, k, size, digest = specs.pop()
        codec = ReedSolomon(k, total)
        recovered = codec.join({i: s.payload for i, s in self.shards.items()}, size)
        if hash_bytes(recovered) != digest:
            raise ValueError("Recovered payload digest mismatch — shards are corrupt")
        return recovered

    def to_dict(self) -> dict:
        return {"shards": [s.to_dict() for s in self.shards.values()]}

    def verify(self) -> bool:
        try:
            self.restore()
            return True
        except (ValueError, KeyError):
            return False
