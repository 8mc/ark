# ARK 架构与数学基础

## 1. 设计公理

1. **无信任根**：任何验证都不应依赖某个机构、域名或服务器仍然在线。
2. **内容即身份**：对象的名字由其字节的 BLAKE2b-256 摘要决定（`ark1:<hex>`）。
3. **冗余优于复制**：以 MDS 纠删码替代简单多副本，同样的存储开销获得更强的抗毁性。
4. **可复现封印**：给定相同输入与创世纪元，任何人独立构建都应得到同一枚封印。
5. **离线自足**：阅读器、索引与解码器随档案一同分发，不依赖任何外部运行时。

## 2. 分层

| 层 | 模块 | 职责 |
| --- | --- | --- |
| 身份层 | `ark/core/hashing.py` | `hash_bytes`、`cid`、canonical JSON、Merkle 树与包含性证明 |
| 存储层 | `ark/core/cas.py` | 不可变对象存储、blob/tree/commit DAG、可达性遍历、GC、完整性校验 |
| 抗毁层 | `ark/core/erasure.py` | GF(2⁸) 运算、Cauchy 生成矩阵、高斯-约当消元、自描述分片 |
| 时间层 | `ark/core/chronicle.py` | 哈希锁链纪元账本、分叉与窜改检测 |
| 语义层 | `ark/core/graph.py` | 实体/关系/证据图谱、多跳路径、加权 PageRank、DOT 导出 |
| 统一图谱层 | `ark/core/unified.py` | 跨纪元投影、来源溯源、ID 冲突命名空间化、精确标签证据桥与全局 PageRank |
| 推理层 | `ark/core/reasoning.py` | `ARK-REASON/1` 确定性证据路径、问题端点解析、显式矛盾/张力检测与可复算报告 |
| 仪表盘层 | `ark/core/dashboard.py` | `ARK-DASHBOARD/1` 覆盖盲区、年代引用衰减与语种不平衡的可拆解指标及可复算报告 |
| 检索层 | `ark/core/index.py` | 中文单字+bigram / 英文词元切分、BM25 + TF-IDF 余弦混合排序 |
| 封装层 | `ark/core/ark.py` | `ArkBuilder` / `ArkReader`：封印、验证、恢复、便携副本 |
| 呈现层 | `ark/web/reader.html`, `export.py` | 单文件离线星图与真实浏览器端 RS 解码 |
| 纪元层 | `ark/core/epochs.py` | 挂接独立封印的子卷，延伸时间链而不改写创世 |
| 见证层 | `ark/core/witness.py` | 纯 Python Ed25519、阈值多签与时间锚定声明 |
| 物理层 | `ark/core/qr.py`, `ark/print.py`, `ark/etch.py` | ISO/IEC 18004 QR 编码器、纸质档案册与金属/胶片蚀刻蓝图 |
| 多语层 | `ark/core/multilingual.py`, `ark/knowledge/multilingual.py` | 平行语料、CID 互锚、语料封印与跨语检索 |
| 自举层 | `bootstrap/ark_bootstrap.c`, `bootstrap/ark_bootstrap.rs` | 纯 C99 与零 crates Rust 的 BLAKE2b-256 + RS 恢复器 |
| 锚定层 | `ark/core/anchor.py` | 锚定原像、RFC 6962 / Bitcoin 风格包含性证明与 Ed25519 外部声明回执 |
| 收敛层 | `ark/core/fork.py` | 分叉检测、确定性裁决 `ARK-CONVERGENCE/1` 与 dissent 证据保留 |
| 分发层 | `ark/core/seed.py` | `ARK-SEED/1` 自描述镜像、逐块校验、BEP 3 种子与离线磁力链接 |
| 光学层 | `ark/core/optic.py` | `ARK-OPTIC/1` 纯 Python PNG 编解码、纯几何栅格化、基准点对齐、Otsu 采样与介质退化仿真 |
| 石防护层 | `bootstrap/ark_bootstrap.js` | `ARK-BOOT/JS` 独立 JavaScript BLAKE2b-256 + GF(2⁸) RS 自举解码器，四方交叉验证 |

## 3. Merkle 树与包含性证明

