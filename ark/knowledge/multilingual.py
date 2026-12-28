"""Build the parallel English corpus bound to the founding Chinese volume."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from ark.core.multilingual import ParallelCorpus, Translation, build_parallel_corpus
from ark.knowledge.genesis import load_documents

DATA_DIR = Path(__file__).parent / "data"


@lru_cache(maxsize=1)
def load_english_translations() -> tuple[Translation, ...]:
    raw = json.loads((DATA_DIR / "documents-en.json").read_text(encoding="utf-8"))
    return tuple(
        Translation(
            id=item["id"],
            lang="en",
            title=item["title"],
            body=item["body"],
            category=item["category"],
            era=item["era"],
            tags=tuple(item.get("tags", [])),
            sources=tuple(item.get("sources", [])),
            source_id=item["id"],
            source_lang="zh",
            note="Faithful English rendering, CID-anchored to the Chinese original.",
        )
        for item in raw
    )


def attach_english_corpus(ark_root: Path | str) -> ParallelCorpus:
    """Attach the English parallel corpus to an existing ARK volume."""
    root = Path(ark_root)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    corpus = build_parallel_corpus(
        list(load_documents()),
        list(load_english_translations()),
        volume_digest=manifest["payload_digest"],
    )
    corpus.save(root)
    return corpus
