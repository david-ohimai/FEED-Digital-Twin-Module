"""Engineering Database writeback (Step 6 <- Step 8).

Unifies the per-check finding files (clashes/spacing/escape/brownfield .json) into ONE
tagged issue register, the single source of truth for the project's open issues.

Design (mirrors the tag-rename work):
  - Issue identity = a fingerprint over (type, subtype, sorted dbIds) -> IMMUTABLE across
    runs and across tag renames (dbId is immutable). The same defect maps to the same
    issue row every run, so re-running checks never duplicates issues.
  - Merge, don't overwrite: re-ingest updates geometry-derived fields but PRESERVES the
    engineer's disposition (status/note). A previously-open issue no longer detected by a
    check that ran is auto-marked 'resolved'; if it reappears it is reopened.

PoC store = SQLite (stdlib). Production = PostgreSQL + pgvector (see repo README).
"""
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone

# finding file -> issue type it carries
FINDING_FILES = {
    "clashes.json": "clash",
    "spacing.json": "spacing",
    "escape.json": "escape_route",
    "brownfield.json": "brownfield",
    "maintainability.json": "maintainability",
    "psv.json": "psv_routing",
    "constructability.json": "constructability",
}


def _now():
    return datetime.now(timezone.utc).isoformat()


def fingerprint(itype, subtype, db_ids):
    key = f"{itype}|{subtype}|{','.join(sorted(db_ids))}"
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS equipment (
        db_id TEXT PRIMARY KEY, tag TEXT, class TEXT, area TEXT,
        prim_path TEXT, revision TEXT, updated_at TEXT);
    CREATE TABLE IF NOT EXISTS issues (
        fingerprint TEXT PRIMARY KEY,
        type TEXT, subtype TEXT, severity TEXT,
        db_ids TEXT, tags TEXT, detail TEXT,
        status TEXT DEFAULT 'open', note TEXT,
        first_seen_run TEXT, last_seen_run TEXT,
        first_seen_revision TEXT, last_seen_revision TEXT,
        updated_at TEXT);
    """)
    conn.commit()
    return conn


def upsert_equipment(conn, out_dir):
    with open(os.path.join(out_dir, "manifest.json"), "r", encoding="utf-8") as fh:
        m = json.load(fh)
    rev = m.get("revision")
    for o in m["objects"]:
        conn.execute("""
            INSERT INTO equipment(db_id, tag, class, area, prim_path, revision, updated_at)
            VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(db_id) DO UPDATE SET
              tag=excluded.tag, class=excluded.class, area=excluded.area,
              prim_path=excluded.prim_path, revision=excluded.revision,
              updated_at=excluded.updated_at
        """, (o["dbId"], o["tag"], o["class"], o.get("area"), o["primPath"], rev, _now()))
    conn.commit()


def ingest(conn, out_dir, run_id=None):
    run_id = run_id or _now()
    with open(os.path.join(out_dir, "manifest.json"), "r", encoding="utf-8") as fh:
        revision = json.load(fh).get("revision")

    ingested_types, seen_fps = set(), set()
    opened = updated = 0

    for fname, itype in FINDING_FILES.items():
        path = os.path.join(out_dir, fname)
        if not os.path.exists(path):
            continue
        ingested_types.add(itype)
        with open(path, "r", encoding="utf-8") as fh:
            issues = json.load(fh).get("issues", [])
        for it in issues:
            subtype = it.get("subtype", itype)
            fp = fingerprint(itype, subtype, it["dbIds"])
            seen_fps.add(fp)
            exists = conn.execute("SELECT 1 FROM issues WHERE fingerprint=?", (fp,)).fetchone()
            if exists:
                updated += 1
            else:
                opened += 1
            conn.execute("""
                INSERT INTO issues(fingerprint, type, subtype, severity, db_ids, tags,
                    detail, status, first_seen_run, last_seen_run,
                    first_seen_revision, last_seen_revision, updated_at)
                VALUES(?,?,?,?,?,?,?, 'open', ?,?,?,?,?)
                ON CONFLICT(fingerprint) DO UPDATE SET
                    severity=excluded.severity, tags=excluded.tags, detail=excluded.detail,
                    last_seen_run=excluded.last_seen_run,
                    last_seen_revision=excluded.last_seen_revision,
                    updated_at=excluded.updated_at,
                    -- preserve disposition; reopen if it had been auto-resolved
                    status=CASE WHEN issues.status='resolved' THEN 'open' ELSE issues.status END
            """, (fp, itype, subtype, it.get("severity", "hard"),
                  json.dumps(it["dbIds"]), json.dumps(it["tags"]),
                  json.dumps(it.get("detail", {})), run_id, run_id,
                  revision, revision, _now()))

    # auto-resolve issues of the checks that ran but were not detected this run
    resolved = 0
    if ingested_types:
        placeholders = ",".join("?" * len(ingested_types))
        rows = conn.execute(
            f"""SELECT fingerprint FROM issues
                WHERE type IN ({placeholders}) AND status IN ('open','accepted')
                AND last_seen_run != ?""",
            (*ingested_types, run_id)).fetchall()
        for r in rows:
            conn.execute("UPDATE issues SET status='resolved', updated_at=? WHERE fingerprint=?",
                         (_now(), r["fingerprint"]))
            resolved += 1
    conn.commit()
    return {"run_id": run_id, "opened": opened, "updated": updated, "resolved": resolved,
            "types": sorted(ingested_types)}


def set_disposition(conn, fingerprint_, status, note=None):
    conn.execute("UPDATE issues SET status=?, note=?, updated_at=? WHERE fingerprint=?",
                 (status, note, _now(), fingerprint_))
    conn.commit()


def list_issues(conn, status=None, itype=None):
    q = "SELECT * FROM issues"
    where, args = [], []
    if status:
        where.append("status=?"); args.append(status)
    if itype:
        where.append("type=?"); args.append(itype)
    if where:
        q += " WHERE " + " AND ".join(where)
    q += " ORDER BY type, fingerprint"
    return conn.execute(q, args).fetchall()


def summary(conn):
    rows = conn.execute("SELECT status, COUNT(*) n FROM issues GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}


def get_issue(conn, fp):
    """Fetch one issue by full or unambiguous prefix of its fingerprint."""
    row = conn.execute("SELECT * FROM issues WHERE fingerprint=?", (fp,)).fetchone()
    if row:
        return row
    rows = conn.execute("SELECT * FROM issues WHERE fingerprint LIKE ?", (fp + "%",)).fetchall()
    if len(rows) == 1:
        return rows[0]
    return None


def equipment_map(conn):
    return {r["db_id"]: r for r in conn.execute("SELECT * FROM equipment").fetchall()}


def list_equipment(conn, area=None):
    if area:
        return conn.execute("SELECT * FROM equipment WHERE area=? ORDER BY tag", (area,)).fetchall()
    return conn.execute("SELECT * FROM equipment ORDER BY area, tag").fetchall()