叶子是每篇典籍 DAG 节点的 32 字节 BLAKE2b 摘要。若某层节点数为奇数，则复制最后一个节点作为右兄弟（Bitcoin 风格平衡）。

证明 `MerkleProof(leaf, index, total, siblings, root)` 记录从叶到根路径上每一层的兄弟哈希与左右方向。验证者在不知道其余叶子的情况下，逐层执行 `H(left || right)`，并可比对最终根与封印中的 `merkle_root`。`total` 被纳入证明，避免树形歧义攻击。

## 4. Cauchy Reed-Solomon 纠删码

在有限域 GF(2⁸) 上（本原多项式 `x⁸+x⁴+x³+x²+1 = 0x11D`），令数据分片数为 `k`，总分片数为 `n = k + m`。生成矩阵为系统形式：

```
G = [ I_k ]
    [ C   ]        C[t][j] = 1 / (x_t ⊕ y_j),  x_t = k + t,  y_j = j
```

其中 `I_k` 为 `k×k` 单位阵，`⊕` 为异或（GF(2⁸) 中的加法），除法为有限域乘法逆元。

**MDS 性质**：由于所有 `x_t` 与 `y_j` 两两互异，Cauchy 矩阵的任意子矩阵都非奇异。因此 `G` 的任意 `k` 行构成可逆 `k×k` 矩阵，可从任意 `k` 枚幸存分片精确恢复全部 `k` 个原始数据块。前 `k` 枚分片即原始数据本身，因此无冗余丢失时解码是平凡的。

每个分片自带 44 字节自描述头：`index(uint32) | total(uint16) | k(uint16) | original_size(uint32) | payload_digest(32B)`，之后再接分片字节。恢复后重新计算 BLAKE2b 与头部摘要比对，可识别被悄悄篡改的分片。

浏览器端 `reader.html` 以 JavaScript 实现了完全同构的 GF(2⁸) 表、矩阵求逆与 SHA-256，因此抗毁模拟是真实计算，而非动画。

## 5. 时间胶囊链与创世封印

每个纪元 `e` 的摘要：

```
H_e = BLAKE2b(canonical_json({
    seq, prev_hash, timestamp, title, root_cid, metadata, witness
}))
```

`prev_hash` 指向前一层摘要，创世前驱为 64 个零。任何历史修改都将导致其后所有 `prev_hash` 校验失败。

**创世封印**把逻辑身份、载荷、DAG 根、Merkle 根与链尖绑定在一起：

```
seal = ark1:BLAKE2b(canonical_json({
    name, description, payload_digest, root_cid,
    chronicle_tip, merkle_root
}))
```

`verify()` 独立复核以下检查：CAS 对象哈希与链接、根提交存在性、提交元数据绑定、全部 Merkle 包含性证明、时间链完整性与链尖一致、封印重算、创世锚点与追加纪元、纠删码恢复与摘要一致；若存在 `translations/` 平行语料，追加语料锚定检查。基线创世卷共 10 项检查（含 `corpus`）。

## 6. 目录结构

```
genesis/
  manifest.json          # 封印、根 CID、Merkle 根与证明、分片清单、统计、纪元表
  chronicle.json         # 时间胶囊链
  index.json             # 离线检索索引
  objects/<aa>/<rest>    # CAS：blob / tree / commit 节点
  shards/shard-00.ark    # 自描述纠删分片 ×16
  translations/          # 独立挂接的并行语料（catalog.json + en/*.json），非创世载荷
  epochs/epoch-01/       # ECHO 纪元：独立封印的子方舟（6 篇元典）
```

## 7. 安全模型与边界

- **能防**：单点字节篡改、历史记录回写、清单元数据伪造、部分介质损毁、离线环境下的完整性核验。
- **不能防**：拥有全部算力者对整座方舟连同封印一起重新构造并对外宣称其为原版（需要外部时间戳或分布式见证人来锚定，见路线图）。
- **密钥与签名**：当前版本使用内容哈希而非非对称签名；外部见证可通过 `ChronicleEntry.witness` 字段承载第三方签名或时间戳凭证。

## 8. 增量纪元与不可变创世锚点

