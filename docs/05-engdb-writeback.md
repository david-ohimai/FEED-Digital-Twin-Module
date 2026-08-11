# 05 — Engineering-Database Writeback (Step 6 ← Step 8)

**Part of:** FEED Digital-Twin Module · **Status:** implemented in PoC · 2026-06-17

How the validation outputs of Step 8 flow back into the **Engineering Database (Step 6)**
as one tagged issue register — the integration seam that makes the twin a *module of the
FEED platform* rather than a standalone tool.

---

## 1. Why one register

Each check (clash, spacing, escape, brownfield) emits its own `*.json` findings. Left
separate, an operator has four lists, no disposition memory, and duplicates on every
re-run. The Engineering Database unifies them into a **single issue register** that is:

- **deduplicated & stable** across re-runs,
- **rename-proof** (keyed by immutable `dbId`),
- **disposition-aware** (engineer decisions persist),
- **self-healing** (fixed issues auto-resolve).

---

## 2. Issue identity = fingerprint

```
fingerprint = sha1( type | subtype | sorted(dbIds) )[:12]
```

Because it is built from the **immutable `dbId`s** (not tags or prim paths), the same
physical defect maps to the same issue row every run — and survives a tag rename (which
only relabels `tags`, never the `dbId`). This is the same identity principle as
`migrate_tags.py`; writeback and migration compose for free.

---

## 3. Merge semantics (not overwrite)

On each `ingest`:

| Situation | Action |
|---|---|
| New fingerprint | insert as `open` |
| Existing fingerprint | update geometry-derived fields (`tags`, `detail`, `severity`); **preserve** `status`/`note` |
| Existing was `resolved`, now re-detected | **reopen** (`resolved` → `open`) |
| Of a check that ran, previously open, now absent | **auto-resolve** (`open`/`accepted` → `resolved`) |

Auto-resolution is scoped to the **check types actually ingested this run**, so ingesting
only clash never resolves spacing issues.

Statuses: `open` (needs review) → `accepted` (engineer agreed deviation) / `resolved`
(no longer detected). Human disposition is sacred — re-ingest never clobbers it.

---

## 4. Schema (PoC = SQLite; prod = PostgreSQL + pgvector)

```
equipment(db_id PK, tag, class, prim_path, revision, updated_at)
issues(fingerprint PK, type, subtype, severity,
       db_ids, tags, detail,                 -- json
       status, note,                          -- disposition (preserved)
       first/last_seen_run, first/last_seen_revision, updated_at)
```

`equipment` is loaded from the export `manifest.json` (the dbId→tag/primPath identity).
In production this is the same store the upstream agents (Steps 1–6) write to — the twin
is just another writer/reader of the shared engineering data, per the README architecture.

---

## 5. Flow

```
        export manifest.json ─► upsert_equipment ─► [equipment]
   clashes/spacing/escape/brownfield.json ─► ingest ─► [issues]  (fingerprint-keyed)
                                                          │
                              set_disposition (engineer) ─┤  status/note
                              re-ingest (next run) ───────┘  preserve + auto-resolve
```

API (`engdb.py`): `connect`, `upsert_equipment`, `ingest`, `set_disposition`,
`list_issues`, `summary`.

---

## 6. Verified (`poc/demo_writeback.py`, 7/7)

```
run 1: clash + spacing -> ingest -> 2 OPEN issues in one register
accept the clash (engineer)
run 2: re-run + re-ingest -> opened=0 (no duplicates), disposition kept
rev B: spacing fixed     -> spacing AUTO-RESOLVED, clash still ACCEPTED
final: {accepted: 1, resolved: 1}
```

---

## 7. Review CLI (`issuecli.py`)

An operator/engineer front end over the register:

```
python issuecli.py summary                 # counts by status and type
python issuecli.py list --status open       # filter by status/type/severity/tag/area/db-id
python issuecli.py list --area 12 --severity hard
python issuecli.py show ed80                 # full detail (accepts fingerprint prefix)
python issuecli.py accept ed80 --note "Agreed deviation"   # disposition
python issuecli.py resolve a666 ; python issuecli.py reopen a666
python issuecli.py equipment --area 80       # equipment registry
```

`--area` resolves through the equipment registry (issue dbIds → equipment.area), enabling
"all open hard issues in Area 12". Fingerprints accept unambiguous prefixes. DB via `--db`
or `FEED_ENGDB`. Verified by `poc/demo_cli.py` (7/7).

## 8. Next

- Re-key stored `tags` on rename inside `ingest` (read `migration_log.json`; the
  fingerprint already makes renames harmless — this just refreshes the label).
- Add issue history / audit rows (one per run) for a full trail.
- Swap SQLite → PostgreSQL + pgvector; add the semantic/DTDL link (doc 03) for richer
  queries ("…on rotating equipment").
- Surface the register to the agent platform (Steps 1–6) and to a web review UI.
