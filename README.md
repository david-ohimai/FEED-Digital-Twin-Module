# FEED Digital-Twin Module — Research Plan

**Owner:** David · **Started:** 2026-06-17 · **Status:** Phase 0 (research)

The **3D / physics / spatial digital-twin module** of a larger AI-agent platform that
automates the **FEED (Front End Engineering Design)** process for **oil & gas
facilities** (greenfield & brownfield). This module is **Steps 7–8** of that
10-step platform:

- **Step 7 — Export to Design Platforms:** build the 3D plant model from the
  Engineering Database.
- **Step 8 — 3D Model & Digital-Twin Validation:** clash detection,
  maintainability, accessibility, escape-route, constructability, and brownfield
  point-cloud checks.

> This is the index for the twin module. Deep-dives go in `docs/`, proof-of-concepts
> in `poc/`, sample data in `data/`. The broader FEED platform is documented
> separately; this module **reads from the shared Engineering Database (Step 6)** and
> does not own engineering authoring.

---

## 1. Scope (locked)

| Dimension | Decision |
|---|---|
| **Domain** | Oil & gas process plant (greenfield + brownfield) |
| **Twin type** | **Design-validation twin** (FEED phase). No live sensors yet — that is the later operational-twin track. |
| **Integration** | A **module of the FEED platform**; consumes the Engineering Database (Step 6) as source of truth |
| **Geometric/sim engines** | **NVIDIA Omniverse** primary (plant-CAD ecosystem via USD); **Unreal Engine** as visualization/walkthrough layer |
| **Interop spine** | **OpenUSD** (geometry/scene) + **ISO 15926 / CFIHOS / DEXPI** (engineering data) |
| **Environment (now)** | Research-only; no RTX build machine → plans, sample data, PoCs |

---

## 2. The two halves of the twin

A plant twin is **two coupled models**:

1. **Data twin** — equipment, lines, instruments, tags, properties, relationships.
   Lives in the **Engineering Database (Step 6)**, structured along
   **ISO 15926 / CFIHOS** (equipment & tag classes) and **DEXPI** (P&ID).
2. **Geometric twin** — 3D geometry + spatial relationships + (optional) physics.
   Lives in **OpenUSD**, consumed by Omniverse/Unreal.

The valuable, under-estimated work is **binding** them: every 3D object (USD prim)
must carry the **same tag/ID** as its row in the engineering database, so a clash or
access failure in Step 8 maps back to a real equipment tag.

```
        Engineering Database (Step 6)  <-- single source of truth
        ISO 15926 / CFIHOS / DEXPI
                    |
        +-----------+-----------+
        |   Step 7: Export       |
        |   to 3D / OpenUSD      |
        +-----------+-----------+
                    v
            +---------------+         OpenUSD = shared
            | OpenUSD scene |  <----- geometric spine
            | (+ USD Physics)|        (tag-tagged prims)
            +-------+-------+
            +-------+--------+
            v                v
      +-----------+   +--------------+
      | Omniverse |   | Unreal Engine|
      | validation|   | walkthrough  |
      | + physics |   | + review     |
      +-----+-----+   +------+-------+
            |                |
            +-------+--------+
                    v
        +-------------------------+
        | Step 8 validation agents |
        | clash / access / escape  |
        | maintainability / scan   |
        +-------------------------+
                    |
                    v
        Validation reports -> back into Engineering DB
        (issues linked to equipment tags)
```

---

## 3. Tooling decision (oil & gas reality)

In this domain the heavyweight 3D authoring is **plant-CAD**, not game engines.
The twin module **visualizes and validates** what plant-CAD produces.

