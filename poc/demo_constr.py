"""Demonstrate the constructability / install-sequence check (doc 04 §6).

  V-1001 (seq 1) installed first              -> no finding
  P-1002 (seq 2) lower-in path blocked by V-1001 above it -> install_path_blocked
  E-1003 (seq 3) standalone, clear column      -> no finding

The conflict is order-dependent: installing P-1002 before V-1001 would clear it.

Usage:  python demo_constr.py
"""
import os
import shutil
import sys

from export_to_usd import export
from constr_check import check

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out_constr_demo")
FIX = os.path.join(HERE, "fixtures", "equipment_constr.json")


def subtypes_for(result, tag):
    return {i["subtype"] for i in result["issues"] if tag in i["tags"]}


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)

    print("== export ==")
    export(FIX, OUT)

    print("\n== constructability check ==")
    res = check(OUT)

    print("\n== checks ==")
    ok = True
    ok &= _expect("V-1001 (installed first) has no findings",
                  subtypes_for(res, "V-1001") == set())
    ok &= _expect("P-1002 flags install_path_blocked",
                  "install_path_blocked" in subtypes_for(res, "P-1002"))
    ok &= _expect("P-1002 is blocked by V-1001",
                  any(i["detail"].get("blockedBy") == ["V-1001"]
                      for i in res["issues"] if "P-1002" in i["tags"]))
    ok &= _expect("E-1003 (standalone) has no findings",
                  subtypes_for(res, "E-1003") == set())

    print(f"\n{'ALL CHECKS PASSED' if ok else 'CHECKS FAILED'} — artifacts in {OUT}/")
    return 0 if ok else 1


def _expect(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    return cond


if __name__ == "__main__":
    sys.exit(main())
