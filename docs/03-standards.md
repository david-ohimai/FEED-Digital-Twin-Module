# 03 — Plant Data Standards: ISO 15926 / CFIHOS / DEXPI (+ USD, AAS)

**Part of:** FEED Digital-Twin Module · **Status:** draft v0.1 · 2026-06-17

Where the **tags, classes, and relationships** in doc 01 come from, and how the data twin
(standards below) couples to the geometric twin (OpenUSD). Scoped to what Steps 7–8 need.

---

## 1. The four-part mental model

| Standard | Twin role | One-line |
|---|---|---|
| **ISO 15926** | Lifecycle glue | Reference data + model for plant data across FEED→ops |
| **CFIHOS** | The data twin | Practical equipment/tag classes & property templates (handover) |
| **DEXPI** | P&ID identity | Intelligent P&ID exchange; source of line/instrument tags |
| **OpenUSD** | The geometric twin | 3D scene/spatial; carries the tags from above |
| **AAS** | Bridge to ops | Asset Administration Shell; later operational live twin |

> The twin module **consumes** CFIHOS/DEXPI identity and **projects** it into USD. It does
> not re-implement these standards — the Engineering Database (Step 6) does that.

---

## 2. ISO 15926 — the lifecycle backbone

- **What:** an ISO standard for **integration of life-cycle data for process plants**,
  covering FEED, engineering, procurement, construction, and operations/maintenance.
- **Why it matters here:** it is the *conceptual* model the Engineering Database aligns to,
  so data created in FEED stays meaningful into operations (and into a future operational
  twin via AAS).
- **What the twin actually uses:** not the full ontology — just the **class identity** of
  each tag (e.g. "this is a pressure vessel") so the right Step-8 rules fire. That class
  arrives via CFIHOS, which is built on ISO 15926.
- **Caution:** ISO 15926 is large and reference-data-heavy. **Do not** try to model the
  twin in raw ISO 15926. Use CFIHOS as the practical projection.

---

## 3. CFIHOS — the practical data twin

- **What:** *Capital Facilities Information HandOver Specification*. A standardized,
  practical spec for **information handover**, closely aligned to / built on ISO 15926.
- **What it gives us:**
  - **Equipment & tag classes** (e.g. pump, vessel, exchanger, instrument) — these become
    `feed:class` in doc 01, driving which validation rules apply.
  - **Property templates** per class — the property *names* the DB stores; the twin pulls
    only the few a spatial rule needs (design P/T, weight, maintenance envelope).
  - **Reference data library (RDL)** — controlled vocabularies for classes/units so tags
    mean the same thing across tools.
- **Twin mapping:**
  - CFIHOS class → `feed:class` token (doc 01 §4)
  - CFIHOS tag → `feed:tag` (the join key)
  - CFIHOS property → optional `feed:*` attr only when a rule consumes it

---

## 4. DEXPI — intelligent P&IDs (line & instrument identity)

- **What:** *Data Exchange in the Process Industry*. A model + exchange format
  (Proteus XML) for **intelligent P&IDs**, with equipment classes built on **ISO 15926
  part 4**; large overlap with CFIHOS classes.
- **Why it matters here:** the P&ID (your Step 5 Smart P&ID engine) is where **lines,
  instruments, valves, and their connectivity** are defined. The 3D twin's non-equipment
  tags (line numbers, instrument tags) and the **topology** (what connects to what) come
  from DEXPI.
- **Twin mapping:**
  - DEXPI node id → `feed:dexpiId` (doc 01 §4), so a 3D line links back to its P&ID line.
  - DEXPI connectivity → USD **relationships** between line/instrument/equipment prims
    (useful for escape-route graphs and cause-effect later).
- **Tooling:** **`pyDEXPI`** — a Python/Pydantic implementation of the DEXPI model that can
  load Proteus XML exports. Good fit for ingesting P&ID identity into the DB and twin.

---

## 5. How CFIHOS + DEXPI combine

The industry pattern (and our pattern): **align CFIHOS and DEXPI classes to build one
common plant data model**, then generate consistent P&IDs *and* datasheets *and* the 3D
tag set from it. For the twin:

```
DEXPI (P&ID: lines, instruments, topology)  ┐
                                            ├─►  Engineering DB (Step 6)  ─►  USD tags
CFIHOS (equipment classes, properties)      ┘     (ISO 15926-aligned)         (doc 01)
```

Equipment identity is CFIHOS-led; line/instrument identity and connectivity are DEXPI-led;
ISO 15926 keeps both coherent over the lifecycle.

---

## 6. OpenUSD — the geometric projection

Covered in doc 02. The standards above define **what each object is and how it's named**;
USD defines **where it is in space and what it looks like**. The bridge is doc 01's
`feed:` attributes. Note the live frontier: **NVIDIA is encoding the IFC/BIM schema in
USD**, and **AVEVA ships a USD SimReady converter** — i.e. the projection from
plant-engineering data into USD is becoming a first-class, vendor-supported path rather
than something we fully hand-roll. Track that maturity (README risk list).

---

## 7. AAS — the bridge to the operational twin (later)

- **What:** *Asset Administration Shell* (Industry 4.0). A standardized digital
  representation of an asset exposing **submodels** (identification, documentation, and —
  crucially — **operational/maintenance data**). Couples to ISO 15926.
- **Why noted now (not built now):** when the project extends from the **design-validation
  twin** to the **operational live-monitoring twin**, AAS is the natural place live
  telemetry and maintenance data attach — keyed by the **same `feed:tag`**. Designing the
  tag join well now (doc 01) is what makes that future bridge cheap.

---

## 8. Practical implications for our build

1. **Don't model raw ISO 15926.** Use CFIHOS classes as the enum behind `feed:class`.
2. **Get the class list early.** The set of `feed:class` tokens drives doc 04's rule
   dispatch — define a starter enum (vessel, pump, compressor, exchanger, line,
   instrument, valve, PSV, structure) and extend.
3. **Use `pyDEXPI` for P&ID ingest** when we add line/instrument identity + topology.
4. **Keep `feed:tag` standard-stable.** CFIHOS tags are designed to be the durable handover
   key — lean on that for the join key (risk #1).
5. **AAS is a later seam, not now** — but keep the tag join clean so it stays cheap.

---

## 9. Open items

- Pin a **starter `feed:class` enum** mapped to specific CFIHOS classes.
- Decide DB ingest order: CFIHOS equipment first, DEXPI P&ID second (matches Steps 4→5).
- Evaluate `pyDEXPI` against a sample Proteus XML to confirm the line/instrument extraction
  we need for topology.

**Next:** `04-step8-checks.md` — the validation algorithms that consume `feed:class`.
