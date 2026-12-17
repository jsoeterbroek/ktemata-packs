#!/usr/bin/env python3
"""Validate, hash and verify Ktemata content pack manifests.

A pack is a JSON manifest plus artifacts (ZIM, AI index, docs). The manifest is the
contract between ktemata-packs, ktemata-node and ktemata-kiwix; it never contains the
archives, and it never contains secrets.

  ./tools/packctl.py validate examples/science-open-demo.json
  ./tools/packctl.py validate examples/*.json
  ./tools/packctl.py hash dist/
  ./tools/packctl.py verify examples/science-open-demo.json --root dist
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SCHEMA_VERSION = 1
PROFILES = {"medical", "law", "science", "general", "custom"}
KINDS = {"zim", "index", "doc", "media", "other"}
STATUSES = {"draft", "review", "released"}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VERSION = re.compile(r"^\d{4}\.\d{2}(\.\d+)?$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
ID = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")
LANG = re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")
SEMVER = re.compile(r"^\d+\.\d+(\.\d+)?$")
PATH = re.compile(r"^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$")


class PackError(Exception):
    pass


def check_manifest(data: dict) -> list[str]:
    """Semantic validation. The JSON Schema is the spec; this is the executable gate."""
    errors: list[str] = []

    def need(key: str, kind, where: str = "manifest"):
        value = data.get(key)
        if not isinstance(value, kind):
            errors.append(f"{where}: {key} must be {kind.__name__}")
            return None
        return value

    if data.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}")
    for key in ("id", "version", "profile", "language", "title", "description",
                "status", "created", "updated"):
        need(key, str)
    for key, pattern, label in (
        ("id", ID, "id"), ("version", VERSION, "version"),
        ("language", LANG, "language"), ("created", DATE, "created"),
        ("updated", DATE, "updated"),
    ):
        value = data.get(key)
        if isinstance(value, str) and not pattern.match(value):
            errors.append(f"{label} has the wrong format: {value!r}")
    if data.get("profile") not in PROFILES:
        errors.append(f"profile must be one of {sorted(PROFILES)}")
    if data.get("status") not in STATUSES:
        errors.append(f"status must be one of {sorted(STATUSES)}")

    sources = data.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("sources must be a non-empty array")
        sources = []
    for i, source in enumerate(sources):
        if not isinstance(source, dict):
            errors.append(f"sources[{i}] must be an object")
            continue
        for key in ("name", "url", "licence", "retrieved"):
            if not isinstance(source.get(key), str) or not source[key].strip():
                errors.append(f"sources[{i}].{key} is required")
        if not str(source.get("url", "")).startswith(("http://", "https://")):
            errors.append(f"sources[{i}].url must be http(s)")
        if not DATE.match(str(source.get("retrieved", ""))):
            errors.append(f"sources[{i}].retrieved must be YYYY-MM-DD")

    artifacts = data.get("artifacts")
    if not isinstance(artifacts, list):
        errors.append("artifacts must be an array")
        artifacts = []
    seen: set[str] = set()
    total = 0
    for i, art in enumerate(artifacts):
        if not isinstance(art, dict):
            errors.append(f"artifacts[{i}] must be an object")
            continue
        path = art.get("path")
        if not isinstance(path, str) or not PATH.match(path) or ".." in path.split("/"):
            errors.append(f"artifacts[{i}].path must be relative and safe")
        elif path in seen:
            errors.append(f"artifacts[{i}].path is duplicated: {path}")
        else:
            seen.add(path)
        if art.get("kind") not in KINDS:
            errors.append(f"artifacts[{i}].kind must be one of {sorted(KINDS)}")
        size = art.get("size")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            errors.append(f"artifacts[{i}].size must be a non-negative integer")
        else:
            total += size
        if not isinstance(art.get("sha256"), str) or not SHA256.match(art["sha256"]):
            errors.append(f"artifacts[{i}].sha256 must be 64 lowercase hex characters")

    req = data.get("requirements")
    if not isinstance(req, dict):
        errors.append("requirements must be an object")
    else:
        for key in ("min_node", "min_kiwix"):
            if not isinstance(req.get(key), str) or not SEMVER.match(req[key]):
                errors.append(f"requirements.{key} must be a version like 1.0")
        disk = req.get("disk_gb")
        if not isinstance(disk, (int, float)) or isinstance(disk, bool) or disk <= 0:
            errors.append("requirements.disk_gb must be > 0")
        elif total and disk * 1_000_000_000 < total:
            errors.append("requirements.disk_gb is smaller than the artifacts")

    if data.get("profile") in {"medical", "law"} and not data.get("disclaimers"):
        errors.append("medical and law packs need at least one disclaimer")
    if data.get("status") == "released":
        if not artifacts:
            errors.append("a released pack needs at least one artifact")
        if not data.get("reviewed_by"):
            errors.append("a released pack needs reviewed_by")
        if not data.get("key_id"):
            errors.append("a released pack needs key_id (see packs sign)")
    if "key_id" in data and not (isinstance(data["key_id"], str)
                                 and re.match(r"^[0-9a-f]{16}$", data["key_id"])):
        errors.append("key_id must be 16 lowercase hex characters")
    if data.get("status") == "draft" and artifacts:
        errors.append("draft packs must not ship artifacts (set status to review/released)")
    return errors


def validate(path: Path) -> int:
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        print(f"{path}: {exc}", file=sys.stderr)
        return 1
    errors = check_manifest(data)
    if errors:
        for error in errors:
            print(f"{path}: {error}", file=sys.stderr)
        return 1
    print(f"{path}: OK ({data['id']} {data['version']}, {data['status']})")
    return 0


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def hash_tree(root: Path) -> list[dict]:
    if not root.is_dir():
        raise PackError(f"not a directory: {root}")
    rows = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        rows.append({"path": rel, "kind": kind_for(rel), "size": path.stat().st_size,
                     "sha256": sha256_file(path)})
    return rows


def kind_for(path: str) -> str:
    suffix = Path(path).suffix.lower()
    return {
        ".zim": "zim", ".idx": "index", ".json": "index", ".pdf": "doc",
        ".epub": "doc", ".txt": "doc", ".md": "doc", ".mp4": "media",
        ".webm": "media", ".jpg": "media", ".png": "media",
    }.get(suffix, "other")


def verify(manifest_path: Path, root: Path) -> int:
    data = json.loads(manifest_path.read_text())
    errors = check_manifest(data)
    if errors:
        for error in errors:
            print(f"{manifest_path}: {error}", file=sys.stderr)
        return 1
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 1
    failed = 0
    for art in data["artifacts"]:
        path = root / art["path"]
        if not path.is_file():
            print(f"MISSING {art['path']}", file=sys.stderr)
            failed += 1
            continue
        size = path.stat().st_size
        if size != art["size"]:
            print(f"SIZE {art['path']}: {size} != {art['size']}", file=sys.stderr)
            failed += 1
        actual = sha256_file(path)
        if actual != art["sha256"]:
            print(f"SHA256 {art['path']}: {actual} != {art['sha256']}", file=sys.stderr)
            failed += 1
    if failed:
        return 1
    print(f"{manifest_path}: verified {len(data['artifacts'])} artifacts")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_validate = sub.add_parser("validate", help="validate one or more manifests")
    p_validate.add_argument("manifests", nargs="+", type=Path)

    p_hash = sub.add_parser("hash", help="hash a directory into manifest artifact rows")
    p_hash.add_argument("root", type=Path)

    p_verify = sub.add_parser("verify", help="check artifacts against a manifest")
    p_verify.add_argument("manifest", type=Path)
    p_verify.add_argument("--root", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.command == "validate":
        return max(validate(path) for path in args.manifests)
    if args.command == "hash":
        try:
            print(json.dumps(hash_tree(args.root), indent=2))
        except PackError as exc:
            print(exc, file=sys.stderr)
            return 1
        return 0
    if args.command == "verify":
        try:
            return verify(args.manifest, args.root)
        except (OSError, json.JSONDecodeError) as exc:
            print(exc, file=sys.stderr)
            return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