| Layer | Tools | Role here |
|---|---|---|
| **Plant 3D authoring** | AVEVA E3D, Hexagon Smart 3D/SmartPlant, Bentley OpenPlant, AutoCAD Plant 3D | Produce the engineering 3D model (Step 7 targets) |
| **Clash / review (incumbent)** | Navisworks, Bentley iTwin | Established Step 8 clash + review workflows |
| **Twin / sim layer** | **NVIDIA Omniverse** (+ USD Physics/PhysX) | Spatially-aware validation, physics, immersive review. Plugs into AVEVA & Bentley via **OpenUSD**. |
| **Experiential viz** | **Unreal Engine** (Datasmith, Cesium for geo-context) | Walkthroughs, training, stakeholder review; reads the same USD |
| **Point cloud (brownfield)** | Open3D, point-cloud tools, IFC validators | As-built vs design comparison (Step 8 brownfield check) |

**Why Omniverse primary:** as of Nov 2025, **AVEVA, Schneider Electric, ETAP joined
the Alliance for OpenUSD**; AVEVA Unified Engineering ships an **OpenUSD SimReady
converter** into Omniverse, and **Bentley iTwin + Omniverse** already supports
real-time plant walkthroughs and clash. The plant ecosystem is converging on USD →
Omniverse. Unreal coexists as the lighter viz layer on the same USD.

---

## 4. Standards spine

| Standard | What it gives the twin module |
|---|---|
| **ISO 15926** | Lifecycle data model for process plants (FEED→ops). Conceptual backbone of the Engineering DB. |
| **CFIHOS** | Practical handover spec aligned to ISO 15926; equipment/tag classes used to tag USD prims. |
| **DEXPI** | Intelligent P&ID exchange (Step 5). `pyDEXPI` = Pydantic model + Proteus XML loader. Source of line/instrument identity. |
| **OpenUSD + USD Physics** | Geometric scene, spatial relationships, physics. The exchange format between AVEVA/Bentley/Omniverse/Unreal. |
| **AAS** (Asset Administration Shell) | Future bridge to the operational live twin; couples to ISO 15926 for maintenance data. |

Mental model: **CFIHOS/DEXPI = data twin · OpenUSD = geometric twin · ISO 15926 =
lifecycle glue · AAS = bridge to operations.**

---

## 5. Step 8 validation checks → technology mapping

| Check (from flowchart) | How the twin module does it |
|---|---|
| Clash detection | USD scene geometry; Omniverse/PhysX collision or iTwin clash; report by tag |
| Maintainability / valve access | Reachability volumes around equipment; rule checks on clearances |
| Accessibility / lifting access | Path & swept-volume analysis from access points |
| Escape-route validation | Graph over walkable space; distance/width vs code |
| Constructability | Sequence + spatial feasibility checks |
| Brownfield tie-in / reality capture | Point-cloud (scan) vs design-USD deviation analysis |
| Equipment spacing / PSV discharge routing | Geometric rules tied to equipment-class data from CFIHOS |

Each finding must carry the **equipment tag** so it writes back to the Engineering
Database as a tracked issue.

---

## 6. Phased plan (twin module)

| Phase | Question | Deliverable | State |
|---|---|---|---|
| **0. Foundation** | How does the Engineering-DB schema map to USD prims + tags? | Data-model → USD mapping spec | researching |
| **1. Export (Step 7)** | Get a tagged plant model into USD cleanly? | DB → OpenUSD exporter; tags survive | todo |
| **2. One check (Step 8)** | Run one validation end-to-end? | Clash check on sample USD → tagged report | todo |
| **3. Check suite** | Cover the Step 8 checks? | Access / escape / maintainability checks | todo |
| **4. Brownfield** | Compare scan vs design? | Point-cloud deviation PoC | todo |
| **5. Engines** | Omniverse + Unreal on same USD? | Walkthrough + physics on shared scene (needs RTX) | todo |

**Smartest first experiment (Phase 0→2):** define a tiny equipment/line dataset in the
DB schema, export it to **tagged OpenUSD**, run **one clash check**, and emit a report
that references the **equipment tags**. That proves the whole data→geometry→validation
→writeback spine. Can be done **without RTX** using USD Python tooling.

