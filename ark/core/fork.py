"""Fork convergence — deterministic agreement between competing valid histories.

Two archivists who both legitimately extend the same Genesis may append
different epochs at the same height.  Both branches are internally valid: every
hash links, every seal recomputes, the shared prefix is identical.  The network
has no coordinator to ask, so the protocol itself must decide, identically on
every machine, which branch is canonical.

ARK-CONVERGENCE/1 is deliberately small and auditable:

1. Both branches must be internally valid Chronicle chains.
2. They must share the same genesis entry (the same Ark).  Otherwise there is
   nothing to negotiate — they are unrelated archives.
3. If one branch is a prefix of the other, the longer one simply supersedes it
   (fast-forward), and no entries are contested.
4. If they truly diverge at sequence ``s``:

   * **longest-chain** — the branch with more sealed epochs wins: more
     preserved knowledge and more work committed to the chain.
   * **first-divergent-hash** — when lengths are equal, the branch whose entry
     at ``s`` has the lexicographically smaller digest wins.  This is a coin
     flip that every observer computes the same way from data they already
     hold; it favours nobody and can be verified without communication.

5. The losing entries are never deleted or rewritten.  They are carried in the
   verdict as ``orphans`` so that the dissent remains inspectable evidence.

The verdict is sealed with a content identifier (``verdict_id``) so it can be
forwarded, quoted, or compared for equality across readers.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ark.core.chronicle import Chronicle
from ark.core.hashing import canonical_json, hash_bytes

CONVERGENCE_VERSION = "ARK-CONVERGENCE/1"


class ForkError(ValueError):
    """Raised when two branches cannot be compared under the protocol."""


@dataclass(frozen=True)
class ForkResolution:
    """The deterministic outcome of comparing two chronicle branches."""

    forked: bool
    fast_forward: bool
    identical: bool
    common_prefix: int
    divergence_seq: int | None
    ancestor_hash: str
    winner_tip: str
    loser_tip: str
    winner_length: int
    loser_length: int
    rule: str
    orphans: tuple[dict, ...]
    verdict_id: str
    version: str = CONVERGENCE_VERSION
    preferred_branch: str = field(default="", compare=False)  # "a" | "b" | "same"

    # -- sealing -----------------------------------------------------------

    def core(self) -> dict:
        """The order-independent part of the verdict that the id commits to."""
        return {
            "version": self.version,
            "forked": self.forked,
            "fast_forward": self.fast_forward,
            "identical": self.identical,
            "common_prefix": self.common_prefix,
            "divergence_seq": self.divergence_seq,
            "ancestor_hash": self.ancestor_hash,
            "winner_tip": self.winner_tip,
            "loser_tip": self.loser_tip,
            "winner_length": self.winner_length,
            "loser_length": self.loser_length,
            "rule": self.rule,
            "orphans": [dict(o) for o in self.orphans],
        }

    def verify_id(self) -> bool:
        """Recompute the verdict id from this object's own fields."""
        expected = "ark1:" + hash_bytes(canonical_json(self.core())).hex()
        return self.verdict_id == expected

    def to_dict(self) -> dict:
        data = self.core()
        data["verdict_id"] = self.verdict_id
        data["preferred_branch"] = self.preferred_branch
        return data

    @classmethod
    def from_dict(cls, data: dict) -> ForkResolution:
        return cls(
            forked=bool(data["forked"]),
            fast_forward=bool(data["fast_forward"]),
            identical=bool(data["identical"]),
            common_prefix=int(data["common_prefix"]),
            divergence_seq=(None if data.get("divergence_seq") is None
                            else int(data["divergence_seq"])),
            ancestor_hash=str(data["ancestor_hash"]),
            winner_tip=str(data["winner_tip"]),
            loser_tip=str(data["loser_tip"]),
            winner_length=int(data["winner_length"]),
            loser_length=int(data["loser_length"]),
            rule=str(data["rule"]),
            orphans=tuple(dict(o) for o in data.get("orphans", [])),
            verdict_id=str(data["verdict_id"]),
            version=str(data.get("version", CONVERGENCE_VERSION)),
            preferred_branch=str(data.get("preferred_branch", "")),
        )

    def save(self, path: Path | str) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @classmethod
    def load(cls, path: Path | str) -> ForkResolution:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def find_divergence(a: Chronicle, b: Chronicle) -> int:
    """Index of the first differing entry, or ``-1`` when one is a prefix of the other."""
    _check_comparable(a, b)
    shorter = min(len(a), len(b))
    for i in range(shorter):
        if a.entries[i].hash != b.entries[i].hash:
            return i
    return -1


