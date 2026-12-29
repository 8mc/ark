import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from ark.core.chronicle import Chronicle
from ark.core.fork import (
    CONVERGENCE_VERSION,
    ForkError,
    ForkResolution,
    adopt,
    find_divergence,
    load_branch,
    resolve_fork,
    verify_resolution,
)

GENESIS_TS = "2026-12-28T00:00:00+00:00"
NEXT_TS = "2026-12-29T12:00:00+00:00"


def _root(name: str) -> str:
    return "ark1:" + hashlib.blake2b(name.encode(), digest_size=32).hexdigest()


def _genesis() -> Chronicle:
    chain = Chronicle()
    chain.append("GENESIS", _root("genesis"), timestamp=GENESIS_TS)
    return chain


def _extend(base: Chronicle, names, timestamp: str = NEXT_TS) -> Chronicle:
    chain = Chronicle(list(base.entries))
    for name in names:
        chain.append(name, _root(name), timestamp=timestamp)
    return chain


class ForkResolutionTests(unittest.TestCase):
    def setUp(self):
        self.genesis = _genesis()

    def test_identical_branches(self):
        a = _extend(self.genesis, ["A1", "A2"])
        b = _extend(self.genesis, ["A1", "A2"])
        res = resolve_fork(a, b)
        self.assertTrue(res.identical)
        self.assertFalse(res.forked)
        self.assertFalse(res.fast_forward)
        self.assertEqual(res.rule, "identical")
        self.assertEqual(res.winner_tip, res.loser_tip)
        self.assertEqual(res.preferred_branch, "same")
        self.assertEqual(res.orphans, ())
        self.assertEqual(res.common_prefix, 3)
        self.assertIsNone(res.divergence_seq)
        self.assertTrue(res.verify_id())
        self.assertEqual(res.verdict_id, resolve_fork(b, a).verdict_id)

    def test_fast_forward_is_not_a_conflict(self):
        short = _extend(self.genesis, ["A1"])
        long = _extend(self.genesis, ["A1", "A2", "A3"])
        res = resolve_fork(short, long)
        self.assertTrue(res.fast_forward)
        self.assertFalse(res.forked)
        self.assertFalse(res.identical)
        self.assertEqual(res.rule, "fast-forward")
        self.assertEqual(res.divergence_seq, None)
        self.assertEqual(res.winner_tip, long.tip)
        self.assertEqual(res.winner_length, 4)
        self.assertEqual(res.loser_length, 2)
        self.assertEqual(res.orphans, ())
        self.assertEqual(res.preferred_branch, "b")
        # Swapping arguments selects the same physical branch.
        rev = resolve_fork(long, short)
        self.assertEqual(rev.winner_tip, long.tip)
        self.assertEqual(rev.preferred_branch, "a")
        self.assertEqual(rev.verdict_id, res.verdict_id)
        self.assertTrue(rev.verify_id())
        self.assertEqual(adopt(res, short, long).tip, long.tip)

    def test_longest_chain_wins_on_conflict(self):
        a = _extend(self.genesis, ["A1", "A2"])
        b = _extend(self.genesis, ["B1"])
        res = resolve_fork(a, b)
        self.assertTrue(res.forked)
        self.assertFalse(res.fast_forward)
        self.assertEqual(res.rule, "longest-chain")
        self.assertEqual(res.common_prefix, 1)
        self.assertEqual(res.divergence_seq, 1)
        self.assertEqual(res.ancestor_hash, self.genesis.entries[0].hash)
        self.assertEqual(res.winner_tip, a.tip)
        self.assertEqual(res.winner_length, 3)
        self.assertEqual(res.loser_length, 2)
        self.assertEqual(res.preferred_branch, "a")
        # Losing entries are preserved verbatim as evidence.
        self.assertEqual(len(res.orphans), 1)
        self.assertEqual(res.orphans[0]["hash"], b.entries[1].hash)
        self.assertEqual(res.orphans[0]["title"], "B1")
        self.assertTrue(res.verify_id())
        self.assertTrue(verify_resolution(res, a, b))
        self.assertTrue(verify_resolution(res, b, a))
        self.assertEqual(resolve_fork(b, a).winner_tip, a.tip)
        self.assertEqual(adopt(res, a, b).tip, a.tip)

    def test_equal_length_tiebreak_is_symmetric_and_deterministic(self):
        a = _extend(self.genesis, ["A1", "A2"])
        b = _extend(self.genesis, ["B1", "B2"])
        res_ab = resolve_fork(a, b)
        res_ba = resolve_fork(b, a)
        self.assertEqual(res_ab.rule, "first-divergent-hash")
        expected = a if a.entries[1].hash < b.entries[1].hash else b
        self.assertEqual(res_ab.winner_tip, expected.tip)
        self.assertEqual(res_ba.winner_tip, expected.tip)
        self.assertEqual(res_ab.verdict_id, res_ba.verdict_id)
        self.assertEqual(res_ab.preferred_branch, "a" if expected is a else "b")
        self.assertEqual(res_ba.preferred_branch, "a" if expected is b else "b")
        loser = b if expected is a else a
        self.assertEqual([o["title"] for o in res_ab.orphans], ["B1", "B2"] if expected is a else ["A1", "A2"])
        self.assertEqual([o["hash"] for o in res_ab.orphans],
                         [e.hash for e in loser.entries[1:]])
        # Verdict is an order-independent certificate.
        self.assertEqual(res_ab.core(), res_ba.core())

    def test_pairwise_determinism_over_many_branches(self):
        branches = [_extend(self.genesis, list(names)) for names in (
            ["A1"], ["A1", "A2"], ["B1"], ["B1", "B2"], ["A1", "B2"],
            ["C1", "C2", "C3"],
        )]
        for i, a in enumerate(branches):
            for j, b in enumerate(branches):
                forward = resolve_fork(a, b)
                backward = resolve_fork(b, a)
                self.assertEqual(forward.verdict_id, backward.verdict_id)
                self.assertEqual(forward.winner_tip, backward.winner_tip)
                self.assertTrue(forward.verify_id(), (i, j))
                self.assertEqual(adopt(forward, a, b).tip, forward.winner_tip)

    def test_deep_fork_and_common_prefix_reporting(self):
        shared = _extend(self.genesis, ["S1", "S2"])
        a = _extend(shared, ["A3"])
        b = _extend(shared, ["B3"])
        res = resolve_fork(a, b)
        self.assertEqual(res.common_prefix, 3)
        self.assertEqual(res.divergence_seq, 3)
        self.assertEqual(res.ancestor_hash, shared.entries[2].hash)
        self.assertEqual(res.forked, True)
        self.assertEqual(len(res.orphans), 1)

    def test_find_divergence(self):
        a = _extend(self.genesis, ["A1", "A2"])
        b = _extend(self.genesis, ["A1", "B2"])
        self.assertEqual(find_divergence(a, b), 2)
        self.assertEqual(find_divergence(a, _extend(self.genesis, ["A1"])), -1)
        self.assertEqual(find_divergence(a, _extend(self.genesis, ["A1", "A2"])), -1)

    def test_unrelated_arbs_cannot_negotiate(self):
        other = Chronicle()
        other.append("OTHER GENESIS", _root("other"), timestamp=GENESIS_TS)
        with self.assertRaises(ForkError):
            resolve_fork(self.genesis, other)
        with self.assertRaises(ForkError):
            resolve_fork(self.genesis, Chronicle())

    def test_invalid_branch_is_rejected(self):
        a = _extend(self.genesis, ["A1", "A2"])
        broken_entries = list(a.entries)
        broken_entries[2] = replace(broken_entries[2], prev_hash="0" * 64)
        broken = Chronicle(broken_entries)
        with self.assertRaises(ForkError):
            resolve_fork(a, broken)
        with self.assertRaises(ForkError):
            resolve_fork(broken, a)

    def test_verdict_tampering_is_detected(self):
        a = _extend(self.genesis, ["A1", "A2"])
        b = _extend(self.genesis, ["B1"])
        res = resolve_fork(a, b)
        data = res.to_dict()
        data["rule"] = "first-divergent-hash"
        tampered = ForkResolution.from_dict(data)
        self.assertFalse(tampered.verify_id())
        self.assertFalse(verify_resolution(tampered, a, b))
        # A verdict for different branches cannot be replayed.
        c = _extend(self.genesis, ["C1", "C2", "C3"])
        self.assertFalse(verify_resolution(res, a, c))

    def test_adopt_rejects_forged_verdict(self):
        a = _extend(self.genesis, ["A1", "A2"])
        b = _extend(self.genesis, ["B1"])
        res = resolve_fork(a, b)
        data = res.to_dict()
        data["winner_tip"] = b.tip
        data["loser_tip"] = a.tip
        forged = ForkResolution.from_dict(data)
        with self.assertRaises(ForkError):
            adopt(forged, a, b)

    def test_resolution_json_roundtrip(self):
        a = _extend(self.genesis, ["A1", "A2"])
        b = _extend(self.genesis, ["B1"])
        res = resolve_fork(a, b)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "verdict.json"
            res.save(path)
            loaded = ForkResolution.load(path)
            self.assertEqual(loaded.to_dict(), json.loads(path.read_text(encoding="utf-8")))
            self.assertEqual(loaded.verdict_id, res.verdict_id)
            self.assertTrue(loaded.verify_id())
            self.assertEqual(loaded.core()["version"], CONVERGENCE_VERSION)
            self.assertTrue(verify_resolution(loaded, a, b))

    def test_load_branch_from_ark_directory(self):
        a = _extend(self.genesis, ["A1"])
        with tempfile.TemporaryDirectory() as tmp:
            chain_file = Path(tmp) / "chronicle.json"
            a.save(chain_file)
            self.assertEqual(load_branch(chain_file).tip, a.tip)
            self.assertEqual(load_branch(tmp).tip, a.tip)


if __name__ == "__main__":
    unittest.main()
