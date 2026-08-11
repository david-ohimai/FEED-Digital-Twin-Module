"""Step 8 (Validation) — clash check (doc 04 §1).

Two-phase:
  broad  : AABB overlap (cheap candidate pairs)
  narrow : OBB separating-axis test (SAT) on the actual oriented geometry — exact for
           the box placeholders and, unlike AABB, accounts for ORIENTATION, so it
           removes the false positives a loose AABB reports for rotated members.
           (Triangle precision for arbitrary non-convex meshes is the next step.)

DEXPI whitelist: topologically connected items (doc 03 §4) are not flagged where they
meet — BUT only up to a nozzle tolerance. A connected pair that penetrates DEEPER than
the tolerance is still flagged (a line routed through a vessel body is an error even if
the two are nominally connected).

Findings are keyed by `dbIds` (immutable) + `tags` (label), per doc 01 §7.
Runs on a laptop with `usd-core` (pure pxr.Gf math, no numpy/fcl).
"""
import itertools
import json
import os
import sys

from pxr import Usd, UsdGeom, Sdf, Gf

NOZZLE_TOL = 0.15  # m: allowed penetration at a declared connection (nozzle stub)


def tagged_components(stage):
    return [p for p in stage.Traverse() if p.HasAttribute("feed:tag")]


# ---------- broad phase (AABB) ----------

def world_range(cache, prim):
    return cache.ComputeWorldBound(prim).ComputeAlignedRange()


def aabb_overlap_center(r1, r2):
    mn1, mx1, mn2, mx2 = r1.GetMin(), r1.GetMax(), r2.GetMin(), r2.GetMax()
    lo = [max(mn1[i], mn2[i]) for i in range(3)]
    hi = [min(mx1[i], mx2[i]) for i in range(3)]
    if all(hi[i] > lo[i] for i in range(3)):
        return [(lo[i] + hi[i]) / 2.0 for i in range(3)]
    return None


# ---------- narrow phase (OBB-SAT) ----------

def obb_of(prim):
    """Oriented bounding box of the prim's '/Geom' unit cube under its world transform.
    Returns (center, [unit axis x3], [half-extent x3])."""
    geom = prim.GetChild("Geom")
    geom = geom if geom and geom.IsValid() else prim
    m = UsdGeom.Xformable(geom).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
    center = m.Transform(Gf.Vec3d(0, 0, 0))
    axes, half = [], []
    for unit in (Gf.Vec3d(0.5, 0, 0), Gf.Vec3d(0, 0.5, 0), Gf.Vec3d(0, 0, 0.5)):
        v = m.TransformDir(unit)            # world half-extent vector (cube half-size 0.5)
        length = v.GetLength()
        half.append(length)
        axes.append(v * (1.0 / length) if length > 1e-12 else Gf.Vec3d(1, 0, 0))
    return center, axes, half


def obb_collision(a, b):
    """OBB-OBB SAT (Gottschalk). Returns (collides: bool, penetration: float).
    penetration = smallest overlap across the 6 face axes."""
    ca, A, ea = a
    cb, B, eb = b
    R = [[Gf.Dot(A[i], B[j]) for j in range(3)] for i in range(3)]
    AbsR = [[abs(R[i][j]) + 1e-9 for j in range(3)] for i in range(3)]
    t = cb - ca
    tA = [Gf.Dot(t, A[i]) for i in range(3)]
    tB = [Gf.Dot(t, B[j]) for j in range(3)]
    min_pen = float("inf")

    # face axes of A
    for i in range(3):
        ra = ea[i]
        rb = eb[0] * AbsR[i][0] + eb[1] * AbsR[i][1] + eb[2] * AbsR[i][2]
        overlap = ra + rb - abs(tA[i])
        if overlap <= 0:
            return False, 0.0
        min_pen = min(min_pen, overlap)
    # face axes of B
    for j in range(3):
        ra = ea[0] * AbsR[0][j] + ea[1] * AbsR[1][j] + ea[2] * AbsR[2][j]
        rb = eb[j]
        overlap = ra + rb - abs(tB[j])
        if overlap <= 0:
            return False, 0.0
        min_pen = min(min_pen, overlap)
    # edge-edge axes (separation only)
    for i in range(3):
        for j in range(3):
            ra = ea[(i + 1) % 3] * AbsR[(i + 2) % 3][j] + ea[(i + 2) % 3] * AbsR[(i + 1) % 3][j]
            rb = eb[(j + 1) % 3] * AbsR[i][(j + 2) % 3] + eb[(j + 2) % 3] * AbsR[i][(j + 1) % 3]
            sep = abs(tA[(i + 2) % 3] * R[(i + 1) % 3][j] - tA[(i + 1) % 3] * R[(i + 2) % 3][j])
            if sep > ra + rb:
                return False, 0.0
    return True, min_pen


