# 04 — Step 8 Validation Checks: Algorithms & Tooling

**Part of:** FEED Digital-Twin Module · **Status:** draft v0.1 · 2026-06-17

The algorithms behind **Step 8 (3D Model & Digital-Twin Validation)**. Each check reads
the tagged USD scene (doc 01), dispatches on `feed:class` (doc 03), and emits findings in
the writeback format (doc 01 §7). Ordered from "buildable on a laptop now" to "needs
Omniverse/RTX".

---

## 0. Common machinery (shared by all checks)

- **Scene query:** traverse the USD stage, collect `component` prims with `feed:tag`,
  compute world-space geometry (`UsdGeom` bounds/meshes, doc 02 §7).
- **Spatial index:** build an **AABB tree / uniform grid** over object bounds so checks are
  near-O(n log n), not O(n²). (`scipy.spatial`, `trimesh`, or a hand-rolled grid.)
- **Rule dispatch:** `feed:class` → applicable rule set + parameters (clearances, widths).
- **Finding emitter:** every issue → the §7 JSON (referencing **tags**) + an `over` marker
  in `validation.usd`.
- **Severity:** `hard` (physical interference / code violation) vs `soft` (advisory /
  margin). Hard findings gate; soft findings advise. Human engineer approves either way.

```
issue = {
  "issueId", "type", "severity",
  "primPaths": [...], "tags": [...],
  "revision", "location": [x,y,z], "detail": {...}
}
```

---

## 1. Clash detection  — *PoC target, no RTX*

**Goal:** find geometric interference between objects (pipe through vessel, valve into
structure).

- **Hard clash:** solid overlap of two objects' geometry.
- **Soft clash / clearance:** objects closer than a required gap (insulation, access).
- **Algorithm (implemented):**
  1. compute world AABB per tagged prim
  2. broad phase: AABB overlap → candidate pairs
  3. narrow phase: **OBB separating-axis test (SAT)** on the actual oriented geometry —
     exact for box placeholders and, unlike AABB, accounts for orientation (removes
     rotated-member false positives). Returns penetration depth.
  4. emit finding with both tags/dbIds + location + penetration
- **Filtering (implemented):** ignore parent/child pairs, and *intended* contact via the
  **DEXPI connection whitelist** — connected items (`feed:connectedTo`, from the manifest)
  are suppressed only up to a **nozzle tolerance**; a connected pair penetrating deeper
  than the tolerance is still flagged (routing error) with an explanatory note.
- **Status:** done in `poc/clash_check.py`; demonstrated by `poc/demo_meshclash.py`
  (OBB removes 1 AABB false positive; whitelist suppresses 1 nozzle connection; deep
  through-line still flagged). Pure `pxr.Gf` math — no numpy/fcl.
- **Next precision step:** triangle-triangle tests (`trimesh`/`python-fcl`) for arbitrary
  **non-convex** meshes; convex/OBB is exact only for convex bodies. Then Omniverse PhysX
  / Bentley iTwin clash at production scale.

---

## 2. Equipment spacing / layout rules — *no RTX* — **IMPLEMENTED**

**Goal:** minimum separations by class (e.g. pump-to-pump, vessel-to-vessel).

- **Algorithm (implemented, `poc/spacing_check.py`):** for each pair, surface-to-surface
  gap (AABB distance) vs a **rule table keyed by sorted `feed:class` pair**; flag
  `gap < required`. Intersecting pairs (gap 0) are skipped — that's the clash check's job.
- **Data:** `config/spacing_rules.json` (`pairs` keyed by `"ClassA|ClassB"` sorted, plus
  an optional `default`) — stand-in for client / API spacing standards; loaded by the
  rule engine, not hard-coded.
- **Status:** demonstrated by `poc/demo_spacing.py` (pumps 0.3 m < 1.0 m flagged; vessels
  0.5 m < 2.0 m flagged; well-spaced vessel/pump not flagged; 4 assertions pass).
- **Limits:** AABB gap is exact for axis-aligned geometry, conservative (slightly
  over-flags) for rotated bodies — OBB closest-feature distance is the refinement.

---

## 3. Maintainability / valve & equipment access — *no RTX (approx)* — **IMPLEMENTED**

**Goal:** can the object be reached, pulled, and serviced?

- **Algorithm (implemented, `poc/maint_check.py`):**
  - **pull_envelope_obstructed** (hard): each maintainable item carries
    `feed:maintEnvelope` (offset+size, doc 01 §4); the withdrawal box is clash-tested
    (AABB overlap) against the scene, excluding the item itself, walkable/point classes,
    and DEXPI-connected items. Names the obstructing tags.
  - **insufficient_access** (soft): distance from the item to the nearest walkable surface
    (`Walkway`/`Platform`/`Grating`) vs a `MAX_REACH` limit.
- **Status:** demonstrated by `poc/demo_maint.py` (clear exchanger → none; second exchanger
  tube-pull hits a vessel → obstructed by `V-6002`; remote pump → access 8.28 m > 1.0 m;
  4 assertions pass). Ingests into the Eng-DB register as type `maintainability`.
- **Approximation note:** true ergonomic reach is better in Omniverse; the envelope-clash +
  nearest-surface approximation catches most blocked-pull / out-of-reach cases on a laptop.

---

## 4. Escape-route validation — *no RTX* — **IMPLEMENTED**

**Goal:** every manned location has a compliant escape path (length, width, dead-ends).

- **Algorithm (implemented, `poc/escape_check.py`):**
  1. rasterize **walkable surfaces** (`Walkway`/`Platform`/`Grating` prims) into a 2.5D
     grid, subtracting obstruction footprints (everything else) inflated by a clearance
  2. Chebyshev distance transform → corridor width per cell
  3. from each `ManningPoint`, **Dijkstra** (8-connected) to every `MusterPoint`/`Exit`
  4. flag per manned point: `unreachable` (hard), `travel_distance` > max (hard),
     `corridor_width` < min (hard), `single_egress` < required exits (soft)
