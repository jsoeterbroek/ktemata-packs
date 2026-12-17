# Pack format

A pack is a JSON manifest (`schema_version: 1`) plus a bundle directory. The JSON Schema is
[`schema/pack-1.schema.json`](../schema/pack-1.schema.json); `tools/packctl.py` is the executable
gate and adds semantic checks the schema cannot express.

## Fields

| Field | Rule |
|---|---|
| `schema_version` | `1` |
| `id` | `lowercase-with-hyphens`, 3–64 chars, stable across versions |
| `version` | `YYYY.MM` or `YYYY.MM.N` |
| `profile` | `medical`, `law`, `science`, `general`, `custom` |
| `language` | BCP 47-ish `en`, `nl`, `pt-BR` |
| `jurisdiction` | ISO 3166-1 alpha-2 for law packs, otherwise `null` |
| `title`, `description` | Human-facing; shown in the node admin |
| `status` | `draft` → `review` → `released` |
| `sources[]` | `name`, `url`, `licence`, `retrieved` (`YYYY-MM-DD`), optional `notes` |
| `artifacts[]` | `path` (relative, safe), `kind`, `size`, `sha256` |
| `requirements` | `min_node`, `min_kiwix`, `disk_gb` |
| `disclaimers[]` | Required for `medical` and `law` |
| `reviewed_by` | Required for `released` |
| `created`, `updated` | `YYYY-MM-DD` |

`kind` is one of `zim`, `index`, `doc`, `media`, `other`. `packctl.py hash` infers it from the
extension (`.zim`, `.idx`, `.json`, `.pdf`, `.epub`, `.mp4`, …); correct it if needed.

## Lifecycle

- **draft** — sources are being collected; no artifacts. This is what the example manifests are.
- **review** — artifacts exist and are hashed; disclaimers and source metadata are complete.
- **released** — reviewed by a named person; artifacts are immutable for that version.

A node must reject a `draft` pack, and must reject a pack whose `min_node` is newer than itself.

## Bundle layout

```text
<id>-<version>/
  manifest.json
  manifest.json.sig        # detached Ed25519 signature (planned, see below)
  artifacts/...            # paths match the manifest exactly
```

Artifact paths are relative to the bundle root, contain no `..`, and are unique. Sizes and hashes
are checked before installation. The node installs ZIMs into `/srv/kiwix/zim`, indexes into its
AI index directory, then rebuilds `library.xml` and restarts `kiwix.service`.

## Signing

Implemented in [`tools/packsign.py`](../tools/packsign.py) with OpenSSL 3 Ed25519. The signature is
detached (`manifest.json.sig`, 64 bytes) over the **canonical JSON** of the manifest: UTF-8, keys
sorted, compact separators, no trailing newline.

```bash
./tools/packsign.py keygen --out release.pem        # 0600 private + release.pub
./tools/packsign.py sign manifest.json --key release.pem
./tools/packsign.py verify manifest.json --trusted-keys keys/
```

`sign` adds `key_id` to the manifest before signing: the first 16 hex characters of
SHA-256(public key SPKI DER). The node trusts a directory of `<key_id>.pem` public keys; an unknown
id or a modified manifest fails verification. A released manifest must carry `key_id`.

Keep the private key offline. The public key and its `key_id` are published with the pack. Never
commit `release.pem`.

## Compatibility

- The node advertises the pack schema and `min_node` it supports.
- Additive fields require a schema version bump; unknown fields are rejected, not ignored.
- Never reuse a released `id` + `version` with different artifacts.
