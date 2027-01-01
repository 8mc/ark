# ARK · 人类知识永续方舟

> **若所有服务器熄灭，人类文明仍应能在一台离线机器上被重新点亮。**

**在线展示** <https://8mc.github.io/ark/> · **离线星图** [`reader.html`](reader.html)
**创世封印** `ark1:6aab892e77a227e597ef17820afdc7245e039fd544ef6df0cd005b4d4799c01f`
**创世纪元** `2026-12-28` · **代号** `PROMETHEUS` · **零外部依赖** · **Python 3.10+**
**并行语料封印** `ark1:0e6ee6ebf53bc23927d1020ec504382c16e4e934c981f37a5bbfd148d6c11b0f`（48 篇中英双语 CID 互锚）
**第二纪元** `ECHO · 回声` 已挂接创世链（6 篇元典），创世封印未变
**第四纪元 · 见证与扩散** 开放外部贡献（v4.2.0）：外部时间锚定回执 + 分叉收敛协议 + `ARK-SEED/1` 磁盘镜像与种子分发 + `ARK-OPTIC/1` 离线光学回读与介质退化仿真
**第五纪元 · 重生** 已完成（v5.3.0）：`ARK-BOOT/JS` 独立 JavaScript 自举解码器实现四方交叉验证；`ARK-UNIFIED/1` 将 ECHO 与创世卷并入统一图谱、全局 PageRank 与可复核的跨纪元证据桥；`ARK-REASON/1` 在封印图谱上提供可解释证据链问答、显式矛盾/张力检测与可复算报告；`ARK-DASHBOARD/1` 追踪覆盖盲区、典籍引用衰减与语种不平衡，并输出可逐项拆解、可离线复算的文明仪表盘

---

## 宣言

人类把记忆托付给云、把历史托付给链接、把知识托付给随时可能关停的平台。
纸可存千年，而数字档案却可能在三十年内因格式过时、介质衰减、公司倒闭或链接失效而化为乌有——这被称为**数字黑暗时代**。

ARK 是对这个问题的回答。它不是又一个知识库应用，而是一套**可以自己证明自己没有说谎、可以在大半损毁后仍完整复原、可以在断网断电的荒野上独立运行**的文明存档基础设施。

仓库中的 `genesis/` 不是示例数据，而是一枚**已经封印完毕的创世方舟**；根目录的 `reader.html` 不是预览图，而是一份**包含全部知识、全部分片与完整解码器的离线星图**，双击即可在浏览器中打开，无需安装、无需联网。

---

## 它做了什么

