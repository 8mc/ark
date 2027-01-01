"""Command-line interface for the Perennial Knowledge Ark."""

from __future__ import annotations

import argparse
import functools
import json
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ark import GENESIS_EPOCH, __version__
from ark.core.ark import ArkBuilder, ArkReader, ArkVolume
from ark.core.chronicle import Chronicle
from ark.core.graph import KnowledgeGraph
from ark.knowledge.genesis import genesis_volume
from ark.web.export import export_html


def _print_json(data: object) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.path)
    root.mkdir(parents=True, exist_ok=True)
    Chronicle().save(root / "chronicle.json")
    print(f"已初始化方舟目录：{root.resolve()}")
    return 0


def cmd_seal(args: argparse.Namespace) -> int:
    root = Path(args.path)
    if args.genesis:
        volume = genesis_volume()
    else:
        volume = ArkVolume(name=args.name, description=args.description or "自定义方舟卷")
    manifest = ArkBuilder(args.data_shards, args.total_shards).build(volume, root)
    report = ArkReader(root).verify()
    result = {
        "name": manifest["name"],
        "genesis_seal": manifest["genesis_seal"],
        "root_cid": manifest["root_cid"],
        "merkle_root": manifest["merkle_root"],
        "stats": manifest["stats"],
        "verified": report["ok"],
    }
    if args.html:
        out = export_html(root, args.html)
        result["reader_html"] = str(Path(out).resolve())
    _print_json(result)
    return 0 if report["ok"] else 1


def cmd_verify(args: argparse.Namespace) -> int:
    report = ArkReader(args.path).verify()
    _print_json(report)
    return 0 if report["ok"] else 1


def cmd_search(args: argparse.Namespace) -> int:
    reader = ArkReader(args.path)
    query = " ".join(args.query)
    if args.lang or args.all:
        hits = reader.search_multilingual(query, args.limit, lang=args.lang)
    else:
        hits = reader.search(query, args.limit)
    _print_json(hits)
    return 0


def cmd_corpus_attach(args: argparse.Namespace) -> int:
    from ark.knowledge.multilingual import attach_english_corpus

    corpus = attach_english_corpus(args.path)
    catalog = corpus.catalog()
    _print_json({
        "corpus_seal": catalog["corpus_seal"],
        "languages": catalog["languages"],
        "counts": catalog["counts"],
        "aligned_documents": catalog["aligned_documents"],
    })
    return 0


def cmd_corpus_verify(args: argparse.Namespace) -> int:
    from ark.core.multilingual import ParallelCorpus

    reader = ArkReader(args.path)
    payload = reader.restore_payload()
    from ark.core.index import Document

    docs = [
        Document(id=d["id"], title=d["title"], body=d["body"],
                 tags=tuple(d.get("tags", [])), metadata=d.get("metadata", {}))
        for d in payload["documents"]
    ]
    report = ParallelCorpus.load(args.path).verify(
        source_docs=docs, volume_digest=reader.manifest["payload_digest"]
    )
    _print_json(report)
    return 0 if report["ok"] else 1


def cmd_etch_plates(args: argparse.Namespace) -> int:
    from ark.etch import make_etching_set

    manifest = make_etching_set(
        args.path, args.output, cols=args.cols, rows=args.rows, cell_mm=args.cell
    )
    summary = {k: v for k, v in manifest.items() if k != "plates"}
    summary["output"] = str(Path(args.output).resolve())
    _print_json(summary)
    return 0


def cmd_etch_verify(args: argparse.Namespace) -> int:
    from ark.etch import restore_from_plate_svgs

    plate_dir = Path(args.path)
    if args.plates:
        files = [Path(x) for x in args.plates.split(",")]
    else:
        files = sorted(plate_dir.glob("*.svg"))
    result = restore_from_plate_svgs(files)
    _print_json({
        "plates_read": len(files),
        "shards_used": result["shards_used"],
        "payload_digest": result["payload_digest"],
        "payload_bytes": len(result["payload"]),
    })
    return 0


def cmd_graph(args: argparse.Namespace) -> int:
    reader = ArkReader(args.path)
    unified_summary = None
    if args.all:
        from ark.core.unified import build_unified_graph

        try:
            projection = build_unified_graph(reader)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        kg = projection.graph
        unified_summary = projection.stats()
    else:
        data = reader.restore_payload()
        kg = KnowledgeGraph.from_dict(data["graph"])
    if args.paths:
        start, end = args.paths
        routes = kg.paths(start, end, args.max_depth)
        _print_json(routes)
        return 0 if routes else 1
    if args.entity:
        if args.entity not in kg.entities:
            print(f"未知实体：{args.entity}", file=sys.stderr)
            return 1
        neighbors = [
            {"relation": e.relation, "direction": "out" if e.source == args.entity else "in",
             "other": e.target if e.source == args.entity else e.source, "evidence": e.evidence}
            for other, e in kg.neighbors(args.entity)
        ]
        _print_json({"entity": kg.entities[args.entity].to_dict(), "neighbors": neighbors})
        return 0
    result = kg.stats()
    if unified_summary is not None:
        result.update({
            "scope": "unified",
            "epochs": unified_summary["epochs"],
            "bridge_edges": unified_summary["bridge_edges"],
            "graph_cid": unified_summary["graph_cid"],
        })
    _print_json(result)
    return 0