`EpochArchivist.append()` 在 `epochs/epoch-NN/` 下铸造一枚**完全独立、可单独移植**的子方舟，并把它接入主 Chronicle。主清单首次追加时冻结 `genesis` 快照，此后 `genesis_seal` 永远按该快照重算；主目录的 CAS、分片与 `payload_digest` 亦不改动。`verify()` 同时校验创世锚点（链首 root 与 hash）、全部挂接子纪元与全链哈希锁。

## 9. 见证人与阈值签名

`ark/core/witness.py` 在 twisted Edwards 曲线 `-x²+y²=1+dx²y² (mod 2²⁵⁵-19)` 上以扩展坐标实现 RFC 8032 Ed25519，仅依赖标准库 SHA-512。签名与公钥编码通过 RFC 8032 §7.1 三组官方向量验证。见证声明对 `(subject, seal, epoch_hash, threshold, witnesses, note)` 的规范 JSON 签名，支持 M-of-N 阈值校验；见证缺失不影响离线内容完整性验证。

## 10. 纸质物理编码

`ark/core/qr.py` 实现 QR Code Model 2（Byte 模式、版本 1–40、四级纠错、全部 8 种掩模、BCH 格式与版本信息、GF(2⁸) 块纠错与交织），矩阵与参考实现在 23 组测试中逐位一致。每枚 ARK 分片被切为 ASCII 载荷 `ARK1:分片:块/总数:BASE64` 编入二维码，再由 `ark/print.py` 排版为 A4 档案册。由于 MDS 性质，印刷损毁只要不超过 n-k 枚分片，仍可完整重建。

## 11. 跨语言自举

`bootstrap/ark_bootstrap.c` 用纯 C99 重写 BLAKE2b-256 与 GF(2⁸) Cauchy RS 解码，不链接任何第三方库。它是「世纪可读性」的实证：即便 Python 生态不复存在，一台只有 C 编译器的机器仍能从碎片中重建并校验创世档案。`bootstrap/ark_bootstrap.rs` 以零 crates 的纯 Rust 实现同一契约：相同算法、相同分片格式、相同的 69,536 字节输出与 BLAKE2b 摘要，并在包含「零数据分片、10 枚全校验分片」的多组组合下与 C 版逐字节一致。

## 12. 多语并行典籍与 CID 互锚

`ark/core/multilingual.py` 定义 `Translation` 与 `ParallelCorpus`。每篇译本记录：源文规范化文档的 CID（`source_cid`，即原文 `Document.to_dict()` 的 BLAKE2b 内容标识）、源纪元原文（`source_era`）、源文献表（`source_sources`）以及整卷载荷摘要（`volume_digest`）。译本自身按规范 JSON 计算 CID，整部语料再由 `corpus_seal` 承诺所有记录与源卷摘要。

语料保存在方舟目录的 `translations/` 下，不进入创世载荷、分片或创世封印。`ArkReader.verify()` 检测到 `translations/catalog.json` 时自动追加 `corpus` 检查：逐条重算译本 CID 并与存储清单封印比对、校验源文 CID 与源纪元/文献表、确认卷摘要绑定。任何对原文或译文的单字符改动都会使 `corpus` 失败，而 `genesis_seal` 仍保持为真——这正好区分了「创世内容未被改动」与「译本确实对应原文」。

## 13. 金属与胶片蚀刻蓝图（ARK-ETCH/1）

`ark/etch.py` 将每枚分片的原始字节编码为点阵：每格 1 bit，MSB 优先，填实方块为 1、留白为 0；每页 160×160 格（3,200 字节），16 枚分片共 48 张 528×552 mm 的 SVG 蚀刻板。版面只依赖几何形状：四角 8 mm 定位基准、每 10 格的刻度线、页眉的人类可读封印与分片摘要，不依赖字体、墨水或条形码。`parse_plate_svg()` 只从 `class="bit"` 矩形的 `x/y` 坐标反推位图（不读取任何隐藏载荷），拼回分片后由 `Shard.decode` 校验头部、再由 Cauchy RS 重建并核对 `payload_digest`。因此蚀刻板本身就是完整的物理档案，而非对数字文件的装饰性附图。

## 14. 离线星图的跨纪元与双语呈现

