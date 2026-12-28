"""A short tour of the ARK Python API.

Run from the repository root:
    python3 examples/quickstart.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ark.core.ark import ArkBuilder, ArkReader
from ark.core.graph import KnowledgeGraph
from ark.knowledge.genesis import genesis_volume
from ark.web.export import export_html


def main() -> None:
    print("=== 1. 载入创世纪元 ===")
    volume = genesis_volume()
    print(f"典籍 {len(volume.documents)} 篇 · 实体 {len(volume.graph.entities)} 个 · 联结 {len(volume.graph.edges)} 条")

    print("\n=== 2. 铸造一枚方舟（10 取 16 纠删码）===")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "ark"
        manifest = ArkBuilder(10, 16).build(volume, root)
        reader = ArkReader(root)
        report = reader.verify()
        print("创世封印:", manifest["genesis_seal"])
        print("完整性校验:", report["ok"], report["checks"])

        print("\n=== 3. 离线检索 ===")
        for hit in reader.search("熵 时间之箭", limit=3):
            print(f"  - {hit['title']}  (score={hit['score']:.3f})")

        print("\n=== 4. 知识图谱多跳路径 ===")
        kg = KnowledgeGraph.from_dict(reader.restore_payload()["graph"])
        print("  图灵机 → 存储程序计算机:", kg.paths("math-turing", "cs-vonneumann"))

        print("\n=== 5. 销毁 6 枚分片后恢复 ===")
        recovered = reader.restore_payload(keep=list(range(10)))
        print("  恢复典籍数:", len(recovered["documents"]))

        print("\n=== 6. 挂接英文全译语料并校验 CID 互锚 ===")
        from ark.knowledge.multilingual import attach_english_corpus

        corpus = attach_english_corpus(root)
        print("  语料封印:", corpus.seal)
        print("  英文检索 entropy:", reader.search_multilingual("entropy", limit=1, lang="en")[0]["title"])
        print("  含语料的校验:", reader.verify()["checks"]["corpus"])

        print("\n=== 7. 导出单文件离线阅读器（含双语与纪元）===")
        out = export_html(root, Path(tmp) / "reader.html")
        print("  大小:", round(out.stat().st_size / 1024), "KiB")

    print("\n=== 8. 直接验证仓库中已封印的创世方舟 ===")
    sealed = ArkReader("genesis")
    print("封印:", sealed.seal)
    print("校验:", sealed.verify()["ok"])
    print("追加纪元:", [e.manifest["name"] for e in sealed.epochs()])


if __name__ == "__main__":
    main()
