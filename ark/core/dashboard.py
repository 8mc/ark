"""ARK-DASHBOARD/1 — auditable civilization health metrics.

The dashboard measures three questions that a sealed archive can honestly
answer offline:

  1. Where are the *evidence* blind spots in the sealed knowledge graph?
  2. How is internal reference reach distributed across document eras, and how
     much of it decays under an explicit half-life model?
  3. How balanced and complete are the parallel language slots?

Every number is decomposed to raw sealed document IDs, entity IDs or tags.
Nothing here claims to measure the completeness of human knowledge, external
citation counts, or the truth of any statement.  ``as_of`` defaults to the
Genesis chronicle timestamp, never the wall clock, so reports are reproducible.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from ark.core.ark import ArkReader
from ark.core.hashing import CID_PREFIX, canonical_json, hash_bytes
from ark.core.multilingual import ParallelCorpus
from ark.core.unified import build_unified_graph


FORMAT = "ARK-DASHBOARD/1"
DEFAULT_HALF_LIFE_YEARS = 100
SPARSE_EVIDENCE_THRESHOLD = 0.5
MIN_SOURCE_REFERENCES = 2
COHORTS = ("古代", "近代", "现代", "当代", "非数值年代")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TOKEN = re.compile(r"(公元前|前)?\s*(\d+(?:\.\d+)?)\s*(亿年前|万年前|年前|年代|世纪|年)")
_YEAR_THEN_CENTURY = re.compile(r"(?<!\d)(\d{3,4})\s*[—–\-~至]\s*(\d{1,2}世纪)")
_YEAR_SLASH_YEAR = re.compile(r"(?<!\d)(\d{3,4})\s*/\s*(\d{3,4})\s*年")
_SHARED_UNIT_RANGE = re.compile(
    r"(?<!\d)(\d+)\s*[—–\-~至]\s*(公元前|前)?\s*(\d+)\s*(世纪|年代|年)"
)


def _round(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def parse_era_points(raw: str) -> list[int]:
    """Extract numeric year points from a Chinese historical-era description.

    The first point is the representative start year; the last is the span end.
    Named eras without digits ("春秋战国", "自古至今") yield an empty list and
    are never silently coerced into a number.
    """

    text = raw or ""
    text = _YEAR_THEN_CENTURY.sub(r"\1年—\2", text)
    text = _YEAR_SLASH_YEAR.sub(r"\1年 / \2年", text)

    def _expand(match: re.Match) -> str:
        left, bc, right, unit = (
            match.group(1), match.group(2) or "", match.group(3), match.group(4)
        )
        # "1712—19世纪" mixes a year with a century; only expand true
        # same-unit ranges such as "17—20世纪" or "1900—1927年".
        if unit == "世纪" and int(left) > 21:
            return match.group(0)
        return f"{left}{unit}—{bc}{right}{unit}"

    text = _SHARED_UNIT_RANGE.sub(_expand, text)
    points: list[int] = []
    for match in _TOKEN.finditer(text):
        bc = bool(match.group(1))
        number = float(match.group(2))
        unit = match.group(3)
        if unit == "亿年前":
            year = -number * 100_000_000
        elif unit == "万年前":
            year = -number * 10_000
        elif unit == "年前":
            year = -number
        elif unit == "世纪":
            year = -(number * 100) if bc else (number - 1) * 100 + 1
        elif bc:
            year = -number
        else:
            year = number
        points.append(int(year))
    if "下半叶" in (raw or "") and points:
        points[-1] += 50
    return points


def cohort_for_year(year: int | None) -> str:
    if year is None:
        return "非数值年代"
    if year < 1500:
        return "古代"
    if year < 1900:
        return "近代"
    if year < 2000:
        return "现代"
    return "当代"


def _default_as_of(reader: ArkReader) -> str:
    if reader.chronicle.entries:
        return str(reader.chronicle.entries[0].timestamp)[:10]
    return str(reader.manifest.get("genesis_epoch", "2026-12-28"))[:10]


def _validate(as_of: str | None, half_life_years: float) -> tuple[str, float]:
    if not _ISO_DATE.match(as_of or ""):
        raise ValueError("as_of must be an ISO date (YYYY-MM-DD)")
    if not math.isfinite(half_life_years) or half_life_years <= 0:
        raise ValueError("half_life_years must be a positive finite number")
    return as_of, float(half_life_years)


def _documents(reader: ArkReader) -> list[dict]:
    documents = [
        dict(doc, _doc_key=doc["id"], _epoch_seq=0)
        for doc in reader.restore_payload()["documents"]
    ]
    for entry in sorted(reader.manifest.get("epochs", []), key=lambda item: item["seq"]):
        sub = ArkReader(reader.root / entry["path"])
        for doc in sub.restore_payload()["documents"]:
            documents.append(dict(
                doc,
                _doc_key=f"epoch-{entry['seq']}:{doc['id']}",
                _epoch_seq=int(entry["seq"]),
            ))
    return documents


def _coverage(documents: list[dict], unified) -> dict:
    graph = unified.graph
    doc_keys = [doc["_doc_key"] for doc in documents]
    doc_entity = {
        entity.attributes["_ark_doc_key"]: entity.id
        for entity in graph.entities.values()
        if "_ark_doc_key" in entity.attributes
    }
    entity_category = {
        doc_entity[doc["_doc_key"]]: doc["metadata"].get("category", "未分类")
        for doc in documents
        if doc["_doc_key"] in doc_entity
    }
    tag_df: Counter[str] = Counter(
        tag for doc in documents for tag in set(doc.get("tags", []))
    )
    categories: dict[str, list[dict]] = defaultdict(list)
    for doc in documents:
        categories[doc["metadata"].get("category", "未分类")].append(doc)

    inbound: Counter[str] = Counter()
    outbound: Counter[str] = Counter()
    for edge in graph.edges:
        if edge.evidence.strip():
            outbound[edge.source] += 1
            inbound[edge.target] += 1

    tag_citations: dict[str, int] = {}
    doc_tags = {doc["_doc_key"]: set(doc.get("tags", [])) for doc in documents}
    for key in doc_keys:
        tags = doc_tags[key]
        tag_citations[key] = sum(
            1 for other in doc_keys
            if other != key and (tags & doc_tags[other])
        )

    incident: Counter[str] = Counter()
    evidenced: Counter[str] = Counter()
    internal: Counter[str] = Counter()
    cross: Counter[str] = Counter()
    for edge in graph.edges:
        left = entity_category.get(edge.source)
        right = entity_category.get(edge.target)
        for cat in {left, right} - {None}:
            incident[cat] += 1
            if edge.evidence.strip():
                evidenced[cat] += 1
                if left is not None and right is not None and left == right:
                    internal[cat] += 1
                else:
                    cross[cat] += 1

    category_rows = []
    for name in sorted(categories):
        members = categories[name]
        years = sorted(
            point
            for doc in members
            for point in parse_era_points(doc["metadata"].get("era", ""))
        )
        tags = sorted({tag for doc in members for tag in doc.get("tags", [])})
        total_incident = incident[name]
        total_evidenced = evidenced[name]
        category_rows.append({
            "category": name,
            "documents": len(members),
            "document_ids": sorted(doc["_doc_key"] for doc in members),
            "incident_edges": total_incident,
            "evidenced_edges": total_evidenced,
            "internal_evidenced_edges": internal[name],
            "cross_category_evidenced_edges": cross[name],
            "evidence_ratio": _round(total_evidenced / total_incident) if total_incident else 0.0,
            "cross_category_ratio": (
                _round(cross[name] / total_evidenced) if total_evidenced else 0.0
            ),
            "sources": sum(len(doc["metadata"].get("sources", [])) for doc in members),
            "tags": len(tags),
            "shared_tags": sum(1 for tag in tags if tag_df[tag] >= 2),
            "earliest_year": years[0] if years else None,
            "latest_year": years[-1] if years else None,
        })

    orphan_tags = [
        {"tag": tag, "document": sorted(
            doc["_doc_key"] for doc in documents if tag in doc_tags[doc["_doc_key"]]
        )[0]}
        for tag, count in sorted(tag_df.items()) if count == 1
    ]
    unlinked_documents = sorted(
        doc["_doc_key"] for doc in documents
        if doc["_doc_key"] in doc_entity
        and inbound[doc_entity[doc["_doc_key"]]] == 0
        and outbound[doc_entity[doc["_doc_key"]]] == 0
    )
    sparse_sources = sorted(
        doc["_doc_key"] for doc in documents
        if len(doc["metadata"].get("sources", [])) < MIN_SOURCE_REFERENCES
    )

    blind_spots = []
    for row in category_rows:
        if row["evidence_ratio"] < SPARSE_EVIDENCE_THRESHOLD:
            blind_spots.append({
                "code": "EVIDENCE_SPARSE_CATEGORY",
                "severity": "warn",
                "scope": row["category"],
                "value": row["evidence_ratio"],
                "threshold": SPARSE_EVIDENCE_THRESHOLD,
                "evidence": row["document_ids"],
                "note": "领域内关联缺少明确证据的比例超过阈值",
            })
        if row["cross_category_evidenced_edges"] == 0:
            blind_spots.append({
                "code": "SILO_CATEGORY",
                "severity": "warn",
                "scope": row["category"],
                "value": 0,
                "threshold": 1,
                "evidence": row["document_ids"],
                "note": "该领域没有任何指向其他领域的带证据联结",
            })
    if unlinked_documents:
        blind_spots.append({
            "code": "UNLINKED_DOCUMENT",
            "severity": "warn",
            "scope": "graph",
            "value": len(unlinked_documents),
            "threshold": 0,
            "evidence": unlinked_documents,
            "note": "典籍实体在统一图谱中没有任何带证据的入边或出边",
        })
    if sparse_sources:
        blind_spots.append({
            "code": "SOURCE_SPARSE_DOCUMENT",
            "severity": "info",
            "scope": "documents",
            "value": len(sparse_sources),
            "threshold": MIN_SOURCE_REFERENCES,
            "evidence": sparse_sources,
            "note": "典籍的文献依据少于两条",
        })
    if orphan_tags:
        blind_spots.append({
            "code": "ORPHAN_TAG",
            "severity": "info",
            "scope": "tags",
            "value": len(orphan_tags),
            "threshold": 0,
            "evidence": [item["tag"] for item in orphan_tags[:8]],
            "note": "仅被单篇典籍使用的标签（evidence 为前 8 项示例，完整列表见 orphan_tags）",
        })

    evidenced_docs = sum(
        1 for doc in documents
        if doc["_doc_key"] in doc_entity
        and (inbound[doc_entity[doc["_doc_key"]]] + outbound[doc_entity[doc["_doc_key"]]]) > 0
    )
    linked_categories = sum(
        1 for row in category_rows if row["cross_category_evidenced_edges"] > 0
    )
    shared_tag_count = sum(1 for count in tag_df.values() if count >= 2)
    evidenced_edge_ratio = _round(
        sum(1 for edge in graph.edges if edge.evidence.strip()) / len(graph.edges)
    ) if graph.edges else 0.0
    coverage_score = _round(100 * (
        0.4 * (evidenced_docs / len(documents) if documents else 0.0)
        + 0.3 * (linked_categories / len(category_rows) if category_rows else 0.0)
        + 0.3 * (shared_tag_count / len(tag_df) if tag_df else 0.0)
    ), 2)

    return {
        "documents": len(documents),
        "categories": category_rows,
        "evidenced_edge_ratio": evidenced_edge_ratio,
        "evidenced_documents": evidenced_docs,
        "linked_categories": linked_categories,
        "unique_tags": len(tag_df),
        "shared_tags": shared_tag_count,
        "orphan_tags": orphan_tags,
        "unlinked_documents": unlinked_documents,
        "blind_spots": blind_spots,
        "coverage_score": coverage_score,
        "doc_entity_map": doc_entity,
        "inbound": inbound,
        "tag_citations": tag_citations,
    }


def _citation_decay(documents: list[dict], coverage: dict, *,
                    as_of_year: int, half_life_years: float) -> dict:
    doc_entity = coverage["doc_entity_map"]
    inbound = coverage["inbound"]
    tag_citations = coverage["tag_citations"]
    rows = []
    for doc in sorted(documents, key=lambda item: item["_doc_key"]):
        raw = doc["metadata"].get("era", "")
        points = parse_era_points(raw)
        year = points[0] if points else None
        age = (as_of_year - year) if year is not None else None
        decay_weight = (
            _round(2.0 ** (-max(0, age) / half_life_years), 6)
            if age is not None else None
        )
        entity = doc_entity.get(doc["_doc_key"])
        cited = inbound[entity] if entity else 0
        shared = tag_citations[doc["_doc_key"]]
        reach = cited + shared
        rows.append({
            "doc": doc["_doc_key"],
            "title": doc["title"],
            "era_raw": raw,
            "era_span": [points[0], points[-1]] if points else None,
            "representative_year": year,
            "cohort": cohort_for_year(year),
            "age_years": age,
            "inbound_evidenced": cited,
            "tag_citations": shared,
            "reference_reach": reach,
            "decay_weight": decay_weight,
            "weighted_reach": (
                _round(reach * decay_weight, 4) if decay_weight is not None else None
            ),
        })

    cohort_rows = []
    for name in COHORTS:
        members = [row for row in rows if row["cohort"] == name]
        if not members:
            cohort_rows.append({
                "cohort": name, "documents": 0, "mean_inbound_evidenced": 0.0,
                "mean_tag_citations": 0.0, "mean_reference_reach": 0.0,
                "mean_decay_weight": None, "mean_weighted_reach": None,
                "retention_ratio": None,
            })
            continue
        dated = [row["decay_weight"] for row in members if row["decay_weight"] is not None]
        weighted = [row["weighted_reach"] for row in members if row["weighted_reach"] is not None]
        cohort_rows.append({
            "cohort": name,
            "documents": len(members),
            "mean_inbound_evidenced": _round(
                sum(row["inbound_evidenced"] for row in members) / len(members)
            ),
            "mean_tag_citations": _round(
                sum(row["tag_citations"] for row in members) / len(members)
            ),
            "mean_reference_reach": _round(
                sum(row["reference_reach"] for row in members) / len(members)
            ),
            "mean_decay_weight": _round(sum(dated) / len(dated), 6) if dated else None,
            "mean_weighted_reach": _round(sum(weighted) / len(weighted)) if weighted else None,
            "retention_ratio": None,
        })
    max_weighted = max(
        (row["mean_weighted_reach"] for row in cohort_rows
         if row["mean_weighted_reach"] is not None),
        default=None,
    )
    if max_weighted is not None and max_weighted > 0:
        for row in cohort_rows:
            if row["mean_weighted_reach"] is not None:
                row["retention_ratio"] = _round(row["mean_weighted_reach"] / max_weighted)

    total_reach = sum(row["reference_reach"] for row in rows)
    total_weighted = sum(row["weighted_reach"] or 0.0 for row in rows)
    dated_count = sum(1 for row in rows if row["representative_year"] is not None)
    top_cited = sorted(
        rows, key=lambda row: (-row["reference_reach"], row["doc"])
    )[:5]
    most_decayed = sorted(
        [row for row in rows if row["weighted_reach"] is not None],
        key=lambda row: (row["weighted_reach"], row["representative_year"] or 0, row["doc"]),
    )[:5]
    return {
        "as_of_year": as_of_year,
        "half_life_years": half_life_years,
        "parsed_years": dated_count,
        "undated_documents": len(rows) - dated_count,
        "decay_index": _round(1 - total_weighted / total_reach) if total_reach else 0.0,
        "total_reference_reach": total_reach,
        "total_weighted_reach": _round(total_weighted),
        "cohorts": cohort_rows,
        "documents": rows,
        "most_referenced": [
            {"doc": row["doc"], "reference_reach": row["reference_reach"]}
            for row in top_cited
        ],
        "most_decayed": [
            {"doc": row["doc"], "era_raw": row["era_raw"],
             "weighted_reach": row["weighted_reach"]}
            for row in most_decayed
        ],
        "note": (
            "仅统计已封印档案内部的带证据入边与精确共享标签引用，按典籍年代起点施加"
            "显式半衰期衰减；不代表外部真实引用次数，非数值年代不参与加权。"
        ),
    }


def _language_balance(documents: list[dict], reader: ArkReader,
                      corpus_seal: str | None,
                      corpus_verified: bool | None) -> dict:
    catalog = None
    if corpus_seal is not None and (reader.root / "translations" / "catalog.json").exists():
        catalog = ParallelCorpus.load(reader.root).catalog()
    total = len(documents)
    translated_keys: set[str] = set()
    langs: list[str] = []
    counts: Counter[str] = Counter()
    if catalog is not None:
        langs = sorted(set(catalog.get("languages", [])))
        counts = Counter(catalog.get("counts", {}))
        translated_keys = {
            record.get("source_id") or record.get("id")
            for record in catalog.get("records", [])
        }

    source_lang = catalog.get("source_lang", "zh") if catalog else "zh"
    lang_rows = [{
        "lang": source_lang,
        "origin": "original",
        "documents": total,
        "coverage_ratio": 1.0,
        "share": 0.0,
    }]
    for lang in langs:
        count = int(counts.get(lang, 0))
        lang_rows.append({
            "lang": lang,
            "origin": "translation",
            "documents": count,
            "coverage_ratio": _round(count / total) if total else 0.0,
            "share": 0.0,
        })
    denom = sum(row["documents"] for row in lang_rows)
    if denom:
        for row in lang_rows:
            row["share"] = _round(row["documents"] / denom, 6)

    entropy = -sum(
        row["share"] * math.log(row["share"])
        for row in lang_rows if row["share"] > 0
    )
    balance_index = _round(
        entropy / math.log(len(lang_rows)) if len(lang_rows) > 1 else 1.0
    )
    target_ratios = [row["coverage_ratio"] for row in lang_rows if row["origin"] == "translation"]
    min_coverage = min(target_ratios) if target_ratios else (1.0 if total else 0.0)
    untranslated = [
        {"doc": doc["_doc_key"], "title": doc["title"],
         "category": doc["metadata"].get("category", "未分类")}
        for doc in sorted(documents, key=lambda item: item["_doc_key"])
        if doc["_doc_key"] not in translated_keys
    ]
    return {
        "source_language": source_lang,
        "corpus_seal": corpus_seal,
        "corpus_verified": corpus_verified,
        "total_documents": total,
        "languages": lang_rows,
        "balance_index": balance_index,
        "min_translation_coverage": _round(min_coverage),
        "language_health": _round(100 * balance_index * min_coverage, 2),
        "untranslated_count": len(untranslated),
        "untranslated": untranslated,
        "note": "balance_index 为语种槽位分布的归一化香农熵；language_health 再乘以最低译本覆盖率。",
    }


def build_dashboard(reader: ArkReader, *, as_of: str | None = None,
                    half_life_years: float = DEFAULT_HALF_LIFE_YEARS,
                    verify: bool = True) -> dict:
    """Compute a fully decomposed, reproducible ARK-DASHBOARD/1 report."""

    as_of, half_life_years = _validate(as_of or _default_as_of(reader), half_life_years)
    verification = reader.verify() if verify else {"ok": True}
    if not verification["ok"]:
        raise ValueError("Cannot measure an unverified Ark: " + "; ".join(verification["errors"]))

    unified = build_unified_graph(reader, verify=False)
    documents = _documents(reader)
    coverage = _coverage(documents, unified)
    citation_decay = _citation_decay(
        documents, coverage,
        as_of_year=int(as_of[:4]), half_life_years=half_life_years,
    )
    corpus_seal = None
    corpus_verified = None
    if (reader.root / "translations" / "catalog.json").exists():
        catalog = ParallelCorpus.load(reader.root).catalog()
        corpus_seal = catalog["corpus_seal"]
        corpus_verified = ParallelCorpus.load(reader.root).verify(
            source_docs=None, volume_digest=reader.manifest["payload_digest"]
        )["ok"]
    language_balance = _language_balance(documents, reader, corpus_seal, corpus_verified)

    core = {
        "format": FORMAT,
        "bindings": {
            "genesis_seal": reader.seal,
            "root_cid": reader.manifest["root_cid"],
            "chronicle_tip": reader.manifest["chronicle_tip"],
            "graph_cid": unified.graph_cid,
            "corpus_seal": corpus_seal,
        },
        "parameters": {
            "as_of": as_of,
            "half_life_years": half_life_years,
            "sparse_evidence_threshold": SPARSE_EVIDENCE_THRESHOLD,
            "min_source_references": MIN_SOURCE_REFERENCES,
        },
        "metrics": {
            "headline": {
                "documents": coverage["documents"],
                "categories": len(coverage["categories"]),
                "entities": unified.graph.stats()["entities"],
                "edges": unified.graph.stats()["edges"],
                "evidenced_edge_ratio": coverage["evidenced_edge_ratio"],
                "cross_epoch_bridges": len(unified.bridges),
                "coverage_score": coverage["coverage_score"],
                "decay_index": citation_decay["decay_index"],
                "language_health": language_balance["language_health"],
                "blind_spot_count": len(coverage["blind_spots"]),
                "untranslated_count": language_balance["untranslated_count"],
            },
            "coverage": {
                key: value for key, value in coverage.items()
                if key not in ("doc_entity_map", "inbound", "tag_citations")
            },
            "citation_decay": citation_decay,
            "language_balance": language_balance,
        },
        "note": (
            "本仪表盘衡量已封印档案内部的证据结构、年代分布与语种覆盖，"
            "不主张人类知识完备、不代表外部引用统计，也不把「未检出盲区」写成「全局完备」。"
        ),
    }
    return dict(core, report_id=CID_PREFIX + hash_bytes(canonical_json(core)).hex())


def verify_dashboard_report(report: dict, reader: ArkReader, *,
                            expected_as_of: str | None = None,
                            expected_half_life_years: float | None = None) -> dict:
    """Independently recompute every field and compare against a stored report.

    Callers may pin ``expected_as_of`` / ``expected_half_life_years`` to verify
    that a report was produced under specific evaluation parameters.
    """

    errors: list[str] = []
    parameters = report.get("parameters") or {}
    try:
        computed = build_dashboard(
            reader,
            as_of=parameters.get("as_of"),
            half_life_years=parameters.get("half_life_years", DEFAULT_HALF_LIFE_YEARS),
        )
    except (ValueError, KeyError, TypeError) as exc:
        return {"ok": False, "errors": [f"cannot recompute report: {exc}"]}

    own_core = {key: value for key, value in report.items() if key != "report_id"}
    own_id = CID_PREFIX + hash_bytes(canonical_json(own_core)).hex()
    if report.get("format") != FORMAT:
        errors.append("format mismatch")
    if report.get("report_id") != own_id:
        errors.append("core digest mismatch")
    if report.get("report_id") != computed["report_id"]:
        errors.append("report_id mismatch")
    if expected_as_of is not None and parameters.get("as_of") != expected_as_of:
        errors.append("as_of mismatch")
    if (expected_half_life_years is not None
            and parameters.get("half_life_years") != expected_half_life_years):
        errors.append("half_life_years mismatch")
    for key in ("bindings", "parameters", "metrics", "note"):
        if report.get(key) != computed[key]:
            errors.append(f"{key} mismatch")
    return {
        "ok": not errors,
        "format": FORMAT,
        "report_id": report.get("report_id"),
        "computed_report_id": computed["report_id"],
        "errors": errors,
    }