`ark/web/export.py` 在单文件 HTML 中嵌入：创世卷文档与图谱、主分片与浏览器端解码器、全部追加纪元的文档、英文平行语料、语料摘要、见证声明及其校验结果。`reader.html` 内 `ALL_ZH`（54 篇 = 48 创世 + 6 ECHO）与 `TR`（48 篇英文）按当前语言切换；文档打开时校验 `byEntity` 是否存在以避免跨纪元文档破坏星图选择。整套界面仍是单文件、零 CDN、零外部请求。

## 15. 外部时间锚定回执（ARK-ANCHOR/1）

哈希链只能证明「内部自洽」，无法证明「这份历史不是昨天连同封印一起重新造出来的」。把封印摘要交给方舟之外的世界保管，才能给时间加上一把锁。ARK 不绑定任何具体服务，只定义唯一的锚定原像：

```
preimage = canonical_json({"ark": "ARK-ANCHOR/1", "seal": "ark1:..."})
```

外部载体只需记录 `preimage`（或其 SHA-256 / SHA-256d / BLAKE2b / RFC 6962 叶哈希），回执保存为 JSON，离线验证器分三类：

- **`rfc6962`**：叶哈希 `SHA-256(0x00 || preimage)`，节点哈希 `SHA-256(0x01 || L || R)`，树根按 RFC 6962 §2.1 的「小于 n 的最大 2 的幂」递归拆分；包含性证明按 §2.1.1 审计路径算法逐层重算。
- **`bitcoin`**：锚定交易 id 为 `SHA-256d(preimage)`；区块内 Merkle 树使用双 SHA-256、奇数层复制末节点；验证时校验索引、路径长度 `(tx_count-1).bit_length()` 与根一致。
- **`attested`**：外部见证方对 `{seal, anchored_at, medium, reference}` 的规范 JSON 做 Ed25519 签名；`medium` 与 `reference`（公开可查证的期号、馆藏号、URL）必填，缺少任何一项即判无效。

信任边界：回执中的 `root_hash` / `merkle_root` 是信任锚，理想情况下应与载体公开（最好已签名）的树头或区块头核对；`tree_size`、`tx_count` 描述树形而非独立签名值。`ark anchor request <ark> --text` 生成可直接刊登的锚定启事，`ark anchor verify <receipt> --path <ark>` 核对回执所锚定的正是该方舟的创世封印。

## 16. 分叉协商协议（ARK-CONVERGENCE/1）

两位诚实的档案员可能在同一高度各自追加了不同的纪元。两条分支都合法，网络中没有协调者，协议必须让每台机器独立得到同一个答案：

1. 两条分支必须各自通过 `Chronicle.verify()`（序号、前驱哈希、摘要、根 CID）。
2. 两者必须共享同一创世条目（`entries[0].hash` 相同），否则拒绝协商——那是两座无关方舟。
3. 一方是另一方前缀时快进（`fast-forward`），无争议条目。
4. 真正分歧于序号 `s` 时：**更长的链胜出**（`longest-chain`）；同高则比较 `entries[s].hash` 的字典序，**较小者胜出**（`first-divergent-hash`）。规则对交换输入对称，因此 `verdict_id = ark1:BLAKE2b(canonical_json(core))` 与参数顺序无关。
5. 败方自 `s` 起的条目原样收录在裁决的 `orphans` 字段中，不删除、不改写——分歧被保留为可审计的异议证据。

`ark fork compare <a> <b>` 读取 `chronicle.json` 或方舟目录，输出可转发、可复核的裁决；`verify_resolution()` 会独立重算并比对 `verdict_id`，`adopt()` 在采纳前再次校验裁决，拒绝被篡改的证书。

## 17. 磁盘镜像与种子分发（ARK-SEED/1）

封印之后的下一道难题是「如何启程与流转」：让整座方舟以单一文件穿过 U 盘、图书馆、局域网与邮寄光盘，同时让接收方无需信任发送者就能逐块核对。

镜像布局（大端序、全文件按 POSIX 路径排序，确定性可复现）：

```
magic "ARKSEED1" (8B) | version uint16 (1) | header_len uint32
header (canonical_json) | 全零填充至 piece_length 的整数倍
按顺序拼接的全部文件字节 | 全零填充至 piece_length 的整数倍
```

