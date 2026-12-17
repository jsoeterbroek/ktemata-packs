"""Ed25519 pack signing tests (OpenSSL 3+ required)."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("packsign", ROOT / "tools" / "packsign.py")
packsign = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packsign)


class SignTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.key = self.root / "release.pem"
        self.pub, self.kid = packsign.keygen(self.key)
        self.manifest = self.root / "manifest.json"
        self.manifest.write_text(json.dumps({
            "schema_version": 1,
            "id": "sign-test",
            "version": "2026.12",
            "profile": "science",
            "language": "en",
            "title": "Sign test",
            "description": "A manifest for the signing tests.",
            "status": "draft",
            "sources": [{"name": "x", "url": "https://example.org/",
                         "licence": "CC BY 4.0", "retrieved": "2026-12-17"}],
            "artifacts": [],
            "requirements": {"min_node": "0.1", "min_kiwix": "3.7", "disk_gb": 1},
            "created": "2026-12-17",
            "updated": "2026-12-17",
        }))

    def test_keygen_sign_verify(self):
        kid, sig = packsign.sign(self.manifest, self.key)
        self.assertEqual(kid, self.kid)
        self.assertEqual(packsign.verify(self.manifest, key=self.pub), kid)
        trusted = self.root / "trusted"
        trusted.mkdir()
        (trusted / f"{kid}.pem").write_bytes(self.pub.read_bytes())
        self.assertEqual(packsign.verify(self.manifest, trusted=trusted), kid)
        self.assertTrue(sig.is_file())

    def test_tamper_fails(self):
        packsign.sign(self.manifest, self.key)
        data = json.loads(self.manifest.read_text())
        data["title"] = "Tampered"
        self.manifest.write_text(json.dumps(data))
        with self.assertRaises(packsign.SignError):
            packsign.verify(self.manifest, key=self.pub)

    def test_wrong_key_fails(self):
        packsign.sign(self.manifest, self.key)
        other = self.root / "other.pem"
        other_pub, _ = packsign.keygen(other)
        with self.assertRaises(packsign.SignError):
            packsign.verify(self.manifest, key=other_pub)

    def test_trusted_dir_requires_known_key(self):
        packsign.sign(self.manifest, self.key)
        trusted = self.root / "empty"
        trusted.mkdir()
        with self.assertRaises(packsign.SignError):
            packsign.verify(self.manifest, trusted=trusted)


if __name__ == "__main__":
    unittest.main()