def is_nested(p1, p2):
    return p1.GetPath().HasPrefix(p2.GetPath()) or p2.GetPath().HasPrefix(p1.GetPath())


def load_connections(out_dir):
    """frozenset({dbIdA, dbIdB}) for each declared DEXPI connection."""
    path = os.path.join(out_dir, "manifest.json")
    if not os.path.exists(path):
        return set()
    with open(path, "r", encoding="utf-8") as fh:
        m = json.load(fh)
    return {frozenset(pair) for pair in m.get("connections", [])}


def check(out_dir, narrow="obb", use_whitelist=True, nozzle_tol=NOZZLE_TOL):
    stage = Usd.Stage.Open(os.path.join(out_dir, "geometry.usd"))
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_])
    connections = load_connections(out_dir) if use_whitelist else set()

    items = []
    for prim in tagged_components(stage):
        items.append((
            prim,
            prim.GetAttribute("feed:tag").Get(),
            prim.GetAttribute("feed:dbId").Get(),
            prim.GetAttribute("feed:revision").Get(),
            world_range(cache, prim),
            obb_of(prim) if narrow == "obb" else None,
        ))

    findings = []
    aabb_false_positives = 0
    suppressed = 0
    for (p1, t1, d1, rev, r1, o1), (p2, t2, d2, _, r2, o2) in itertools.combinations(items, 2):
        if is_nested(p1, p2):
            continue
        center = aabb_overlap_center(r1, r2)   # broad phase
        if center is None:
            continue

        if narrow == "obb":
            collides, pen = obb_collision(o1, o2)
            if not collides:
                aabb_false_positives += 1     # AABB said clash, oriented geometry says no
                continue
        else:
            collides, pen = True, None        # AABB-only mode

        connected = frozenset({d1, d2}) in connections
        note = None
        if connected and pen is not None:
            if pen <= nozzle_tol:
                suppressed += 1               # intended connection at the joint
                continue
            note = (f"connected items but penetration {pen:.2f} m exceeds nozzle "
                    f"tolerance {nozzle_tol} m — likely routing error")

        finding = {
            "issueId": f"clash_{len(findings) + 1:05d}",
            "type": "clash",
            "severity": "hard",
            "dbIds": [d1, d2],
            "tags": [t1, t2],
            "primPaths": [str(p1.GetPath()), str(p2.GetPath())],
            "revision": rev,
            "location": [round(c, 3) for c in center],
            "detail": {"method": "OBB-SAT" if narrow == "obb" else "AABB",
                       "penetration": round(pen, 4) if pen is not None else None,
                       "connected": connected},
        }
        if note:
            finding["note"] = note
        findings.append(finding)

    result = {"project_out": out_dir, "issueCount": len(findings), "issues": findings,
              "aabbFalsePositivesRemoved": aabb_false_positives,
              "connectionsSuppressed": suppressed}

    with open(os.path.join(out_dir, "clashes.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)

    vstage = Usd.Stage.CreateNew(os.path.join(out_dir, "validation.usd"))
    for fnd in findings:
        for path in fnd["primPaths"]:
            ov = vstage.OverridePrim(path)
            ov.CreateAttribute("feed:hasIssue", Sdf.ValueTypeNames.Bool).Set(True)
            ov.SetCustomDataByKey("feed:issueId", fnd["issueId"])
    vstage.GetRootLayer().Save()

    twin_path = os.path.join(out_dir, "twin.usda")
    twin = Usd.Stage.Open(twin_path)
    if "validation.usd" not in list(twin.GetRootLayer().subLayerPaths):
        twin.GetRootLayer().subLayerPaths.insert(0, "validation.usd")
        twin.GetRootLayer().Save()

    print(f"{len(findings)} clash finding(s) -> {os.path.join(out_dir, 'clashes.json')}  "
          f"[method={'OBB-SAT' if narrow == 'obb' else 'AABB'}, "
          f"AABB-false-positives-removed={aabb_false_positives}, "
          f"connections-suppressed={suppressed}]")
    for fnd in findings:
        extra = f"  pen={fnd['detail']['penetration']}m" if fnd['detail']['penetration'] else ""
        flag = "  (!) " + fnd["note"] if "note" in fnd else ""
        print(f"  HARD CLASH  {fnd['tags'][0]} x {fnd['tags'][1]}  @ {fnd['location']}{extra}{flag}")
    return result


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "out")
    res = check(out)
    sys.exit(1 if res["issueCount"] else 0)