- **头部**绑定创世封印、`piece_length` 与文件表 `{path, size, cid}`；文件表 Merkle 根 `file_tree_root` 记录在证书中，避免只改路径不改内容。
- **逐块校验**：每个 `piece_length` 块（默认 16 KiB，2 的幂）的 SHA-256 汇成块列表与 BLAKE2b Merkle 根；`verify_piece()` 允许点对点交换时逐块验真，不必等整包到齐。`verify_image()` 会精确定位损坏块下标。
- **无 tracker 的 BEP 3 种子**：从同一镜像字节按 BEP 3 编码生成 `.torrent`（`name`、`piece length`、`length`、逐块 SHA-1 拼接的 `pieces`，不含 `announce`），`info_hash = SHA-1(bencode(info))`，磁力链接附带 `x.ark=<创世封印>` 与 `x.ark-seed=<seed_id>` 扩展参数。即使 swarm 与 tracker 全部消失，磁力链接仍是一枚可离线解读的身份标签。
- **证书自绑定**：`seed_id = ark1:BLAKE2b(canonical_json(core))`；证书另绑定 `root_cid`、`payload_digest`、可选的 `corpus_seal`。`ark seed verify --extract <dir>` 先逐块/逐文件验真，再解包并执行完整 `ArkReader.verify()`，确保镜像里的确是一枚可独立验证的方舟。

## 18. 离线光学回读与介质退化仿真（ARK-OPTIC/1）

`ARK-ETCH/1` 给出了可以刻进金属或胶片的空间编码，但一块物理板在数十年后能否被重新读出，必须有一条不依赖任何成像库、也不依赖隐藏元数据的验证链路。`ark/core/optic.py` 闭合了「蚀刻板 → 退化扫描件 → 像素回读 → 方舟校验」这一完整实测回路：

- **最小 PNG 编解码器**：仅用 `zlib` 与 `struct` 实现 8-bit 灰度／RGB、非隔行 PNG 的读写；解码逐个还原 None / Sub / Up / Average / Paeth 五种扫描线滤波，并逐块校验 CRC；RGB 按整数权重 `299/587/114` 转为灰度。
- **纯几何栅格化**：`render_plate_raster()` 只解析 `class="bit|fiducial|fiducial-hole"` 的 `x/y/width/height` 与 `fill`，无视 `data-*` 属性与文字；因此把 `data-seal` 改成伪值也不会改变栅格 pixels。
- **确定性退化**：`Degradation` 以固定种子依次施加垂直光照梯度、均匀颗粒、可分离 `[1,2,1]` 模糊、椒盐噪点、单像素划痕与整数平移（扫描仪错位）。四档预设 `none / light / heavy / corroded` 均为可复现函数，其中 `light` 保证位精确，`corroded` 用于压测不可读判定。
- **基准点对齐**：在 `MARGIN_MM`、`HEADER_MM`、`cols`、`rows`、`cell_mm` 推出的四角名义坐标附近 ±16 mm 窗口内做全像素搜索，以「8 mm 黑环均值 − 3 mm 白孔均值」为评分定位四个基准点；由孔心间距反推每格像素边长 `cell_px` 与 `cell_mm`，并拒绝各向异性或越界网格。全程不读取 SVG 元数据。
- **中心窗口采样与 Otsu 阈值**：因为实心方块仅占 `0.82 × cell`，采样半径取 `round(0.18 × cell_px)`（窗口严格落在方块内部），避免边缘部分覆盖把稀疏末页的阈值拉偏；再对全格暗度直方图做 Otsu 分割得到 0/1 位流。
- **分片重建与互证**：文件名采用 1-based 的 `shard-NN-plate-PP.png`（`plate-01` 对应页 0），页 0 内嵌的 44 字节分片头独立复核 `index`；按 `payload_len = ceil(original_size / k)` 计算所需页数并截断到精确长度。解码出的页字节经 `Shard.decode` 与 `ShardSet(shards).restore()` 做 Cauchy RS 恢复，由 `payload_digest` 作最终判据。`reference/*.svg` 仅用于统计误码数，绝不参与解码或纠偏；重复标签、错标分片、篡改位与严重腐蚀都会返回结构化 `ok: false` 诊断及退出码 1。

