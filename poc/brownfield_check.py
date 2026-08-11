"""Step 8 (Validation) — brownfield reality-capture comparison (doc 04 §7).

Compares the design USD geometry against an as-built point cloud (laser scan) and flags:
  - tie_in_deviation : an as-built structure exists near a design tie-in but is OFF by
                       more than the tolerance (the existing connection moved)      -> hard
  - tie_in_missing   : no as-built structure at all near a design tie-in            -> hard
  - asbuilt_clash    : scan points intrude into a NEW design solid -> the new design
                       overlaps existing structure that isn't in the model          -> hard

Assumes the scan is already registered to the design frame. (Production: an ICP step,
e.g. Open3D, performs that registration first — see doc 04 §7.) Findings keyed by tag +
dbId per doc 01 §7. Pure pxr.Gf math — no Open3D/numpy.
"""
import json
import math
import os
import sys

from pxr import Usd, UsdGeom, Gf

from clash_check import obb_of
from make_scan import load as load_scan

TIE_TOL = 0.10        # m, allowed tie-in deviation
SEARCH_RADIUS = 0.60  # m, beyond this a tie-in has no as-built structure -> missing
SKIN = 0.05           # m, points within the skin of a surface are "on" it, not intruding
MIN_INTRUSION = 8     # min intruding points to call an as-built clash


def _design(out_dir):
    stage = Usd.Stage.Open(os.path.join(out_dir, "geometry.usd"))
    tie_ins, new_solids, others = [], [], []
    for prim in stage.Traverse():
        if not prim.HasAttribute("feed:tag"):
            continue
        cls = prim.GetAttribute("feed:class").Get()
        tag = prim.GetAttribute("feed:tag").Get()
        db = prim.GetAttribute("feed:dbId").Get()
        status = prim.GetAttribute("feed:status").Get() if prim.HasAttribute("feed:status") else "new"
        rec = {"tag": tag, "dbId": db, "path": str(prim.GetPath()),
               "obb": obb_of(prim), "status": status}
        if cls == "TieIn":
            tie_ins.append(rec)
        elif status == "new":
            new_solids.append(rec)
        else:
            others.append(rec)
    return tie_ins, new_solids


def _nearest(pt, points):
    best = math.inf
    px, py, pz = pt
    for qx, qy, qz in points:
        d = (px - qx) ** 2 + (py - qy) ** 2 + (pz - qz) ** 2
        if d < best:
            best = d
    return math.sqrt(best)


def _intrusion_depth(p, obb):
    """How far point p is inside the OBB (0 if outside or within skin)."""
    center, axes, half = obb
    d = Gf.Vec3d(*p) - center
    depth = math.inf
    for k in range(3):
        loc = abs(Gf.Dot(d, axes[k]))
        if loc > half[k] - SKIN:
            return 0.0
        depth = min(depth, half[k] - loc)
    return depth


def check(out_dir, tie_tol=TIE_TOL, search_radius=SEARCH_RADIUS, min_intrusion=MIN_INTRUSION):
    tie_ins, new_solids = _design(out_dir)
    pts = load_scan(os.path.join(out_dir, "scan.xyz"))

    findings = []

    def add(rec, subtype, detail):
        findings.append({
            "issueId": f"bf_{len(findings) + 1:05d}",
            "type": "brownfield", "subtype": subtype, "severity": "hard",
            "dbIds": [rec["dbId"]], "tags": [rec["tag"]], "primPaths": [rec["path"]],
            "detail": detail,
        })

    # tie-in verification
    for t in tie_ins:
        center = t["obb"][0]
        d = _nearest((center[0], center[1], center[2]), pts)
        if d > search_radius:
            add(t, "tie_in_missing", {"nearestScan_m": round(d, 2), "searchRadius_m": search_radius})
        elif d > tie_tol:
            add(t, "tie_in_deviation", {"deviation_m": round(d, 2), "tolerance_m": tie_tol})

    # unmodeled-obstruction clash: scan points inside NEW design solids
    for s in new_solids:
        intruding = sum(1 for p in pts if _intrusion_depth(p, s["obb"]) > 0)
        if intruding >= min_intrusion:
            add(s, "asbuilt_clash",
                {"intrudingPoints": intruding,
                 "meaning": "new design solid overlaps un-modeled as-built structure"})

    result = {"project_out": out_dir, "issueCount": len(findings), "issues": findings,
              "scanPoints": len(pts)}
    with open(os.path.join(out_dir, "brownfield.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)

    print(f"{len(findings)} brownfield finding(s) over {len(tie_ins)} tie-in(s) + "
          f"{len(new_solids)} new solid(s) vs {len(pts)} scan points -> "
          f"{os.path.join(out_dir, 'brownfield.json')}")
    for f in findings:
        print(f"  [HARD] {f['tags'][0]}: {f['subtype']}  {f['detail']}")
    return result


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "out")
    res = check(out)
    sys.exit(1 if res["issueCount"] else 0)