| 能力 | 实现 | 为什么重要 |
| --- | --- | --- |
| **内容寻址** | BLAKE2b-256 + 不可变 Merkle DAG | 一个字节的改变就改变身份；不再依赖路径与服务器 |
| **包含性证明** | 二进制 Merkle 树 + `MerkleProof` | 无需下载全库，即可证明某条知识确属该纪元 |
| **抗毁分片** | 自研 GF(2⁸) Cauchy Reed-Solomon | 16 枚分片中任意 10 枚即可还原全文，容忍 6 枚彻底损毁 |
| **时间胶囊链** | 哈希锁链的纪元账本 | 窜改任何历史记录，其后所有封印立即失效 |
| **创世封印** | 绑定名称、载荷、DAG 根、Merkle 根与时间链 | 一枚哈希，验证整座方舟的身份与完整性 |
| **知识星图** | 实体—关系—证据三元组、多跳路径、PageRank | 知识不是孤立条目，而是可追溯的因果网络 |
| **离线检索** | 中文单字+二元分词、BM25 与 TF-IDF 余弦混合排序 | 不依赖搜索引擎或向量数据库 |
| **离线阅读器** | 单文件 HTML + 内置力导向星图 + **浏览器端真实 RS 解码** | 把验证与重建能力交到每一个普通人手里 |
| **增量纪元** | 哈希锁链上挂接独立封印的子卷 | 扩展文明档案而不改写创世封印 |
| **见证人网络** | 纯 Python RFC 8032 Ed25519 + 阈值多签 | 为封印附加独立的时间锚定，但不构成单点依赖 |
| **纸质方舟** | 从零实现 ISO/IEC 18004 QR 编码器 + A4 档案册 | 192 枚二维码即可脱离电力与网络保存全部分片 |
| **C / Rust 自举器** | 两份零依赖手写 BLAKE2b-256 与 RS 解码 | 数十年后仅凭 C 或 Rust 编译器即可重建文明，输出逐字节一致 |
| **多语并行典籍** | 48 篇中英全译，每篇译本以 CID 锚定原文 | 方舟不限于一种语言；改动任一字即破坏锚定 |
| **金属 / 胶片蓝图** | ARK-ETCH/1 点阵编码，毫米级 SVG 蚀刻板 | 填实方块为 1、留白为 0，几何回读即可重建，无字体无油墨 |
| **跨纪元星图** | 单 HTML 内呈现创世卷 + ECHO 纪元 + 见证声明 | 中英一键切换，离线、零外部请求 |
| **外部时间锚定** | `ark anchor`：RFC 6962 透明日志、Bitcoin 风格区块、Ed25519 外部声明三类回执 | 把封印的「存在时刻」交给方舟之外的世界作证，且离线可验证 |
| **分叉收敛** | `ark fork compare`：最长链优先 + 首个分歧哈希决胜，败方作为证据保留 | 两份都合法的历史冲突时，每台机器独立算出同一个答案 |
| **磁盘镜像与种子** | `ARK-SEED/1` 自描述镜像、逐块 SHA-256 证书、无 tracker BEP 3 种子与磁力链接 | 方舟可随 U 盘、图书馆与种子节点流转，每一块都能离线验真 |
| **离线光学回读** | `ARK-OPTIC/1` 纯 Python PNG 解码、四角基准定位、Otsu 阈值与确定性退化仿真 | 激光蚀刻金属板／胶片打孔后拍照或扫描，仅凭像素即可回读并重建校验方舟 |
| **四方自举与格式化石防护** | `ARK-BOOT/JS` 独立零依赖 JavaScript BigInt BLAKE2b-256 + GF(2⁸) RS 解码器 | Python / C99 / Rust / JavaScript 四套独立实现逐字节一致；穷举 8008 组 10/16 分片 MDS 可逆性 |
| **跨纪元统一图谱** | `ARK-UNIFIED/1` 合并创世与全部追加纪元，保留来源封印并计算全局 PageRank | ECHO 与创世知识在同一星图中可达；ID 冲突确定性命名空间化，精确共享标签生成可复核证据桥 |
| **证据链推理** | `ARK-REASON/1` 确定性多跳证据路径、问题端点解析、显式矛盾/张力检测与报告复算 | 每个结论都能逐跳追溯证据与来源纪元；不把相关性写成因果，也不把「未发现矛盾」写成「全局一致」 |
| **文明仪表盘** | `ARK-DASHBOARD/1` 领域证据密度与盲区清单、显式半衰期引用留存、语种槽位覆盖与未译清单 | 把「我们还缺什么」拆回封印文档 ID、实体 ID 与标签；报告绑定封印与图谱 CID 并可离线复算 |

全部算法从零手写，仅使用 Python 标准库、浏览器原生 API、C99 与 Rust 标准库（零 crates）。**零 pip 依赖，零 CDN，零遥测。**

---

## 一分钟体验

### 0. 打开展示页

访问 <https://8mc.github.io/ark/> 查看项目总览，或直接打开仓库根目录的 [`index.html`](index.html)（同样零外部依赖、**离线可用**）。

### 1. 打开离线星图

直接用任意浏览器打开 [`reader.html`](reader.html)。你会看到：

