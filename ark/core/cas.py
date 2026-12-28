"""Content-addressed store and Merkle DAG.

Objects are immutable, addressed by BLAKE2b digest, and linked by CID.
Renaming a file changes nothing; altering a single byte changes its identity.
"""

from __future__ import annotations

import base64
import shutil
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Iterator

from ark.core.hashing import CID_PREFIX, canonical_json, cid, hash_bytes


class NodeKind(str, Enum):
    BLOB = "blob"
    TREE = "tree"
    COMMIT = "commit"


@dataclass(frozen=True)
class Link:
    name: str
    target: str

    def to_dict(self) -> dict:
        return {"name": self.name, "target": self.target}

    @classmethod
    def from_dict(cls, data: dict) -> Link:
        return cls(name=data["name"], target=data["target"])


@dataclass(frozen=True)
class DagNode:
    kind: NodeKind
    payload: bytes = b""
    links: tuple[Link, ...] = field(default_factory=tuple)
    meta: dict = field(default_factory=dict)

    def encode(self) -> bytes:
        return canonical_json({
            "v": 1,
            "kind": self.kind.value,
            "payload": base64.b64encode(self.payload).decode("ascii"),
            "links": [link.to_dict() for link in self.links],
            "meta": self.meta,
        })

    @property
    def digest(self) -> bytes:
        return hash_bytes(self.encode())

    @property
    def cid(self) -> str:
        return CID_PREFIX + self.digest.hex()

    @classmethod
    def decode(cls, raw: bytes, expected_cid: str | None = None) -> DagNode:
        if expected_cid is not None and CID_PREFIX + hash_bytes(raw).hex() != expected_cid:
            raise ValueError(f"DAG node integrity failure: {expected_cid}")
        import json

        obj = json.loads(raw.decode("utf-8"))
        if obj.get("v") != 1:
            raise ValueError("Unsupported DAG node version")
        return cls(
            kind=NodeKind(obj["kind"]),
            payload=base64.b64decode(obj["payload"]),
            links=tuple(Link.from_dict(link) for link in obj.get("links", [])),
            meta=obj.get("meta", {}),
        )


class ContentAddressableStore:
    """A filesystem-backed, immutable object store."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.objects = self.root / "objects"
        self.objects.mkdir(parents=True, exist_ok=True)

    def _path(self, identifier: str) -> Path:
        if not identifier.startswith(CID_PREFIX):
            raise ValueError(f"Invalid CID: {identifier!r}")
        hexpart = identifier[len(CID_PREFIX):]
        if len(hexpart) != 64 or any(c not in "0123456789abcdef" for c in hexpart):
            raise ValueError(f"Malformed CID digest: {identifier!r}")
        return self.objects / hexpart[:2] / hexpart[2:]

    def has(self, identifier: str) -> bool:
        return self._path(identifier).exists()

    def put_node(self, node: DagNode) -> DagNode:
        path = self._path(node.cid)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = node.encode()
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(raw)
            tmp.replace(path)  # atomic on POSIX
        return node

    def put_blob(self, data: bytes, meta: dict | None = None) -> DagNode:
        return self.put_node(DagNode(kind=NodeKind.BLOB, payload=data, meta=meta or {}))

    def put_tree(self, entries: dict[str, str], meta: dict | None = None) -> DagNode:
        links = tuple(
            sorted((Link(name=name, target=target) for name, target in entries.items()),
                   key=lambda link: link.name)
        )
        return self.put_node(DagNode(kind=NodeKind.TREE, links=links, meta=meta or {}))

    def put_commit(self, tree_cid: str, parents: list[str], meta: dict) -> DagNode:
        links = [Link(name="tree", target=tree_cid)]
        links.extend(Link(name=f"parent:{i}", target=p) for i, p in enumerate(parents))
        return self.put_node(DagNode(kind=NodeKind.COMMIT, links=tuple(links), meta=meta))

    def get(self, identifier: str) -> DagNode:
        path = self._path(identifier)
        if not path.exists():
            raise KeyError(f"Object not found: {identifier}")
        return DagNode.decode(path.read_bytes(), expected_cid=identifier)

    def delete(self, identifier: str) -> None:
        path = self._path(identifier)
        if path.exists():
            path.unlink()

    def reachable(self, root: str) -> set[str]:
        """Iteratively collect every CID reachable from *root*."""
        seen: set[str] = set()
        stack = [root]
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            node = self.get(current)
            for link in node.links:
                if link.target not in seen:
                    stack.append(link.target)
        return seen

    def all_cids(self) -> Iterator[str]:
        for shard in sorted(self.objects.iterdir()):
            if shard.is_dir():
                for item in sorted(shard.iterdir()):
                    if item.is_file() and not item.name.endswith(".tmp"):
                        yield CID_PREFIX + shard.name + item.name

    def verify(self) -> list[str]:
        """Return a list of integrity errors (empty means sound)."""
        errors: list[str] = []
        for identifier in self.all_cids():
            try:
                node = self.get(identifier)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{identifier}: {exc}")
                continue
            for link in node.links:
                if not self.has(link.target):
                    errors.append(f"{identifier}: missing link {link.target}")
        return errors

    def gc(self, roots: list[str]) -> int:
        """Remove unreachable objects; return the number deleted."""
        keep: set[str] = set()
        for root in roots:
            keep |= self.reachable(root)
        removed = 0
        for identifier in list(self.all_cids()):
            if identifier not in keep:
                self.delete(identifier)
                removed += 1
        return removed

    def stats(self) -> dict:
        cids = list(self.all_cids())
        total_bytes = sum(self._path(c).stat().st_size for c in cids)
        return {"objects": len(cids), "bytes": total_bytes}


def copy_store(source: ContentAddressableStore, target: ContentAddressableStore,
               root: str | None = None) -> set[str]:
    """Copy all objects (or the subgraph under *root*) between two stores."""
    cids = source.reachable(root) if root else set(source.all_cids())
    for identifier in cids:
        path = source._path(identifier)
        dest = target._path(identifier)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    return cids
