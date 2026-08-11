"""Demonstrate the equipment spacing check (doc 04 §2).

  P-5001 / P-5002 : two pumps 0.3 m apart, rule 1.0 m  -> spacing violation
  V-5010 / P-5011 : vessel & pump 2.5 m apart, rule 1.5 m -> OK (no finding)
  V-5020 / V-5021 : two vessels 0.5 m apart, rule 2.0 m -> spacing violation

Usage:  python demo_spacing.py
"""
import os
import shutil
import sys

from export_to_usd import export
from spacing_check import check

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out_spacing_demo")
FIX = os.path.join(HERE, "fixtures", "equipment_spacing.json")


def pairs(result):
    return {frozenset(i["tags"]) for i in result["issues"]}


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)

    print("== export ==")
    export(FIX, OUT)

    print("\n== spacing check ==")
    res = check(OUT)
    p = pairs(res)

    print("\n== checks ==")
    ok = True
    ok &= _expect("pumps P-5001/P-5002 flagged (0.3 m < 1.0 m)",
                  frozenset({"P-5001", "P-5002"}) in p)
    ok &= _expect("vessels V-5020/V-5021 flagged (0.5 m < 2.0 m)",
                  frozenset({"V-5020", "V-5021"}) in p)
    ok &= _expect("well-spaced V-5010/P-5011 NOT flagged",
                  frozenset({"V-5010", "P-5011"}) not in p)
    ok &= _expect("exactly 2 spacing findings", res["issueCount"] == 2)

    print(f"\n{'ALL CHECKS PASSED' if ok else 'CHECKS FAILED'} — artifacts in {OUT}/")
    return 0 if ok else 1


def _expect(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    return cond


if __name__ == "__main__":
    sys.exit(main())