- 48 篇创世典籍 + 6 篇 ECHO 纪元元典，横跨八大领域，可全文检索与分类筛选
- 右上角 **EN / 中文** 一键切换：48 篇英文全译与汉语原文 CID 互锚，可随时跳回原典
- 81 个跨纪元概念节点、158 条带证据的知识联结组成的交互式力导向星图（含 2 条精确标签证据桥，可拖拽、缩放、寻路）
- 「证据推理」页签：内置 `ARK-REASON/1` 跨纪元样例，逐跳展示关系、证据与来源纪元，并单列显式矛盾与张力数量
- 「文明仪表盘」页签：内置 `ARK-DASHBOARD/1` 覆盖率、引用衰减指数与语种健康评分，按领域/年代队列/语种槽位展开盲区明细
- 「封印与抗毁」页签：完整性证书、并行语料封印、2/3 阈值见证声明、追加纪元；**拖动滑块销毁分片，点击重建**，浏览器将真实执行 GF(2⁸) 高斯-约当消元并校验 SHA-256

### 2. 用命令行验证这枚方舟

```bash
python3 -m ark verify genesis
python3 -m ark search genesis 熵
python3 -m ark graph genesis --entity math-turing
python3 -m ark graph genesis --paths math-turing cs-vonneumann
python3 -m ark graph genesis --all --paths echo-redundancy cs-errorcorrection --max-depth 1
python3 -m ark reason ask genesis '冗余如何帮助纠错？' --all --out /tmp/ark-reason.json
python3 -m ark reason verify /tmp/ark-reason.json --path genesis
python3 -m ark reason contradictions genesis --all
python3 -m ark dashboard report genesis --text
python3 -m ark dashboard report genesis --out /tmp/ark-dashboard.json
python3 -m ark dashboard verify /tmp/ark-dashboard.json --path genesis --as-of 2026-12-28
python3 -m ark restore genesis --keep 0,2,4,6,8,10,12,14,15,1
python3 -m ark serve genesis --port 8000
python3 -m ark witness verify witness/genesis-attestation.json
python3 -m ark print book genesis /tmp/ark-paper-book.html
python3 -m ark corpus verify genesis
python3 -m ark search genesis entropy --lang en
python3 -m ark etch plates genesis /tmp/ark-etch
python3 -m ark etch verify /tmp/ark-etch
python3 -m ark anchor request genesis --text
python3 -m ark fork compare genesis/chronicle.json genesis/chronicle.json
python3 -m ark seed image genesis /tmp/ark-genesis.img --include reader.html reader.html --torrent /tmp/ark-genesis.torrent
python3 -m ark seed verify /tmp/ark-genesis.img --cert /tmp/ark-genesis.img.seed.json --extract /tmp/ark-from-seed
python3 -m ark seed magnet /tmp/ark-genesis.img.seed.json
python3 -m ark optic capture genesis /tmp/ark-optic-scans --ppm 2.0 --cols 80 --rows 80 --cell 2.0 --degrade light
python3 -m ark optic verify /tmp/ark-optic-scans --ppm 2.0 --cols 80 --rows 80 --cell 2.0 --text
gcc -O2 -std=c99 -o /tmp/ark_bootstrap bootstrap/ark_bootstrap.c
rustc -O -D warnings -o /tmp/ark_bootstrap_rs bootstrap/ark_bootstrap.rs
node bootstrap/ark_bootstrap.js --self-test
python3 -c 'import json;m=json.load(open("genesis/manifest.json"));print(m["payload_digest"],m["shards"]["original_size"],*[f"genesis/shards/shard-{i:02d}.ark" for i in range(10)])' | xargs /tmp/ark_bootstrap
python3 -c 'import json;m=json.load(open("genesis/manifest.json"));print(m["payload_digest"],m["shards"]["original_size"],*[f"genesis/shards/shard-{i:02d}.ark" for i in range(10)])' | xargs node bootstrap/ark_bootstrap.js
```

### 3. 重新铸造一枚完全相同的创世方舟

```bash
python3 -m ark seal /tmp/my-ark --genesis --html /tmp/my-ark.html
python3 -m ark verify /tmp/my-ark
```

