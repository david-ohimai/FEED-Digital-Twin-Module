"""Demonstrate Engineering-Database writeback (Step 6 <- Step 8).

  run 1: clash + spacing checks -> ingest -> 2 OPEN issues in one register
  review: engineer ACCEPTS the clash (agreed deviation)
  run 2: re-run + re-ingest          -> still 2 issues, no duplicates, disposition kept
  rev B: spacing fixed (pump moved)  -> re-ingest -> spacing AUTO-RESOLVED, clash kept

Usage:  python demo_writeback.py
"""
import json
import os
import shutil
import sys

from export_to_usd import export
from clash_check import check as clash_check
from spacing_check import check as spacing_check
import engdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out_writeback_demo")
FIX_A = os.path.join(HERE, "fixtures", "equipment_writeback.json")
FIX_B = os.path.join(HERE, "fixtures", "equipment_writeback_fixed.json")
DB = os.path.join(OUT, "engineering.db")


def run_checks(out_dir):
    clash_check(out_dir)
    spacing_check(out_dir)


def register(conn):
    rows = engdb.list_issues(conn)
    print("  REGISTER:")
    for r in rows:
        print(f"    {r['fingerprint']}  {r['type']:<12} {json.loads(r['tags'])}  "
              f"status={r['status']}" + (f"  note={r['note']}" if r['note'] else ""))
    return rows


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    conn = engdb.connect(DB)

    print("== run 1: export rev A, run clash + spacing, ingest ==")
    export(FIX_A, OUT)
    run_checks(OUT)
    engdb.upsert_equipment(conn, OUT)
    s1 = engdb.ingest(conn, OUT)
    print(f"  ingest: {s1}")
    register(conn)

    print("\n== engineer accepts the clash (agreed deviation) ==")
    clash_fp = engdb.list_issues(conn, itype="clash")[0]["fingerprint"]
    engdb.set_disposition(conn, clash_fp, "accepted",
                          "Agreed deviation: reroute in detail design.")

    print("\n== run 2: re-run + re-ingest (no design change) ==")
    run_checks(OUT)
    s2 = engdb.ingest(conn, OUT)
    print(f"  ingest: {s2}")

    print("\n== rev B: spacing fixed, re-export + re-ingest ==")
    export(FIX_B, OUT)
    run_checks(OUT)
    engdb.upsert_equipment(conn, OUT)
    s3 = engdb.ingest(conn, OUT)
    print(f"  ingest: {s3}")
    register(conn)
    print(f"  summary by status: {engdb.summary(conn)}")

    print("\n== checks ==")
    ok = True
    ok &= _expect("run 1 opened 2 issues from 2 different checks", s1["opened"] == 2)
    ok &= _expect("run 1 register spans clash + spacing",
                  {r["type"] for r in engdb.list_issues(conn)} >= {"clash", "spacing"})
    ok &= _expect("run 2 opened 0 (no duplicates)", s2["opened"] == 0)
    clash_row = engdb.list_issues(conn, itype="clash")[0]
    ok &= _expect("clash disposition preserved across runs",
                  clash_row["status"] == "accepted" and bool(clash_row["note"]))
    ok &= _expect("rev B auto-resolved the fixed spacing issue", s3["resolved"] == 1)
    spacing_row = engdb.list_issues(conn, itype="spacing")[0]
    ok &= _expect("spacing issue now 'resolved'", spacing_row["status"] == "resolved")
    ok &= _expect("clash still accepted after rev B", clash_row["status"] == "accepted")

    conn.close()
    print(f"\n{'ALL CHECKS PASSED' if ok else 'CHECKS FAILED'} — DB at {DB}")
    return 0 if ok else 1


def _expect(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    return cond


if __name__ == "__main__":
    sys.exit(main())
