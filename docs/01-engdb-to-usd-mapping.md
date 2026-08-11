# 01 — Engineering Database → OpenUSD Mapping Spec

**Part of:** FEED Digital-Twin Module (Steps 7–8) · **Status:** draft v0.1 · 2026-06-17

Defines how rows in the **Engineering Database (Step 6)** become **tagged USD prims**
in the geometric twin, so that any validation finding in Step 8 (clash, access, escape)
maps back to a real **equipment tag** and writes back to the database.

This is the **Step 7 (Export)** contract. Get this right and the rest of the twin is
mechanical; get it wrong and validation history breaks every time the design changes.

---

## 1. Design goals

1. **Tag is the join key.** Every physical object exists once in the DB (a tag) and
   once in USD (a prim). They are linked by a **stable, human-readable tag**, not by a
   filesystem path or an auto-generated GUID that changes on re-export.
2. **USD carries identity, not authority.** The DB remains source of truth for
   engineering properties. USD carries *enough* metadata to (a) render, (b) run spatial
   checks, and (c) resolve back to the DB row. It does not duplicate the full datasheet.
3. **Re-export is idempotent.** Exporting the same design twice yields the same prim
   paths and same tags. A design *change* moves geometry but keeps the tag → validation
   issues stay attached to their equipment.
4. **Composable & non-destructive.** Geometry, tags, and validation results live in
   **separate USD layers** so the twin can be re-exported without losing analysis.

---

## 2. The identity model (CFIHOS / ISO 15926 → USD)

The DB classifies every object by **tag class** (CFIHOS equipment/line/instrument
classes, aligned to ISO 15926). We carry three identifiers onto every prim:

| Field | Example | Source | Role |
|---|---|---|---|
| `feed:tag` | `V-1201` | DB tag (CFIHOS) | **Join key** — stable across exports |
| `feed:class` | `PressureVessel` | CFIHOS/ISO 15926 class | Drives which validation rules apply |
| `feed:dbId` | `eqp_8f3a…` (UUID) | DB primary key | Internal resolve; never used as the join key |

> **Rule:** `feed:tag` is authoritative for linking. `feed:dbId` is a convenience
> backref. If a tag is renamed in the DB (a real engineering event), that is an explicit
> migration, logged — not a silent re-key.

These are written as **USD custom attributes** in a `feed` namespace, plus mirrored
into prim `customData` for tools that read metadata but not attributes.

---

## 3. USD stage structure

### 3.1 Prim hierarchy

Mirror the plant breakdown structure (PBS), not the CAD file layout. Process area →
unit → equipment → sub-component:

```
/Plant                         (Xform, kind=assembly)
  /Area_12                     (Xform, kind=group)   feed:area="12"
    /Unit_1201                 (Xform, kind=group)
      /V_1201                  (Xform, kind=component)  <-- equipment = tag
        feed:tag="V-1201"
        feed:class="PressureVessel"
        feed:dbId="eqp_8f3a..."
        /Geom                  (Mesh / referenced payload)
        /Nozzles
          /N1                  feed:tag="V-1201-N1"
      /P_1201A                 (Xform, kind=component)  feed:tag="P-1201A"
    /Lines
      /L_1201_001              (BasisCurve/Mesh)        feed:tag="1201-001-..."
```

- **`kind=component`** marks the level a reviewer treats as a single selectable object
  (the tagged equipment). Keep tags at this level.
- Tag characters illegal in USD prim names (`-`, `/`) are sanitized in the **prim name**
  (`V_1201`) but the **real tag** is preserved verbatim in `feed:tag`. Never reverse-parse
  the tag from the prim name — read the attribute.

### 3.2 Layer stack (non-destructive)

```
twin.usda            (root, composes the below via sublayers)
├── geometry.usd     (Step 7 export: meshes/payloads) — overwritten on re-export
├── tags.usd         (feed:tag / class / dbId overrides) — keyed by prim path
├── physics.usd      (USD Physics: colliders, mass) — for Omniverse checks
└── validation.usd   (Step 8 results: issues, markers) — NEVER overwritten by export
```

Re-export rewrites only `geometry.usd`. Because `validation.usd` overrides are keyed by
**prim path**, and prim paths are stable (derived from tag), analysis survives re-export.

---

## 4. Attribute schema (the `feed:` namespace)

Applied to each `component`-kind prim. Use a custom **applied API schema**
(`FeedTagAPI`) so the set is validated and discoverable.

| Attribute | Type | Required | Notes |
|---|---|---|---|
| `feed:tag` | `string` | yes | CFIHOS tag; the join key |
| `feed:class` | `token` | yes | Enum of CFIHOS/ISO-15926 classes used by rules |
| `feed:dbId` | `string` | yes | DB UUID backref |
| `feed:area` | `string` | yes | Process area code |
| `feed:revision` | `string` | yes | DB revision that produced this geometry |
| `feed:dexpiId` | `string` | for P&ID-linked items | Ties 3D object to DEXPI P&ID node |
| `feed:designP` `feed:designT` | `float` | optional | Carried only where a rule needs it (e.g. PSV routing) |
| `feed:maintEnvelope` | `float3` | optional | Pull/access clearance box for maintainability rule |

