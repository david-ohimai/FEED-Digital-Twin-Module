# PoC — DB → tagged USD → clash → tag-keyed writeback

The **Phase 2** proof-of-concept for the FEED digital-twin module. Proves the whole
spine — **data → geometry → validation → writeback** — on a laptop, **no RTX / no
Omniverse**.

Implements:
- **Step 7 export** (`export_to_usd.py`) per `docs/01-engdb-to-usd-mapping.md` §6
- **Step 8 clash** (`clash_check.py`) per `docs/04-step8-checks.md` §1
- Findings keyed by **equipment tag** (doc 01 §7), with results in a separate
  `validation.usd` layer so re-export never wipes analysis.

## Run

```bash
pip install -r requirements.txt      # just usd-core
python run.py
```

## Expected output

```
== Step 7: export DB -> tagged USD ==
wrote .../out/geometry.usd  (6 tagged objects)
wrote .../out/twin.usda

== Step 8: clash validation ==
1 clash finding(s) -> .../out/clashes.json
  HARD CLASH  V-1201 x 1201-044-CS  @ [0.25, 0.0, 2.5]

Done. 1 hard clash(es). Artifacts in .../out/
```

The fixture deliberately routes line **1201-044-CS** through vessel **V-1201**; the
pumps **P-1201A/B** are correctly spaced (no clash). `run.py` exits non-zero when hard
clashes exist, so it can act as a pipeline gate.

## Artifacts produced (`out/`)

| File | What |
|---|---|
| `geometry.usd` | tagged placeholder geometry (overwritten on re-export) |
| `validation.usd` | `over` issue markers — survives re-export |
| `twin.usda` | root composing validation (strongest) + geometry |
| `clashes.json` | findings for the Engineering-DB issue register, **keyed by tag** |

## What this validates about the design

- **Tag is the join key** — `clashes.json` references `V-1201`, not a fragile path.
- **Deterministic paths** — re-running export reproduces identical prim paths.
- **Layer separation** — clash markers live in `validation.usd`, not `geometry.usd`.
- **Laptop-only** — no game engine or RTX needed for the core validation spine.

## Tag-rename migration (README risk #1 — resolved)

Renaming a tag moves its prim path, which would orphan existing validation issues.
Identity continuity instead rides on the **immutable `dbId`**.

```bash
python demo_rename.py      # full scenario + assertions
```

This: exports rev A + clash → an engineer dispositions the issue → re-exports rev B
with `V-1201` renamed to `V-1201A` → migrates. The existing issue follows the vessel by
`dbId`: **same `issueId` (no duplicate), tag/path updated, disposition preserved**, and
the rename is recorded in append-only `migration_log.json`. All 7 assertions pass.

Pieces:
- `export_to_usd.py` now emits `manifest.json` (dbId → tag/primPath) and backs up the prior one.
- `clash_check.py` findings now carry `dbIds` (immutable) alongside `tags` (label).
- `migrate_tags.py` diffs manifests by dbId, re-keys issues, regenerates `validation.usd`,
  logs events. Removed dbIds mark their issues `orphaned` (never silently dropped).

## Mesh-precision clash + DEXPI whitelist

The clash check uses an **OBB separating-axis test** narrow phase (after an AABB broad
phase), so it accounts for orientation and removes the false positives a loose AABB
reports for rotated members. Topologically connected items (DEXPI, via `feed:connectedTo`
in the manifest) are suppressed at the joint **up to a nozzle tolerance** — a connection
that penetrates deeper than the tolerance is still flagged as a routing error.

```bash
python demo_meshclash.py    # AABB-only vs OBB+whitelist, with assertions
```

Demonstrates: OBB removes a rotated AABB false positive (`BR-A`×`BR-B`); the whitelist
suppresses an intended nozzle connection (`V-9001`×`9001-N1`); a line routed clean
through a vessel body (`V-9001`×`9001-044`) is still flagged despite being connected.
All 8 assertions pass. Pure `pxr.Gf` math — no numpy/fcl.

## Escape-route check (doc 04 §4)

2.5D navigation analysis: rasterize walkable decks (minus obstructions), then Dijkstra
from each manned point to muster/exit points. Flags `unreachable`, `travel_distance`,
`corridor_width`, and `single_egress`.

```bash
python demo_escape.py    # 4 decks isolating each outcome, with assertions
```

Demonstrates: `OPS-A` clean (two egresses); `OPS-B` corridor_width (0.5 m < 0.75 m);
`OPS-C` travel_distance (67 m > 45 m); `OPS-D` unreachable. 5 assertions pass.
Pure `pxr` + `heapq` — no networkx/numpy.

