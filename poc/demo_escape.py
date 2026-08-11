"""Demonstrate the escape-route check (doc 04 §4).

Four decks, each isolating one outcome:
  OPS-A : two clear, wide egresses        -> PASS (no findings)
  OPS-B : only exit is past a 0.4 m gap   -> corridor_width (+ single_egress)
  OPS-C : ~67 m to the only exit          -> travel_distance (+ single_egress)
  OPS-D : isolated deck, no exit           -> unreachable

Usage:  python demo_escape.py
"""
import os
import shutil
import sys

from export_to_usd import export
from escape_check import check

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out_escape_demo")
FIX = os.path.join(HERE, "fixtures", "equipment_escape.json")


def subtypes_for(result, tag):
    return {i["subtype"] for i in result["issues"] if tag in i["tags"]}


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)

    print("== export ==")
    export(FIX, OUT)

    print("\n== escape-route check ==")
    res = check(OUT)

    print("\n== checks ==")
    ok = True
    ok &= _expect("OPS-A has no findings (two compliant egresses)",
                  subtypes_for(res, "OPS-A") == set())
    ok &= _expect("OPS-B flags corridor_width", "corridor_width" in subtypes_for(res, "OPS-B"))
    ok &= _expect("OPS-C flags travel_distance", "travel_distance" in subtypes_for(res, "OPS-C"))
    ok &= _expect("OPS-D flags unreachable", "unreachable" in subtypes_for(res, "OPS-D"))
    ok &= _expect("single-egress advisory raised for B and C",
                  "single_egress" in subtypes_for(res, "OPS-B")
                  and "single_egress" in subtypes_for(res, "OPS-C"))

    print(f"\n{'ALL CHECKS PASSED' if ok else 'CHECKS FAILED'} — artifacts in {OUT}/")
    return 0 if ok else 1


def _expect(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    return cond


if __name__ == "__main__":
    sys.exit(main())
