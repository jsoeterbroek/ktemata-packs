# ktemata-packs

Content packs for [Ktemata Node](https://github.com/jsoeterbroek/ktemata-node) and the
[Kiwix library stack](https://github.com/jsoeterbroek/ktemata-kiwix): a versioned manifest that
describes a curated, licensed, indexed knowledge set — `medical`, `law`, `science`, `general`.

**This repository holds manifests, source metadata and tooling. It does not hold ZIM archives or
AI indexes.** Those are gigabytes; they are built into signed release bundles and published as
release assets or objects, never committed to Git.

## A pack

```text
manifest.json          # the contract: sources, licences, artifacts, requirements, disclaimers
artifacts/             # not in Git: ZIMs, indexes, docs
dist/<id>-<version>/   # built bundle, published as a release asset
```

The manifest is what the node verifies and installs. Every artifact has a relative path, size and
SHA-256. Every source has a licence and retrieval date. Medical and law packs must carry
disclaimers; released packs must name a reviewer.

```bash
./tools/packctl.py validate examples/*.json
./tools/packctl.py hash dist/science-open-2026.12
./tools/packctl.py verify dist/science-open-2026.12/manifest.json --root dist/science-open-2026.12
```

## Profiles

| Profile | Examples | Gate |
|---|---|---|
| `medical` | MedlinePlus, WHO guidelines, national formularies | Disclaimer, clinical reviewer, per-document licence check |
| `law` | official gazettes, codes, court opinions | Jurisdiction, disclaimers, legal reviewer |
| `science` | Wikipedia/Wikibooks, OpenStax, public-domain texts | Licence and attribution check |
| `general` / `custom` | customer documents, mixed libraries | Customer-owned rights |

## Versioning

Packs use calendar versions (`2026.12`, `2026.12.1`) independent of hardware or app tags. A
manifest declares `min_node` and `min_kiwix`; the node refuses a pack it cannot run. The node
records the installed pack id, version, manifest hash and artifact hashes.

## Release flow

1. Curate sources and record licence/provenance in the manifest.
2. Build ZIMs and AI indexes; place them in a staging directory.
3. `packctl.py hash` the staging directory; put the rows into `artifacts`.
4. Set `status: review`, then `released` with `reviewed_by`.
5. `packctl.py verify` against the staging directory.
6. Sign the manifest with the release key (OpenSSL Ed25519; see `docs/PACK-FORMAT.md`).
7. Publish the bundle as a release asset; commit only the manifest.

```bash
./tools/packsign.py keygen --out release.pem          # once, offline
./tools/packsign.py sign dist/.../manifest.json --key release.pem
./tools/packsign.py verify dist/.../manifest.json --trusted-keys keys/
```

## Links

- [Ktemata Node](https://github.com/jsoeterbroek/ktemata-node) — the headless device.
- [ktemata-kiwix](https://github.com/jsoeterbroek/ktemata-kiwix) — Kiwix server, admin and RAG.
- [Ktemata](https://github.com/jsoeterbroek/ktemata) — the R7 laptop.

## Licence

Tooling MIT; manifests and docs CC BY-SA 4.0. Content keeps its own licences and is **not**
relicensed by this repository.
