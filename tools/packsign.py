#!/usr/bin/env python3
"""Ed25519 signing for Ktemata packs.

The signature is detached and covers the canonical JSON of the manifest:
UTF-8, keys sorted, compact separators, no trailing newline. The manifest carries
`key_id` = first 16 hex of SHA-256(public key SPKI DER); the node trusts a directory of
`<key_id>.pem` public keys and refuses a pack whose key is absent.

  ./tools/packsign.py keygen --out release.pem
  ./tools/packsign.py sign manifest.json --key release.pem
  ./tools/packsign.py verify manifest.json --trusted-keys keys/
  ./tools/packsign.py verify manifest.json --key release.pub
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SIG_SUFFIX = ".sig"


class SignError(Exception):
    pass


def canonical(data: dict) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def run(args: list[str]) -> bytes:
    try:
        return subprocess.run(args, check=True, capture_output=True).stdout
    except FileNotFoundError as exc:
        raise SignError("openssl not found (OpenSSL 3+ is required)") from exc
    except subprocess.CalledProcessError as exc:
        message = exc.stderr.decode(errors="replace").strip()
        raise SignError(message or "openssl failed") from exc


def public_key(priv: Path) -> Path:
    pub = priv.with_suffix(".pub")
    run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)])
    return pub


def key_id(pub: Path) -> str:
    der = run(["openssl", "pkey", "-pubin", "-in", str(pub), "-outform", "DER"])
    return hashlib.sha256(der).hexdigest()[:16]


def keygen(out: Path) -> tuple[Path, str]:
    if out.exists():
        raise SignError(f"refusing to overwrite {out}")
    run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(out)])
    os.chmod(out, 0o600)
    pub = public_key(out)
    return pub, key_id(pub)


def sign(manifest_path: Path, key: Path, sig_path: Path | None = None) -> tuple[str, Path]:
    if not key.is_file():
        raise SignError(f"private key not found: {key}")
    data = json.loads(manifest_path.read_text())
    pub = public_key(key)
    kid = key_id(pub)
    data["key_id"] = kid
    body = canonical(data)
    manifest_path.write_bytes(body + b"\n")
    sig = sig_path or manifest_path.with_name(manifest_path.name + SIG_SUFFIX)
    with tempfile.TemporaryDirectory() as tmp:
        msg = Path(tmp) / "manifest.json"
        msg.write_bytes(body)
        run(["openssl", "pkeyutl", "-sign", "-inkey", str(key), "-rawin",
             "-in", str(msg), "-out", str(sig)])
    print(f"key_id {kid}")
    print(f"signed {manifest_path} -> {sig}")
    return kid, sig


def verify(manifest_path: Path, key: Path | None = None,
           trusted: Path | None = None) -> str:
    data = json.loads(manifest_path.read_text())
    kid = data.get("key_id")
    if not isinstance(kid, str):
        raise SignError("manifest has no key_id (sign it first)")
    if key is None:
        if trusted is None:
            raise SignError("give --key or --trusted-keys")
        key = trusted / f"{kid}.pem"
        if not key.is_file():
            key = trusted / f"{kid}.pub"
    if not key.is_file():
        raise SignError(f"unknown key_id {kid}; no key in {key.parent}")
    if key_id(key) != kid:
        raise SignError(f"key_id mismatch: manifest {kid}, key {key_id(key)}")
    sig = manifest_path.with_name(manifest_path.name + SIG_SUFFIX)
    if not sig.is_file():
        raise SignError(f"signature not found: {sig}")
    if sig.stat().st_size != 64:
        raise SignError("signature must be 64 bytes")
    body = canonical(data)
    with tempfile.TemporaryDirectory() as tmp:
        msg = Path(tmp) / "manifest.json"
        msg.write_bytes(body)
        result = subprocess.run(
            ["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", str(key),
             "-rawin", "-in", str(msg), "-sigfile", str(sig)],
            capture_output=True,
        )
    if result.returncode != 0:
        raise SignError("signature does not verify")
    print(f"{manifest_path}: verified with key {kid}")
    return kid


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_key = sub.add_parser("keygen", help="create an Ed25519 release key")
    p_key.add_argument("--out", type=Path, required=True)

    p_sign = sub.add_parser("sign", help="sign a manifest in place (adds key_id)")
    p_sign.add_argument("manifest", type=Path)
    p_sign.add_argument("--key", type=Path, required=True)

    p_verify = sub.add_parser("verify", help="verify a manifest signature")
    p_verify.add_argument("manifest", type=Path)
    p_verify.add_argument("--key", type=Path)
    p_verify.add_argument("--trusted-keys", type=Path)

    args = parser.parse_args(argv)
    try:
        if args.command == "keygen":
            pub, kid = keygen(args.out)
            print(f"private {args.out}\npublic  {pub}\nkey_id  {kid}")
        elif args.command == "sign":
            sign(args.manifest, args.key)
        elif args.command == "verify":
            verify(args.manifest, args.key, args.trusted_keys)
    except (SignError, OSError, json.JSONDecodeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