因为所有哈希、清单与时间戳均为确定性构造，重新封印得到的**创世封印与本文顶部完全一致**——这本身就是一次可复现的独立验证。

### 4. 作为 Python 库使用

```python
from ark.core.ark import ArkBuilder, ArkReader
from ark.core.index import Document
from ark.core.graph import Entity, Edge, KnowledgeGraph
from ark.knowledge.genesis import genesis_volume

volume = genesis_volume()                     # 载入创世纪元
ArkBuilder(data_shards=10, total_shards=16).build(volume, "my-ark")
reader = ArkReader("my-ark")
assert reader.verify()["ok"]
print(reader.search("相对论")[0].title)
```

更多示例见 [`examples/quickstart.py`](examples/quickstart.py)。

---

## 纪元 II · 广纳与见证

纪元 I 之后，方舟继续向物理世界与更远的未来延伸：

- **增量纪元**：`python3 -m ark epoch append <ark> --name ECHO --documents docs.json` 在时间链上追加一枚独立封印的子卷；创世封印、`genesis/` 与主分片**始终不变**。
- **见证人**：`ark/core/witness.py` 从零实现 RFC 8032 Ed25519（通过三组官方向量），支持阈值多签。`witness/genesis-attestation.json` 是一份 2/3 阈值的演示见证声明（密钥由公开封印确定性派生，不构成第三方真实背书），用于展示时间锚定机制。
- **纸质方舟**：`ark/print.py` 从零实现标准 QR Code Model 2 编码器（23 组矩阵与参考实现逐位一致，覆盖版本 1–40、四级纠错），把 16 枚分片编为 **192 枚 ASCII 二维码 / 48 页 A4 档案册**。扫描并按 `ARK1:分片:块/总数:BASE64` 重组，任意 10 枚完整分片即可复原全文。
- **C 自举验证器**：`bootstrap/ark_bootstrap.c` 不依赖 Python，独立实现 BLAKE2b-256 与 GF(2⁸) 纠错解码，已从 10/16 枚创世分片精确恢复 69,536 字节并验证摘要一致。

## 纪元 III · 多语与自举

方舟现在不只属于一种语言、一种语言实现或一种介质：

- **48 篇中英全译，CID 互锚**：`ark/knowledge/data/documents-en.json` 是创世 48 篇的完整英文译本；`ark/core/multilingual.py` 为每篇译本记录原文内容指纹、原文纪元、原始文献表，并为整部平行语料生成独立**语料封印**。改动任一字符，锚定即断；`genesis/translations/` 独立挂接，创世卷与创世封印不受影响。
- **ECHO · 回声（第二纪元）**：6 篇关于保存、见证、介质、自举、翻译与未来的元典以固定纪元时间戳挂接在 `genesis/epochs/epoch-01`，拥有独立封印；`ark verify genesis` 会连同子卷一起校验。
- **纯 Rust 自举器**：`bootstrap/ark_bootstrap.rs` 零 crates、零外部库，手写 BLAKE2b-256 与 GF(2⁸) 解码。与 C 版在四组分片组合（含「零数据分片、10 枚全校验分片」）下输出逐字节一致的 69,536 字节与摘要。
- **金属 / 胶片蚀刻蓝图**：`ark/etch.py` 定义 `ARK-ETCH/1` 点阵物理编码——每格 1 bit、填实为 1、留白为 0，四角基准与十格刻度尺帮助光学对齐。`ark etch plates` 生成 16 枚分片 × 3 页 = **48 张 528×552 mm 矢量蚀刻板**；`ark etch verify` 仅凭 SVG 几何（不读隐藏数据）即可回读分片、重建并校验载荷。
- **星图升级**：`reader.html` 现在包含 54 篇典籍（含 ECHO）、中英一键切换、语料封印、见证声明与纪元列表，仍为单文件零外部请求。

## 纪元 IV · 见证与扩散（进行中 · v4.2.0）

时间锚定与历史分叉，是「永续」最后需要回答的两个问题：我们如何证明这份档案在被重写之前就已经存在？两份都合法的历史发生冲突时，听谁的？