CLI 提供 `ark optic capture`（生成退化 PNG 与诊断参考板）与 `ark optic verify`（仅凭 PNG 像素验收并输出可转发的 `optical_notice` 声明）。

## 19. 格式化石防护与四方自举（ARK-BOOT/JS）

若 Python、C 与 Rust 编译器都不可得，只剩浏览器引擎或一台能运行 JavaScript 的旧设备，方舟仍须能被重建。`bootstrap/ark_bootstrap.js` 是独立于 `reader.html` 的第四份最小解码器（前三者为 Python、C99、Rust）：

- **仅用语言内建能力**：核心实现只用 `BigInt`（64 位字与掩码 `2^64-1`）、`Uint8Array` 与 `Buffer`，不引入任何 npm 包；CLI 仅在入口处读取 Node 内置的 `node:fs`，同一源文件亦可在浏览器中作为库加载。
- **BLAKE2b-256**：按 RFC 7693 实现 12 轮 `G` 混合与 10 组 `SIGMA`，参数块 `0x01010020`（fanout=1、depth=1、keylen=0、digestlen=32），逐 128 字节压缩并处理末块标志；`--hash-file` / `--hash-hex` 与 Python `hashlib.blake2b(digest_size=32)` 在 0–69,536 字节的块边界上逐字节一致。
- **GF(2⁸) 与 Cauchy RS**：与本原多项式 `0x11D`、44 字节分片头及 `[I_k ; C]` 生成矩阵逐项同构；Gauss-Jordan 求逆时严格按分片索引排序取前 `k` 枚，与 C / Rust 行为一致。
- **离线自证**：`--self-test` 内置 3 组 BLAKE2b-256 权威向量、255 个元素的逆元与交换律检验，并**穷举 `C(16,10)=8008` 组分片子集**验证 `A · A⁻¹ = I`，在离线机器上直接证明 MDS 恢复对任意 10 枚组合成立。
- **四方交叉验证**：同一组 10/16 分片（含纯校验分片）在 Python / C99 / Rust / JavaScript 下输出相同的 69,536 字节与 `BLAKE2b-256: 5183f3c3…394dc87`；篡改、重复索引、不足 10 枚或错误期望摘要均被拒绝。

## 20. 跨纪元统一知识图谱（ARK-UNIFIED/1）

每枚纪元都是独立封印的方舟，实体 ID 只在卷内唯一。`ark/core/unified.py` 提供不改写任何源卷的**派生投影**：先执行完整 `ArkReader.verify()`，再按纪元序号载入创世卷与全部子卷图谱。创世实体保留原 ID；后续冲突 ID 改为 `epoch-N:<id>`，若仍冲突则追加确定性序号。每个节点写入 `_ark_epoch`、`_ark_epoch_seq`、`_ark_seal`、`_ark_original_id`，文档节点另写 `_ark_doc_key`，因此星图可以看到每个结论来自哪枚封印。

统一图谱不会凭标题相似度伪造知识联结。它只为不同纪元中**共享至少一个精确标签**的文档节点生成 `跨纪元共享标签` 边，边证据列出标签全集与两端原始文档 ID，方向由较晚纪元指回较早纪元。当前创世卷 75 节点 / 149 边与 ECHO 6 节点 / 7 边合并为 81 节点 / 158 边，其中 2 条为派生证据桥；PageRank 在这 81 个节点上一次性重算，而不是各卷排名的事后拼接。

`ark graph <ark> --all` 输出统一图谱统计、邻域与最短路径；`ark/web/export.py` 把同一投影嵌入 `reader.html`，以紫色外环标识追加纪元节点、金色虚线标识证据桥。投影 CID 由规范化图谱字节计算，可离线重算验证；源 `genesis/`、ECHO 子卷与其封印保持字节不变。

## 21. 证据链问答与矛盾检测（ARK-REASON/1）

`ark/core/reasoning.py` 在已验证的 `KnowledgeGraph` 或 `ARK-UNIFIED/1` 投影上工作，不调用语言模型，也不把文本相似度当成结论。问题中的中文二元词与英文词元只用于匹配实体的**精确标签和别名**；同分时按词在问题中的首次出现位置与实体 ID 排序，因此「冗余如何帮助纠错？」会确定性地解析为 `echo-redundancy → cs-errorcorrection`，而不是受字典或哈希迭代顺序影响。

