# ARK · 人类知识永续方舟

> **若所有服务器熄灭，人类文明仍应能在一台离线机器上被重新点亮。**

**创世封印** `ark1:6aab892e77a227e597ef17820afdc7245e039fd544ef6df0cd005b4d4799c01f`
**创世纪元** `2026-12-28` · **代号** `PROMETHEUS` · **零外部依赖** · **Python 3.10+**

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
| **C 自举器** | 纯 C99 手写 BLAKE2b-256 与 RS 解码 | 几十年后仅凭一台有 C 编译器的机器即可重建文明 |

全部算法从零手写，仅使用 Python 标准库、浏览器原生 API 与 C99 标准库。**零 pip 依赖，零 CDN，零遥测。**

---

## 一分钟体验

### 1. 打开离线星图

直接用任意浏览器打开 [`reader.html`](reader.html)。你会看到：

- 48 篇横跨八大领域的人类知识典籍，可全文检索与分类筛选
- 75 个概念节点、149 条带证据的知识联结组成的交互式力导向星图（可拖拽、缩放、寻路）
- 「封印与抗毁」页签：**拖动滑块销毁分片，点击重建**，浏览器将真实执行 GF(2⁸) 高斯-约当消元并校验 SHA-256

### 2. 用命令行验证这枚方舟

```bash
python3 -m ark verify genesis
python3 -m ark search genesis 熵
python3 -m ark graph genesis --entity math-turing
python3 -m ark graph genesis --paths math-turing cs-vonneumann
python3 -m ark restore genesis --keep 0,2,4,6,8,10,12,14,15,1
python3 -m ark serve genesis --port 8000
python3 -m ark witness verify witness/genesis-attestation.json
python3 -m ark print book genesis /tmp/ark-paper-book.html
gcc -O2 -std=c99 -o /tmp/ark_bootstrap bootstrap/ark_bootstrap.c
python3 -c 'import json;m=json.load(open("genesis/manifest.json"));print(m["payload_digest"],m["shards"]["original_size"],*[f"genesis/shards/shard-{i:02d}.ark" for i in range(10)])' | xargs /tmp/ark_bootstrap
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

每篇典籍均附时代、分类、关键词与文献依据；知识图谱以 149 条带证据的联结将它们织成一张可遍历的网。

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

30 个单元测试覆盖有限域运算、全部 k 分片子集恢复、Merkle 证明、CAS 垃圾回收、时间链篡改检测、图谱遍历、BM25 排序、增量纪元、RFC 8032 Ed25519 向量、阈值见证、QR 标准结构与纸质档案册扫码重组闭环。CI 在 Python 3.10–3.13 上自动运行，复核创世封印可复现性，并用 gcc -Werror 编译 C 自举器交叉验证创世摘要。

---

## 路线图与贡献

ARK 的愿景不止于此：多语并行典籍、物理介质印刷编码（二维码/纸张）、分布式见证人网络、增量纪元与分叉协商、可验证的长期时间戳。详见 [`docs/ROADMAP.md`](docs/ROADMAP.md)。

欢迎任何人向方舟添一块砖：见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。

---

## 许可与铭记

MIT License — 自由复制，自由保存，自由重建。

> 我们无法保证服务器永在，但可以让真相在被重新读出时，自己证明自己。
>
> *「把文明打碎，不是毁灭它，而是让它更难被彻底毁灭。」*

`8MC · ARK/PROMETHEUS · 2026-12-28`
