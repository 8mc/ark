"""Export an ARK volume into a self-contained, zero-dependency HTML reader.

The reader embeds:
  * the founding volume (documents, graph, chronicle, shards, verification),
  * every attached epoch's documents (within the same page, no network),
  * the parallel multilingual corpus (bilingual reading + language toggle),
  * the Ed25519 threshold attestation and its live verification result.
"""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

from ark.core.ark import ArkReader

TEMPLATE = Path(__file__).parent / "reader.html"


def _load_epochs(reader: ArkReader) -> list[dict]:
    epochs: list[dict] = []
    for entry in reader.manifest.get("epochs", []):
        sub = ArkReader(reader.root / entry["path"])
        payload = sub.restore_payload()
        documents = [
            dict(doc, _doc_key=f"epoch-{entry['seq']}:{doc['id']}")
            for doc in payload["documents"]
        ]
        epochs.append({
            "seq": entry["seq"],
            "name": entry["name"],
            "seal": entry["seal"],
            "path": entry["path"],
            "description": sub.manifest.get("description", ""),
            "documents": documents,
            "document_count": len(documents),
            "graph": payload["graph"],
        })
    return epochs


def _load_translations(reader: ArkReader) -> tuple[list[dict], dict | None]:
    if not (reader.root / "translations" / "catalog.json").exists():
        return [], None
    from ark.core.multilingual import ParallelCorpus

    corpus = ParallelCorpus.load(reader.root)
    catalog = corpus.catalog()
    records = [
        {
            "id": r.id,
            "lang": r.lang,
            "title": r.title,
            "body": r.body,
            "tags": list(r.tags),
            "metadata": {"category": r.category, "era": r.era, "sources": list(r.sources)},
            "source_id": r.source_id,
            "source_cid": r.source_cid,
        }
        for r in corpus.records
    ]
    summary = {
        "corpus_seal": catalog["corpus_seal"],
        "languages": catalog["languages"],
        "counts": catalog["counts"],
        "aligned_documents": catalog["aligned_documents"],
        "verified": corpus.verify(
            source_docs=None, volume_digest=reader.manifest["payload_digest"]
        )["ok"],
    }
    return records, summary


def _load_attestation(reader: ArkReader) -> dict | None:
    repo_root = Path(__file__).resolve().parents[2]
    path = repo_root / "witness" / "genesis-attestation.json"
    if not path.exists():
        return None
    from ark.core.witness import WitnessStatement

    statement = WitnessStatement.load(path)
    report = statement.verify()
    return {
        "subject": statement.subject,
        "seal": statement.seal,
        "threshold": statement.threshold,
        "witnesses": list(statement.witnesses),
        "signers": [s.signer for s in statement.signatures],
        "note": statement.note,
        "verified": report["ok"],
        "errors": report.get("errors", []),
    }


def export_html(ark_root: Path | str, output: Path | str) -> Path:
    """Produce a single HTML file with knowledge, shards, corpus and verifier embedded."""
    from ark.core.dashboard import build_dashboard
    from ark.core.reasoning import build_report, detect_contradictions
    from ark.core.unified import build_unified_graph

    reader = ArkReader(ark_root)
    shard_set = reader.load_shards()
    raw_payload = shard_set.restore()
    payload = json.loads(raw_payload.decode("utf-8"))
    verification = reader.verify()
    unified = build_unified_graph(reader, verify=False)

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

    translations, corpus = _load_translations(reader)
    documents = [dict(doc, _doc_key=doc["id"]) for doc in payload["documents"]]
    translations = [dict(doc, _doc_key=doc["id"]) for doc in translations]
    data = {
        "manifest": reader.manifest,
        "documents": documents,
        "graph": unified.graph.to_dict(),
        "chronicle": json.loads((reader.root / "chronicle.json").read_text(encoding="utf-8")),
        "shards": shard_records,
        "payload_sha256": hashlib.sha256(raw_payload).hexdigest(),
        "pagerank": unified.pagerank,
        "unified": {
            "graph_cid": unified.graph_cid,
            "sources": list(unified.sources),
            "bridges": list(unified.bridges),
            "stats": unified.stats(),
        },
        "verification": verification,
        "epochs": _load_epochs(reader),
        "translations": translations,
        "corpus": corpus,
        "attestation": _load_attestation(reader),
        "reasoning": {
            "sample": build_report(
                unified.graph,
                mode="ask",
                question="冗余如何帮助纠错？",
                seal=reader.seal,
                scope="unified",
            ),
            "contradictions": detect_contradictions(unified.graph),
        },
        "dashboard": build_dashboard(reader, verify=False),
    }
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace(
        "/*__ARK_DATA__*/", "window.__ARK_DATA__ = " + blob + ";"
    )
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