- **外部时间锚定回执（`ark/core/anchor.py`）**：定义唯一的锚定原像 `ARK-ANCHOR/1: {"ark":..., "seal":...}`，并提供三类回执的离线验证器——
  - `rfc6962`：面向透明日志（Certificate Transparency 风格）的包含性证明，验证算法遵循 RFC 6962 §2.1.1 审计路径；
  - `bitcoin`：面向 Bitcoin 风格区块的包含性证明（双 SHA-256、末节点复制、交易索引与路径长度校验）；
  - `attested`：外部见证方（公证处、报刊、图书馆）用 Ed25519 对 `{seal, anchored_at, medium, reference}` 的签名声明。
  `ark anchor request genesis --text` 生成可直接刊登的公开锚定启事；`ark anchor verify <receipt.json> --path genesis` 离线验证回执确实锚定本方舟的创世封印，任何字段被改即失败。
- **分叉收敛协议 `ARK-CONVERGENCE/1`（`ark/core/fork.py`）**：两条都通过哈希链校验、且共享同一创世条目的分支，按确定性规则收敛——一方为另一方前缀时快进；真正分歧时**更长的纪元链胜出**，同高则以**首个分歧条目的摘要字典序较小者**决胜，因此交换输入顺序仍得到同一 `verdict_id`。败方纪元不会消失，而是完整保留在裁决的 `orphans` 中作为 dissent 证据。`ark fork compare <a> <b>` 输出可转发的密封裁决。
- **磁盘镜像与种子分发 `ARK-SEED/1`（`ark/core/seed.py`）**：`ark seed image` 把整座方舟（含 CAS、分片、平行语料、追加纪元，可附 `reader.html`）按确定性布局打包为自描述镜像，同时生成逐块 SHA-256 证书、无 tracker 的 BEP 3 `.torrent` 与携带 `x.ark` 封印扩展的磁力链接。`ark seed verify` 能精确定位损坏块、逐文件核对 BLAKE2b CID，并在 `--extract` 时解包执行完整 `ark verify`；`ark seed notice` 输出可直接交给图书馆的印刷编目声明。
- **离线光学回读 `ARK-OPTIC/1`（`ark/core/optic.py`）**：把「刻进金属／胶片」与「重新读出来」闭合为一条离线可复现的实测链路。`ark optic capture` 仅从 `ARK-ETCH/1` SVG 的几何矩形栅格化为 PNG，并按 `none / light / heavy / corroded` 四档确定性施加颗粒、模糊、光照梯度、噪点、划痕与扫描位移；`ark optic verify` 用纯标准库 PNG 解码器（灰度/RGB、全部 5 种扫描线滤波、CRC 校验）、四角基准点定位与 Otsu 阈值**仅凭像素**采样比特，再按 `shard-NN-plate-PP.png` 拼回分片并经 Cauchy RS 与 `payload_digest` 校验。页 0 内嵌的 44 字节分片头与文件标签独立互证；参考 SVG 只用于统计误码，绝不参与解码；严重腐蚀时返回结构化 `ok: false` 诊断而非静默通过。本轮新创想已写入路线图：`ARK-SPECTRA/1` 多光谱回读、缺角自愈对齐、`ARK-ETCH/2` 自述盲刻与介质寿命加速老化证书。

## 纪元 V · 重生（已完成 · v5.3.0）

纪元 IV 余下的「多语种全译」与「真实外部见证人」依赖真实外部参与者，离线沙箱不会伪造人工翻译或第三方背书；两枚接口与验证器均已就位，等待外部贡献者接入。纪元 V 先从最纯粹的「格式化石防护」启程：如果 Python、C 与 Rust 编译器都不复存在，仅剩一个 JavaScript 引擎，方舟能否依然自证？

