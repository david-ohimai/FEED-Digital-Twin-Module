"""Demonstrate the brownfield reality-capture check (doc 04 §7).

  V-7001  (existing) coincides with as-built scan   -> no finding
  TIE-7001 expects existing pipe, as-built off ~0.25 m -> tie_in_deviation
  TIE-7002 expects existing pipe, nothing there        -> tie_in_missing
  P-7002  (new) placed over an un-modeled steel column -> asbuilt_clash

Usage:  python demo_brownfield.py
"""
import json
import os
import shutil
import sys

from export_to_usd import export
from make_scan import generate
from brownfield_check import check

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out_brownfield_demo")
FIX = os.path.join(HERE, "fixtures", "equipment_brownfield.json")


def subtypes_for(result, tag):
    return {i["subtype"] for i in result["issues"] if tag in i["tags"]}


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)

    data = json.load(open(FIX, encoding="utf-8"))

    print("== export design model ==")
    export(FIX, OUT)

    print("\n== synthesize as-built laser scan ==")
    generate(data["asbuilt"], os.path.join(OUT, "scan.xyz"))

    print("\n== brownfield comparison ==")
    res = check(OUT)

    print("\n== checks ==")
    ok = True
    ok &= _expect("V-7001 (existing) raises no finding", subtypes_for(res, "V-7001") == set())
    ok &= _expect("TIE-7001 flags tie_in_deviation",
                  "tie_in_deviation" in subtypes_for(res, "TIE-7001"))
    ok &= _expect("TIE-7002 flags tie_in_missing",
                  "tie_in_missing" in subtypes_for(res, "TIE-7002"))
    ok &= _expect("P-7002 (new) flags asbuilt_clash",
                  "asbuilt_clash" in subtypes_for(res, "P-7002"))

    print(f"\n{'ALL CHECKS PASSED' if ok else 'CHECKS FAILED'} — artifacts in {OUT}/")
    return 0 if ok else 1


def _expect(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    return cond


if __name__ == "__main__":
    sys.exit(main())
