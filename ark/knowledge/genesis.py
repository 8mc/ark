"""Load the built-in Genesis Corpus into an ArkVolume."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from ark import GENESIS_EPOCH
from ark.core.ark import ArkVolume
from ark.core.graph import Edge, Entity, KnowledgeGraph
from ark.core.index import Document

DATA_DIR = Path(__file__).parent / "data"
DOCUMENT_FILES = ("documents-science.json", "documents-civilization.json")


@lru_cache(maxsize=1)
def load_documents() -> tuple[Document, ...]:
    docs: list[Document] = []
    for name in DOCUMENT_FILES:
        raw = json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
        for item in raw:
            docs.append(Document(
                id=item["id"],
                title=item["title"],
                body=item["body"],
                tags=tuple(item.get("tags", [])),
                metadata={
                    "category": item.get("category", ""),
                    "era": item.get("era", ""),
                    "sources": item.get("sources", []),
                },
            ))
    return tuple(docs)


@lru_cache(maxsize=1)
def load_graph() -> KnowledgeGraph:
    raw = json.loads((DATA_DIR / "graph.json").read_text(encoding="utf-8"))
    entities = [
        Entity(
            id=e["id"],
            label=e["label"],
            kind=e.get("kind", "concept"),
            summary=e.get("summary", ""),
            attributes={"doc": e["doc"]} if "doc" in e else {},
        )
        for e in raw["entities"]
    ]
    edges = [
        Edge(
            source=e["source"],
            target=e["target"],
            relation=e["relation"],
            weight=float(e.get("weight", 1.0)),
            evidence=e.get("evidence", ""),
        )
        for e in raw["edges"]
    ]
    return KnowledgeGraph(entities, edges)


def genesis_volume() -> ArkVolume:
    """Construct the founding volume of the Perennial Knowledge Ark."""
    return ArkVolume(
        name="GENESIS",
        description="人类知识永续方舟 · 创世纪元：四十八篇文明典籍，七十五个概念节点，一百四十九条有据可循的知识联结",
        documents=list(load_documents()),
        graph=load_graph(),
        witness="8MC / ARK-PROMETHEUS / 2026-12-28",
        fixed_timestamp=f"{GENESIS_EPOCH}T00:00:00+00:00",
    )
