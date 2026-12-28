"""Knowledge graph engine: entities, evidenced relations, traversal, PageRank."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Iterable

from ark.core.hashing import canonical_json


@dataclass(frozen=True)
class Entity:
    id: str
    label: str
    kind: str = "concept"
    summary: str = ""
    aliases: tuple[str, ...] = field(default_factory=tuple)
    attributes: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "label": self.label, "kind": self.kind,
            "summary": self.summary, "aliases": list(self.aliases),
            "attributes": self.attributes,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Entity:
        return cls(
            id=data["id"], label=data["label"], kind=data.get("kind", "concept"),
            summary=data.get("summary", ""),
            aliases=tuple(data.get("aliases", [])),
            attributes=data.get("attributes", {}),
        )


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    relation: str
    weight: float = 1.0
    evidence: str = ""

    def to_dict(self) -> dict:
        return {
            "source": self.source, "target": self.target,
            "relation": self.relation, "weight": self.weight,
            "evidence": self.evidence,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Edge:
        return cls(
            source=data["source"], target=data["target"],
            relation=data["relation"], weight=float(data.get("weight", 1.0)),
            evidence=data.get("evidence", ""),
        )


class KnowledgeGraph:
    """Directed, weighted knowledge graph with citation-bearing edges."""

    def __init__(self, entities: Iterable[Entity] = (), edges: Iterable[Edge] = ()) -> None:
        self.entities: dict[str, Entity] = {}
        self.edges: list[Edge] = []
        self._out: dict[str, list[Edge]] = defaultdict(list)
        self._in: dict[str, list[Edge]] = defaultdict(list)
        for entity in entities:
            self.add_entity(entity)
        for edge in edges:
            self.add_edge(edge)

    def add_entity(self, entity: Entity) -> None:
        self.entities[entity.id] = entity

    def add_edge(self, edge: Edge) -> None:
        if edge.source not in self.entities or edge.target not in self.entities:
            raise KeyError(f"Edge references unknown entity: {edge.source} -> {edge.target}")
        self.edges.append(edge)
        self._out[edge.source].append(edge)
        self._in[edge.target].append(edge)

    def neighbors(self, entity_id: str, relation: str | None = None,
                  direction: str = "both") -> list[tuple[str, Edge]]:
        if entity_id not in self.entities:
            raise KeyError(entity_id)
        if direction not in ("out", "in", "both"):
            raise ValueError("direction must be out, in or both")
        found: list[tuple[str, Edge]] = []
        if direction in ("out", "both"):
            for e in self._out[entity_id]:
                if relation is None or e.relation == relation:
                    found.append((e.target, e))
        if direction in ("in", "both"):
            for e in self._in[entity_id]:
                if relation is None or e.relation == relation:
                    found.append((e.source, e))
        return found

    def paths(self, start: str, end: str, max_depth: int = 4) -> list[list[str]]:
        """Shortest directed paths from *start* to *end* up to *max_depth* hops."""
        if start not in self.entities or end not in self.entities:
            return []
        queue: deque[tuple[str, list[str]]] = deque([(start, [start])])
        results: list[list[str]] = []
        best = max_depth + 1
        while queue:
            node, path = queue.popleft()
            if len(path) > best:
                continue
            if node == end:
                best = len(path)
                results.append(path)
                continue
            if len(path) > max_depth:
                continue
            for nxt, _ in self.neighbors(node, direction="out"):
                if nxt not in path:
                    queue.append((nxt, path + [nxt]))
        return results

    def subgraph(self, center: str, radius: int = 1) -> KnowledgeGraph:
        visited = {center}
        frontier = {center}
        for _ in range(radius):
            nxt: set[str] = set()
            for node in frontier:
                for neighbor, _ in self.neighbors(node):
                    if neighbor not in visited:
                        visited.add(neighbor)
                        nxt.add(neighbor)
            frontier = nxt
        entities = [self.entities[i] for i in visited]
        edges = [e for e in self.edges if e.source in visited and e.target in visited]
        return KnowledgeGraph(entities, edges)

    def pagerank(self, damping: float = 0.85, iterations: int = 40) -> dict[str, float]:
        """Weighted PageRank over the knowledge graph."""
        ids = list(self.entities)
        n = len(ids)
        if n == 0:
            return {}
        rank = {i: 1.0 / n for i in ids}
        out_weight = {i: sum(e.weight for e in self._out[i]) for i in ids}
        for _ in range(iterations):
            new = {i: (1 - damping) / n for i in ids}
            dangling = sum(rank[i] for i in ids if out_weight[i] == 0)
            for i in ids:
                if out_weight[i] == 0:
                    continue
                for e in self._out[i]:
                    new[e.target] += damping * rank[i] * (e.weight / out_weight[i])
            for i in ids:
                new[i] += damping * dangling / n
            rank = new
        return rank

    def digest_cid(self) -> str:
        from ark.core.hashing import CID_PREFIX, hash_bytes

        return CID_PREFIX + hash_bytes(canonical_json(self.to_dict())).hex()

    def stats(self) -> dict:
        kinds: dict[str, int] = defaultdict(int)
        for e in self.entities.values():
            kinds[e.kind] += 1
        relations: dict[str, int] = defaultdict(int)
        for e in self.edges:
            relations[e.relation] += 1
        return {
            "entities": len(self.entities),
            "edges": len(self.edges),
            "entity_kinds": dict(kinds),
            "relations": dict(relations),
        }

    def to_dict(self) -> dict:
        return {
            "entities": [e.to_dict() for e in self.entities.values()],
            "edges": [e.to_dict() for e in self.edges],
        }

    @classmethod
    def from_dict(cls, data: dict) -> KnowledgeGraph:
        return cls(
            [Entity.from_dict(e) for e in data.get("entities", [])],
            [Edge.from_dict(e) for e in data.get("edges", [])],
        )

    def to_dot(self) -> str:
        lines = ["digraph ARK {", '  graph [bgcolor="transparent", rankdir=LR];',
                 '  node [shape=box, style="rounded,filled", fillcolor="#111827", fontcolor="#E5E7EB"];',
                 '  edge [color="#6B7280", fontcolor="#9CA3AF"];']
        for e in self.entities.values():
            label = e.label.replace('"', '\\"')
            lines.append(f'  "{e.id}" [label="{label} ({e.kind})"];')
        for e in self.edges:
            lines.append(f'  "{e.source}" -> "{e.target}" [label="{e.relation}"];')
        lines.append("}")
        return "\n".join(lines)