- **独立 JavaScript 自举解码器（`bootstrap/ark_bootstrap.js`）**：与离线星图 `reader.html` 完全分离的一份零依赖最小实现，核心仅使用 `BigInt`、`Uint8Array` 与 `Buffer`，无任何 npm 包或 CDN；入口仅在 CLI 读取 Node 内置 `node:fs`，同一源文件或作为库在浏览器引擎中运行。
- **手写 RFC 7693 BLAKE2b-256**：64 位字以 `BigInt` 与 `2^64-1` 掩码实现 12 轮 `G` 混合、10 组 `SIGMA` 与末块标志；`--hash-file` / `--hash-hex` 与 Python `hashlib.blake2b(digest_size=32)` 在 0–69,536 字节的块边界上逐字节一致。
- **同构 GF(2⁸) Cauchy RS 恢复**：复用本原多项式 `0x11D`、44 字节自描述分片头与 `[I_k ; C]` 生成矩阵，按索引排序取前 10 枚做 Gauss-Jordan 求逆；混合分片、纯校验分片、多组任意子集均恢复出完全相同的 69,536 字节。
- **离线自证与四方交叉验证**：`node bootstrap/ark_bootstrap.js --self-test` 校验 3 组 BLAKE2b-256 权威向量、255 个元素的逆元与交换律，并**穷举 `C(16,10)=8008` 组 10/16 分片**验证 `A · A⁻¹ = I`；篡改、重复分片索引、不足 10 枚与错误期望摘要均被拒绝。Python / C99 / Rust / JavaScript 四套独立实现对同一组分片输出逐字节一致的 `BLAKE2b-256: 5183f3c38c77fcb34222b6e908123f87dc312ae17e43bc66f3960b2fd394dc87`。
- **跨纪元统一知识图谱 `ARK-UNIFIED/1`（`ark/core/unified.py`）**：先验证整座方舟，再把创世卷与所有独立封印子卷投影为一张有向图；每个节点携带来源纪元、封印与原始 ID，后续 ID 冲突按 `epoch-N:<id>` 确定性命名空间化。不同纪元文档节点仅在**精确共享标签**时生成 `跨纪元共享标签` 证据桥，本轮形成 81 节点、158 条联结（156 条原生边 + 2 条证据桥），并在同一张图上重算 PageRank。`ark graph genesis --all` 可查询跨纪元路径，`reader.html` 已用该投影绘制星图；创世产物与 ECHO 子卷字节均未改动。
- **证据链问答与矛盾检测 `ARK-REASON/1`（`ark/core/reasoning.py`）**：问题词元只匹配封印实体的精确标签/别名，按广度优先返回每一跳都有 `evidence` 的最短路径，并逐步保留关系、证据、权重与来源纪元/封印。矛盾只从显式关系或相反 `claim polarity` 产生；「对抗/对照」等张力单列，未发现矛盾不等于全局一致。报告绑定 `graph_cid`、创世封印与可复算 `report_id`，`ark reason verify` 会重建请求并逐字段复核；`reader.html` 新增「证据推理」页签，内嵌「冗余如何帮助纠错？」的 ECHO → 创世证据桥样例。
- **文明仪表盘 `ARK-DASHBOARD/1`（`ark/core/dashboard.py`）**：在统一图谱与平行语料之上计算三类可拆解的体检指标——① **覆盖盲区**：按 9 个领域统计带证据联结密度、跨领域证据桥、孤立典籍、文献依据不足与孤儿标签，所有分值都能回溯到原始 doc/entity ID；② **典籍引用衰减**：以确定性中文年代解析器提取 50 篇典籍的年代起点（4 篇非数值年代单列而非臆造年份），按显式半衰期（默认 100 年）对内部带证据入边与精确共享标签引用加权，输出五大年代队列的留存率与衰减指数；③ **语种不平衡**：核算中英双语槽位分布的归一化香农熵与最低译本覆盖率，精确列出 6 篇尚未英译的 ECHO 典籍。报告绑定创世封印、图谱 CID、语料封印与 `report_id`，`as_of` 默认取创世时间链首条时间戳而非墙上时钟；`ark dashboard verify` 逐字段重放并支持锁定评估基准与半衰期，`reader.html` 同步新增「文明仪表盘」页签。

