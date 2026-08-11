"""Demonstrate tag-rename resilience end to end (README risk #1).

Scenario:
  rev A : export + clash  -> issue clash_00001 on (V-1201, 1201-044-CS)
  review: an engineer dispositions that issue ('accepted', with a note)
  rev B : vessel eqp-0001 is re-tagged V-1201 -> V-1201A (geometry unchanged)
  migrate: the EXISTING issue must follow the vessel by dbId -- same issueId,
           disposition preserved, tag/path updated, NO duplicate created.

Usage:  python demo_rename.py
"""
import json
import os
import shutil
import sys

from export_to_usd import export
from clash_check import check
from migrate_tags import migrate

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out_rename_demo")
FIX = os.path.join(HERE, "fixtures")


def show_issue(label):
    reg = json.load(open(os.path.join(OUT, "clashes.json"), encoding="utf-8"))
    iss = reg["issues"][0]
    print(f"  [{label}] {iss['issueId']}  tags={iss['tags']}  "
          f"dbIds={iss['dbIds']}  status={iss.get('status', '-')}  "
          f"note={iss.get('note', '-')}")
    return iss


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)

    print("== rev A: export + clash ==")
    export(os.path.join(FIX, "equipment.json"), OUT)
    check(OUT)

    print("\n== engineer reviews the clash and dispositions it ==")
    reg_path = os.path.join(OUT, "clashes.json")
    reg = json.load(open(reg_path, encoding="utf-8"))
    reg["issues"][0]["status"] = "accepted"
    reg["issues"][0]["note"] = "Agreed deviation: line reroute deferred to detail design."
    json.dump(reg, open(reg_path, "w", encoding="utf-8"), indent=2)
    before = show_issue("before")

    print("\n== rev B: re-export with V-1201 renamed to V-1201A ==")
    export(os.path.join(FIX, "equipment_revB.json"), OUT)

    print("\n== migrate: follow the rename by dbId ==")
    migrate(OUT)
    after = show_issue("after")

    print("\n== checks ==")
    ok = True
    ok &= _expect("same issueId (no duplicate)", before["issueId"] == after["issueId"])
    ok &= _expect("vessel tag updated to V-1201A", "V-1201A" in after["tags"])
    ok &= _expect("old tag V-1201 gone", "V-1201" not in after["tags"])
    ok &= _expect("dbIds unchanged", before["dbIds"] == after["dbIds"])
    ok &= _expect("disposition preserved", after.get("status") == "accepted"
                  and after.get("note", "").startswith("Agreed deviation"))
    ok &= _expect("primPath points at new path",
                  any(p.endswith("V_1201A") for p in after["primPaths"]))
    ok &= _expect("migration logged",
                  os.path.exists(os.path.join(OUT, "migration_log.json")))

    print(f"\n{'ALL CHECKS PASSED' if ok else 'CHECKS FAILED'} — artifacts in {OUT}/")
    return 0 if ok else 1


def _expect(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    return cond


if __name__ == "__main__":
    sys.exit(main())