> **Principle:** carry the *minimum* property set the spatial rules need. Full datasheets
> stay in the DB and are fetched via `feed:dbId` when a report is rendered.

---

## 5. Mapping table (DB object → USD)

| DB object (Step 6 register) | USD representation | Tag attr | Geometry source |
|---|---|---|---|
| Equipment (vessel, pump, exchanger…) | `component` Xform + `/Geom` payload | `feed:tag` | Plant-CAD export / parametric placeholder |
| Nozzle / connection | child prim under equipment | `feed:tag` (parent-derived) | from datasheet nozzle schedule |
| Line (piping) | `BasisCurves` or swept `Mesh` | line number | routing or schematic stub |
| Instrument | small `component` + marker | instrument tag | tag location |
| Valve | `component` on a line | valve tag | catalogue block |
| Structure / platform / access way | `Mesh`, `kind=group` | structure id | civil/structural export |
| PSV / relief device | `component` + discharge vector | PSV tag | + `feed:dischargeDir` |

For the **no-RTX PoC** (Phase 2), equipment geometry can be **parametric placeholders**
(bounding primitives sized from the datasheet) — enough to run clash without real CAD.

---

## 6. Step 7 export algorithm (DB → USD)

```
for each area in project:
    create/define Area Xform  (feed:area)
    for each equipment tag in area:
        prim_path = pbs_path(area, unit, sanitize(tag))   # deterministic
        define component Xform at prim_path
        apply FeedTagAPI; set feed:tag/class/dbId/area/revision
        attach geometry:
            if CAD geometry available -> reference/payload the USD asset
            else -> author parametric placeholder from datasheet dims
        place at engineering coordinates (plant grid -> USD meters, Z-up or Y-up: fix one)
    author lines, instruments, valves similarly
write geometry.usd ; (re)write tags.usd ; leave validation.usd untouched
```

Determinism rules:
- `prim_path` is a pure function of (area, unit, tag) — **same input, same path**.
- Units: choose **meters**, set `metersPerUnit`; pick an up-axis once and document it.
- Coordinate origin: define a single plant reference point; store it in stage metadata.

---

## 7. Writeback contract (Step 8 → DB)

A validation finding must be expressible as:

```json
{
  "issueId": "clash_00417",
  "type": "clash",
  "severity": "hard",
  "primPaths": ["/Plant/Area_12/Unit_1201/V_1201",
                "/Plant/Area_12/Lines/L_1201_044"],
  "tags": ["V-1201", "1201-044-..."],
  "revision": "C",
  "location": [12.4, 3.1, 5.7]
}
```

- `tags` (not prim paths) are what the DB stores, so the issue stays meaningful even if
  the USD is regenerated.
- Findings are authored into `validation.usd` as markers AND emitted as the JSON above
  for the Engineering Database issue register.

---

## 8. Open questions to resolve next

1. ~~**Tag rename handling**~~ — **RESOLVED** (`poc/migrate_tags.py`, verified by
   `poc/demo_rename.py`). Identity continuity rides on the **immutable `dbId`**, not the
   mutable tag: export emits a `manifest.json` (dbId → tag/primPath) and backs up the
   prior one; on re-export the migrator diffs by dbId, detects renames, re-keys existing
   issues (preserving `issueId` + engineer disposition) to the new tag/path, regenerates
   the validation markers, and appends to an append-only `migration_log.json`. Removed
   dbIds mark their issues `orphaned` rather than dropping them.
2. **Up-axis & units** — confirm against the target plant-CAD export (AVEVA E3D / Plant
   3D conventions) to avoid a global flip later.
3. **Geometry source for PoC** — confirm parametric placeholders are acceptable for
   Phase 2, deferring real CAD geometry to Phase 5.
4. **`FeedTagAPI` schema** — author as a codeless USD schema (plugin) or as plain
   `customData` first? Plain customData is faster for the PoC; promote to a schema later.

---

## 9. What this unlocks

With this contract, the **Phase 2 no-RTX PoC** is: define ~5 equipment tags in a tiny DB
fixture → run the Step 7 exporter → produce tagged `geometry.usd` → run one clash check
over USD geometry (Python, `pxr` + simple AABB/mesh overlap) → emit the §7 JSON
referencing **tags**. That proves data → geometry → validation → writeback end to end on
a laptop.

**Next doc:** `02-openusd-primer.md` (USD/USD-Physics concepts this spec relies on),
then `poc/` implementing §6 + §7.