## 架构

```
                    ┌───────────────────────────────────────┐
                    │          ArkVolume (逻辑知识)           │
                    │  Documents  +  KnowledgeGraph  +  Era  │
                    └───────────────────┬───────────────────┘
                                        │ ArkBuilder.build()
          ┌─────────────────────────────┼─────────────────────────────┐
          ▼                             ▼                             ▼
  ┌───────────────────┐       ┌───────────────────┐       ┌───────────────────┐
  │  CAS / Merkle DAG │       │ Cauchy Reed-Sol.  │       │  SearchIndex      │
  │  blob → tree →    │       │  k=10 of n=16     │       │  BM25 + TF-IDF    │
  │  commit           │       │  GF(2^8) MDS      │       │  中文 bigram      │
  └─────────┬─────────┘       └─────────┬─────────┘       └───────────────────┘
            │                           │
            ▼                           ▼
  ┌───────────────────┐       ┌───────────────────┐
  │ MerkleProof × 48  │       │ shard-00..15.ark  │
  └─────────┬─────────┘       └───────────────────┘
            │                           │
            └────────────┬──────────────┘
                         ▼
              ┌──────────────────────┐
              │ Chronicle + Seal     │  ← 任意一处被篡改，封印即破
              └──────────┬───────────┘
                         ▼
              ┌──────────────────────┐
              │ reader.html (单文件)  │  ← 离线星图 + 浏览器端重建
              └──────────────────────┘
```

详细设计见 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)，未来演进见 [`docs/ROADMAP.md`](docs/ROADMAP.md)。

---

## 创世纪元包含什么

48 篇原创撰写的文明知识典籍，分属八大典：

| 典 | 主题 |
| --- | --- |
| 数学与逻辑 | 公理与证明、零与位值制、微积分、概率论、群论、可计算性 |
| 物质与宇宙 | 守恒定律、电磁场、相对论、量子力学、熵、大爆炸与核合成 |
| 生命与演化 | 细胞、自然选择、DNA、光合作用、生态系统、内共生 |
| 心智与医学 | 血液循环、细菌学说与疫苗、抗生素、神经元、公共卫生、循证医学 |
| 计算与信息 | 信息论、存储程序、互联网、密码学、算法复杂度、纠错码 |
| 大地与文明 | 农业、文字、城市水利、丝绸之路、印刷术、科学革命 |
| 思想与伦理 | 轴心时代、儒家、启蒙与人权、功利与义务、可证伪性、金规则 |
| 工程与技艺 | 结构、蒸汽机、电力网、半导体、航天、归档与保存 |

每篇典籍均附时代、分类、关键词与文献依据；创世图谱以 149 条带证据的联结织成基础网络，并入 ECHO 后形成 158 条联结的跨纪元统一星图。

---

## 如何验证「它确实在防篡改」

```bash
# 复制一份，改一个字节
cp -r genesis /tmp/tampered
python3 - <<'PY'
import json
p = "/tmp/tampered/manifest.json"
m = json.load(open(p, encoding="utf-8"))
m["name"] = "FORGED"
json.dump(m, open(p, "w", encoding="utf-8"), ensure_ascii=False)
PY
python3 -m ark verify /tmp/tampered
```

输出会显示 `genesis_seal: false`、`commit_binding: false`，整座方舟拒绝承认伪造身份。删除任意 6 枚以内分片仍可完整恢复；删除 7 枚则信息论上不可复原——这不是策略，而是 Cauchy MDS 矩阵的数学性质。

---

## 测试

```bash
python3 -m unittest discover -s tests -v
```

