"""Smoke-test the issue-review CLI against a freshly built register.

Builds a small register (export -> clash + spacing -> ingest), then drives issuecli.main()
the way a user would and verifies the effects via engdb. Keeps the CLI in the green-demo
suite.

Usage:  python demo_cli.py
"""
import os
import shutil
import sys

from export_to_usd import export
from clash_check import check as clash_check
from spacing_check import check as spacing_check
import engdb
import issuecli

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out_cli_demo")
FIX = os.path.join(HERE, "fixtures", "equipment_writeback.json")
DB = os.path.join(OUT, "engineering.db")


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)

    export(FIX, OUT)
    clash_check(OUT)
    spacing_check(OUT)
    conn = engdb.connect(DB)
    engdb.upsert_equipment(conn, OUT)
    engdb.ingest(conn, OUT)
    clash_fp = engdb.list_issues(conn, itype="clash")[0]["fingerprint"]
    conn.close()

    print("== drive the CLI ==")
    ok = True
    ok &= _expect("summary exits 0", issuecli.main(["--db", DB, "summary"]) == 0)
    ok &= _expect("list --status open exits 0",
                  issuecli.main(["--db", DB, "list", "--status", "open"]) == 0)
    ok &= _expect("show by prefix exits 0",
                  issuecli.main(["--db", DB, "show", clash_fp[:4]]) == 0)
    ok &= _expect("accept (prefix) exits 0",
                  issuecli.main(["--db", DB, "accept", clash_fp[:4], "--note", "ok in ops"]) == 0)
    ok &= _expect("unknown fingerprint exits non-zero",
                  issuecli.main(["--db", DB, "show", "zzzzzz"]) != 0)

    # verify the mutation actually persisted
    conn = engdb.connect(DB)
    row = engdb.get_issue(conn, clash_fp)
    ok &= _expect("accept persisted (status + note)",
                  row["status"] == "accepted" and row["note"] == "ok in ops")
    ok &= _expect("reopen persists",
                  issuecli.main(["--db", DB, "reopen", clash_fp[:4]]) == 0
                  and engdb.get_issue(conn, clash_fp)["status"] == "open")
    conn.close()

    print(f"\n{'ALL CHECKS PASSED' if ok else 'CHECKS FAILED'} — DB at {DB}")
    return 0 if ok else 1


def _expect(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    return cond


if __name__ == "__main__":
    sys.exit(main())
