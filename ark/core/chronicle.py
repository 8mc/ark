"""The Chronicle — a tamper-evident chain of sealed epochs.

Each epoch binds its predecessor's digest to the Merkle root of the knowledge
it preserves. Rewriting history breaks every seal that follows.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from ark.core.hashing import CID_PREFIX, MerkleTree, canonical_json, hash_bytes

GENESIS_PREV = "0" * 64


@dataclass(frozen=True)
class ChronicleEntry:
    seq: int
    prev_hash: str
    timestamp: str
    title: str
    root_cid: str
    metadata: dict = field(default_factory=dict)
    witness: str = ""

    def body(self) -> bytes:
        return canonical_json({
            "seq": self.seq,
            "prev_hash": self.prev_hash,
            "timestamp": self.timestamp,
            "title": self.title,
            "root_cid": self.root_cid,
            "metadata": self.metadata,
            "witness": self.witness,
        })

    @property
    def digest(self) -> bytes:
        return hash_bytes(self.body())

    @property
    def hash(self) -> str:
        return self.digest.hex()

    def to_dict(self) -> dict:
        return {
            "seq": self.seq,
            "prev_hash": self.prev_hash,
            "timestamp": self.timestamp,
            "title": self.title,
            "root_cid": self.root_cid,
            "metadata": self.metadata,
            "witness": self.witness,
            "hash": self.hash,
        }

    @classmethod
    def from_dict(cls, data: dict) -> ChronicleEntry:
        return cls(
            seq=int(data["seq"]),
            prev_hash=data["prev_hash"],
            timestamp=data["timestamp"],
            title=data["title"],
            root_cid=data["root_cid"],
            metadata=data.get("metadata", {}),
            witness=data.get("witness", ""),
        )


class Chronicle:
    """Append-only epoch ledger."""

    def __init__(self, entries: list[ChronicleEntry] | None = None) -> None:
        self.entries: list[ChronicleEntry] = list(entries or [])

    def append(self, title: str, root_cid: str, metadata: dict | None = None,
               witness: str = "", timestamp: str | None = None) -> ChronicleEntry:
        if not root_cid.startswith(CID_PREFIX):
            raise ValueError("Chronicle root must be a valid ARK CID")
        ts = timestamp or datetime.now(timezone.utc).isoformat()
        entry = ChronicleEntry(
            seq=len(self.entries),
            prev_hash=self.tip,
            timestamp=ts,
            title=title,
            root_cid=root_cid,
            metadata=metadata or {},
            witness=witness,
        )
        self.entries.append(entry)
        return entry

    @property
    def tip(self) -> str:
        return self.entries[-1].hash if self.entries else GENESIS_PREV

    @property
    def head(self) -> ChronicleEntry | None:
        return self.entries[-1] if self.entries else None

    @property
    def root(self) -> bytes:
        return MerkleTree([e.digest for e in self.entries]).root

    def __iter__(self) -> Iterator[ChronicleEntry]:
        return iter(self.entries)

    def __len__(self) -> int:
        return len(self.entries)

    def verify(self) -> list[str]:
        """Return a list of tampering diagnostics; empty means intact."""
        errors: list[str] = []
        prev = GENESIS_PREV
        for i, entry in enumerate(self.entries):
            if entry.seq != i:
                errors.append(f"epoch {i}: sequence mismatch ({entry.seq})")
            if entry.prev_hash != prev:
                errors.append(f"epoch {i}: broken chain link")
            if entry.hash != entry.digest.hex():
                errors.append(f"epoch {i}: digest mismatch")
            if not entry.root_cid.startswith(CID_PREFIX):
                errors.append(f"epoch {i}: malformed root CID")
            prev = entry.hash
        return errors

    def to_dict(self) -> dict:
        return {"epochs": [e.to_dict() for e in self.entries]}

    @classmethod
    def from_dict(cls, data: dict) -> Chronicle:
        return cls([ChronicleEntry.from_dict(e) for e in data.get("epochs", [])])

    def save(self, path: Path | str) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @classmethod
    def load(cls, path: Path | str) -> Chronicle:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