- **Data needed:** walkable/manning/exit prims classified by `feed:class`; thresholds are
  config (`MAX_TRAVEL`, `MIN_WIDTH`, `MIN_EGRESS`, `CELL`).
- **Status:** demonstrated by `poc/demo_escape.py` (4 decks → clean / width / distance /
  unreachable; 5 assertions pass). Pure `pxr` + `heapq` — no networkx/numpy.
- **Limits:** single-deck 2.5D; grid width/distance are resolution approximations; no
  inter-deck stairs/ladders yet. Multi-deck + finer geometric width are the next steps.

---

## 5. PSV discharge & relief routing — *no RTX (geometric)* — **IMPLEMENTED**

**Goal:** relief device discharge vectors are safely routed (no impingement on people,
equipment, intakes).

- **Algorithm (implemented, `poc/psv_check.py`):** cast the jet from each PSV
  (`feed:dischargeDir`, doc 01 §5) as a ray inflated by a safety radius (~cone); ray-AABB
  (slab) test against targets within `MAX_RANGE`. Classify the hit: `ManningPoint` →
  `discharge_on_personnel` (hard), `AirIntake` → `discharge_into_intake` (hard), else
  `discharge_on_equipment` (soft). The protected vessel (DEXPI-connected) and other PSVs
  are excluded.
- **Status:** demonstrated by `poc/demo_psv.py` (vents-up clear; horizontal vents hit a
  manned platform / equipment / air intake; 4 assertions pass). Ingests as type
  `psv_routing`.
- **Limits/next:** straight jet (no buoyant/dispersion plume — that's a CFD study);
  constant cone radius; single discharge point.

---

## 6. Constructability / sequence — *no RTX* — **IMPLEMENTED**

**Goal:** can it actually be built in sequence (crane access, install order, temporary
clearances)?

- **Algorithm (implemented, `poc/constr_check.py`):** sort items by `feed:installSeq`;
  process in order keeping a set of already-installed items; each item's **install swept
  volume** (`feed:installSweptOffset/Size`, or a default vertical crane lower-in column)
  is overlap-tested against everything installed **earlier** → `install_path_blocked`
  (hard), naming the blocker. Order-dependent by design: a later item is invisible.
- **Status:** demonstrated by `poc/demo_constr.py` (vessel installed first is clear; a
  pump beneath it can no longer be lowered in → blocked by the vessel; standalone item
  clear; 4 assertions pass). Ingests as type `constructability`.
- **Limits/next:** vertical lower-in model (horizontal skid paths next); crane/lift swept
  dynamics are richer with physics (Phase 5); install sequence comes from schedule data.

---

## 7. Brownfield reality-capture comparison — *no RTX (point cloud)* — **IMPLEMENTED**

**Goal:** does the design match the as-built world at tie-in points, and is any new design
volume already occupied by existing structure?

- **Inputs:** design USD geometry (with `feed:status` = new/existing) + a **point cloud**
  (`scan.xyz`; production: E57/LAS).
- **Algorithm (implemented, `poc/brownfield_check.py`):**
  1. *(assumed registered; production = ICP via `Open3D` — see note below)*
  2. **tie-in verification:** nearest scan point to each `TieIn` prim →
     `tie_in_deviation` (> tolerance) or `tie_in_missing` (no scan within search radius)
  3. **as-built clash:** count scan points intruding (beyond a skin tol) into each **new**
     design solid → `asbuilt_clash` (new design overlaps un-modeled existing structure)
- **Status:** demonstrated by `poc/demo_brownfield.py` (existing vessel → no false
  positive; tie-in deviation 0.26 m; tie-in missing; new pump over an un-modeled column =
  94 intruding points; 4 assertions pass). `poc/make_scan.py` synthesizes the scan.
  Pure `pxr.Gf` — no Open3D/numpy.
- **Limits/next:** scan assumed pre-registered — add an **ICP** registration step (Open3D
  in production); point-to-mesh (vs point-to-OBB) deviation for real geometry; voxel index
  for large clouds.

---

## 8. Immersive / physics checks — *needs Omniverse + RTX (Phase 5)*

Deferred until hardware is available:
- PhysX-driven precise clash, dropped-object / lifting dynamics.
- Real-time walkthrough review (Omniverse / Unreal) for human constructability sign-off,
  wayfinding, safety-route validation in first person.
- These *augment* — they don't replace — the geometric checks above.

---

## 9. What is buildable now (no RTX) vs later

| Check | Now (laptop) | Better with RTX/Omniverse |
|---|---|---|
| Clash | ✅ AABB→mesh | precise PhysX |
| Spacing | ✅ | — |
| Maintainability | ✅ envelope approx | ergonomic reach |
| Escape route | ✅ graph | first-person validation |
| PSV routing | ✅ geometric | CFD/dispersion (separate) |
| Constructability | ◑ install-order | crane/lift dynamics |
| Brownfield scan | ✅ Open3D | live immersive overlay |

---

## 10. PoC scope (Phase 2) — pick the smallest end-to-end slice

Implement **clash (§1) only**, at AABB precision, over a tiny exported scene:
- input: ~5 tagged equipment + 1 deliberately-clashing line (doc 01 §10)
- output: §7 JSON referencing **tags** + markers in `validation.usd`
- proves: data → geometry → validation → writeback, **on a laptop**.

Everything else in this doc is the roadmap once that spine holds.

**Next:** `poc/` — implement export (doc 01 §6) + clash (§1) end to end.
