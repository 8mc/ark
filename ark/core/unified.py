"""Deterministic cross-epoch knowledge graph projection.

Each ARK epoch is independently sealed and may reuse entity identifiers.  The
unified projection therefore keeps the founding identifiers stable, namespaces
later collisions, records provenance on every node, and adds evidence bridges
only when two document nodes from different epochs share an exact tag.
"""

from __future__ import annotations

from dataclasses import dataclass

from ark.core.ark import ArkReader
from ark.core.graph import Edge, Entity, KnowledgeGraph


BRIDGE_RELATION = "跨纪元共享标签"


@dataclass(frozen=True)
class _Source:
    seq: int
    name: str
    seal: str
    graph: KnowledgeGraph
    documents: list[dict]


@dataclass(frozen=True)
class UnifiedGraph:
    """A verified graph projection spanning Genesis and every attached epoch."""

    graph: KnowledgeGraph
    sources: tuple[dict, ...]
    bridges: tuple[dict, ...]
    pagerank: dict[str, float]

    @property
    def graph_cid(self) -> str:
        return self.graph.digest_cid()

    def stats(self) -> dict:
        data = self.graph.stats()
        data.update({
            "scope": "unified",
            "epochs": len(self.sources),
            "native_edges": data["edges"] - len(self.bridges),
            "bridge_edges": len(self.bridges),
            "graph_cid": self.graph_cid,
        })
        return data

    def to_dict(self) -> dict:
        return {
            "graph": self.graph.to_dict(),
            "sources": list(self.sources),
            "bridges": list(self.bridges),
            "pagerank": self.pagerank,
            "graph_cid": self.graph_cid,
            "stats": self.stats(),
        }


def _doc_key(seq: int, doc_id: str) -> str:
    return doc_id if seq == 0 else f"epoch-{seq}:{doc_id}"


def _sources(reader: ArkReader) -> list[_Source]:
    payload = reader.restore_payload()
    result = [_Source(
        seq=0,
        name=reader.manifest["name"],
        seal=reader.seal,
        graph=KnowledgeGraph.from_dict(payload["graph"]),
        documents=payload["documents"],
    )]
    for entry in sorted(reader.manifest.get("epochs", []), key=lambda item: item["seq"]):
        sub = ArkReader(reader.root / entry["path"])
        sub_payload = sub.restore_payload()
        result.append(_Source(
            seq=int(entry["seq"]),
            name=entry["name"],
            seal=entry["seal"],
            graph=KnowledgeGraph.from_dict(sub_payload["graph"]),
            documents=sub_payload["documents"],
        ))
    return result


def _unique_id(original: str, seq: int, used: set[str]) -> str:
    if original not in used:
        return original
    base = f"epoch-{seq}:{original}"
    candidate = base
    suffix = 2
    while candidate in used:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def _bridge_edges(sources: list[_Source], id_map: dict[tuple[int, str], str],
                  node_tags: dict[tuple[int, str], set[str]]) -> list[Edge]:
    """Create one deterministic edge per cross-epoch exact-tag intersection."""

    source_by_seq = {source.seq: source for source in sources}
    nodes = sorted(node_tags, key=lambda key: (key[0], id_map[key]))
    bridges: list[Edge] = []
    for index, left in enumerate(nodes):
        for right in nodes[index + 1:]:
            if left[0] == right[0]:
                continue
            shared = sorted(node_tags[left] & node_tags[right])
            if not shared:
                continue
            # Later epochs point back to the earlier evidence they reuse.
            source_id, target_id = id_map[right], id_map[left]
            bridges.append(Edge(
                source=source_id,
                target=target_id,
                relation=BRIDGE_RELATION,
                weight=float(len(shared)),
                evidence=(
                    f"精确标签交集: {', '.join(shared)} | "
                    f"{source_by_seq[left[0]].name}:{left[1]} ↔ "
                    f"{source_by_seq[right[0]].name}:{right[1]}"
                ),
            ))
    return bridges


def build_unified_graph(reader: ArkReader, *, verify: bool = True) -> UnifiedGraph:
    """Merge all sealed epochs into one evidenced graph and rank it globally.

    Verification is intentionally performed before reading any graph payload.
    The projection is derived data only: it never rewrites a source epoch, its
    manifest, shards, or seal.
    """

    if verify:
        report = reader.verify()
        if not report["ok"]:
            raise ValueError("Cannot project an unverified Ark: " + "; ".join(report["errors"]))

    sources = _sources(reader)
    used: set[str] = set()
    id_map: dict[tuple[int, str], str] = {}
    entities: list[Entity] = []
    node_tags: dict[tuple[int, str], set[str]] = {}
    source_summaries: list[dict] = []

    for source in sources:
        docs = {doc["id"]: doc for doc in source.documents}
        for original in source.graph.entities.values():
            merged_id = _unique_id(original.id, source.seq, used)
            used.add(merged_id)
            id_map[(source.seq, original.id)] = merged_id
            attributes = dict(original.attributes)
            attributes.update({
                "_ark_epoch": source.name,
                "_ark_epoch_seq": source.seq,
                "_ark_seal": source.seal,
                "_ark_original_id": original.id,
            })
            if "doc" in attributes:
                doc_id = attributes["doc"]
                attributes["_ark_doc_key"] = _doc_key(source.seq, doc_id)
                node_tags[(source.seq, original.id)] = set(docs.get(doc_id, {}).get("tags", []))
            entities.append(Entity(
                id=merged_id,
                label=original.label,
                kind=original.kind,
                summary=original.summary,
                aliases=original.aliases,
                attributes=attributes,
            ))
        source_summaries.append({
            "seq": source.seq,
            "name": source.name,
            "seal": source.seal,
            "entities": len(source.graph.entities),
            "edges": len(source.graph.edges),
            "documents": len(source.documents),
        })

    native_edges: list[Edge] = []
    for source in sources:
        for edge in source.graph.edges:
            native_edges.append(Edge(
                source=id_map[(source.seq, edge.source)],
                target=id_map[(source.seq, edge.target)],
                relation=edge.relation,
                weight=edge.weight,
                evidence=edge.evidence,
            ))

    bridges = _bridge_edges(sources, id_map, node_tags)
    graph = KnowledgeGraph(entities, native_edges + bridges)
    bridge_summaries = tuple({
        "source": edge.source,
        "target": edge.target,
        "relation": edge.relation,
        "weight": edge.weight,
        "evidence": edge.evidence,
    } for edge in bridges)
    return UnifiedGraph(
        graph=graph,
        sources=tuple(source_summaries),
        bridges=bridge_summaries,
        pagerank=graph.pagerank(),
    )
