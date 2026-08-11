"""Demonstrate the PSV discharge-routing check (doc 04 §5).

  PSV-9100 vents up to a safe location      -> no finding
  PSV-9200 vents at a manned platform        -> discharge_on_personnel (hard)
  PSV-9300 vents at equipment                -> discharge_on_equipment (soft)
  PSV-9400 vents at an air intake            -> discharge_into_intake (hard)

Usage:  python demo_psv.py
"""
import os
import shutil
import sys

from export_to_usd import export
from psv_check import check

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out_psv_demo")
FIX = os.path.join(HERE, "fixtures", "equipment_psv.json")


def subtypes_for(result, tag):
    return {i["subtype"] for i in result["issues"] if tag in i["tags"]}


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)

    print("== export ==")
    export(FIX, OUT)

    print("\n== PSV discharge-routing check ==")
    res = check(OUT)

    print("\n== checks ==")
    ok = True
    ok &= _expect("PSV-9100 (vents up) has no findings",
                  subtypes_for(res, "PSV-9100") == set())
    ok &= _expect("PSV-9200 flags discharge_on_personnel",
                  "discharge_on_personnel" in subtypes_for(res, "PSV-9200"))
    ok &= _expect("PSV-9300 flags discharge_on_equipment",
                  "discharge_on_equipment" in subtypes_for(res, "PSV-9300"))
    ok &= _expect("PSV-9400 flags discharge_into_intake",
                  "discharge_into_intake" in subtypes_for(res, "PSV-9400"))

    print(f"\n{'ALL CHECKS PASSED' if ok else 'CHECKS FAILED'} — artifacts in {OUT}/")
    return 0 if ok else 1


def _expect(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    return cond


if __name__ == "__main__":
    sys.exit(main())
