"""Export an ARK volume into a self-contained, zero-dependency HTML reader."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ark.core.ark import ArkReader

TEMPLATE = Path(__file__).parent / "reader.html"


def export_html(ark_root: Path | str, output: Path | str) -> Path:
    """Produce a single HTML file with all knowledge, shards and verifier embedded."""
    import base64

    from ark.core.graph import KnowledgeGraph

    reader = ArkReader(ark_root)
    shard_set = reader.load_shards()
    raw_payload = shard_set.restore()
    payload = json.loads(raw_payload.decode("utf-8"))
    verification = reader.verify()

    kg = KnowledgeGraph.from_dict(payload["graph"])
    pagerank = kg.pagerank()

    shard_records = []
    for shard in shard_set.shards.values():
        shard_records.append({
            "index": shard.index,
            "total": shard.total,
            "k": shard.data_shards,
            "size": shard.original_size,
            "digest": shard.payload_digest.hex(),
            "payload_b64": base64.b64encode(shard.payload).decode("ascii"),
        })

    data = {
        "manifest": reader.manifest,
        "documents": payload["documents"],
        "graph": payload["graph"],
        "chronicle": json.loads((reader.root / "chronicle.json").read_text(encoding="utf-8")),
        "shards": shard_records,
        "payload_sha256": hashlib.sha256(raw_payload).hexdigest(),
        "pagerank": pagerank,
        "verification": verification,
    }
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace(
        "/*__ARK_DATA__*/", "window.__ARK_DATA__ = " + blob + ";"
    )
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
