"""Step 8 (Validation) — constructability / install-sequence check (doc 04 §6).

Items are installed in order (feed:installSeq). At each step the item's installation
swept volume (how it is lowered/skidded into place) must be clear of everything ALREADY
installed (lower seq). A swept volume that hits an earlier item means the item cannot be
placed in this order:

  install_path_blocked : install swept volume intersects an already-installed item -> hard

Swept volume = explicit (feed:installSweptOffset/Size) or, by default, a vertical crane
lower-in column from the item up to a clear height. Connected items are not counted.
Findings keyed by tag + dbId per doc 01 §7. Pure pxr math — reuses clash helpers.
"""
import json
import os
import sys

from pxr import Usd, UsdGeom, Gf

from clash_check import aabb_overlap_center, load_connections

CLEAR_HEIGHT = 12.0   # m, default crane lower-in column height above the item


def _range(mn, mx):
    return Gf.Range3d(Gf.Vec3d(*mn), Gf.Vec3d(*mx))


def _swept(item):
    """World AABB of the install swept volume (explicit, else a vertical lower-in column)."""
    r = item["range"]
    mn, mx = r.GetMin(), r.GetMax()
    center = (mn + mx) * 0.5
    p = item["prim"]
    if p.HasAttribute("feed:installSweptSize"):
        off = p.GetAttribute("feed:installSweptOffset").Get() or Gf.Vec3f(0, 0, 0)
        size = p.GetAttribute("feed:installSweptSize").Get()
        ec = [center[i] + off[i] for i in range(3)]
        half = [size[i] / 2.0 for i in range(3)]
        return _range([ec[i] - half[i] for i in range(3)],
                      [ec[i] + half[i] for i in range(3)])
    # default: vertical column over the item footprint, from its base up by CLEAR_HEIGHT
    return _range([mn[0], mn[1], mn[2]], [mx[0], mx[1], mx[2] + CLEAR_HEIGHT])


def check(out_dir):
    stage = Usd.Stage.Open(os.path.join(out_dir, "geometry.usd"))
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_])
    connections = load_connections(out_dir)

    items = []
    for p in stage.Traverse():
        if not p.HasAttribute("feed:installSeq"):
            continue
        items.append({
            "tag": p.GetAttribute("feed:tag").Get(),
            "dbId": p.GetAttribute("feed:dbId").Get(),
            "path": str(p.GetPath()),
            "seq": p.GetAttribute("feed:installSeq").Get(),
            "range": cache.ComputeWorldBound(p).ComputeAlignedRange(),
            "prim": p,
        })
    items.sort(key=lambda d: d["seq"])

    findings = []
    placed = []   # items already installed (lower seq)
    for item in items:
        swept = _swept(item)
        blockers = []
        for prev in placed:
            if prev["path"] == item["path"]:
                continue
            if frozenset({item["dbId"], prev["dbId"]}) in connections:
                continue
            if aabb_overlap_center(swept, prev["range"]) is not None:
                blockers.append(prev["tag"])
        if blockers:
            findings.append({
                "issueId": f"constr_{len(findings) + 1:05d}",
                "type": "constructability", "subtype": "install_path_blocked",
                "severity": "hard",
                "dbIds": [item["dbId"]], "tags": [item["tag"]], "primPaths": [item["path"]],
                "detail": {"installSeq": item["seq"], "blockedBy": sorted(blockers)},
            })
        placed.append(item)

    result = {"project_out": out_dir, "issueCount": len(findings), "issues": findings}
    with open(os.path.join(out_dir, "constructability.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)

    print(f"{len(findings)} constructability finding(s) over {len(items)} sequenced item(s) "
          f"-> {os.path.join(out_dir, 'constructability.json')}")
    for f in findings:
        print(f"  [HARD] {f['tags'][0]} (seq {f['detail']['installSeq']}): "
              f"install_path_blocked by {f['detail']['blockedBy']}")
    return result


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "out")
    res = check(out)
    sys.exit(1 if res["issueCount"] else 0)
