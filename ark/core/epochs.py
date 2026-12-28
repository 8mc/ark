"""Incremental epochs — extend an Ark's Chronicle without rewriting Genesis.

An attached epoch is a fully sealed, independently portable Ark nested under
``epochs/epoch-NN``. The founding volume, its shards and its Genesis Seal are
never modified; the Chronicle simply grows a new link pointing at the new epoch.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ark.core.ark import ArkBuilder, ArkReader, ArkVolume


@dataclass(frozen=True)
class EpochReceipt:
    seq: int
    name: str
    path: str
    seal: str
    root_cid: str
    chronicle_hash: str
    documents: int

    def to_dict(self) -> dict:
        return {
            "seq": self.seq, "name": self.name, "path": self.path,
            "seal": self.seal, "root_cid": self.root_cid,
            "chronicle_hash": self.chronicle_hash, "documents": self.documents,
        }


class EpochArchivist:
    """Append new sealed volumes to an existing Ark."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.reader = ArkReader(self.root)
        self.manifest_path = self.root / "manifest.json"

    def append(self, volume: ArkVolume, data_shards: int = 10,
               total_shards: int = 16, witness: str = "") -> EpochReceipt:
        seq = len(self.reader.chronicle)
        rel_path = f"epochs/epoch-{seq:02d}"
        epoch_root = self.root / rel_path
        sub_manifest = ArkBuilder(data_shards, total_shards).build(volume, epoch_root)

        entry = self.reader.chronicle.append(
            title=f"{volume.name} :: EPOCH {seq}",
            root_cid=sub_manifest["root_cid"],
            metadata={
                "epoch_seal": sub_manifest["genesis_seal"],
                "path": rel_path,
                "documents": sub_manifest["stats"]["documents"],
                "entities": sub_manifest["stats"]["entities"],
                "edges": sub_manifest["stats"]["edges"],
            },
            witness=witness or volume.witness,
        )
        self.reader.chronicle.save(self.root / "chronicle.json")

        manifest = self.reader.manifest
        if "genesis" not in manifest:
            manifest["genesis"] = {
                "name": manifest["name"],
                "description": manifest["description"],
                "payload_digest": manifest["payload_digest"],
                "root_cid": manifest["root_cid"],
                "chronicle_tip": self.reader.chronicle.entries[0].hash,
                "merkle_root": manifest["merkle_root"],
                "seal": manifest["genesis_seal"],
            }
        manifest.setdefault("epochs", []).append({
            "seq": seq,
            "name": volume.name,
            "path": rel_path,
            "seal": sub_manifest["genesis_seal"],
            "root_cid": sub_manifest["root_cid"],
            "chronicle_hash": entry.hash,
            "documents": sub_manifest["stats"]["documents"],
        })
        manifest["chronicle_tip"] = self.reader.chronicle.tip
        manifest["head_seal"] = sub_manifest["genesis_seal"]
        manifest["epoch_count"] = len(self.reader.chronicle)
        self.manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return EpochReceipt(
            seq=seq, name=volume.name, path=rel_path,
            seal=sub_manifest["genesis_seal"], root_cid=sub_manifest["root_cid"],
            chronicle_hash=entry.hash, documents=sub_manifest["stats"]["documents"],
        )