def _check_comparable(a: Chronicle, b: Chronicle) -> None:
    for label, chain in (("a", a), ("b", b)):
        errors = chain.verify()
        if errors:
            raise ForkError(f"分支 {label} 不是合法时间链: {errors[0]}")
    if len(a) == 0 or len(b) == 0:
        raise ForkError("空时间链无法协商")
    if a.entries[0].hash != b.entries[0].hash:
        raise ForkError("两条链不共享同一创世条目，属于互不相关的方舟")


def resolve_fork(a: Chronicle, b: Chronicle) -> ForkResolution:
    """Compare *a* and *b* and return the deterministic verdict."""
    _check_comparable(a, b)
    shorter = min(len(a), len(b))
    common = 0
    while common < shorter and a.entries[common].hash == b.entries[common].hash:
        common += 1
    ancestor = a.entries[common - 1].hash if common else ""

    if common == len(a) == len(b):
        return _build(
            forked=False, fast_forward=False, identical=True, common_prefix=common,
            divergence_seq=None, ancestor_hash=ancestor, rule="identical",
            winner=a, loser=b, orphans=(), preferred="same",
        )

    if common == shorter:
        winner = a if len(a) > len(b) else b
        loser = b if winner is a else a
        return _build(
            forked=False, fast_forward=True, identical=False, common_prefix=common,
            divergence_seq=None, ancestor_hash=ancestor, rule="fast-forward",
            winner=winner, loser=loser, orphans=(),
            preferred="a" if winner is a else "b",
        )

    if len(a) != len(b):
        winner = a if len(a) > len(b) else b
        rule = "longest-chain"
    else:
        # Equal height: the smaller first-divergent digest wins.  Total order
        # on distinct hashes, so exactly one branch is chosen on every machine.
        winner = a if a.entries[common].hash < b.entries[common].hash else b
        rule = "first-divergent-hash"
    loser = b if winner is a else a
    orphans = tuple(entry.to_dict() for entry in loser.entries[common:])
    return _build(
        forked=True, fast_forward=False, identical=False, common_prefix=common,
        divergence_seq=common, ancestor_hash=ancestor, rule=rule,
        winner=winner, loser=loser, orphans=orphans,
        preferred="a" if winner is a else "b",
    )


def _build(*, forked: bool, fast_forward: bool, identical: bool, common_prefix: int,
           divergence_seq: int | None, ancestor_hash: str, rule: str,
           winner: Chronicle, loser: Chronicle, orphans: tuple[dict, ...],
           preferred: str) -> ForkResolution:
    core = {
        "version": CONVERGENCE_VERSION,
        "forked": forked,
        "fast_forward": fast_forward,
        "identical": identical,
        "common_prefix": common_prefix,
        "divergence_seq": divergence_seq,
        "ancestor_hash": ancestor_hash,
        "winner_tip": winner.tip,
        "loser_tip": loser.tip,
        "winner_length": len(winner),
        "loser_length": len(loser),
        "rule": rule,
        "orphans": [dict(o) for o in orphans],
    }
    verdict_id = "ark1:" + hash_bytes(canonical_json(core)).hex()
    return ForkResolution(
        forked=forked, fast_forward=fast_forward, identical=identical,
        common_prefix=common_prefix, divergence_seq=divergence_seq,
        ancestor_hash=ancestor_hash, winner_tip=winner.tip, loser_tip=loser.tip,
        winner_length=len(winner), loser_length=len(loser), rule=rule,
        orphans=orphans, verdict_id=verdict_id, preferred_branch=preferred,
    )


def verify_resolution(resolution: ForkResolution, a: Chronicle, b: Chronicle) -> bool:
    """Independently recompute the verdict for (a, b) and compare with *resolution*."""
    if not resolution.verify_id():
        return False
    try:
        fresh = resolve_fork(a, b)
    except ForkError:
        return False
    return fresh.verdict_id == resolution.verdict_id


def adopt(resolution: ForkResolution, a: Chronicle, b: Chronicle) -> Chronicle:
    """Return the canonical branch selected by *resolution* (after re-verifying it)."""
    if not verify_resolution(resolution, a, b):
        raise ForkError("裁决与当前分支不一致，拒绝采纳")
    if resolution.identical:
        return a
    if resolution.fast_forward:
        return a if len(a) >= len(b) else b
    return a if a.tip == resolution.winner_tip else b


def load_branch(path: Path | str) -> Chronicle:
    """Load a Chronicle from a JSON file or from an Ark directory's chronicle.json."""
    p = Path(path)
    if p.is_dir():
        p = p / "chronicle.json"
    return Chronicle.load(p)
