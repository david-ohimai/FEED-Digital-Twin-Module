"""Step 8 (Validation) — PSV / relief discharge routing (doc 04 §5).

Each relief device carries a discharge direction (feed:dischargeDir, doc 01 §5). The jet
is cast from the device as a ray (inflated by a safety radius ~ cone) and tested for
impingement, within range, on:
  - personnel        (ManningPoint)        -> discharge_on_personnel   (hard)
  - air intakes      (AirIntake)           -> discharge_into_intake    (hard)
  - other equipment  (solids)              -> discharge_on_equipment   (soft)

The device's own protected vessel (DEXPI-connected) and other relief valves are excluded.
Findings keyed by tag + dbId per doc 01 §7. Pure pxr math — no numpy.
"""
import json
import math
import os
import sys

from pxr import Usd, UsdGeom, Gf

from clash_check import load_connections

EXCLUDE = {"Walkway", "Platform", "Grating", "MusterPoint", "Exit", "TieIn", "ReliefValve"}
MAX_RANGE = 12.0   # m, how far the jet is considered hazardous
SAFETY_R = 0.6     # m, jet/cone safety radius (target inflation)


def ray_aabb(origin, d, mn, mx, margin, max_range):
    """Slab method. Entry distance t in [0, max_range] if the (inflated) box is hit, else None."""
    tmin, tmax = 0.0, max_range
    for i in range(3):
        lo, hi = mn[i] - margin, mx[i] + margin
        if abs(d[i]) < 1e-9:
            if origin[i] < lo or origin[i] > hi:
                return None
        else:
            t1, t2 = (lo - origin[i]) / d[i], (hi - origin[i]) / d[i]
            if t1 > t2:
                t1, t2 = t2, t1
            tmin, tmax = max(tmin, t1), min(tmax, t2)
            if tmin > tmax:
                return None
    return tmin


def check(out_dir, max_range=MAX_RANGE, safety_r=SAFETY_R):
    stage = Usd.Stage.Open(os.path.join(out_dir, "geometry.usd"))
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_])
    connections = load_connections(out_dir)

    prims = []
    for p in stage.Traverse():
        if not p.HasAttribute("feed:tag"):
            continue
        r = cache.ComputeWorldBound(p).ComputeAlignedRange()
        prims.append({
            "tag": p.GetAttribute("feed:tag").Get(),
            "dbId": p.GetAttribute("feed:dbId").Get(),
            "cls": p.GetAttribute("feed:class").Get(),
            "path": str(p.GetPath()),
            "range": r, "prim": p,
        })

    psvs = [d for d in prims if d["prim"].HasAttribute("feed:dischargeDir")]
    targets = [d for d in prims if d["cls"] not in EXCLUDE]

    def classify(cls):
        if cls == "ManningPoint":
            return "discharge_on_personnel", "hard"
        if cls == "AirIntake":
            return "discharge_into_intake", "hard"
        return "discharge_on_equipment", "soft"

    findings = []
    for psv in psvs:
        r = psv["range"]
        origin = (r.GetMin() + r.GetMax()) * 0.5
        v = psv["prim"].GetAttribute("feed:dischargeDir").Get()
        length = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2) or 1.0
        d = (v[0] / length, v[1] / length, v[2] / length)

        hits = []
        for t in targets:
            if t["path"] == psv["path"]:
                continue
            if frozenset({psv["dbId"], t["dbId"]}) in connections:
                continue
            dist = ray_aabb(origin, d, t["range"].GetMin(), t["range"].GetMax(),
                            safety_r, max_range)
            if dist is not None:
                hits.append((dist, t))

        for dist, t in sorted(hits, key=lambda h: h[0]):
            subtype, severity = classify(t["cls"])
            findings.append({
                "issueId": f"psv_{len(findings) + 1:05d}",
                "type": "psv_routing", "subtype": subtype, "severity": severity,
                "dbIds": [psv["dbId"], t["dbId"]],
                "tags": [psv["tag"], t["tag"]],
                "primPaths": [psv["path"], t["path"]],
                "detail": {"dischargeDir": [round(x, 2) for x in d],
                           "distance_m": round(dist, 2), "hitClass": t["cls"]},
            })

    result = {"project_out": out_dir, "issueCount": len(findings), "issues": findings}
    with open(os.path.join(out_dir, "psv.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)

    print(f"{len(findings)} PSV-routing finding(s) over {len(psvs)} relief device(s) -> "
          f"{os.path.join(out_dir, 'psv.json')}")
    for f in findings:
        print(f"  [{f['severity'].upper()}] {f['tags'][0]} -> {f['tags'][1]}: "
              f"{f['subtype']}  @ {f['detail']['distance_m']}m")
    return result


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "out")
    res = check(out)
    sys.exit(1 if any(i["severity"] == "hard" for i in res["issues"]) else 0)