路径搜索按广度优先层进行，只接受 `evidence` 非空的边（可用 `--allow-empty-evidence` 显式关闭）。每个节点最多保留 `max_paths` 条按证据权重排序的前缀，同分按实体 ID 元组决胜；该上界不会丢掉更优后缀，因为相同前缀的扩展边权重完全相同。输出逐步记录源/目标标签、关系、证据、权重与两端纪元/封印溯源，并明确声明「关联不自动等于因果」。找不到路径只表示给定深度与证据约束下无解，不表示命题为假。

矛盾检测同样保持保守：关系名含「矛盾/冲突/互斥/反驳/否定/反对」才记为显式矛盾；「对抗/对照/争议/张力」单列为张力；实体可用 `attributes.claim` 与 `attributes.polarity` 编码同一主张的肯定/否定两侧。检测器不对正文做统计分类，因此「未发现矛盾」从不被表述为「全局一致」。

每份报告绑定 `graph_cid`、可选创世封印、请求参数与完整结果，并计算 `report_id = ark1:BLAKE2b(canonical_json(report_core))`。`ark reason verify <report> --path <ark>` 会重新构建同一请求、逐字段重算结果与报告 ID；篡改证据、更换图谱或换一枚方舟都会失败。`reader.html` 内嵌同一协议生成的跨纪元样例与矛盾/张力统计，仍保持单文件、零外部请求。

## 22. 文明仪表盘与可拆解盲区（ARK-DASHBOARD/1）

方舟不仅要能自证完整，还要能诚实回答「还有什么没被封好」。`ark/core/dashboard.py` 只在已验证的统一图谱与平行语料上计算派生指标，不写入任何源卷，并把每一项分值拆回可核对的原始封印对象：

- **覆盖盲区**：领域证据密度 `evidenced_edges / incident_edges`（阈值 0.5）、跨领域带证据联结数、无带证据入/出边的孤立典籍、文献依据少于 2 条的典籍，以及全文文档频率恰为 1 的孤儿标签；每条盲区都列出对应 doc ID / 标签，`coverage_score` 由「有证据典籍比例、存在跨域联结的领域比例、共享标签比例」按 `0.4 / 0.3 / 0.3` 加权构成。
- **典籍年代与引用衰减**：确定性中文年代解析器把「约公元前300年」「17—20世纪」「20世纪下半叶」「约30亿年前至今」「公元前2世纪—15世纪」等描述解析为数值区间起点；「春秋战国」「自古至今」等无名年代返回空列表并单列为 `非数值年代`，绝不臆造年份。对每篇典籍统计统一图谱中的带证据入边与精确共享标签引用数之和 `reference_reach`，再按 `2^(-age / half_life_years)` 加权（默认半衰期 100 年，`as_of` 取创世时间链首条时间戳而非墙上时钟），得到五大年代队列留存率与全局 `decay_index`。它衡量的是封闭档案内部的互证分布，**不代表外部真实引用次数**。
- **语种不平衡**：包含原文槽位与所有译本槽位，计算归一化香农熵 `balance_index = H / ln(L)`，再乘以最低译本覆盖率得到 `language_health`；`untranslated` 精确列出缺少译本的封印文档键。

报告核心的规范 JSON 摘要构成 `report_id = ark1:BLAKE2b(...)`，同时绑定 `genesis_seal`、`root_cid`、`chronicle_tip`、`graph_cid` 与 `corpus_seal`。`ark dashboard verify` 会从方舟重放全部指标，校验自摘要与重算摘要，并可通过 `--as-of` / `--half-life` 锁定评估参数；评分只描述封印档案内部结构，绝不把「未检出盲区」表述为「人类知识完备」。

## 23. 为何不用现成依赖

所有组件均为数百行以内的清晰实现，目的不是重新发明轮子以炫技，而是让**整套文明档案在最极端条件下仍可被一个人在一台干净的机器上从零重建**。依赖越少，跨越世纪的可读性越高。
