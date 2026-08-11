"""Step 8 (Validation) — maintainability check (doc 04 §3).

For each maintainable item (one carrying a feed:maintEnvelope, doc 01 §4):
  - pull_envelope_obstructed : the withdrawal/pull volume intersects other geometry, so
    the bundle/motor/internals cannot be removed                              -> hard
  - insufficient_access      : the item is farther than the reach limit from any access
    surface (Walkway/Platform/Grating)                                       -> soft

The pull envelope is treated as a box clash against the scene; access is a distance to the
nearest walkable surface. Connected items (DEXPI whitelist) are not counted as obstructions.
Findings keyed by tag + dbId per doc 01 §7. Pure pxr math — reuses clash/spacing helpers.
"""
import json
import os
import sys

from pxr import Usd, UsdGeom, Gf

from clash_check import aabb_overlap_center, load_connections
from spacing_check import aabb_distance

WALKABLE = {"Walkway", "Platform", "Grating"}
NON_OBSTRUCTION = WALKABLE | {"ManningPoint", "MusterPoint", "Exit", "TieIn"}

MAX_REACH = 1.0   # m, max distance from an item to an access surface


def _range(mn, mx):
    return Gf.Range3d(Gf.Vec3d(*mn), Gf.Vec3d(*mx))


def check(out_dir, max_reach=MAX_REACH):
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
            "range": r,
            "prim": p,
        })

    items = [d for d in prims if d["prim"].HasAttribute("feed:maintEnvelopeSize")]
    candidates = [d for d in prims if d["cls"] not in NON_OBSTRUCTION]
    walkables = [d["range"] for d in prims if d["cls"] in WALKABLE]

    findings = []

    def add(item, subtype, severity, detail):
        findings.append({
            "issueId": f"maint_{len(findings) + 1:05d}",
            "type": "maintainability", "subtype": subtype, "severity": severity,
            "dbIds": [item["dbId"]], "tags": [item["tag"]], "primPaths": [item["path"]],
            "detail": detail,
        })

    for item in items:
        r = item["range"]
        center = (r.GetMin() + r.GetMax()) * 0.5
        off = item["prim"].GetAttribute("feed:maintEnvelopeOffset").Get() or Gf.Vec3f(0, 0, 0)
        size = item["prim"].GetAttribute("feed:maintEnvelopeSize").Get()
        ec = Gf.Vec3d(center[0] + off[0], center[1] + off[1], center[2] + off[2])
        half = (size[0] / 2.0, size[1] / 2.0, size[2] / 2.0)
        env = _range([ec[i] - half[i] for i in range(3)],
                     [ec[i] + half[i] for i in range(3)])

        blockers = []
        for c in candidates:
            if c["path"] == item["path"]:
                continue
            if frozenset({item["dbId"], c["dbId"]}) in connections:
                continue
            if aabb_overlap_center(env, c["range"]) is not None:
                blockers.append(c["tag"])
        if blockers:
            add(item, "pull_envelope_obstructed", "hard",
                {"envelopeCenter": [round(v, 2) for v in ec],
                 "obstructedBy": sorted(blockers)})

        if walkables:
            reach = min(aabb_distance(r, w) for w in walkables)
        else:
            reach = float("inf")
        if reach > max_reach:
            add(item, "insufficient_access", "soft",
                {"nearestAccess_m": (round(reach, 2) if reach != float("inf") else None),
                 "maxReach_m": max_reach})

    result = {"project_out": out_dir, "issueCount": len(findings), "issues": findings}
    with open(os.path.join(out_dir, "maintainability.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)

    print(f"{len(findings)} maintainability finding(s) over {len(items)} maintainable item(s) "
          f"-> {os.path.join(out_dir, 'maintainability.json')}")
    for f in findings:
        print(f"  [{f['severity'].upper()}] {f['tags'][0]}: {f['subtype']}  {f['detail']}")
    return result


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "out")
    res = check(out)
    sys.exit(1 if any(i["severity"] == "hard" for i in res["issues"]) else 0)