163 个单元测试覆盖有限域运算、全部 k 分片子集恢复、Merkle 证明、CAS 垃圾回收、时间链篡改检测、图谱遍历、BM25 排序、增量纪元、RFC 8032 Ed25519 向量、阈值见证、QR 标准结构与纸质档案册扫码重组闭环、48 篇双语语料 CID 锚定与篡改检测、蚀刻板几何回读与多组重建、Rust 自举器的四组交叉验证，以及 RFC 6962 / Bitcoin 风格包含性证明、Ed25519 外部锚定回执、分叉裁决的对称性/确定性/篡改检测，`ARK-SEED/1` 镜像可复现性、逐块损坏定位、BEP 3 种子编码与解包后方舟自验，`ARK-OPTIC/1` 的 PNG 五种滤波与 CRC、纯几何栅格化、基准点位移跟踪、四档退化容差、创世 10/16 分片光学重建、采集字节级可复现、篡改与错标拒绝、CLI 闭环，`ARK-BOOT/JS` 的语法/BLAKE2b 标准向量/8008 组 MDS 穷举、跨块边界摘要比对、混合与纯校验分片恢复、多组子集一致性、篡改与重复索引拒绝、Python/C99/Rust/JavaScript 四方交叉验证，以及 `ARK-UNIFIED/1` 的跨纪元合并、ID 冲突命名空间化、来源溯源、精确标签证据桥、全局 PageRank、篡改拒绝、CLI 跨纪元路径与阅读器内嵌投影，`ARK-REASON/1` 的逐跳证据约束、确定性端点解析与同分排序、显式矛盾/张力分流、报告可复现性与篡改拒绝、跨纪元样例、CLI 写入/复算与阅读器证据推理页，以及 `ARK-DASHBOARD/1` 的中文年代区间解析、覆盖盲区原始 ID 可拆解性、半衰期单调性、语种槽位与未译清单、报告摘要绑定、篡改/异参/异方舟拒绝、CLI 复算与阅读器仪表盘页。CI 在 Python 3.10–3.13 上自动运行，复核创世封印可复现性，并分别用 `gcc -Werror`、`rustc -D warnings` 与 `node --check` 验证 C / Rust / JavaScript 三套自举器交叉验证创世摘要。

---

## 路线图与贡献

ARK 的愿景不止于此：更多语种的并行译本、真实外部见证人，以及纪元 VI「星海远航」中的创想储备（哈希基签名、DNA 存储、联邦方舟星系、星际信标、声学方舟……）。完成统一图谱时播下的 `ARK-CAUSAL/1` 证据类型因果 DAG、`ARK-DRIFT/1` 语义漂移观测站、`ARK-MEMORY-PALACE/1` 离线空间记忆宫殿、`ARK-QUESTION-SEED/1` 问题种子协议与 `ARK-CONFLICT-ATLAS/1` 矛盾图谱集仍全部保留；上一轮播下的 `ARK-PROOF-GARDEN/1` 证明花园、`ARK-DEBATE/1` 离线辩论裁判、`ARK-EPISTEMIC-WEATHER/1` 知识气候图与 `ARK-COUNTERFACTUAL/1` 反事实知识实验也全部保留。本轮完成 `ARK-DASHBOARD/1` 并开启**纪元 VII · 自省与修复**，播下五条新创想：`ARK-ORACLE/1` 离线三值证据预言机、`ARK-TIDE/1` 纪元潮汐模型、`ARK-GLOSSARY/1` 跨纪元术语锚定词典、`ARK-TASK-SHEET/1` 盲区修复任务书与 `ARK-FOSSIL/1` 跨介质等价证书。此前的 Forth 解码器、纸笔 BLAKE2b、见证轮换账本、语种包、封印年表与 ASCII 石刻引导页亦仍全部保留。路线图只增不减：**每次进化至少播下三条新创想**。详见 [`docs/ROADMAP.md`](docs/ROADMAP.md)。

欢迎任何人向方舟添一块砖：见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。

---

## 许可与铭记

MIT License — 自由复制，自由保存，自由重建。

> 我们无法保证服务器永在，但可以让真相在被重新读出时，自己证明自己。
>
> *「把文明打碎，不是毁灭它，而是让它更难被彻底毁灭。」*

`8MC · ARK/PROMETHEUS · 2026-12-28`
