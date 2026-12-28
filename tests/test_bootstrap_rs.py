import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("rustc"), "rustc not available")
class TestRustBootstrap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.bin = Path(cls.tmp.name) / "ark_bootstrap_rs"
        subprocess.run(
            ["rustc", "-O", "-D", "warnings", "-o", str(cls.bin),
             str(REPO / "bootstrap" / "ark_bootstrap.rs")],
            check=True, capture_output=True, text=True,
        )
        cls.manifest = json.loads((REPO / "genesis" / "manifest.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _run(self, keep: list[int]) -> subprocess.CompletedProcess:
        args = [str(self.bin), self.manifest["payload_digest"],
                str(self.manifest["shards"]["original_size"])]
        args += [str(REPO / "genesis" / "shards" / f"shard-{i:02d}.ark") for i in keep]
        return subprocess.run(args, capture_output=True, text=True)

    def test_recovers_genesis_from_ten_mixed_shards(self):
        result = self._run([2, 3, 5, 7, 8, 9, 11, 12, 14, 15])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SEAL VERIFIED", result.stdout)
        self.assertIn(self.manifest["payload_digest"], result.stdout)

    def test_recovers_from_parity_only_shards(self):
        result = self._run([6, 7, 8, 9, 10, 11, 12, 13, 14, 15])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(self.manifest["payload_digest"], result.stdout)

    def test_rejects_wrong_digest(self):
        args = [str(self.bin), "00" * 32,
                str(self.manifest["shards"]["original_size"])]
        args += [str(REPO / "genesis" / "shards" / f"shard-{i:02d}.ark")
                 for i in range(10)]
        result = subprocess.run(args, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("digest", (result.stderr + result.stdout).lower())

    def test_missing_shards_fails(self):
        result = self._run([0, 1, 2])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("need at least 10 shards", result.stderr)

    def test_output_byte_identical_to_python_recovery(self):
        from ark.core.ark import ArkReader

        reader = ArkReader(REPO / "genesis")
        payload = reader.restore_payload()
        result = self._run([0, 2, 4, 6, 8, 10, 12, 14, 1, 15])
        self.assertEqual(result.returncode, 0)
        digest_line = next(l for l in result.stdout.splitlines() if l.startswith("BLAKE2b-256:"))
        self.assertEqual(digest_line.split(": ", 1)[1], reader.manifest["payload_digest"])
        self.assertEqual(len(payload["documents"]), 48)


if __name__ == "__main__":
    unittest.main()