def _reason_graph(path: str, unified: bool) -> tuple[KnowledgeGraph, str, str]:
    from ark.core.unified import build_unified_graph

    reader = ArkReader(path)
    report = reader.verify()
    if not report["ok"]:
        raise ValueError("Cannot reason over an unverified Ark: " + "; ".join(report["errors"]))
    if unified:
        projection = build_unified_graph(reader, verify=False)
        return projection.graph, reader.seal, "unified"
    payload = reader.restore_payload()
    return KnowledgeGraph.from_dict(payload["graph"]), reader.seal, "volume"


def _emit_reason_report(report: dict, output: str | None = None) -> None:
    if output:
        Path(output).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    _print_json(report)


def cmd_reason_path(args: argparse.Namespace) -> int:
    from ark.core.reasoning import build_report

    try:
        graph, seal, scope = _reason_graph(args.ark_path, args.all)
        report = build_report(
            graph,
            mode="path",
            seal=seal,
            scope=scope,
            start=args.start,
            end=args.end,
            max_depth=args.max_depth,
            max_paths=args.max_paths,
            require_evidence=not args.allow_empty_evidence,
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        _print_json({"ok": False, "format": "ARK-REASON/1", "error": str(exc)})
        return 1
    _emit_reason_report(report, args.out)
    return 0 if report["result"]["status"] == "answered" else 1


def cmd_reason_ask(args: argparse.Namespace) -> int:
    from ark.core.reasoning import build_report

    try:
        graph, seal, scope = _reason_graph(args.ark_path, args.all)
        report = build_report(
            graph,
            mode="ask",
            seal=seal,
            scope=scope,
            question=" ".join(args.question),
            start=args.start,
            end=args.end,
            max_depth=args.max_depth,
            max_paths=args.max_paths,
            require_evidence=not args.allow_empty_evidence,
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        _print_json({"ok": False, "format": "ARK-REASON/1", "error": str(exc)})
        return 1
    _emit_reason_report(report, args.out)
    return 0 if report["result"]["status"] == "answered" else 1


def cmd_reason_contradictions(args: argparse.Namespace) -> int:
    from ark.core.reasoning import build_report

    try:
        graph, seal, scope = _reason_graph(args.ark_path, args.all)
        report = build_report(graph, mode="contradictions", seal=seal, scope=scope)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        _print_json({"ok": False, "format": "ARK-REASON/1", "error": str(exc)})
        return 1
    _emit_reason_report(report, args.out)
    return 0


def cmd_reason_verify(args: argparse.Namespace) -> int:
    from ark.core.reasoning import verify_report

    try:
        report = json.loads(Path(args.report).read_text(encoding="utf-8"))
        graph, seal, _ = _reason_graph(args.path, report.get("scope") == "unified")
        result = verify_report(report, graph, expected_seal=seal)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        _print_json({"ok": False, "format": "ARK-REASON/1", "error": str(exc)})
        return 1
    _print_json(result)
    return 0 if result["ok"] else 1


def _dashboard_text(report: dict) -> str:
    metrics = report["metrics"]
    head = metrics["headline"]
    coverage = metrics["coverage"]
    decay = metrics["citation_decay"]
    balance = metrics["language_balance"]
    lines = [
        "ARK-DASHBOARD/1 · 文明仪表盘",
        f"报告 ID   : {report['report_id']}",
        f"创世封印  : {report['bindings']['genesis_seal']}",
        f"评估基准  : as_of={report['parameters']['as_of']} · 半衰期={report['parameters']['half_life_years']} 年",
        f"档案规模  : {head['documents']} 篇典籍 / {head['categories']} 个领域 / "
        f"{head['entities']} 节点 / {head['edges']} 联结（带证据 {head['evidenced_edge_ratio']:.2%}）",
        f"覆盖评分  : {head['coverage_score']} / 100（盲区 {head['blind_spot_count']} 项）",
        f"引用衰减  : {head['decay_index']:.2%}（{decay['parsed_years']} 篇可数值化年代 / "
        f"{decay['undated_documents']} 篇非数值年代）",
        f"语种健康  : {head['language_health']} / 100（未译 {head['untranslated_count']} 篇）",
        "",
        "覆盖盲区：",
    ]
    for spot in coverage["blind_spots"]:
        lines.append(f"  - [{spot['severity']}] {spot['code']} · {spot['scope']} = {spot['value']} · {spot['note']}")
    lines.append("")
    lines.append("年代队列（按半衰期加权留存）：")
    for row in decay["cohorts"]:
        if row["documents"]:
            retention = "—" if row["retention_ratio"] is None else f"{row['retention_ratio']:.2%}"
            lines.append(f"  - {row['cohort']}: {row['documents']} 篇 · 平均引用 {row['mean_reference_reach']} · 留存 {retention}")
    lines.append("")
    lines.append("语种槽位：")
    for row in balance["languages"]:
        lines.append(f"  - {row['lang']} ({row['origin']}): {row['documents']} 篇 · 覆盖 {row['coverage_ratio']:.2%} · 占比 {row['share']:.2%}")
    lines.append("")
    lines.append(report["note"])
    return "\n".join(lines)


def cmd_dashboard_report(args: argparse.Namespace) -> int:
    from ark.core.dashboard import build_dashboard

    try:
        report = build_dashboard(
            ArkReader(args.path),
            as_of=args.as_of,
            half_life_years=args.half_life,
        )
        if args.out:
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        _print_json({"ok": False, "format": "ARK-DASHBOARD/1", "error": str(exc)})
        return 1
    if args.text:
        print(_dashboard_text(report))
    else:
        _print_json(report)
    return 0


def cmd_dashboard_verify(args: argparse.Namespace) -> int:
    from ark.core.dashboard import verify_dashboard_report

    try:
        report = json.loads(Path(args.report).read_text(encoding="utf-8"))
        result = verify_dashboard_report(
            report, ArkReader(args.path),
            expected_as_of=args.as_of,
            expected_half_life_years=args.half_life,
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        _print_json({"ok": False, "format": "ARK-DASHBOARD/1", "error": str(exc)})
        return 1
    _print_json(result)
    return 0 if result["ok"] else 1


def cmd_split(args: argparse.Namespace) -> int:
    reader = ArkReader(args.path)
    keep = [int(x) for x in args.keep.split(",")] if args.keep else None
    dest = Path(args.output)
    reader.export_copy(dest, keep)
    _print_json({"destination": str(dest.resolve()), "shards": sorted(p.name for p in (dest / "shards").glob("*.ark"))})
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    reader = ArkReader(args.path)
    keep = [int(x) for x in args.keep.split(",")] if args.keep else None
    payload = reader.restore_payload(keep)
    _print_json({
        "name": payload["name"],
        "documents": len(payload["documents"]),
        "entities": len(payload["graph"]["entities"]),
        "edges": len(payload["graph"]["edges"]),
        "seal": reader.seal,
    })
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    reader = ArkReader(args.path)
    m = reader.manifest
    _print_json({
        "name": m["name"], "genesis_epoch": m["genesis_epoch"],
        "genesis_seal": m["genesis_seal"], "root_cid": m["root_cid"],
        "stats": m["stats"], "shards": m["shards"],
        "chronicle_epochs": len(reader.chronicle),
    })
    return 0


def cmd_epoch_append(args: argparse.Namespace) -> int:
    from ark.core.epochs import EpochArchivist
    from ark.core.graph import Edge, Entity, KnowledgeGraph
    from ark.core.index import Document

    documents: list[Document] = []
    graph = KnowledgeGraph()
    if args.documents:
        raw = json.loads(Path(args.documents).read_text(encoding="utf-8"))
        documents = [
            Document(
                id=item["id"], title=item["title"], body=item.get("body", ""),
                tags=tuple(item.get("tags", [])),
                metadata={"category": item.get("category", ""), "era": item.get("era", ""),
                          "sources": item.get("sources", [])},
            )
            for item in raw
        ]
        graph = KnowledgeGraph(
            [Entity(d.id, d.title, "concept", attributes={"doc": d.id}) for d in documents]
        )
    if args.graph:
        from ark.core.graph import KnowledgeGraph as KG
        graph = KG.from_dict(json.loads(Path(args.graph).read_text(encoding="utf-8")))
    volume = ArkVolume(
        name=args.name, description=args.description or f"追加纪元 · {args.name}",
        documents=documents, graph=graph, fixed_timestamp=args.timestamp,
    )
    receipt = EpochArchivist(args.path).append(
        volume, data_shards=args.data_shards, total_shards=args.total_shards,
    )
    _print_json(receipt.to_dict())
    return 0


def cmd_witness_keygen(args: argparse.Namespace) -> int:
    from ark.core.witness import Ed25519KeyPair

    seed = bytes.fromhex(args.seed) if args.seed else None
    kp = Ed25519KeyPair.generate(seed)
    _print_json({"seed": kp.seed.hex(), "public_key": kp.public_key.hex()})
    return 0


def cmd_witness_sign(args: argparse.Namespace) -> int:
    from ark.core.witness import Ed25519KeyPair, WitnessStatement

    path = Path(args.statement)
    stmt = WitnessStatement.load(path)
    kp = Ed25519KeyPair(bytes.fromhex(args.seed))
    sig = stmt.add_signature(kp, args.signer)
    stmt.save(args.out or path)
    _print_json({"signer": sig.signer, "sig": sig.signature, "verification": stmt.verify()})
    return 0


def cmd_witness_verify(args: argparse.Namespace) -> int:
    from ark.core.witness import WitnessStatement

    report = WitnessStatement.load(args.statement).verify()
    _print_json(report)
    return 0 if report["ok"] else 1


def cmd_anchor_request(args: argparse.Namespace) -> int:
    from ark.core.anchor import anchor_notice, anchor_request

    seal = args.seal
    if seal is None:
        if not args.path:
            print("需要提供方舟目录，或使用 --seal 直接指定封印", file=sys.stderr)
            return 1
        manifest = json.loads(
            (Path(args.path) / "manifest.json").read_text(encoding="utf-8")
        )
        seal = manifest["genesis_seal"]
    if args.text:
        print(anchor_notice(seal))
        return 0
    request = anchor_request(seal)
    if args.out:
        Path(args.out).write_text(
            json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    _print_json(request)
    return 0


def cmd_anchor_verify(args: argparse.Namespace) -> int:
    from ark.core.anchor import AnchorReceipt, anchor_summary

    try:
        receipt = AnchorReceipt.load(args.receipt)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        _print_json({"ok": False, "errors": [f"无法读取回执: {exc}"]})
        return 1
    seal = args.seal
    if args.path:
        manifest = json.loads(
            (Path(args.path) / "manifest.json").read_text(encoding="utf-8")
        )
        seal = manifest["genesis_seal"]
    report = receipt.verify(seal=seal)
    report["summary"] = anchor_summary(receipt)
    _print_json(report)
    return 0 if report["ok"] else 1


def cmd_anchor_attest(args: argparse.Namespace) -> int:
    from datetime import datetime, timezone

    from ark.core.anchor import attested_receipt
    from ark.core.witness import Ed25519KeyPair

    manifest = json.loads((Path(args.path) / "manifest.json").read_text(encoding="utf-8"))
    seal = manifest["genesis_seal"]
    keypair = Ed25519KeyPair(bytes.fromhex(args.seed))
    receipt = attested_receipt(
        seal, keypair,
        anchored_at=args.anchored_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        medium=args.medium, reference=args.reference, note=args.note or "",
    )
    out = Path(args.out)
    receipt.save(out)
    report = receipt.verify(seal=seal)
    report["out"] = str(out.resolve())
    _print_json(report)
    return 0 if report["ok"] else 1


def cmd_fork_compare(args: argparse.Namespace) -> int:
    from ark.core.fork import ForkError, load_branch, resolve_fork

    try:
        a = load_branch(args.a)
        b = load_branch(args.b)
        resolution = resolve_fork(a, b)
    except (ForkError, OSError, ValueError, KeyError) as exc:
        _print_json({"ok": False, "error": str(exc)})
        return 1
    if args.out:
        resolution.save(args.out)
    data = {"ok": True}
    data.update(resolution.to_dict())
    _print_json(data)
    return 0


def _load_seed_cert(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def cmd_seed_image(args: argparse.Namespace) -> int:
    from ark.core.seed import build_seed

    extra = [(target, Path(src)) for target, src in (args.include or [])]
    bundle = build_seed(
        args.path, name=args.name, piece_length=args.piece_size, extra=extra
    )
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(bundle.image)
    if args.torrent:
        tor = Path(args.torrent)
        tor.parent.mkdir(parents=True, exist_ok=True)
        tor.write_bytes(bundle.torrent)
    cert_path = args.cert or str(out) + ".seed.json"
    Path(cert_path).write_text(
        json.dumps(bundle.certificate, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _print_json({
        "ok": True,
        "image": str(out.resolve()),
        "image_cid": bundle.certificate["image"]["cid"],
        "image_size": len(bundle.image),
        "certificate": str(Path(cert_path).resolve()),
        "torrent": str(Path(args.torrent).resolve()) if args.torrent else None,
        "seed_id": bundle.seed_id,
        "ark": bundle.certificate["ark"],
        "magnet": bundle.magnet,
        "pieces": bundle.certificate["pieces"]["count"],
    })
    return 0


def cmd_seed_verify(args: argparse.Namespace) -> int:
    from ark.core.ark import ArkReader
    from ark.core.seed import extract_image, verify_image

    cert = _load_seed_cert(args.cert)
    image = Path(args.image).read_bytes()
    report = verify_image(image, cert)
    if args.path:
        manifest = json.loads(
            (Path(args.path) / "manifest.json").read_text(encoding="utf-8")
        )
        report["ark_matches_path"] = cert["ark"] == manifest["genesis_seal"]
        report["ok"] = report["ok"] and report["ark_matches_path"]
    if report["ok"] and args.extract:
        written = extract_image(image, args.extract, certificate=cert)
        ark_report = ArkReader(args.extract).verify()
        report["extracted_files"] = len(written)
        report["embedded_ark"] = ark_report
        report["ok"] = report["ok"] and ark_report["ok"]
    _print_json(report)
    return 0 if report["ok"] else 1


def cmd_seed_magnet(args: argparse.Namespace) -> int:
    from ark.core.seed import magnet_uri

    cert = _load_seed_cert(args.cert)
    print(magnet_uri(
        cert["name"], cert["torrent"]["info_hash"], cert["ark"], cert["seed_id"],
        cert["image"]["size"],
    ))
    return 0


def cmd_seed_notice(args: argparse.Namespace) -> int:
    from ark.core.seed import seed_notice

    print(seed_notice(_load_seed_cert(args.cert)))
    return 0


def cmd_seed_inspect(args: argparse.Namespace) -> int:
    from ark.core.seed import parse_header

    data = Path(args.image).read_bytes()
    parsed = parse_header(data)
    header = parsed["header"]
    _print_json({
        "format": header["format"],
        "ark": header["ark"],
        "piece_length": header["piece_length"],
        "data_offset": parsed["data_offset"],
        "file_count": len(header["files"]),
        "image_size": len(data),
    })
    return 0


def cmd_optic_capture(args: argparse.Namespace) -> int:
    from ark.core.optic import capture_optical_plates

    report = capture_optical_plates(
        args.path, args.output, ppm=args.ppm, degradation=args.degrade,
        seed=args.seed, cols=args.cols, rows=args.rows, cell_mm=args.cell,
    )
    _print_json({
        "ok": True,
        "format": report["format"],
        "seal": report["seal"],
        "preset": report["preset"],
        "degradation": report["degradation"],
        "ppm": report["ppm"],
        "total_plates": report["total_plates"],
        "output": str(Path(args.output).resolve()),
    })
    return 0


def cmd_optic_verify(args: argparse.Namespace) -> int:
    from ark.core.optic import optical_notice, verify_optical_plates

    plates = [x for x in args.plates.split(",") if x] if args.plates else None
    try:
        report = verify_optical_plates(
            args.path, ppm=args.ppm, cols=args.cols, rows=args.rows,
            cell_mm=args.cell, plates=plates
        )
    except (OSError, ValueError, KeyError) as exc:
        _print_json({"ok": False, "error": str(exc)})
        return 1
    if args.text:
        print(optical_notice(report), end="")
    else:
        _print_json(report)
    return 0 if report["ok"] else 1


def cmd_print_book(args: argparse.Namespace) -> int:
    from ark.print import make_printable_book

    result = make_printable_book(
        args.path, args.output, chunk_size=args.chunk_size,
        ec=args.ec, qr_per_page=args.per_page,
    )
    _print_json(result)
    return 0


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


def cmd_serve(args: argparse.Namespace) -> int:
    root = Path(args.path).resolve()
    handler = functools.partial(_QuietHandler, directory=str(root))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"ARK 离线阅览服务已启动：http://{args.host}:{args.port}  （Ctrl+C 停止）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ark",
        description="ARK · 人类知识永续方舟 — 零依赖、离线优先、自验证的抗毁知识基础设施",
    )
    parser.add_argument("--version", action="version", version=f"ARK {__version__} · {GENESIS_EPOCH}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="初始化方舟目录")
    p.add_argument("path")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("seal", help="封装方舟（创世纪元或自定义卷）")
    p.add_argument("path", help="方舟输出目录")
    p.add_argument("--genesis", action="store_true", help="载入内置创世纪元知识典籍")
    p.add_argument("--name", default="CUSTOM", help="自定义卷名称")
    p.add_argument("--description", default="", help="自定义卷描述")
    p.add_argument("--data-shards", type=int, default=10, help="重建所需分片数 k")
    p.add_argument("--total-shards", type=int, default=16, help="总分片数 n")
    p.add_argument("--html", help="同时导出单文件离线 HTML 阅读器")
    p.set_defaults(func=cmd_seal)

    p = sub.add_parser("verify", help="验证完整性：CAS、Merkle、时间链、封印与分片恢复")
    p.add_argument("path")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("search", help="离线全文与语义检索")
    p.add_argument("path")
    p.add_argument("query", nargs="+")
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--all", action="store_true", help="同时检索附加纪元与并行语料")
    p.add_argument("--lang", choices=["zh", "en"], help="按语种检索并行语料（隐含 --all）")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("graph", help="知识图谱统计、邻域与最短路径")
    p.add_argument("path")
    p.add_argument("--all", action="store_true", help="合并创世与全部追加纪元，并计算全局 PageRank")
    p.add_argument("--entity", help="查看指定实体的关联")
    p.add_argument("--paths", nargs=2, metavar=("START", "END"), help="寻找两实体间最短路径")
    p.add_argument("--max-depth", type=int, default=4)
    p.set_defaults(func=cmd_graph)

    p = sub.add_parser("reason", help="ARK-REASON/1：证据路径问答、矛盾检测与报告复算")
    rp = p.add_subparsers(dest="reason_cmd", required=True)

    rp_path = rp.add_parser("path", help="输出两实体之间带完整证据的最短路径")
    rp_path.add_argument("ark_path", help="方舟目录")
    rp_path.add_argument("start", help="起点实体 ID")
    rp_path.add_argument("end", help="终点实体 ID")
    rp_path.add_argument("--all", action="store_true", help="在跨纪元统一图谱上推理")
    rp_path.add_argument("--max-depth", type=int, default=4)
    rp_path.add_argument("--max-paths", type=int, default=3)
    rp_path.add_argument("--allow-empty-evidence", action="store_true",
                         help="允许把没有 evidence 字段的结构边纳入路径（默认拒绝）")
    rp_path.add_argument("--out", help="将可复算报告写入 JSON")
    rp_path.set_defaults(func=cmd_reason_path)

    rp_ask = rp.add_parser("ask", help="从问题关键词解析端点并返回证据链，不生成无依据结论")
    rp_ask.add_argument("ark_path", help="方舟目录")
    rp_ask.add_argument("question", nargs="+", help="自然语言问题")
    rp_ask.add_argument("--from", dest="start", help="显式指定起点实体 ID")
    rp_ask.add_argument("--to", dest="end", help="显式指定终点实体 ID")
    rp_ask.add_argument("--all", action="store_true", help="在跨纪元统一图谱上推理")
    rp_ask.add_argument("--max-depth", type=int, default=4)
    rp_ask.add_argument("--max-paths", type=int, default=3)
    rp_ask.add_argument("--allow-empty-evidence", action="store_true",
                        help="允许把没有 evidence 字段的结构边纳入路径（默认拒绝）")
    rp_ask.add_argument("--out", help="将可复算报告写入 JSON")
    rp_ask.set_defaults(func=cmd_reason_ask)

    rp_conflicts = rp.add_parser("contradictions", help="检测显式矛盾关系、相反 claim polarity 与单列张力")
    rp_conflicts.add_argument("ark_path", help="方舟目录")
    rp_conflicts.add_argument("--all", action="store_true", help="在跨纪元统一图谱上检测")
    rp_conflicts.add_argument("--out", help="将可复算报告写入 JSON")
    rp_conflicts.set_defaults(func=cmd_reason_contradictions)

    rp_verify = rp.add_parser("verify", help="用方舟图谱独立重放并核验 ARK-REASON/1 报告")
    rp_verify.add_argument("report", help="待验证的推理报告 JSON")
    rp_verify.add_argument("--path", required=True, help="方舟目录")
    rp_verify.set_defaults(func=cmd_reason_verify)

    p = sub.add_parser("dashboard", help="ARK-DASHBOARD/1：覆盖盲区、典籍引用衰减与语种不平衡")
    dp = p.add_subparsers(dest="dashboard_cmd", required=True)

    dp_report = dp.add_parser("report", help="生成可复算的文明仪表盘报告")
    dp_report.add_argument("path", help="方舟目录")
    dp_report.add_argument("--as-of", help="评估基准日期 YYYY-MM-DD（默认取创世时间链首条时间戳）")
    dp_report.add_argument("--half-life", type=float, default=100.0,
                           help="引用衰减半衰期（年，默认 100）")
    dp_report.add_argument("--out", help="将报告写入 JSON")
    dp_report.add_argument("--text", action="store_true", help="输出人类可读摘要")
    dp_report.set_defaults(func=cmd_dashboard_report)

    dp_verify = dp.add_parser("verify", help="用已封印方舟独立重放并核验仪表盘报告")
    dp_verify.add_argument("report", help="待验证的仪表盘报告 JSON")
    dp_verify.add_argument("--path", required=True, help="方舟目录")
    dp_verify.add_argument("--as-of", help="要求报告使用该评估基准日期 YYYY-MM-DD")
    dp_verify.add_argument("--half-life", type=float, help="要求报告使用该衰减半衰期（年）")
    dp_verify.set_defaults(func=cmd_dashboard_verify)

    p = sub.add_parser("split", help="导出仅含指定分片的便携副本")
    p.add_argument("path")
    p.add_argument("output")
    p.add_argument("--keep", help="逗号分隔的分片编号，如 0,2,5,7")
    p.set_defaults(func=cmd_split)

    p = sub.add_parser("restore", help="从指定分片恢复并核验载荷")
    p.add_argument("path")
    p.add_argument("--keep", help="逗号分隔的分片编号")
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser("stats", help="查看方舟统计与创世封印")
    p.add_argument("path")
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("serve", help="启动本地离线阅览服务")
    p.add_argument("path")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("epoch", help="增量纪元管理")
    ep = p.add_subparsers(dest="epoch_cmd", required=True)
    p = ep.add_parser("append", help="在既有时间链上追加一枚新纪元")
    p.add_argument("path")
    p.add_argument("--name", required=True, help="新纪元卷名")
    p.add_argument("--description", default="")
    p.add_argument("--documents", help="典籍 JSON 文件（数组）")
    p.add_argument("--graph", help="图谱 JSON 文件（entities/edges）")
    p.add_argument("--data-shards", type=int, default=10)
    p.add_argument("--total-shards", type=int, default=16)
    p.add_argument("--timestamp", help="固定纪元时间戳（用于可复现封印）")
    p.set_defaults(func=cmd_epoch_append)

    p = sub.add_parser("corpus", help="多语并行典籍：挂接、校验与检索")
    cp = p.add_subparsers(dest="corpus_cmd", required=True)
    p = cp.add_parser("attach", help="将英文全译语料挂接到方舟（不改写创世封印）")
    p.add_argument("path")
    p.set_defaults(func=cmd_corpus_attach)
    p = cp.add_parser("verify", help="校验译本与原文的 CID 锚定关系")
    p.add_argument("path")
    p.set_defaults(func=cmd_corpus_verify)

    p = sub.add_parser("etch", help="金属/胶片蚀刻蓝图（ARK-ETCH/1 点阵）")
    ep = p.add_subparsers(dest="etch_cmd", required=True)
    p = ep.add_parser("plates", help="生成全部蚀刻板 SVG（毫米单位）")
    p.add_argument("path")
    p.add_argument("output")
    p.add_argument("--cols", type=int, default=160)
    p.add_argument("--rows", type=int, default=160)
    p.add_argument("--cell", type=float, default=3.0, help="单元格边长（毫米）")
    p.set_defaults(func=cmd_etch_plates)
    p = ep.add_parser("verify", help="从蚀刻板几何回读并重建载荷")
    p.add_argument("path", help="蚀刻板目录")
    p.add_argument("--plates", help="逗号分隔的指定 SVG 文件（默认读取目录下全部）")
    p.set_defaults(func=cmd_etch_verify)

    p = sub.add_parser("witness", help="Ed25519 见证与阈值签名")
    wp = p.add_subparsers(dest="witness_cmd", required=True)
    p = wp.add_parser("keygen", help="生成 Ed25519 密钥对")
    p.add_argument("--seed", help="32 字节十六进制种子（省略则随机）")
    p.set_defaults(func=cmd_witness_keygen)
    p = wp.add_parser("sign", help="以指定见证人签署声明")
    p.add_argument("statement")
    p.add_argument("--seed", required=True)
    p.add_argument("--signer", required=True)
    p.add_argument("--out")
    p.set_defaults(func=cmd_witness_sign)
    p = wp.add_parser("verify", help="核验见证声明的阈值签名")
    p.add_argument("statement", nargs="?", default=str(
        Path(__file__).resolve().parents[1] / "witness" / "genesis-attestation.json"
    ), help="见证声明 JSON（默认校验仓库内置创世见证）")
    p.set_defaults(func=cmd_witness_verify)

    p = sub.add_parser("anchor", help="外部时间锚定：生成请求、验证回执与签署声明")
    ap = p.add_subparsers(dest="anchor_cmd", required=True)
    p = ap.add_parser("request", help="生成锚定请求（原像、SHA-256、SHA-256d 与 RFC 6962 叶哈希）")
    p.add_argument("path", nargs="?", help="方舟目录（省略时需 --seal）")
    p.add_argument("--seal", help="直接指定封印（ark1:...）")
    p.add_argument("--text", action="store_true", help="输出人类可读的公开锚定启事")
    p.add_argument("--out", help="将请求 JSON 写入文件")
    p.set_defaults(func=cmd_anchor_request)
    p = ap.add_parser("verify", help="离线验证外部锚定回执")
    p.add_argument("receipt", help="回执 JSON 文件")
    p.add_argument("--path", help="方舟目录（校验回执锚定的正是该方舟的创世封印）")
    p.add_argument("--seal", help="直接指定期望的封印")
    p.set_defaults(func=cmd_anchor_verify)
    p = ap.add_parser("attest", help="以外部见证方 Ed25519 密钥签署锚定声明")
    p.add_argument("path", help="方舟目录")
    p.add_argument("--seed", required=True, help="见证方 32 字节种子（hex）")
    p.add_argument("--medium", required=True, help="发布介质，如 newspaper / notary / library")
    p.add_argument("--reference", required=True, help="公开可查证线索，如期号、URL、馆藏号")
    p.add_argument("--anchored-at", help="声称的锚定时间（ISO 8601，默认当前 UTC）")
    p.add_argument("--note", help="备注")
    p.add_argument("--out", required=True, help="回执输出路径")
    p.set_defaults(func=cmd_anchor_attest)

    p = sub.add_parser("fork", help="分叉协商：比较两条合法时间链并给出确定性裁决")
    fp = p.add_subparsers(dest="fork_cmd", required=True)
    p = fp.add_parser("compare", help="比较两条时间链（chronicle.json 或方舟目录）")
    p.add_argument("a", help="分支 A：chronicle.json 或方舟目录")
    p.add_argument("b", help="分支 B：chronicle.json 或方舟目录")
    p.add_argument("--out", help="将裁决 JSON 写入文件")
    p.set_defaults(func=cmd_fork_compare)

    p = sub.add_parser("seed", help="磁盘镜像与种子分发（ARK-SEED/1：镜像、校验块、BEP 3 种子与磁力链接）")
    sp = p.add_subparsers(dest="seed_cmd", required=True)
    p = sp.add_parser("image", help="把方舟打包为可复现的自描述镜像与种子证书")
    p.add_argument("path", help="方舟目录")
    p.add_argument("output", help="镜像输出文件，如 /tmp/ark-genesis.img")
    p.add_argument("--torrent", help="同时写出无 tracker 的 BEP 3 .torrent 文件")
    p.add_argument("--cert", help="种子证书 JSON（默认 <output>.seed.json）")
    p.add_argument("--piece-size", type=int, default=16384, help="校验块大小（2 的幂，默认 16384）")
    p.add_argument("--name", default="ark-genesis-seed", help="种子名称")
    p.add_argument("--include", action="append", nargs=2, metavar=("TARGET", "SOURCE"),
                   help="附加单个文件到镜像，如 --include reader.html reader.html")
    p.set_defaults(func=cmd_seed_image)
    p = sp.add_parser("verify", help="逐块验证镜像、文件 CID、种子元数据，可选解包并验证内嵌方舟")
    p.add_argument("image")
    p.add_argument("--cert", required=True, help="种子证书 JSON")
    p.add_argument("--path", help="同时核对证书锚定的创世封印与指定方舟一致")
    p.add_argument("--extract", help="解包到指定目录并执行完整 ark verify")
    p.set_defaults(func=cmd_seed_verify)
    p = sp.add_parser("magnet", help="输出无 tracker 的磁力链接")
    p.add_argument("cert")
    p.set_defaults(func=cmd_seed_magnet)
    p = sp.add_parser("notice", help="输出可打印的图书馆种子编目声明")
    p.add_argument("cert")
    p.set_defaults(func=cmd_seed_notice)
    p = sp.add_parser("inspect", help="查看镜像头部信息")
    p.add_argument("image")
    p.set_defaults(func=cmd_seed_inspect)

    p = sub.add_parser("optic", help="ARK-OPTIC/1：离线光学回读与介质退化仿真")
    op = p.add_subparsers(dest="optic_cmd", required=True)
    p = op.add_parser("capture", help="把蚀刻板栅格化为退化 PNG 扫描件（含诊断参考板）")
    p.add_argument("path", help="方舟目录")
    p.add_argument("output", help="PNG 扫描件输出目录")
    p.add_argument("--ppm", type=float, default=2.0, help="每毫米像素数（默认 2.0）")
    p.add_argument("--degrade", default="light",
                   choices=["none", "light", "heavy", "corroded"], help="退化预设")
    p.add_argument("--seed", type=int, default=20261228, help="确定性随机种子")
    p.add_argument("--cols", type=int, default=160)
    p.add_argument("--rows", type=int, default=160)
    p.add_argument("--cell", type=float, default=3.0, help="单元格边长（毫米）")
    p.set_defaults(func=cmd_optic_capture)
    p = op.add_parser("verify", help="仅凭 PNG 像素定位基准点、采样比特并重建校验方舟")
    p.add_argument("path", help="PNG 扫描件目录")
    p.add_argument("--ppm", type=float, default=2.0, help="每毫米像素数（需与采集一致）")
    p.add_argument("--cols", type=int, default=160)
    p.add_argument("--rows", type=int, default=160)
    p.add_argument("--cell", type=float, default=3.0, help="单元格边长（毫米）")
    p.add_argument("--plates", help="逗号分隔的指定 PNG 文件（默认读取目录下全部）")
    p.add_argument("--text", action="store_true", help="输出人类可读的验收声明")
    p.set_defaults(func=cmd_optic_verify)

    p = sub.add_parser("print", help="纸质方舟：生成可扫描二维码档案册")
    pp = p.add_subparsers(dest="print_cmd", required=True)
    p = pp.add_parser("book", help="导出 A4 可打印 HTML 档案册")
    p.add_argument("path")
    p.add_argument("output")
    p.add_argument("--chunk-size", type=int, default=620)
    p.add_argument("--ec", default="L", choices=["L", "M", "Q", "H"])
    p.add_argument("--per-page", type=int, default=4)
    p.set_defaults(func=cmd_print_book)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
