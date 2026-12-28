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
    _print_json(kg.stats())
    return 0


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
    p.add_argument("--entity", help="查看指定实体的关联")
    p.add_argument("--paths", nargs=2, metavar=("START", "END"), help="寻找两实体间最短路径")
    p.add_argument("--max-depth", type=int, default=4)
    p.set_defaults(func=cmd_graph)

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
    p.add_argument("statement")
    p.set_defaults(func=cmd_witness_verify)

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