---

## 7. Open questions / risks

- ~~**Tag identity stability**~~ **(RESOLVED in PoC):** equipment tags can be renamed
  without losing validation history. Identity rides on the immutable `dbId`; the migrator
  (`poc/migrate_tags.py`, verified by `poc/demo_rename.py`) re-keys existing issues by
  dbId, preserves issueId + disposition, and logs every rename. Was the highest-risk item.
- **IFC/plant-CAD → USD fidelity:** how much CFIHOS/DEXPI semantic data survives into
  USD? NVIDIA's IFC-in-USD work is early; AVEVA's USD converter is new — track maturity.
- **No-RTX constraint:** Phases 0–4 are mostly doable with **USD Python tooling +
  point-cloud libs**; Omniverse physics + immersive review (Phase 5) wait for RTX/cloud.
- **Incumbent overlap:** Navisworks/iTwin already do clash. Decide where the agentic
  twin *adds value* (auto-tagged writeback, rule coverage, agent-driven triage) vs
  reinventing clash.
- **Human gates:** Step 8 outputs feed safety-adjacent decisions — keep engineer
  approval gates, per the FEED plan's principle.

---

## 8. Next actions (this repo)

1. [x] Phase 0 — write this research plan *(option 1)*
2. [x] `docs/01-engdb-to-usd-mapping.md` — Engineering-DB schema → USD prim/tag spec
3. [x] `docs/02-openusd-primer.md` — USD/USD-Physics for plant geometry
4. [x] `docs/03-standards.md` — ISO 15926 / CFIHOS / DEXPI deep-dive + pyDEXPI
5. [x] `docs/04-step8-checks.md` — validation-check algorithms + tooling
6. [x] `poc/` — Phase 2 clash "hello world" on sample tagged USD (no RTX) — **runs & verified**
7. [x] `docs/05-engdb-writeback.md` — Step 8 → Step 6 unified issue register — **verified**

**PoC now covers:** export, tag-rename migration, **all 7 Step-8 checks** (clash·spacing·
escape·brownfield·maintainability·PSV-routing·constructability), Engineering-DB writeback,
and a review CLI (`issuecli.py`). Eleven demo scripts, all green. The Step-8 validation
suite from doc 04 is complete.

---

## 9. Sources

- [Schneider Electric, AVEVA, ETAP join the Alliance for OpenUSD (Nov 2025)](https://www.aveva.com/en/about/news/press-releases/2025/schneider-electric-aveva-and-etap-join-alliance-for-openusd-to-advance-digital-twins-and-3d-modeling-for-industries/)
- [AVEVA + NVIDIA lifecycle digital-twin architecture](https://www.engineering.com/aveva-collaborates-with-nvidia-to-develop-digital-twin-architecture-for-ai-factories/)
- [Bentley Systems brings infrastructure digital twins to NVIDIA Omniverse](https://www.arcweb.com/blog/bentley-systems-brings-infrastructure-digital-twins-nvidia-omniverse)
- [What Is a Digital Twin? — NVIDIA](https://www.nvidia.com/en-us/omniverse/solutions/digital-twins/)
- [NVIDIA looking to encode the IFC schema in USD — AEC Magazine](https://aecmag.com/news/nvidia-looking-to-encode-the-ifc-schema-in-usd/)
- [DEXPI process: Standardizing interoperable information (ScienceDirect)](https://www.sciencedirect.com/science/article/pii/S0098135423004349)
- [ISO 15926 and the data-handover standard CFIHOS](https://docslib.org/doc/1260962/iso-15926-and-the-data-handover-standard-cfihos-based-on-it)
- [Information Modeling for the Process Industries — ARC Advisory](https://www.arcweb.com/blog/information-modeling-process-industries)
- [What Is OpenUSD — NVIDIA](https://www.nvidia.com/en-us/omniverse/usd/)
