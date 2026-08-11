"""Demonstrate OBB mesh-precision clash + DEXPI connection whitelist.

Scene (fixtures/equipment_mesh.json):
  - BR-A (rotated 45 deg) vs BR-B: their AABBs overlap but the oriented bodies miss
    -> OBB removes this AABB FALSE POSITIVE.
  - V-9001 vs 9001-N1 (connected, ~0.1 m at the nozzle) -> SUPPRESSED by whitelist.
  - V-9001 vs 9001-044 (connected, but routed clean through the body) -> STILL FLAGGED.

Compares AABB-only/no-whitelist against OBB+whitelist.

Usage:  python demo_meshclash.py
"""
import os
import shutil
import sys

from export_to_usd import export
from clash_check import check

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out_mesh_demo")
FIX = os.path.join(HERE, "fixtures", "equipment_mesh.json")


def tagset(result):
    return {frozenset(i["tags"]) for i in result["issues"]}


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)

    print("== export ==")
    export(FIX, OUT)

    print("\n== baseline: AABB only, no whitelist ==")
    aabb = check(OUT, narrow="aabb", use_whitelist=False)

    print("\n== upgraded: OBB-SAT + DEXPI whitelist ==")
    obb = check(OUT, narrow="obb", use_whitelist=True)

    a, o = tagset(aabb), tagset(obb)
    print("\n== checks ==")
    ok = True
    ok &= _expect("AABB reports 3 clashes", aabb["issueCount"] == 3)
    ok &= _expect("AABB false-positive present (BR-A x BR-B)",
                  frozenset({"BR-A", "BR-B"}) in a)
    ok &= _expect("OBB reports exactly 1 clash", obb["issueCount"] == 1)
    ok &= _expect("OBB removed the rotated false positive",
                  frozenset({"BR-A", "BR-B"}) not in o)
    ok &= _expect("whitelist suppressed the nozzle connection",
                  frozenset({"V-9001", "9001-N1"}) not in o)
    ok &= _expect("deep through-line still flagged (connected but too deep)",
                  frozenset({"V-9001", "9001-044"}) in o)
    ok &= _expect("counters reported", obb["aabbFalsePositivesRemoved"] == 1
                  and obb["connectionsSuppressed"] == 1)
    ok &= _expect("flagged through-line carries the over-penetration note",
                  any("note" in i for i in obb["issues"]))

    print(f"\n{'ALL CHECKS PASSED' if ok else 'CHECKS FAILED'} — artifacts in {OUT}/")
    return 0 if ok else 1


def _expect(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    return cond


if __name__ == "__main__":
    sys.exit(main())
