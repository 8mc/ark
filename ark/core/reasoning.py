"""ARK-REASON/1 — deterministic, evidence-bearing knowledge reasoning.

The reasoner deliberately avoids probabilistic language generation.  It resolves
question terms against sealed entity labels/aliases, returns simple shortest
paths whose every hop carries explicit evidence, and reports contradictions only
when the graph encodes them as an explicit relation or opposing claim polarity.
Every report is bound to the graph CID, optional Ark seal and a recomputable
``report_id`` so another offline machine can independently replay it.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

from ark.core.graph import Edge, KnowledgeGraph
from ark.core.hashing import CID_PREFIX, canonical_json, hash_bytes


FORMAT = "ARK-REASON/1"
MAX_DEPTH = 8
MAX_PATHS = 10
CONTRADICTION_TOKENS = ("矛盾", "冲突", "互斥", "反驳", "否定", "反对")
TENSION_TOKENS = ("对抗", "争议", "张力", "对照")
STOP_PHRASES = (
    "请问", "为什么", "为何", "如何", "怎么", "怎样", "什么", "是否", "能否",
    "可以", "帮助", "解释", "说明", "关系", "之间", "有关", "关于", "一个",
    "the", "what", "why", "how", "does", "do", "is", "are", "can", "could",
    "between", "and", "or", "to", "of", "in", "on", "for", "with",
)


@dataclass(frozen=True)
class _PartialPath:
    nodes: tuple[str, ...]
    edges: tuple[Edge, ...]
    score: float


def _validate_limits(max_depth: int, max_paths: int) -> None:
    if not 1 <= max_depth <= MAX_DEPTH:
        raise ValueError(f"max_depth must be between 1 and {MAX_DEPTH}")
    if not 1 <= max_paths <= MAX_PATHS:
        raise ValueError(f"max_paths must be between 1 and {MAX_PATHS}")


def _provenance(graph: KnowledgeGraph, entity_id: str) -> dict:
    attributes = graph.entities[entity_id].attributes
    return {
        "epoch": attributes.get("_ark_epoch", "GENESIS"),
        "epoch_seq": attributes.get("_ark_epoch_seq", 0),
        "seal": attributes.get("_ark_seal"),
        "original_id": attributes.get("_ark_original_id", entity_id),
    }


def _adjacency(graph: KnowledgeGraph, require_evidence: bool) -> dict[str, list[tuple[str, Edge]]]:
    adjacency: dict[str, list[tuple[str, Edge]]] = defaultdict(list)
    for edge in graph.edges:
        if require_evidence and not edge.evidence.strip():
            continue
        adjacency[edge.source].append((edge.target, edge))
    for node in adjacency:
        adjacency[node].sort(key=lambda item: (
            item[0], item[1].relation, item[1].evidence, item[1].weight,
        ))
    return adjacency


def _path_record(graph: KnowledgeGraph, path: _PartialPath) -> dict:
    steps: list[dict] = []
    for edge in path.edges:
        steps.append({
            "source": edge.source,
            "target": edge.target,
            "source_label": graph.entities[edge.source].label,
            "target_label": graph.entities[edge.target].label,
            "relation": edge.relation,
            "evidence": edge.evidence,
            "weight": edge.weight,
            "source_provenance": _provenance(graph, edge.source),
            "target_provenance": _provenance(graph, edge.target),
        })
    labels = [graph.entities[node].label for node in path.nodes]
    chain = " → ".join(
        f"{labels[index]} —[{edge.relation}]→ {labels[index + 1]}"
        for index, edge in enumerate(path.edges)
    )
    return {
        "nodes": list(path.nodes),
        "node_labels": labels,
        "hops": len(path.edges),
        "score": round(path.score, 6),
        "evidence_complete": all(step["evidence"].strip() for step in steps),
        "steps": steps,
        "statement": chain or "起点与终点相同；未产生跨实体推理。",
    }


def evidence_paths(
    graph: KnowledgeGraph,
    start: str,
    end: str,
    *,
    max_depth: int = 4,
    max_paths: int = 3,
    require_evidence: bool = True,
) -> list[dict]:
    """Return deterministic shortest evidence paths from *start* to *end*.

    Paths are explored by breadth-first layers.  At each node only the best
    ``max_paths`` prefixes are retained; because every suffix has the same edge
    weights for a given prefix, this bound cannot discard a better completion.
    Ties are resolved by the entity-id tuple, never by hash iteration order.
    """

    _validate_limits(max_depth, max_paths)
    if start not in graph.entities or end not in graph.entities:
        return []
    if start == end:
        return []

    adjacency = _adjacency(graph, require_evidence)
    paths_to: dict[str, list[_PartialPath]] = {
        start: [_PartialPath((start,), (), 0.0)],
    }
    distances = {start: 0}
    frontier = [start]

    for depth in range(1, max_depth + 1):
        candidates: dict[str, list[_PartialPath]] = defaultdict(list)
        for node in sorted(frontier):
            for target, edge in adjacency.get(node, []):
                if target in distances:
                    continue
                for prefix in paths_to[node]:
                    candidates[target].append(_PartialPath(
                        nodes=prefix.nodes + (target,),
                        edges=prefix.edges + (edge,),
                        score=prefix.score + float(edge.weight),
                    ))
        if not candidates:
            break
        next_frontier: list[str] = []
        for target in sorted(candidates):
            ranked = sorted(
                candidates[target],
                key=lambda path: (-path.score, path.nodes),
            )[:max_paths]
            distances[target] = depth
            paths_to[target] = ranked
            next_frontier.append(target)
        frontier = next_frontier
        if end in distances:
            break

    return [_path_record(graph, path) for path in paths_to.get(end, [])]


def _normalise_text(text: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", " ", text.casefold(), flags=re.UNICODE).strip()


def _query_terms(question: str) -> list[str]:
    text = question.casefold()
    for phrase in sorted(STOP_PHRASES, key=len, reverse=True):
        if phrase.isascii():
            text = re.sub(rf"\b{re.escape(phrase)}\b", " ", text)
        else:
            text = text.replace(phrase, " ")
    terms: set[str] = set()
    for token in re.findall(r"[a-z0-9][a-z0-9_+-]*", text):
        if len(token) > 1:
            terms.add(token)
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) >= 2:
            terms.add(run)
        for index in range(len(run) - 1):
            terms.add(run[index:index + 2])
    return sorted(terms)


def resolve_question_entities(graph: KnowledgeGraph, question: str, limit: int = 2) -> list[dict]:
    """Resolve Chinese/English query terms against exact labels and aliases."""

    if limit < 1:
        raise ValueError("limit must be positive")
    terms = _query_terms(question)
    if not terms:
        return []
    candidates: list[dict] = []
    for entity in graph.entities.values():
        searchable = _normalise_text(" ".join((entity.label, *entity.aliases)))
        matched = [term for term in terms if term and term in searchable]
        if not matched:
            continue
        score = sum(3 if len(term) >= 3 else 1 for term in matched)
        folded_question = question.casefold()
        candidates.append({
            "id": entity.id,
            "label": entity.label,
            "score": score,
            "matched_terms": matched,
            "first_position": min(folded_question.find(term) for term in matched),
        })
    candidates.sort(key=lambda item: (-item["score"], item["first_position"], item["id"]))
    return candidates[:limit]


def _path_result(
    graph: KnowledgeGraph,
    start: str,
    end: str,
    *,
    max_depth: int,
    max_paths: int,
    require_evidence: bool,
) -> dict:
    unknown = [entity_id for entity_id in (start, end) if entity_id not in graph.entities]
    if unknown:
        return {
            "status": "unknown_entity",
            "start": start,
            "end": end,
            "unknown": unknown,
            "paths": [],
            "note": "请求的实体不在当前封印图谱中；不猜测替代节点。",
        }
    if start == end:
        return {
            "status": "same_entity",
            "start": start,
            "end": end,
            "paths": [],
            "note": "起点与终点相同；需要两个不同实体才能形成证据链。",
        }
    paths = evidence_paths(
        graph, start, end,
        max_depth=max_depth,
        max_paths=max_paths,
        require_evidence=require_evidence,
    )
    answered = bool(paths)
    return {
        "status": "answered" if answered else "no_evidence_path",
        "start": start,
        "end": end,
        "start_label": graph.entities[start].label,
        "end_label": graph.entities[end].label,
        "paths": paths,
        "note": (
            "路径中的每一跳都带有图谱显式证据；关联不自动等于因果。"
            if answered else
            "在给定深度与证据约束下未找到路径；这不是对命题真伪的裁决。"
        ),
    }


def answer_question(
    graph: KnowledgeGraph,
    question: str,
    *,
    start: str | None = None,
    end: str | None = None,
    max_depth: int = 4,
    max_paths: int = 3,
    require_evidence: bool = True,
) -> dict:
    """Answer a path question using only sealed labels, aliases and evidence."""

    _validate_limits(max_depth, max_paths)
    if not question.strip():
        raise ValueError("question must not be empty")
    if (start is None) != (end is None):
        raise ValueError("start and end must be provided together")

    if start is None or end is None:
        resolved = resolve_question_entities(graph, question, limit=2)
        if len(resolved) < 2:
            return {
                "status": "insufficient_entities",
                "question": question,
                "resolved_entities": resolved,
                "paths": [],
                "note": "问题需解析出两个不同的封印实体；可用 --from/--to 显式指定端点。",
            }
        start, end = resolved[0]["id"], resolved[1]["id"]
    else:
        resolved = resolve_question_entities(graph, question, limit=2)

    result = _path_result(
        graph, start, end,
        max_depth=max_depth,
        max_paths=max_paths,
        require_evidence=require_evidence,
    )
    result["question"] = question
    result["resolved_entities"] = resolved
    return result


def _pair_id(kind: str, left: str, right: str, detail: str = "") -> str:
    return CID_PREFIX + hash_bytes(canonical_json({
        "format": "ARK-REASON/PAIR/1",
        "kind": kind,
        "nodes": sorted((left, right)),
        "detail": detail,
    })).hex()


def _polarity(value: object) -> str | None:
    normalised = str(value or "").strip().casefold()
    if normalised in {"affirm", "deny", "肯定", "否定", "正", "负"}:
        return "affirm" if normalised in {"affirm", "肯定", "正"} else "deny"
    return None


def detect_contradictions(graph: KnowledgeGraph) -> dict:
    """Detect only explicitly encoded contradictions and softer tensions.

    Relation names containing contradiction tokens are treated as contradictions.
    Relations such as ``对抗`` or ``对照`` are reported separately as tensions.
    Entities may also encode ``attributes.claim`` plus ``attributes.polarity``;
    opposing polarities for the same normalised claim form a contradiction.
    No statistical text classifier is used, so silence is never called proof of
    consistency and a tension is never silently promoted to a contradiction.
    """

    contradictions: list[dict] = []
    tensions: list[dict] = []
    for edge in graph.edges:
        relation = _normalise_text(edge.relation).replace(" ", "")
        record = {
            "source": edge.source,
            "target": edge.target,
            "source_label": graph.entities[edge.source].label,
            "target_label": graph.entities[edge.target].label,
            "relation": edge.relation,
            "evidence": edge.evidence,
            "source_provenance": _provenance(graph, edge.source),
            "target_provenance": _provenance(graph, edge.target),
        }
        if any(token in relation for token in CONTRADICTION_TOKENS):
            record["kind"] = "explicit_relation"
            record["pair_id"] = _pair_id("contradiction", edge.source, edge.target, edge.relation)
            contradictions.append(record)
        elif any(token in relation for token in TENSION_TOKENS):
            record["kind"] = "tension_relation"
            record["pair_id"] = _pair_id("tension", edge.source, edge.target, edge.relation)
            tensions.append(record)

    claims: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for entity in graph.entities.values():
        claim = _normalise_text(str(entity.attributes.get("claim", "")))
        polarity = _polarity(entity.attributes.get("polarity"))
        if claim and polarity:
            claims[claim][polarity].append(entity.id)
    for claim in sorted(claims):
        for affirm in sorted(claims[claim].get("affirm", [])):
            for deny in sorted(claims[claim].get("deny", [])):
                contradictions.append({
                    "kind": "claim_polarity",
                    "pair_id": _pair_id("claim_polarity", affirm, deny, claim),
                    "claim": claim,
                    "affirm": affirm,
                    "deny": deny,
                    "affirm_label": graph.entities[affirm].label,
                    "deny_label": graph.entities[deny].label,
                    "affirm_provenance": _provenance(graph, affirm),
                    "deny_provenance": _provenance(graph, deny),
                })

    contradictions.sort(key=lambda item: item["pair_id"])
    tensions.sort(key=lambda item: item["pair_id"])
    return {
        "status": "complete",
        "contradictions": contradictions,
        "tensions": tensions,
        "counts": {
            "contradictions": len(contradictions),
            "tensions": len(tensions),
        },
        "note": (
            "矛盾仅来自显式关系或相反 claim polarity；张力单列，未发现不等于全局一致。"
        ),
    }


def build_report(
    graph: KnowledgeGraph,
    *,
    mode: str,
    seal: str | None = None,
    scope: str = "volume",
    question: str | None = None,
    start: str | None = None,
    end: str | None = None,
    max_depth: int = 4,
    max_paths: int = 3,
    require_evidence: bool = True,
) -> dict:
    """Build a reproducible ARK-REASON/1 report bound to a graph and seal."""

    if mode not in {"path", "ask", "contradictions"}:
        raise ValueError("mode must be path, ask or contradictions")
    if scope not in {"volume", "unified"}:
        raise ValueError("scope must be volume or unified")
    request: dict = {"mode": mode}
    if mode in {"path", "ask"}:
        _validate_limits(max_depth, max_paths)
        request.update({
            "max_depth": max_depth,
            "max_paths": max_paths,
            "require_evidence": require_evidence,
        })
    if mode == "path":
        if not start or not end:
            raise ValueError("path mode requires start and end")
        request.update({"start": start, "end": end})
        result = _path_result(
            graph, start, end,
            max_depth=max_depth,
            max_paths=max_paths,
            require_evidence=require_evidence,
        )
    elif mode == "ask":
        if question is None:
            raise ValueError("ask mode requires question")
        request.update({
            "question": question,
            "start": start,
            "end": end,
        })
        result = answer_question(
            graph, question,
            start=start,
            end=end,
            max_depth=max_depth,
            max_paths=max_paths,
            require_evidence=require_evidence,
        )
    else:
        result = detect_contradictions(graph)

    report = {
        "format": FORMAT,
        "graph_cid": graph.digest_cid(),
        "graph_stats": graph.stats(),
        "seal": seal,
        "scope": scope,
        "request": request,
        "result": result,
    }
    report["report_id"] = CID_PREFIX + hash_bytes(canonical_json(report)).hex()
    return report


def verify_report(
    report: dict,
    graph: KnowledgeGraph,
    *,
    expected_seal: str | None = None,
) -> dict:
    """Replay a report against the supplied sealed graph and verify its ID."""

    errors: list[str] = []
    if not isinstance(report, dict):
        return {"ok": False, "format": FORMAT, "errors": ["report must be a JSON object"]}
    if report.get("format") != FORMAT:
        errors.append("unsupported report format")
    if report.get("graph_cid") != graph.digest_cid():
        errors.append("graph CID does not match the supplied graph")
    if expected_seal is not None and report.get("seal") != expected_seal:
        errors.append("report seal does not match the supplied Ark")

    request = report.get("request")
    if not isinstance(request, dict):
        errors.append("request must be an object")
        recomputed = None
    else:
        params = dict(request)
        mode = params.pop("mode", None)
        try:
            recomputed = build_report(
                graph,
                mode=mode,
                seal=report.get("seal"),
                scope=report.get("scope", "volume"),
                **params,
            )
        except (TypeError, ValueError) as exc:
            errors.append(f"cannot replay request: {exc}")
            recomputed = None
    if recomputed is not None:
        for key, value in recomputed.items():
            if report.get(key) != value:
                errors.append(f"replayed field differs: {key}")

    return {
        "ok": not errors,
        "format": FORMAT,
        "report_id": report.get("report_id"),
        "graph_cid": report.get("graph_cid"),
        "errors": errors,
    }
