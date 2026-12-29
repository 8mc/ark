"""Independent JavaScript bootstrap verifier and four-way cross-verification."""

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "bootstrap" / "ark_bootstrap.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestJavaScriptBootstrap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((REPO / "genesis" / "manifest.json").read_text(encoding="utf-8"))
        cls.digest = cls.manifest["payload_digest"]
        cls.size = cls.manifest["shards"]["original_size"]
        cls.shard_dir = REPO / "genesis" / "shards"

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["node", str(SCRIPT), *args], capture_output=True, text=True)

    def _recover(self, keep: list[int], digest: str | None = None) -> subprocess.CompletedProcess:
        args = [digest or self.digest, str(self.size)]
        args += [str(self.shard_dir / f"shard-{i:02d}.ark") for i in keep]
        return self._run(*args)

    def test_syntax_check(self):
        r = subprocess.run(["node", "--check", str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_self_test_blake2b_vectors_and_exhaustive_mds(self):
        r = self._run("--self-test")
        self.assertEqual(r.returncode, 0, r.stderr)
        report = json.loads(r.stdout)
        self.assertTrue(report["ok"])
        self.assertEqual(report["vectors"], 3)
        self.assertEqual(report["field_elements"], 255)
        self.assertEqual(report["mds_subsets"], 8008)  # C(16, 10)

    def test_blake2b_matches_stdlib_across_block_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            for n in (0, 1, 127, 128, 129, 255, 256, 257, 1000, 69536):
                data = bytes((i * 37 + 11) & 255 for i in range(n))
                p = Path(tmp) / f"b{n}.bin"
                p.write_bytes(data)
                expected = hashlib.blake2b(data, digest_size=32).hexdigest()
                r = self._run("--hash-file", str(p))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout.strip(), expected, f"length {n}")
        short = b"ark-formatted-stone"
        self.assertEqual(
            self._run("--hash-hex", short.hex()).stdout.strip(),
            hashlib.blake2b(short, digest_size=32).hexdigest(),
        )

    def test_recovers_genesis_from_ten_mixed_shards(self):
        r = self._recover([2, 3, 5, 7, 8, 9, 11, 12, 14, 15])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("SEAL VERIFIED", r.stdout)
        self.assertIn(f"BLAKE2b-256: {self.digest}", r.stdout)
        self.assertIn("recovered 69536 bytes from 10/16 shards", r.stdout)

    def test_recovers_from_parity_only_shards(self):
        r = self._recover(list(range(6, 16)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(self.digest, r.stdout)
        self.assertIn("SEAL VERIFIED", r.stdout)

    def test_multiple_shard_subsets_agree_with_python_recovery(self):
        from ark.core.ark import ArkReader

        expected = ArkReader(REPO / "genesis").load_shards().restore()
        expected_digest = hashlib.blake2b(expected, digest_size=32).hexdigest()
        self.assertEqual(expected_digest, self.digest)
        subsets = [
            [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
            [0, 2, 4, 6, 8, 10, 12, 14, 1, 15],
            [7, 3, 11, 15, 0, 9, 5, 13, 1, 10],
            [6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
        ]
        for keep in subsets:
            with self.subTest(keep=keep):
                r = self._recover(keep)
                self.assertEqual(r.returncode, 0, r.stderr)
                line = next(l for l in r.stdout.splitlines() if l.startswith("BLAKE2b-256: "))
                self.assertEqual(line.split(": ", 1)[1], self.digest)

    def test_rejects_wrong_expected_digest(self):
        r = self._recover(list(range(10)), digest="00" * 32)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("digest mismatch", r.stderr)

    def test_rejects_insufficient_shards(self):
        r = self._recover([0, 1, 2])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Need at least 10 shards", r.stderr)

    def test_rejects_duplicate_shard_index(self):
        r = self._recover([0, 0, 2, 3, 4, 5, 6, 7, 8, 9, 10])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Duplicate shard index", r.stderr)

    def test_rejects_tampered_shard(self):
        with tempfile.TemporaryDirectory() as tmp:
            shards = []
            for i in range(10):
                raw = bytearray((self.shard_dir / f"shard-{i:02d}.ark").read_bytes())
                if i == 4:
                    raw[-1] ^= 0x01
                p = Path(tmp) / f"shard-{i:02d}.ark"
                p.write_bytes(bytes(raw))
                shards.append(str(p))
            r = self._run(self.digest, str(self.size), *shards)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("digest mismatch", r.stderr)


@unittest.skipUnless(
    shutil.which("node") and shutil.which("gcc") and shutil.which("rustc"),
    "node, gcc and rustc are required for four-way cross-verification",
)
class TestFourWayBootstrapAgreement(unittest.TestCase):
    """Python / C99 / Rust / JavaScript agree byte-for-byte on the same shards."""

    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((REPO / "genesis" / "manifest.json").read_text(encoding="utf-8"))
        cls.keep = [2, 3, 5, 7, 8, 9, 11, 12, 14, 15]
        cls.args = [cls.manifest["payload_digest"], str(cls.manifest["shards"]["original_size"])]
        cls.args += [str(REPO / "genesis" / "shards" / f"shard-{i:02d}.ark") for i in cls.keep]
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.c_bin = root / "ark_bootstrap_c"
        cls.rs_bin = root / "ark_bootstrap_rs"
        subprocess.run(
            ["gcc", "-O2", "-std=c99", "-Wall", "-Wextra", "-Werror",
             "-o", str(cls.c_bin), str(REPO / "bootstrap" / "ark_bootstrap.c")],
            check=True, capture_output=True, text=True,
        )
        subprocess.run(
            ["rustc", "-O", "-D", "warnings", "-o", str(cls.rs_bin),
             str(REPO / "bootstrap" / "ark_bootstrap.rs")],
            check=True, capture_output=True, text=True,
        )

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_four_independent_implementations_emit_same_digest(self):
        outputs = {}
        for name, cmd in (
            ("c", [str(self.c_bin), *self.args]),
            ("rust", [str(self.rs_bin), *self.args]),
            ("js", ["node", str(SCRIPT), *self.args]),
        ):
            r = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{name}: {r.stderr}")
            line = next(l for l in r.stdout.splitlines() if l.startswith("BLAKE2b-256: "))
            outputs[name] = line.split(": ", 1)[1]
        from ark.core.hashing import hash_bytes
        from ark.core.ark import ArkReader

        outputs["python"] = hash_bytes(ArkReader(REPO / "genesis").load_shards().restore()).hex()
        self.assertEqual(len(set(outputs.values())), 1, outputs)
        self.assertEqual(outputs["python"], self.manifest["payload_digest"])


if __name__ == "__main__":
    unittest.main()
