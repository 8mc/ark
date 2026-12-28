# 向方舟添砖

ARK 欢迎一切能让知识更耐久、更易验证、更易被普通人读到的贡献。

## 开发约定

- 核心库**只使用 Python 标准库**，不引入第三方运行时依赖。
- 阅读器必须是**单文件、零 CDN、零外部字体**；所有算法在浏览器内原生实现。
- 所有哈希结构使用 `canonical_json`（排序键、无空白、UTF-8、非 ASCII 直出）。
- 新增算法需配套单元测试，并用 `python3 -m unittest discover -s tests -v` 验证。

## 添加一篇创世典籍

1. 在 `ark/knowledge/data/documents-science.json` 或 `documents-civilization.json` 中追加条目，字段包括 `id`、`title`、`category`、`era`、`tags`、`body`、`sources`。
2. 在 `ark/knowledge/data/graph.json` 中为该典籍添加概念实体（含 `"doc": "<id>"`）与至少一条有证据的联结。
3. 运行测试，然后重新封印：

```bash
python3 -m unittest discover -s tests -v
python3 -m ark seal genesis --genesis --html reader.html
python3 -m ark verify genesis
```

> 注意：创世封印会随语料变化而改变。修改语料属于铸造**新纪元**，请在提交说明中记录新旧封印，并同步更新 `README.md` 中的封印值。

## 添加或修订译文

译文位于 `ark/knowledge/data/documents-en.json`（与 `documents-*.json` 同 ID、同数量）。修订后重新挂接语料：

```bash
python3 -m ark corpus verify genesis
python3 - <<'PY'
from ark.knowledge.multilingual import attach_english_corpus
print(attach_english_corpus("genesis").seal)
PY
python3 -m ark verify genesis
```

> 语料封印会变化，但**创世封印不会**。请同时更新 README 顶部的并行语料封印值。

## 提交前检查

```bash
python3 -m unittest discover -s tests -v
python3 -m ark verify genesis
python3 -m ark corpus verify genesis
python3 -m ark witness verify witness/genesis-attestation.json
python3 -m ark search genesis 熵
python3 -m ark search genesis entropy --lang en
gcc -O2 -std=c99 -Wall -Wextra -Werror -o /tmp/ark_bootstrap bootstrap/ark_bootstrap.c
rustc -O -D warnings -o /tmp/ark_bootstrap_rs bootstrap/ark_bootstrap.rs
python3 -m ark etch plates genesis /tmp/ark-etch && python3 -m ark etch verify /tmp/ark-etch
git status --short
```

## 报告问题

若你发现任何算法缺陷、篡改检测盲区或离线阅读器兼容性问题，请开启 Issue 并附上最小复现步骤。安全性问题请优先私下联系维护者，待修复后再公开。

---

*每一篇被认真写下的典籍，都是投向时间深处的一枚信标。*
