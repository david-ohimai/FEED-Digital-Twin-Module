"""Demonstrate the maintainability check (doc 04 §3).

  E-6001 : tube-pull clear + near a deck        -> no finding
  E-6002 : tube-pull volume hits vessel V-6002  -> pull_envelope_obstructed
  P-6003 : far from any access surface           -> insufficient_access

Usage:  python demo_maint.py
"""
import os
import shutil
import sys

from export_to_usd import export
from maint_check import check

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out_maint_demo")
FIX = os.path.join(HERE, "fixtures", "equipment_maint.json")


def subtypes_for(result, tag):
    return {i["subtype"] for i in result["issues"] if tag in i["tags"]}


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)

    print("== export ==")
    export(FIX, OUT)

    print("\n== maintainability check ==")
    res = check(OUT)

    print("\n== checks ==")
    ok = True
    ok &= _expect("E-6001 has no findings (clear pull + accessible)",
                  subtypes_for(res, "E-6001") == set())
    ok &= _expect("E-6002 flags pull_envelope_obstructed",
                  "pull_envelope_obstructed" in subtypes_for(res, "E-6002"))
    ok &= _expect("E-6002 obstruction names V-6002",
                  any(i["detail"].get("obstructedBy") == ["V-6002"]
                      for i in res["issues"] if "E-6002" in i["tags"]))
    ok &= _expect("P-6003 flags insufficient_access",
                  "insufficient_access" in subtypes_for(res, "P-6003"))

    print(f"\n{'ALL CHECKS PASSED' if ok else 'CHECKS FAILED'} — artifacts in {OUT}/")
    return 0 if ok else 1


def _expect(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    return cond


if __name__ == "__main__":
    sys.exit(main())
