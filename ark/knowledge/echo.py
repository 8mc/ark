"""Epoch II of the live archive: ECHO · 回声 — six meta-documents on preservation."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from ark.core.ark import ArkVolume
from ark.core.graph import Edge, Entity, KnowledgeGraph
from ark.core.index import Document

DATA_DIR = Path(__file__).parent / "data"
ECHO_EPOCH = "2026-12-28T12:00:00+00:00"


@lru_cache(maxsize=1)
def echo_documents() -> tuple[Document, ...]:
    raw = json.loads((DATA_DIR / "documents-echo.json").read_text(encoding="utf-8"))
    return tuple(
        Document(
            id=item["id"],
            title=item["title"],
            body=item["body"],
            tags=tuple(item.get("tags", [])),
            metadata={
                "category": item.get("category", ""),
                "era": item.get("era", ""),
                "sources": item.get("sources", []),
            },
        )
        for item in raw
    )


@lru_cache(maxsize=1)
def echo_graph() -> KnowledgeGraph:
    raw = json.loads((DATA_DIR / "graph-echo.json").read_text(encoding="utf-8"))
    return KnowledgeGraph(
        [
            Entity(
                id=e["id"],
                label=e["label"],
                kind=e.get("kind", "concept"),
                summary=e.get("summary", ""),
                attributes={"doc": e["doc"]} if "doc" in e else {},
            )
            for e in raw["entities"]
        ],
        [
            Edge(
                source=e["source"],
                target=e["target"],
                relation=e["relation"],
                weight=float(e.get("weight", 1.0)),
                evidence=e.get("evidence", ""),
            )
            for e in raw["edges"]
        ],
    )


def echo_volume() -> ArkVolume:
    """The second epoch, appended to the live Genesis Ark without touching its seal."""
    return ArkVolume(
        name="ECHO",
        description="第二纪元 · 回声：关于保存、见证、介质、自举、翻译与未来的六篇元典",
        documents=list(echo_documents()),
        graph=echo_graph(),
        witness="8MC / ARK-ECHO / 2026-12-28",
        fixed_timestamp=ECHO_EPOCH,
    )
