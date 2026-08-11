# 02 — OpenUSD Primer (for the FEED twin)

**Part of:** FEED Digital-Twin Module · **Status:** draft v0.1 · 2026-06-17

The USD concepts that `01-engdb-to-usd-mapping.md` and the PoC rely on. Scoped to what
the twin module needs — not a full USD course. If a concept isn't used by Steps 7–8,
it's omitted.

---

## 1. Why USD at all

OpenUSD (Universal Scene Description, from Pixar) is the format AVEVA, Bentley,
Autodesk, NVIDIA and Apple all converged on (Alliance for OpenUSD). For the twin it
gives us three things no plain mesh format does:

1. **Composition** — assemble a scene from many layers/files non-destructively. This is
   what lets us keep `geometry` and `validation` results separate (README §, doc 01 §3.2).
2. **A typed scene graph** — prims with schemas, kinds, and custom metadata → we can hang
   `feed:tag` on objects and query the scene like a database.
3. **Physics & interchange** — USD Physics schema (PhysX in Omniverse) for collision /
   mass, and the same file opens in Unreal and Omniverse.

---

## 2. Core objects

| Term | What it is | How the twin uses it |
|---|---|---|
| **Stage** | The composed scene you open/edit (`Usd.Stage`) | One stage = one plant model |
| **Prim** | A node in the scene graph (`Usd.Prim`) at a **path** like `/Plant/Area_12/V_1201` | One equipment tag = one `component` prim |
| **Attribute** | Typed, possibly time-varying value on a prim | `feed:tag`, transforms, geometry data |
| **Relationship** | A typed pointer from one prim to others | link an instrument prim to its line |
| **Metadata** | Non-attribute data (`customData`, `kind`, docs) | mirror tag for tools that read metadata only |

Paths are the addressing system. **Stable paths = stable identity**, which is why doc 01
derives paths deterministically from the tag.

---

## 3. Schemas (typed prims)

- **Typed schemas** define what a prim *is*: `Xform` (a transform), `Mesh`, `Scope`,
  `BasisCurves`. We use `Xform` for assemblies/equipment and `Mesh`/`BasisCurves` for
  geometry.
- **Applied API schemas** add a named set of attributes to any prim — e.g. our
  `FeedTagAPI` adds `feed:tag/class/dbId`. Two ways to get one:
  - **Fast path (PoC):** just author the `feed:` attributes + `customData` directly. No
    plugin needed.
  - **Proper path (later):** ship a **codeless schema** (a `.usda` schema definition +
    `plugInfo.json`) so the API is validated and discoverable by tools. Promote when the
    contract stabilizes.

`kind` metadata (`assembly` / `group` / `component`) marks model hierarchy. Reviewers
select at `component` level — that's where we keep tags (doc 01 §3.1).

---

## 4. Composition (the layer stack)

USD composes multiple layers into one stage. The operators we use:

- **subLayers** — stack whole layers; higher layers override lower. This is our root
  `twin.usda` stacking `geometry`, `tags`, `physics`, `validation` (doc 01 §3.2).
- **references / payloads** — pull external assets into a prim. **Payloads** are
  *deferred* references (load on demand) — essential for big plants: load one area's
  geometry without loading the whole site.
- **overrides (`over`)** — author opinions on a prim defined elsewhere *without*
  redefining it. `validation.usd` uses `over` to attach issue markers onto geometry prims
  it doesn't own → re-exporting geometry never wipes validation.

**LIVRPS** is the strength order USD resolves opinions by (Local, Inherits, Variantsets,
References, Payloads, Specializes). The only practical consequence for us: an opinion in a
**stronger** layer (our `validation`/`tags` sublayers placed above `geometry`) wins. Keep
the sublayer order intentional.

---

## 5. Transforms, units, coordinates

- Geometry placement uses `xformOp` attributes on `Xform` prims. Author a single
  `xformOp:transform` (a 4×4 matrix) or translate/rotate/scale ops — pick one convention.
- **`metersPerUnit`** stage metadata: set to `1.0` and author in **meters** (doc 01 §6).
- **`upAxis`** stage metadata: USD default is **Y-up**; most plant CAD is **Z-up**. Pick
  one, set it explicitly, and convert on export. A late flip is painful — decide now.

---

## 6. USD Physics (for Omniverse-side checks, Phase 5)

Applied API schemas from the UsdPhysics domain:

- `UsdPhysicsCollisionAPI` — marks a mesh as a collider (clash via physics).
- `UsdPhysicsRigidBodyAPI`, `UsdPhysicsMassAPI` — dynamics/mass (lifting, drop checks).
- Joints (`UsdPhysics*Joint`) — articulation, not core to Step 8.

For the **no-RTX PoC we don't need physics** — clash can be done as pure geometry overlap
in Python (doc 04). Physics-driven checks come when Omniverse/RTX is available.

---

## 7. The Python API we'll actually call (`pxr`)

Installable on a laptop via **`pip install usd-core`** (no RTX, no Omniverse).

```python
from pxr import Usd, UsdGeom, Sdf, Gf

stage = Usd.Stage.CreateNew("geometry.usd")
UsdGeom.SetStageMetersPerUnit(stage, 1.0)
UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)   # decide & document

xf = UsdGeom.Xform.Define(stage, "/Plant/Area_12/V_1201")
prim = xf.GetPrim()
prim.SetKind("component")                          # via Usd.ModelAPI in practice
prim.CreateAttribute("feed:tag", Sdf.ValueTypeNames.String).Set("V-1201")
prim.SetCustomDataByKey("feed:tag", "V-1201")      # mirror for metadata readers

# a parametric placeholder box (datasheet-sized) for the PoC
cube = UsdGeom.Cube.Define(stage, "/Plant/Area_12/V_1201/Geom")
stage.GetRootLayer().Save()
```

Reading back for validation:

```python
stage = Usd.Stage.Open("twin.usda")
for prim in stage.Traverse():
    if prim.HasAttribute("feed:tag"):
        tag = prim.GetAttribute("feed:tag").Get()
        bbox = UsdGeom.Imageable(prim).ComputeWorldBound(
            Usd.TimeCode.Default(), UsdGeom.Tokens.default_)
```

`UsdGeom.BBoxCache` / `ComputeWorldBound` give world-space bounds for fast AABB clash —
the basis of the PoC in doc 04.

---

## 8. What to remember

- **Path = identity**; keep paths deterministic from tags.
- **Layers keep concerns separate**; `validation` overrides geometry it doesn't own.
- **Payloads** make plant-scale loadable.
- **Set `metersPerUnit` + `upAxis` explicitly**, today.
- **`usd-core` runs on a laptop** — the whole PoC needs no RTX.

**Next:** `03-standards.md` (where the tags & classes come from), then `04-step8-checks.md`
(the algorithms), then `poc/`.
