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
| 检索层 | `ark/core/index.py` | 中文单字+bigram / 英文词元切分、BM25 + TF-IDF 余弦混合排序 |
| 封装层 | `ark/core/ark.py` | `ArkBuilder` / `ArkReader`：封印、验证、恢复、便携副本 |
| 呈现层 | `ark/web/reader.html`, `export.py` | 单文件离线星图与真实浏览器端 RS 解码 |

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

`verify()` 独立复核七项检查：CAS 对象哈希与链接、根提交存在性、提交元数据绑定、全部 Merkle 包含性证明、时间链完整性与链尖一致、封印重算、纠删码恢复与摘要一致。

## 6. 目录结构

```
genesis/
  manifest.json          # 封印、根 CID、Merkle 根与证明、分片清单、统计
  chronicle.json         # 时间胶囊链
  index.json             # 离线检索索引
  objects/<aa>/<rest>    # CAS：blob / tree / commit 节点
  shards/shard-00.ark    # 自描述纠删分片 ×16
```

## 7. 安全模型与边界

- **能防**：单点字节篡改、历史记录回写、清单元数据伪造、部分介质损毁、离线环境下的完整性核验。
- **不能防**：拥有全部算力者对整座方舟连同封印一起重新构造并对外宣称其为原版（需要外部时间戳或分布式见证人来锚定，见路线图）。
- **密钥与签名**：当前版本使用内容哈希而非非对称签名；外部见证可通过 `ChronicleEntry.witness` 字段承载第三方签名或时间戳凭证。

## 8. 为何不用现成依赖

所有组件均为数百行以内的清晰实现，目的不是重新发明轮子以炫技，而是让**整套文明档案在最极端条件下仍可被一个人在一台干净的机器上从零重建**。依赖越少，跨越世纪的可读性越高。