## Brownfield reality-capture check (doc 04 §7)

Compares the design model against an as-built point cloud (`scan.xyz`). Flags
`tie_in_deviation`, `tie_in_missing`, and `asbuilt_clash` (new design over un-modeled
existing structure). Design objects carry `feed:status` = new/existing.

```bash
python demo_brownfield.py    # synthesizes a scan, runs the comparison, asserts
```

Demonstrates: existing `V-7001` matches the scan (no false positive); `TIE-7001`
deviation 0.26 m; `TIE-7002` missing; new pump `P-7002` over an un-modeled steel column
(94 intruding points). 4 assertions pass. `make_scan.py` builds the synthetic scan.
Pure `pxr.Gf` — no Open3D/numpy.

## Spacing check (doc 04 §2)

Surface-to-surface gap per object pair vs a minimum separation looked up by class pair
from an editable rule table (`config/spacing_rules.json`). Intersecting pairs are left to
the clash check.

```bash
python demo_spacing.py    # too-close pumps & vessels flagged, well-spaced pair not
```

Demonstrates: pumps 0.3 m < 1.0 m and vessels 0.5 m < 2.0 m flagged; a well-spaced
vessel/pump (2.5 m, rule 1.5 m) not flagged. 4 assertions pass.

## Maintainability check (doc 04 §3)

For each item with a `feed:maintEnvelope` (offset+size pull/withdrawal box): clash-tests
the envelope against the scene (`pull_envelope_obstructed`, hard) and checks distance to
the nearest access surface (`insufficient_access`, soft).

```bash
python demo_maint.py
```

Demonstrates: clear exchanger → none; second exchanger's tube-pull hits vessel `V-6002`
→ obstructed (names the blocker); remote pump 8.28 m from any deck → access. 4 assertions
pass.

## PSV discharge-routing check (doc 04 §5)

Casts each relief device's discharge jet (`feed:dischargeDir`) as a ray and flags
impingement within range on personnel (`discharge_on_personnel`, hard), air intakes
(`discharge_into_intake`, hard), or equipment (`discharge_on_equipment`, soft). The
protected vessel (connected) is excluded.

```bash
python demo_psv.py
```

Demonstrates: vents-up PSV clear; horizontal vents hitting a manned platform, equipment,
and an air intake — each classified. 4 assertions pass.

## Constructability check (doc 04 §6)

Processes items in install order (`feed:installSeq`); each item's install swept volume
(crane lower-in column) is tested against everything installed earlier →
`install_path_blocked` (hard). Order-dependent.

```bash
python demo_constr.py
```

Demonstrates: vessel installed first is clear; a pump beneath it can no longer be lowered
in (blocked by the vessel); standalone item clear. 4 assertions pass.

## Engineering-Database writeback (Step 6 ← Step 8, doc 05)

Unifies all check outputs (clash/spacing/escape/brownfield `*.json`) into ONE tagged
issue register (SQLite PoC; PostgreSQL+pgvector in production). Issues are keyed by a
fingerprint over immutable `dbId`s, so re-runs don't duplicate, renames are harmless,
engineer dispositions persist, and fixed issues auto-resolve.

```bash
python demo_writeback.py    # 2 checks -> 1 register; accept; re-run; fix -> auto-resolve
```

Demonstrates: run 1 opens 2 issues from 2 checks; engineer accepts the clash; re-run
adds no duplicates and keeps the disposition; rev B (spacing fixed) auto-resolves the
spacing issue while the clash stays accepted. 7 assertions pass. API in `engdb.py`.

## Review CLI (`issuecli.py`)

Query and disposition the register from the command line:

```bash
python issuecli.py summary
python issuecli.py list --status open --area 80
python issuecli.py show ed80                       # fingerprint prefix ok
python issuecli.py accept ed80 --note "Agreed deviation"
python issuecli.py equipment --area 80
```

Filters: `--status --type --severity --tag --area --db-id`. `--area` joins through the
equipment registry. DB via `--db` or `FEED_ENGDB` (defaults to the writeback demo).
Verified by `python demo_cli.py` (7 assertions).

## Next (beyond PoC)

- Triangle-precision clash (`trimesh`/`python-fcl`) for non-convex meshes (OBB is exact
  only for convex bodies); OBB closest-feature distance for spacing on rotated bodies.
- Add ICP scan registration (Open3D) before the brownfield check.
- Multi-deck escape routes (stairs/ladders) + finer geometric corridor width.
- Re-key stored `tags` on rename inside ingest (read `migration_log.json`); add issue history.
- Visual review in Omniverse/Unreal on the same USD (Phase 5, needs RTX).
