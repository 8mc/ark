"""External time anchoring — prove a seal existed *outside* the Ark itself.

Content hashes protect an Ark from silent edits, and signatures bind it to
witnesses, but neither can stop a well-resourced forger from rebuilding the
whole archive together with a fresh seal and claiming it is the original.
The missing ingredient is an independent clock: a record of the seal's digest
kept somewhere the forger cannot rewrite.

ARK does not depend on any particular external system surviving. Instead it
defines one canonical *anchor preimage* and ships verifiers for receipts from
three families of external carriers, all checkable offline:

``rfc6962``
    A Certificate-Transparency-style Merkle log (RFC 6962).  The receipt is an
    inclusion proof: leaf index, tree size, audit path and signed-tree-head
    root hash.  Verification follows the RFC 6962 §2.1.1 / audit-path algorithm.
``bitcoin``
    A Bitcoin-style block Merkle tree (double SHA-256, duplicate-last-note).
    The preimage is placed in an OP_RETURN output; the receipt proves that
    anchoring transaction is included in a block at a given height.
``attested``
    A signed statement by an external party (a notary, a newspaper, a
    librarian) with an Ed25519 signature over the statement, plus a public,
    checkable reference such as a URL, issue number or archive shelf mark.

No network access is ever required to verify a receipt.

Trust note: the ``root_hash`` (rfc6962) or ``merkle_root`` (bitcoin) inside a
receipt is the trust anchor.  It should be compared out of band against the
carrier's published, preferably signed, root (a transparency-log signed tree
head or a block header).  The receipt then proves that the seal's preimage is
included under that root.  ``tree_size`` and ``tx_count`` describe the tree
shape and are not independently signed; treat them as context, not as proof.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from ark.core.hashing import canonical_json, hash_bytes
from ark.core.witness import verify_signature

ANCHOR_VERSION = "ARK-ANCHOR/1"
ANCHOR_KINDS = ("rfc6962", "bitcoin", "attested")


# ---------------------------------------------------------------------------
# The canonical preimage every external carrier commits to
# ---------------------------------------------------------------------------

def anchor_preimage(seal: str) -> bytes:
    """Return the exact bytes an external system commits to for *seal*."""
    if not isinstance(seal, str) or not seal.startswith("ark1:") or len(seal) != 69:
        raise ValueError("anchor target must be an ARK seal: ark1:<64 hex>")
    return canonical_json({"ark": ANCHOR_VERSION, "seal": seal})


def anchor_request(seal: str) -> dict:
    """A self-describing anchoring request, ready to hand to any external carrier."""
    preimage = anchor_preimage(seal)
    return {
        "version": ANCHOR_VERSION,
        "seal": seal,
        "preimage_hex": preimage.hex(),
        "sha256": hashlib.sha256(preimage).hexdigest(),
        "sha256d": _sha256d(preimage).hex(),
        "blake2b": hash_bytes(preimage).hex(),
        "rfc6962_leaf_hash": rfc6962_leaf_hash(preimage).hex(),
    }


def anchor_notice(seal: str) -> str:
    """A human-readable notice suitable for printing, mailing or publishing."""
    req = anchor_request(seal)
    return "\n".join([
        "ARK-ANCHOR/1 — 公开时间锚定请求",
        "",
        f"方舟封印:              {seal}",
        f"锚定原像 (hex):        {req['preimage_hex']}",
        f"原像 SHA-256:          {req['sha256']}",
        f"原像 SHA-256d:         {req['sha256d']}",
        f"原像 BLAKE2b-256:      {req['blake2b']}",
        f"RFC 6962 叶哈希:       {req['rfc6962_leaf_hash']}",
        "",
        "请将上述原像（或其任一摘要）发布到任何可长期公开查证的载体：",
        "透明日志、区块链交易、报纸、期刊、公证处、图书馆寄存记录……",
        "随后把对方给出的包含性证明或签署声明保存为 JSON 回执，",
        "任何人仅凭 `ark anchor verify <receipt.json>` 即可离线验证：",
        "该封印在回执所载时刻已经存在，且此后未被重写。",
        "",
    ])


# ---------------------------------------------------------------------------
# RFC 6962 Certificate Transparency Merkle tree
# ---------------------------------------------------------------------------

def rfc6962_leaf_hash(data: bytes) -> bytes:
    return hashlib.sha256(b"\x00" + data).digest()


def rfc6962_node_hash(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(b"\x01" + left + right).digest()


def _largest_power_of_two_less(n: int) -> int:
    k = 1
    while (k << 1) < n:
        k <<= 1
    return k


def rfc6962_merkle_root(leaf_datas: Sequence[bytes]) -> bytes:
    """Merkle Tree Hash (MTH) as defined by RFC 6962 §2.1."""
    if not leaf_datas:
        return hashlib.sha256(b"").digest()
    if len(leaf_datas) == 1:
        return rfc6962_leaf_hash(leaf_datas[0])
    k = _largest_power_of_two_less(len(leaf_datas))
    return rfc6962_node_hash(
        rfc6962_merkle_root(leaf_datas[:k]),
        rfc6962_merkle_root(leaf_datas[k:]),
    )


def rfc6962_inclusion_path(leaf_datas: Sequence[bytes], index: int) -> list[bytes]:
    """Audit path from the leaf at *index* up to the tree root (leaf-to-root)."""
    if not (0 <= index < len(leaf_datas)):
        raise IndexError("leaf index out of range")
    path: list[bytes] = []

    def walk(m: int, lo: int, hi: int) -> None:
        n = hi - lo
        if n == 1:
            return
        k = _largest_power_of_two_less(n)
        if m < k:
            walk(m, lo, lo + k)
            path.append(rfc6962_merkle_root(leaf_datas[lo + k:hi]))
        else:
            walk(m - k, lo + k, hi)
            path.append(rfc6962_merkle_root(leaf_datas[lo:lo + k]))

    walk(index, 0, len(leaf_datas))
    return path


def verify_rfc6962_inclusion(leaf_data: bytes, leaf_index: int, tree_size: int,
                             audit_path: Sequence[bytes], root_hash: bytes) -> bool:
    """Verify an RFC 6962 inclusion proof using the audit-path algorithm."""
    if tree_size <= 0 or leaf_index < 0 or leaf_index >= tree_size:
        return False
    if len(root_hash) != 32 or len(audit_path) > 64:
        return False
    node = rfc6962_leaf_hash(leaf_data)
    fn = leaf_index
    sn = tree_size - 1
    for sibling in audit_path:
        if len(sibling) != 32:
            return False
        if fn & 1 or fn == sn:
            node = rfc6962_node_hash(sibling, node)
            while not (fn & 1) and fn != 0:
                fn >>= 1
                sn >>= 1
        else:
            node = rfc6962_node_hash(node, sibling)
        fn >>= 1
        sn >>= 1
    return sn == 0 and node == root_hash


# ---------------------------------------------------------------------------
# Bitcoin-style Merkle tree
# ---------------------------------------------------------------------------

def _sha256d(data: bytes) -> bytes:
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def bitcoin_merkle_root(txids: Sequence[bytes]) -> bytes:
    if not txids:
        raise ValueError("empty transaction list")
    level = list(txids)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [_sha256d(level[i] + level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def bitcoin_merkle_path(txids: Sequence[bytes], index: int) -> list[bytes]:
    if not (0 <= index < len(txids)):
        raise IndexError("transaction index out of range")
    path: list[bytes] = []
    level = list(txids)
    pos = index
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        path.append(level[pos ^ 1])
        level = [_sha256d(level[i] + level[i + 1]) for i in range(0, len(level), 2)]
        pos //= 2
    return path


def verify_bitcoin_inclusion(txid: bytes, index: int, tx_count: int,
                             merkle_path: Sequence[bytes], merkle_root: bytes) -> bool:
    if len(txid) != 32 or len(merkle_root) != 32:
        return False
    if tx_count <= 0 or index < 0 or index >= tx_count:
        return False
    if len(merkle_path) != (tx_count - 1).bit_length():
        return False
    node = txid
    pos = index
    for sibling in merkle_path:
        if len(sibling) != 32:
            return False
        node = _sha256d(sibling + node) if pos & 1 else _sha256d(node + sibling)
        pos >>= 1
    return node == merkle_root


# ---------------------------------------------------------------------------
# Receipts
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AnchorReceipt:
    """A portable, offline-verifiable proof that an external system saw a seal."""

    kind: str
    seal: str
    proof: dict = field(default_factory=dict)
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "version": ANCHOR_VERSION,
            "kind": self.kind,
            "seal": self.seal,
            "note": self.note,
            "proof": self.proof,
        }

    @classmethod
    def from_dict(cls, data: dict) -> AnchorReceipt:
        version = data.get("version", ANCHOR_VERSION)
        if version != ANCHOR_VERSION:
            raise ValueError(f"unsupported anchor receipt version: {version!r}")
        kind = data.get("kind")
        if kind not in ANCHOR_KINDS:
            raise ValueError(f"unsupported anchor kind: {kind!r}")
        return cls(
            kind=kind,
            seal=str(data.get("seal", "")),
            proof=dict(data.get("proof", {})),
            note=str(data.get("note", "")),
        )

    def save(self, path: Path | str) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @classmethod
    def load(cls, path: Path | str) -> AnchorReceipt:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def verify(self, seal: str | None = None) -> dict:
        """Verify the receipt offline. Never raises on malformed receipts."""
        errors: list[str] = []
        if seal is not None and self.seal != seal:
            errors.append("回执锚定的封印与目标方舟的封印不一致")
        try:
            preimage = anchor_preimage(self.seal)
        except ValueError as exc:
            return {"ok": False, "kind": self.kind, "seal": self.seal,
                    "errors": [str(exc)]}
        if self.kind == "rfc6962":
            errors.extend(self._verify_rfc6962(preimage))
        elif self.kind == "bitcoin":
            errors.extend(self._verify_bitcoin(preimage))
        elif self.kind == "attested":
            errors.extend(self._verify_attested())
        else:  # pragma: no cover - from_dict already guards this
            errors.append(f"未知锚定类型: {self.kind}")
        return {"ok": not errors, "kind": self.kind, "seal": self.seal, "errors": errors}

    # -- per-kind verifiers -------------------------------------------------

    def _verify_rfc6962(self, preimage: bytes) -> list[str]:
        errors: list[str] = []
        p = self.proof
        if p.get("preimage_hex") != preimage.hex():
            errors.append("proof.preimage_hex 与封印的锚定原像不一致")
        try:
            index = int(p["leaf_index"])
            size = int(p["tree_size"])
            path = [bytes.fromhex(x) for x in p["audit_path"]]
            root = bytes.fromhex(p["root_hash"])
        except (KeyError, TypeError, ValueError) as exc:
            return errors + [f"rfc6962 回执字段缺失或格式错误: {exc}"]
        if not verify_rfc6962_inclusion(preimage, index, size, path, root):
            errors.append("RFC 6962 包含性证明与根哈希不匹配")
        return errors

    def _verify_bitcoin(self, preimage: bytes) -> list[str]:
        errors: list[str] = []
        p = self.proof
        if p.get("preimage_hex") != preimage.hex():
            errors.append("proof.preimage_hex 与封印的锚定原像不一致")
        txid = _sha256d(preimage)
        stored = p.get("txid")
        if stored is not None and stored != txid.hex():
            errors.append("proof.txid 与锚定交易的哈希不一致")
        try:
            index = int(p["index"])
            tx_count = int(p["tx_count"])
            path = [bytes.fromhex(x) for x in p["merkle_path"]]
            root = bytes.fromhex(p["merkle_root"])
        except (KeyError, TypeError, ValueError) as exc:
            return errors + [f"bitcoin 回执字段缺失或格式错误: {exc}"]
        if not verify_bitcoin_inclusion(txid, index, tx_count, path, root):
            errors.append("Bitcoin 风格区块包含性证明与区块 Merkle 根不匹配")
        return errors

    def _verify_attested(self) -> list[str]:
        errors: list[str] = []
        p = self.proof
        statement = p.get("statement")
        if not isinstance(statement, dict):
            return ["attested 回执缺少 statement"]
        if statement.get("seal") != self.seal:
            errors.append("声明中的 seal 与回执封印不一致")
        if not str(statement.get("medium", "")).strip():
            errors.append("声明缺少 medium（发布介质）")
        if not str(statement.get("reference", "")).strip():
            errors.append("声明缺少 reference（公开可查证线索）")
        if not str(statement.get("anchored_at", "")).strip():
            errors.append("声明缺少 anchored_at（声称的锚定时间）")
        try:
            public_key = bytes.fromhex(p["public_key"])
            signature = bytes.fromhex(p["signature"])
        except (KeyError, TypeError, ValueError) as exc:
            return errors + [f"attested 回执缺少有效公钥或签名: {exc}"]
        if len(public_key) != 32 or len(signature) != 64:
            errors.append("公钥或签名长度非法")
        elif not verify_signature(public_key, canonical_json(statement), signature):
            errors.append("外部见证方对声明的 Ed25519 签名无效")
        return errors


def verify_receipt(receipt: AnchorReceipt | dict, seal: str | None = None) -> dict:
    """Convenience wrapper accepting a dict or an :class:`AnchorReceipt`."""
    if isinstance(receipt, dict):
        try:
            receipt = AnchorReceipt.from_dict(receipt)
        except (KeyError, TypeError, ValueError) as exc:
            return {"ok": False, "kind": receipt.get("kind") if isinstance(receipt, dict) else None,
                    "seal": None, "errors": [f"回执格式错误: {exc}"]}
    return receipt.verify(seal=seal)


# ---------------------------------------------------------------------------
# Builders — used by tools, demos and tests (no network needed)
# ---------------------------------------------------------------------------

def rfc6962_receipt(seal: str, log_leaves: Sequence[bytes], index: int,
                    log: str = "") -> AnchorReceipt:
    """Build a receipt for a transparency log whose leaf inputs are *log_leaves*."""
    preimage = anchor_preimage(seal)
    if not (0 <= index < len(log_leaves)) or log_leaves[index] != preimage:
        raise ValueError("the requested index does not hold this seal's preimage")
    path = rfc6962_inclusion_path(log_leaves, index)
    proof = {
        "preimage_hex": preimage.hex(),
        "leaf_index": index,
        "tree_size": len(log_leaves),
        "audit_path": [p.hex() for p in path],
        "root_hash": rfc6962_merkle_root(log_leaves).hex(),
    }
    if log:
        proof["log"] = log
    return AnchorReceipt(kind="rfc6962", seal=seal, proof=proof)


def bitcoin_receipt(seal: str, txids: Sequence[bytes], index: int,
                    block_height: int | None = None,
                    block_hash: str = "") -> AnchorReceipt:
    """Build a receipt proving the anchoring transaction is in a block.

    The anchoring transaction id is ``SHA256d(preimage)`` and must appear at
    *index* in *txids* (the block's transaction ids in order).
    """
    preimage = anchor_preimage(seal)
    txid = _sha256d(preimage)
    if not (0 <= index < len(txids)) or txids[index] != txid:
        raise ValueError("the requested index does not hold this seal's anchoring txid")
    proof = {
        "preimage_hex": preimage.hex(),
        "txid": txid.hex(),
        "index": index,
        "tx_count": len(txids),
        "merkle_path": [p.hex() for p in bitcoin_merkle_path(txids, index)],
        "merkle_root": bitcoin_merkle_root(txids).hex(),
    }
    if block_height is not None:
        proof["block_height"] = int(block_height)
    if block_hash:
        proof["block_hash"] = block_hash
    return AnchorReceipt(kind="bitcoin", seal=seal, proof=proof)


def attested_receipt(seal: str, keypair, anchored_at: str, medium: str,
                     reference: str, note: str = "") -> AnchorReceipt:
    """Build an externally signed attestation (Ed25519) for *seal*."""
    statement = {
        "seal": seal,
        "anchored_at": anchored_at,
        "medium": medium,
        "reference": reference,
    }
    signature = keypair.sign(canonical_json(statement))
    proof = {
        "statement": statement,
        "public_key": keypair.public_key.hex(),
        "signature": signature.hex(),
    }
    return AnchorReceipt(kind="attested", seal=seal, proof=proof, note=note)


def anchor_summary(receipt: AnchorReceipt) -> dict:
    """A compact, human-oriented description of a receipt."""
    p = receipt.proof
    if receipt.kind == "rfc6962":
        return {"kind": "rfc6962", "log": p.get("log", ""),
                "leaf_index": p.get("leaf_index"), "tree_size": p.get("tree_size"),
                "root_hash": p.get("root_hash")}
    if receipt.kind == "bitcoin":
        return {"kind": "bitcoin", "txid": p.get("txid"),
                "block_height": p.get("block_height"), "block_hash": p.get("block_hash", ""),
                "merkle_root": p.get("merkle_root")}
    st = p.get("statement", {})
    return {"kind": "attested", "anchored_at": st.get("anchored_at"),
            "medium": st.get("medium"), "reference": st.get("reference"),
            "signer_public_key": p.get("public_key")}
