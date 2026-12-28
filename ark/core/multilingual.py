"""Parallel multilingual corpora anchored by content identifiers.

A translation must never silently drift from its source. Each translated
document carries:
  * source_cid  — the BLAKE2b CID of the canonical source document,
  * volume_digest — the BLAKE2b digest of the entire founding volume,
  * its own CID derived from the translated record.

The catalog seal commits to every record and to the founding volume. If a
single character of either a Chinese original or an English translation is
changed, the correspondence breaks — while the Genesis Seal remains untouched.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from ark.core.hashing import CID_PREFIX, canonical_json, cid, hash_bytes
from ark.core.index import Document, SearchIndex


def document_cid(doc: Document) -> str:
    """Content identifier of a normalized document, independent of CAS metadata."""
    return cid(canonical_json(doc.to_dict()))


@dataclass(frozen=True)
class Translation:
    id: str
    lang: str
    title: str
    body: str
    category: str
    era: str
    tags: tuple[str, ...]
    sources: tuple[str, ...]
    source_id: str
    source_lang: str = "zh"
    source_cid: str = ""
    source_era: str = ""
    source_sources: tuple[str, ...] = ()
    volume_digest: str = ""
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "lang": self.lang,
            "title": self.title,
            "body": self.body,
            "category": self.category,
            "era": self.era,
            "tags": list(self.tags),
            "sources": list(self.sources),
            "source_id": self.source_id,
            "source_lang": self.source_lang,
            "source_cid": self.source_cid,
            "source_era": self.source_era,
            "source_sources": list(self.source_sources),
            "volume_digest": self.volume_digest,
            "note": self.note,
        }

    @property
    def cid(self) -> str:
        return cid(canonical_json(self.to_dict()))

    def to_document(self) -> Document:
        return Document(
            id=f"{self.lang}:{self.id}",
            title=self.title,
            body=self.body,
            tags=self.tags,
            metadata={"lang": self.lang, "source_id": self.source_id},
        )


@dataclass
class ParallelCorpus:
    """A set of translations bound to a specific source volume."""

    source_lang: str = "zh"
    volume_digest: str = ""
    records: list[Translation] = field(default_factory=list)
    note: str = "独立挂接的多语并行典籍；不改写创世卷与创世封印。"

    def catalog(self) -> dict:
        entries = [
            {
                "id": r.id,
                "lang": r.lang,
                "cid": r.cid,
                "source_id": r.source_id,
                "source_lang": r.source_lang,
                "source_cid": r.source_cid,
                "title": r.title,
            }
            for r in sorted(self.records, key=lambda r: (r.lang, r.id))
        ]
        seal_input = canonical_json({
            "format": "ARK-CORPUS/1",
            "source_lang": self.source_lang,
            "volume_digest": self.volume_digest,
            "records": entries,
        })
        languages = sorted({r.lang for r in self.records})
        by_lang = Counter(r.lang for r in self.records)
        aligned_ids = sorted({r.id for r in self.records})
        return {
            "format": "ARK-CORPUS/1",
            "source_lang": self.source_lang,
            "volume_digest": self.volume_digest,
            "corpus_seal": CID_PREFIX + hash_bytes(seal_input).hex(),
            "languages": languages,
            "counts": dict(by_lang),
            "aligned_documents": len(aligned_ids),
            "records": entries,
            "note": self.note,
        }

    @property
    def seal(self) -> str:
        return self.catalog()["corpus_seal"]

    def save(self, root: Path | str) -> Path:
        """Write the corpus into ``root/translations`` without touching the Ark volume."""
        base = Path(root) / "translations"
        base.mkdir(parents=True, exist_ok=True)
        for rec in self.records:
            lang_dir = base / rec.lang
            lang_dir.mkdir(exist_ok=True)
            (lang_dir / f"{rec.id}.json").write_text(
                json.dumps(rec.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
            )
        (base / "catalog.json").write_text(
            json.dumps(self.catalog(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return base

    @classmethod
    def load(cls, root: Path | str) -> "ParallelCorpus":
        base = Path(root) / "translations"
        cat = json.loads((base / "catalog.json").read_text(encoding="utf-8"))
        records = []
        for entry in cat["records"]:
            path = base / entry["lang"] / f"{entry['id']}.json"
            records.append(Translation(**json.loads(path.read_text(encoding="utf-8"))))
        return cls(
            source_lang=cat["source_lang"],
            volume_digest=cat["volume_digest"],
            records=records,
            note=cat.get("note", ""),
        )

    def verify(self, source_docs: list[Document] | None = None,
               volume_digest: str | None = None,
               expected_seal: str | None = None) -> dict:
        """Check every CID anchor, catalog seal and optional binding to source docs."""
        errors: list[str] = []
        cat = self.catalog()
        if volume_digest is not None and self.volume_digest != volume_digest:
            errors.append("Corpus volume_digest does not match the Ark payload digest")
        if expected_seal is not None and expected_seal != cat["corpus_seal"]:
            errors.append("Corpus seal changed: translations or catalog were altered")
        by_id = {d.id: d for d in source_docs} if source_docs is not None else None
        for rec in self.records:
            if rec.cid != next(e["cid"] for e in cat["records"]
                               if e["id"] == rec.id and e["lang"] == rec.lang):
                errors.append(f"Translation CID changed: {rec.lang}/{rec.id}")
            if rec.volume_digest and rec.volume_digest != self.volume_digest:
                errors.append(f"Volume digest mismatch: {rec.lang}/{rec.id}")
            if by_id is not None:
                src = by_id.get(rec.source_id)
                if src is None:
                    errors.append(f"Unknown source document: {rec.source_id}")
                elif rec.source_cid != document_cid(src):
                    errors.append(f"Broken source anchor: {rec.lang}/{rec.id}")
                elif rec.source_era != src.metadata.get("era"):
                    errors.append(f"Source era mismatch: {rec.lang}/{rec.id}")
                elif tuple(rec.source_sources) != tuple(src.metadata.get("sources", [])):
                    errors.append(f"Source bibliography mismatch: {rec.lang}/{rec.id}")
        return {
            "ok": not errors,
            "corpus_seal": cat["corpus_seal"],
            "languages": cat["languages"],
            "counts": cat["counts"],
            "aligned_documents": cat["aligned_documents"],
            "errors": errors,
        }

    def search(self, query: str, lang: str | None = None, limit: int = 10) -> list[dict]:
        docs = [r.to_document() for r in self.records if lang is None or r.lang == lang]
        return [hit.to_dict() for hit in SearchIndex(docs).search(query, limit)]

    def parallel(self, doc_id: str) -> dict[str, Translation]:
        return {r.lang: r for r in self.records if r.id == doc_id}


def build_parallel_corpus(source_docs: list[Document], translations: list[Translation],
                          volume_digest: str = "") -> ParallelCorpus:
    """Bind every translation to its exact source document by CID."""
    by_id = {d.id: d for d in source_docs}
    bound: list[Translation] = []
    for rec in translations:
        src = by_id.get(rec.source_id)
        if src is None:
            raise ValueError(f"No source document {rec.source_id} for {rec.lang}/{rec.id}")
        bound.append(
            Translation(
                id=rec.id,
                lang=rec.lang,
                title=rec.title,
                body=rec.body,
                category=rec.category,
                era=rec.era,
                tags=rec.tags,
                sources=rec.sources,
                source_id=rec.source_id,
                source_lang=rec.source_lang,
                source_cid=document_cid(src),
                source_era=src.metadata.get("era", ""),
                source_sources=tuple(src.metadata.get("sources", [])),
                volume_digest=volume_digest,
                note=rec.note,
            )
        )
    return ParallelCorpus(
        source_lang="zh",
        volume_digest=volume_digest,
        records=bound,
    )
