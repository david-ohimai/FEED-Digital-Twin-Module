"""Step 8 (Validation) — equipment spacing / layout check (doc 04 §2).

For every pair of solids, the surface-to-surface gap is compared against a minimum
separation looked up by class pair from a config table (client / API spacing standards).
Pairs that already intersect (gap = 0) are left to the clash check; spacing is about
objects that are too CLOSE without touching.

Findings keyed by tag + dbId per doc 01 §7. Pure pxr math — no numpy.
"""
import itertools
import json
import math
import os
import sys

from pxr import Usd, UsdGeom

DEFAULT_RULES = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "config", "spacing_rules.json")


def load_rules(path):
    with open(path, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    return cfg.get("pairs", {}), cfg.get("default", None)


def required_gap(cls_a, cls_b, pairs, default):
    key = "|".join(sorted([cls_a or "", cls_b or ""]))
    return pairs.get(key, default)


def aabb_distance(r1, r2):
    """Euclidean surface-to-surface distance between two axis-aligned boxes (0 if they
    overlap). Exact for axis-aligned geometry; conservative for rotated bodies."""
    mn1, mx1, mn2, mx2 = r1.GetMin(), r1.GetMax(), r2.GetMin(), r2.GetMax()
    d2 = 0.0
    for i in range(3):
        if mx1[i] < mn2[i]:
            gap = mn2[i] - mx1[i]
        elif mx2[i] < mn1[i]:
            gap = mn1[i] - mx2[i]
        else:
            gap = 0.0
        d2 += gap * gap
    return math.sqrt(d2)


def check(out_dir, rules_path=DEFAULT_RULES):
    pairs, default = load_rules(rules_path)
    stage = Usd.Stage.Open(os.path.join(out_dir, "geometry.usd"))
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_])

    items = []
    for prim in stage.Traverse():
        if not prim.HasAttribute("feed:tag"):
            continue
        items.append({
            "tag": prim.GetAttribute("feed:tag").Get(),
            "dbId": prim.GetAttribute("feed:dbId").Get(),
            "cls": prim.GetAttribute("feed:class").Get(),
            "path": str(prim.GetPath()),
            "range": cache.ComputeWorldBound(prim).ComputeAlignedRange(),
        })

    findings = []
    for a, b in itertools.combinations(items, 2):
        req = required_gap(a["cls"], b["cls"], pairs, default)
        if req is None:
            continue
        gap = aabb_distance(a["range"], b["range"])
        if gap <= 0.0:
            continue                       # intersecting -> clash check's job
        if gap < req:
            findings.append({
                "issueId": f"spacing_{len(findings) + 1:05d}",
                "type": "spacing", "severity": "hard",
                "dbIds": [a["dbId"], b["dbId"]],
                "tags": [a["tag"], b["tag"]],
                "primPaths": [a["path"], b["path"]],
                "detail": {"classes": [a["cls"], b["cls"]],
                           "gap_m": round(gap, 3), "required_m": req},
            })

    result = {"project_out": out_dir, "issueCount": len(findings), "issues": findings}
    with open(os.path.join(out_dir, "spacing.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)

    print(f"{len(findings)} spacing finding(s) over {len(items)} object(s) -> "
          f"{os.path.join(out_dir, 'spacing.json')}")
    for f in findings:
        d = f["detail"]
        print(f"  [HARD] {f['tags'][0]} <-> {f['tags'][1]}  gap={d['gap_m']}m "
              f"< required {d['required_m']}m  ({d['classes'][0]}/{d['classes'][1]})")
    return result


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "out")
    res = check(out)
    sys.exit(1 if res["issueCount"] else 0)
