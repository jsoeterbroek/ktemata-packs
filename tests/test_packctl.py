"""Tests for the pack manifest validator and artifact verifier."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("packctl", ROOT / "tools" / "packctl.py")
packctl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packctl)


def manifest(**overrides):
    base = {
        "schema_version": 1,
        "id": "demo-pack",
        "version": "2026.12",
        "profile": "science",
        "language": "en",
        "jurisdiction": None,
        "title": "Demo pack",
        "description": "A test manifest for the validator.",
        "status": "draft",
        "sources": [{
            "name": "Example",
            "url": "https://example.org/",
            "licence": "CC BY 4.0",
            "retrieved": "2026-12-17",
        }],
        "artifacts": [],
        "requirements": {"min_node": "0.1", "min_kiwix": "3.7", "disk_gb": 1},
        "created": "2026-12-17",
        "updated": "2026-12-17",
    }
    base.update(overrides)
    return base


class ManifestTests(unittest.TestCase):
    def test_examples_validate(self):
        for path in sorted((ROOT / "examples").glob("*.json")):
            with self.subTest(path=path.name):
                self.assertEqual(packctl.check_manifest(json.loads(path.read_text())), [])

    def test_released_pack_needs_artifacts_and_reviewer(self):
        errors = packctl.check_manifest(manifest(status="released"))
        self.assertTrue(any("artifact" in e for e in errors))
        self.assertTrue(any("reviewed_by" in e for e in errors))

    def test_medical_and_law_need_disclaimers(self):
        errors = packctl.check_manifest(manifest(profile="medical"))
        self.assertTrue(any("disclaimer" in e for e in errors))

    def test_unsafe_and_duplicate_paths(self):
        art = {"path": "a.zim", "kind": "zim", "size": 1, "sha256": "0" * 64}
        errors = packctl.check_manifest(manifest(status="review", artifacts=[art, art]))
        self.assertTrue(any("duplicated" in e for e in errors))
        bad = dict(art, path="../a.zim")
        errors = packctl.check_manifest(manifest(status="review", artifacts=[bad]))
        self.assertTrue(any("relative" in e for e in errors))

    def test_disk_smaller_than_artifacts(self):
        art = {"path": "a.zim", "kind": "zim", "size": 2_000_000_000,
               "sha256": "0" * 64}
        errors = packctl.check_manifest(
            manifest(status="review", artifacts=[art],
                     requirements={"min_node": "0.1", "min_kiwix": "3.7", "disk_gb": 1})
        )
        self.assertTrue(any("disk_gb" in e for e in errors))

    def test_draft_must_not_ship_artifacts(self):
        art = {"path": "a.zim", "kind": "zim", "size": 1, "sha256": "0" * 64}
        errors = packctl.check_manifest(manifest(artifacts=[art]))
        self.assertTrue(any("draft" in e for e in errors))

    def test_hash_and_verify_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / "a.zim").write_bytes(b"zim bytes")
            rows = packctl.hash_tree(root)
            self.assertEqual(rows[0]["path"], "data/a.zim")
            self.assertEqual(rows[0]["kind"], "zim")
            data = manifest(status="released", reviewed_by="Reviewer", key_id="0"*16,
                            artifacts=rows)
            manifest_path = root / "pack.json"
            manifest_path.write_text(json.dumps(data))
            self.assertEqual(packctl.verify(manifest_path, root), 0)
            (root / "data" / "a.zim").write_bytes(b"changed")
            self.assertEqual(packctl.verify(manifest_path, root), 1)


if __name__ == "__main__":
    unittest.main()
