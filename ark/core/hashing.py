"""BLAKE2b content identifiers, Merkle trees and inclusion proofs.

Every byte ever sealed into an ARK is addressed by its own cryptographic
digest. Nothing is named by location; everything is named by what it *is*.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Iterable, Sequence

CID_PREFIX = "ark1:"
DIGEST_SIZE = 32
EMPTY_ROOT = b"\x00" * DIGEST_SIZE


def hash_bytes(data: bytes) -> bytes:
    """Return the 256-bit BLAKE2b digest of *data*."""
    return hashlib.blake2b(data, digest_size=DIGEST_SIZE).digest()


def canonical_json(obj: object) -> bytes:
    """Deterministic UTF-8 JSON encoding used for all hashed structures."""
    return json.dumps(
        obj,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def cid(data: bytes) -> str:
    """Compute the content identifier of *data*."""
    return CID_PREFIX + hash_bytes(data).hex()


def verify_cid(data: bytes, identifier: str) -> bool:
    """Constant-time-safe comparison of a payload against a CID."""
    import hmac

    return hmac.compare_digest(cid(data), identifier)


@dataclass(frozen=True)
class MerkleProof:
    """Proof that a leaf at ``index`` belongs to a tree of ``total`` leaves."""

    leaf: bytes
    index: int
    total: int
    siblings: tuple[tuple[str, bytes], ...]  # ("L"|"R", digest)
    root: bytes

    def to_dict(self) -> dict:
        return {
            "leaf": self.leaf.hex(),
            "index": self.index,
            "total": self.total,
            "siblings": [[side, digest.hex()] for side, digest in self.siblings],
            "root": self.root.hex(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> MerkleProof:
        return cls(
            leaf=bytes.fromhex(data["leaf"]),
            index=int(data["index"]),
            total=int(data["total"]),
            siblings=tuple((s, bytes.fromhex(h)) for s, h in data["siblings"]),
            root=bytes.fromhex(data["root"]),
        )

    def verify(self) -> bool:
        """Recompute the root and confirm it matches the committed root."""
        if self.total <= 0 or not (0 <= self.index < self.total):
            return False
        if len(self.leaf) != DIGEST_SIZE or len(self.root) != DIGEST_SIZE:
            return False
        current = self.leaf
        index = self.index
        width = self.total
        for side, sibling in self.siblings:
            if len(sibling) != DIGEST_SIZE or side not in ("L", "R"):
                return False
            if side == "L":
                current = hash_bytes(sibling + current)
            else:
                current = hash_bytes(current + sibling)
            index //= 2
            width = (width + 1) // 2
        return width == 1 and current == self.root


class MerkleTree:
    """Binary Merkle tree with Bitcoin-style duplicate-last-node balancing."""

    def __init__(self, leaves: Sequence[bytes]) -> None:
        if any(len(leaf) != DIGEST_SIZE for leaf in leaves):
            raise ValueError("Merkle leaves must be 32-byte digests")
        self.leaves = tuple(leaves)
        self.levels: list[list[bytes]] = [list(self.leaves)]
        while len(self.levels[-1]) > 1:
            level = self.levels[-1]
            nxt: list[bytes] = []
            for i in range(0, len(level), 2):
                left = level[i]
                right = level[i + 1] if i + 1 < len(level) else left
                nxt.append(hash_bytes(left + right))
            self.levels.append(nxt)

    @classmethod
    def from_items(cls, items: Iterable[bytes]) -> MerkleTree:
        return cls([hash_bytes(item) for item in items])

    @property
    def root(self) -> bytes:
        return self.levels[-1][0] if self.levels[0] else EMPTY_ROOT

    @property
    def root_cid(self) -> str:
        return CID_PREFIX + self.root.hex()

    def proof(self, index: int) -> MerkleProof:
        if not (0 <= index < len(self.leaves)):
            raise IndexError(f"leaf index {index} out of range")
        siblings: list[tuple[str, bytes]] = []
        pos = index
        for level in self.levels[:-1]:
            if pos % 2 == 0:
                right = level[pos + 1] if pos + 1 < len(level) else level[pos]
                siblings.append(("R", right))
            else:
                siblings.append(("L", level[pos - 1]))
            pos //= 2
        return MerkleProof(
            leaf=self.leaves[index],
            index=index,
            total=len(self.leaves),
            siblings=tuple(siblings),
            root=self.root,
        )

    def verify_proof(self, proof: MerkleProof) -> bool:
        return proof.verify() and proof.root == self.root
