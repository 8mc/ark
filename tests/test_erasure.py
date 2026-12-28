"""Tests for GF(2^8) Reed-Solomon erasure coding."""

import itertools
import random
import unittest

from ark.core.erasure import ReedSolomon, Shard, ShardSet, gf_inv, gf_mul


class TestGaloisField(unittest.TestCase):
    def test_multiplicative_inverse(self):
        for a in range(1, 256):
            self.assertEqual(gf_mul(a, gf_inv(a)), 1)

    def test_distributivity(self):
        rng = random.Random(42)
        for _ in range(200):
            a, b, c = (rng.randrange(256) for _ in range(3))
            self.assertEqual(gf_mul(a, b ^ c), gf_mul(a, b) ^ gf_mul(a, c))


class TestReedSolomon(unittest.TestCase):
    def test_every_subset_of_k_shards_restores(self):
        payload = "若所有服务器熄灭，人类文明仍应能被重新点亮。".encode() * 7
        k, n = 4, 7
        codec = ReedSolomon(k, n)
        shards = codec.split(payload)
        self.assertEqual(len(shards), n)
        self.assertTrue(all(len(s) == len(shards[0]) for s in shards))
        for subset in itertools.combinations(range(n), k):
            restored = codec.join({i: shards[i] for i in subset}, len(payload))
            self.assertEqual(restored, payload)

    def test_arbitrary_binary_payload(self):
        payload = bytes(random.Random(7).randrange(256) for _ in range(1003))
        codec = ReedSolomon(6, 10)
        shards = codec.split(payload)
        subset = {i: shards[i] for i in (1, 3, 4, 5, 8, 9)}
        self.assertEqual(codec.join(subset, len(payload)), payload)

    def test_insufficient_shards_raises(self):
        codec = ReedSolomon(4, 6)
        shards = codec.split(b"knowledge survives")
        with self.assertRaises(ValueError):
            codec.join({i: shards[i] for i in range(3)}, len(b"knowledge survives"))

    def test_shardset_roundtrip_and_corruption_detection(self):
        payload = b"ARK/1 self-verifying archive" * 20
        sset = ShardSet.from_payload(payload, 3, 6)
        self.assertEqual(sset.restore(), payload)
        self.assertEqual(sset.subset([0, 2, 5]).restore(), payload)
        self.assertEqual(Shard.decode(sset.shards[2].encode()), sset.shards[2])
        self.assertTrue(sset.subset([1, 3, 4]).verify())

        corrupt = ShardSet({
            i: (Shard(s.index, s.total, s.data_shards, s.original_size, s.payload_digest,
                      bytes([s.payload[0] ^ 1]) + s.payload[1:]) if i == 4 else s)
            for i, s in sset.subset([1, 3, 4]).shards.items()
        })
        with self.assertRaises(ValueError):
            corrupt.restore()
        self.assertFalse(corrupt.verify())


if __name__ == "__main__":
    unittest.main()
