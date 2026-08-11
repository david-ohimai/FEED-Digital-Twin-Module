"""End-to-end PoC: DB fixture -> tagged USD -> clash -> tag-keyed writeback.
Proves the data -> geometry -> validation -> writeback spine on a laptop (no RTX).

Usage:  python run.py
"""
import os
import sys

from export_to_usd import export
from clash_check import check

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    fixture = os.path.join(here, "fixtures", "equipment.json")
    out = os.path.join(here, "out")

    print("== Step 7: export DB -> tagged USD ==")
    export(fixture, out)
    print("\n== Step 8: clash validation ==")
    result = check(out)

    print(f"\nDone. {result['issueCount']} hard clash(es). Artifacts in {out}/")
    sys.exit(1 if result["issueCount"] else 0)
