"""ArkBuilder / ArkReader — seal knowledge into a self-verifying volume.

An ARK volume is simultaneously:
  * a content-addressed Merkle DAG of every document,
  * a chronological, tamper-evident epoch chain,
  * a searchable offline index,
  * and an erasure-coded set of recoverable shards.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from ark import __version__, GENESIS_EPOCH
from ark.core.cas import ContentAddressableStore, DagNode, NodeKind, copy_store
from ark.core.chronicle import Chronicle
from ark.core.erasure import Shard, ShardSet
from ark.core.graph import KnowledgeGraph
from ark.core.hashing import CID_PREFIX, MerkleProof, MerkleTree, canonical_json, hash_bytes
from ark.core.index import Document, SearchIndex


@dataclass
class ArkVolume:
    """The logical knowledge content to be sealed."""

    name: str = "GENESIS"
    description: str = "人类知识永续方舟 · 创世纪元"
    documents: list[Document] = field(default_factory=list)
    graph: KnowledgeGraph = field(default_factory=KnowledgeGraph)
    chronicle: Chronicle = field(default_factory=Chronicle)
    witness: str = "ARK/PROMETHEUS"
    fixed_timestamp: str | None = None

    def payload(self) -> bytes:
        return canonical_json({
            "name": self.name,
            "description": self.description,
            "documents": [d.to_dict() for d in self.documents],
            "graph": self.graph.to_dict(),
        })


class ArkBuilder:
    """Compile an ArkVolume into a portable ARK directory."""

    def __init__(self, data_shards: int = 10, total_shards: int = 16) -> None:
        self.k = data_shards
        self.n = total_shards

    def build(self, volume: ArkVolume, output: Path | str,
              timestamp: str | None = None) -> dict:
        out = Path(output)
        out.mkdir(parents=True, exist_ok=True)
        store = ContentAddressableStore(out / "objects")
        payload = volume.payload()
        payload_digest = hash_bytes(payload)
        ts = timestamp or volume.fixed_timestamp or datetime.now(timezone.utc).isoformat()

        # 1. Seal every document into the CAS and build a Merkle tree over them.
        doc_nodes: list[DagNode] = []
        for doc in volume.documents:
            raw = canonical_json(doc.to_dict())
            doc_nodes.append(store.put_blob(raw, meta={"id": doc.id, "title": doc.title}))
        tree_node = store.put_tree({doc.id: node.cid for doc, node in zip(volume.documents, doc_nodes)})
        graph_node = store.put_blob(canonical_json(volume.graph.to_dict()),
                                    meta={"kind": "knowledge-graph"})
        commit_node = store.put_commit(
            tree_node.cid,
            parents=[volume.chronicle.head.root_cid] if volume.chronicle.head else [],
            meta={
                "name": volume.name,
                "description": volume.description,
                "payload_digest": payload_digest.hex(),
                "documents": len(volume.documents),
                "entities": len(volume.graph.entities),
                "edges": len(volume.graph.edges),
                "sealed_at": ts,
            },
        )

        leaves = [bytes.fromhex(n.digest.hex()) for n in doc_nodes]
        merkle = MerkleTree(leaves)
        proofs = [merkle.proof(i).to_dict() for i in range(len(leaves))]

        # 2. Append this epoch to the Chronicle.
        chronicle = Chronicle(list(volume.chronicle.entries))
        chronicle.append(
            title=f"{volume.name} :: GENESIS" if len(chronicle) == 0 else f"{volume.name} :: EPOCH {len(chronicle)}",
            root_cid=commit_node.cid,
            metadata={
                "documents": len(volume.documents),
                "entities": len(volume.graph.entities),
                "edges": len(volume.graph.edges),
                "payload_digest": payload_digest.hex(),
                "genesis_epoch": GENESIS_EPOCH,
            },
            witness=volume.witness,
            timestamp=ts,
        )
        chronicle.save(out / "chronicle.json")

        # 3. Shatter the payload into MDS shards.
        shard_set = ShardSet.from_payload(payload, self.k, self.n)
        shard_dir = out / "shards"
        shard_dir.mkdir(exist_ok=True)
        for index, shard in shard_set.shards.items():
            (shard_dir / f"shard-{index:02d}.ark").write_bytes(shard.encode())

        # 4. Offline search index.
        SearchIndex(volume.documents).save(out / "index.json")

        # 5. The Genesis Seal binds the payload, the DAG root and the Chronicle tip.
        seal_input = canonical_json({
            "name": volume.name,
            "description": volume.description,
            "payload_digest": payload_digest.hex(),
            "root_cid": commit_node.cid,
            "chronicle_tip": chronicle.tip,
            "merkle_root": merkle.root.hex(),
        })
        seal = CID_PREFIX + hash_bytes(seal_input).hex()

        manifest = {
            "format": "ARK/1",
            "version": __version__,
            "name": volume.name,
            "description": volume.description,
            "genesis_epoch": GENESIS_EPOCH,
            "genesis_seal": seal,
            "root_cid": commit_node.cid,
            "payload_digest": payload_digest.hex(),
            "merkle_root": merkle.root.hex(),
            "merkle_leaves": [leaf.hex() for leaf in leaves],
            "merkle_proofs": proofs,
            "chronicle_tip": chronicle.tip,
            "shards": {
                "data_shards": self.k,
                "total_shards": self.n,
                "original_size": len(payload),
                "digest": payload_digest.hex(),
                "files": [f"shards/shard-{i:02d}.ark" for i in range(self.n)],
            },
            "stats": {
                "documents": len(volume.documents),
                "entities": len(volume.graph.entities),
                "edges": len(volume.graph.edges),
                "cas": store.stats(),
            },
        }
        (out / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return manifest


class ArkReader:
    """Open, inspect, search and verify an ARK volume."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        self.store = ContentAddressableStore(self.root / "objects")
        self.chronicle = Chronicle.load(self.root / "chronicle.json")
        self.index = SearchIndex.load(self.root / "index.json")

    @property
    def seal(self) -> str:
        return self.manifest["genesis_seal"]

    def load_shards(self, keep: Iterable[int] | None = None) -> ShardSet:
        shards: dict[int, Shard] = {}
        for path in sorted((self.root / "shards").glob("shard-*.ark")):
            shard = Shard.decode(path.read_bytes())
            if keep is None or shard.index in set(keep):
                shards[shard.index] = shard
        return ShardSet(shards)

    def restore_payload(self, keep: Iterable[int] | None = None) -> dict:
        """Reconstitute the volume from any k surviving shards."""
        recovered = self.load_shards(keep).restore()
        if hash_bytes(recovered).hex() != self.manifest["payload_digest"]:
            raise ValueError("Restored payload digest does not match the Genesis Seal")
        return json.loads(recovered.decode("utf-8"))

    def verify(self, check_shards: bool = True) -> dict:
        errors: list[str] = []
        checks: dict[str, bool] = {}

        # CAS integrity
        cas_errors = self.store.verify()
        checks["cas_integrity"] = not cas_errors
        errors.extend(cas_errors)
        checks["root_cid_present"] = self.store.has(self.manifest["root_cid"])
        if not checks["root_cid_present"]:
            errors.append("Root commit missing from CAS")
        else:
            commit = self.store.get(self.manifest["root_cid"])
            checks["commit_binding"] = (
                commit.kind == NodeKind.COMMIT
                and commit.meta.get("name") == self.manifest["name"]
                and commit.meta.get("payload_digest") == self.manifest["payload_digest"]
            )
            if not checks["commit_binding"]:
                errors.append("Root commit metadata does not match manifest")

        # Merkle inclusion proofs
        proofs_ok = all(MerkleProof.from_dict(p).verify() for p in self.manifest["merkle_proofs"])
        root_ok = all(
            MerkleProof.from_dict(p).root.hex() == self.manifest["merkle_root"]
            for p in self.manifest["merkle_proofs"]
        )
        checks["merkle_proofs"] = proofs_ok and root_ok
        if not checks["merkle_proofs"]:
            errors.append("Merkle inclusion proof verification failed")

        # Chronicle
        chain_errors = self.chronicle.verify()
        checks["chronicle"] = not chain_errors and (
            self.chronicle.tip == self.manifest["chronicle_tip"]
        )
        errors.extend(chain_errors)
        if self.chronicle.tip != self.manifest["chronicle_tip"]:
            errors.append("Chronicle tip does not match manifest")

        # Seal recomputation
        seal_input = canonical_json({
            "name": self.manifest["name"],
            "description": self.manifest["description"],
            "payload_digest": self.manifest["payload_digest"],
            "root_cid": self.manifest["root_cid"],
            "chronicle_tip": self.chronicle.tip,
            "merkle_root": self.manifest["merkle_root"],
        })
        checks["genesis_seal"] = (CID_PREFIX + hash_bytes(seal_input).hex()) == self.seal
        if not checks["genesis_seal"]:
            errors.append("Genesis Seal mismatch")

        # Erasure-coded recovery
        if check_shards:
            try:
                payload = self.restore_payload()
                checks["shard_recovery"] = hash_bytes(canonical_json(payload)).hex() == self.manifest["payload_digest"]
            except Exception as exc:  # noqa: BLE001
                checks["shard_recovery"] = False
                errors.append(f"Shard recovery failed: {exc}")

        return {"ok": not errors, "seal": self.seal, "checks": checks, "errors": errors}

    def search(self, query: str, limit: int = 10) -> list[dict]:
        return [hit.to_dict() for hit in self.index.search(query, limit)]

    def export_copy(self, destination: Path | str, keep: Iterable[int] | None = None) -> None:
        """Create a portable copy containing only the chosen shards."""
        dest = Path(destination)
        dest.mkdir(parents=True, exist_ok=True)
        copy_store(self.store, ContentAddressableStore(dest / "objects"))
        for name in ("manifest.json", "chronicle.json", "index.json"):
            (dest / name).write_bytes((self.root / name).read_bytes())
        shard_dir = dest / "shards"
        shard_dir.mkdir(exist_ok=True)
        keep_set = set(keep) if keep is not None else None
        for path in sorted((self.root / "shards").glob("shard-*.ark")):
            shard = Shard.decode(path.read_bytes())
            if keep_set is None or shard.index in keep_set:
                (shard_dir / path.name).write_bytes(path.read_bytes())
