"""Step 8 (Validation) — escape-route check (doc 04 §4).

2.5D navigation analysis on a single deck:
  1. rasterize walkable surfaces (Walkway/Platform/Grating prims) into a grid,
     subtracting obstruction footprints (everything else) inflated by a body clearance,
  2. from each manned point (ManningPoint) run Dijkstra to every muster/exit
     (MusterPoint/Exit),
  3. flag per manned point:
       - unreachable      (no egress at all)            -> hard
       - travel_distance  (nearest exit > max)          -> hard
       - corridor_width   (narrowest point on the path) -> hard
       - single_egress    (< required independent exits) -> soft (advisory)

Pure pxr.Gf + heapq, no numpy/networkx. Runs on a laptop.
Grid width/distance are grid-resolution approximations (note in doc 04 §4).
"""
import heapq
import json
import math
import os
import sys
from collections import deque

from pxr import Usd, UsdGeom, Sdf

WALKABLE = {"Walkway", "Platform", "Grating"}
MANNING = {"ManningPoint"}
EXITS = {"MusterPoint", "Exit"}

CELL = 0.25          # m, grid resolution
MIN_WIDTH = 0.75     # m, minimum compliant corridor width
MAX_TRAVEL = 45.0    # m, maximum travel distance to an exit
MIN_EGRESS = 2       # independent exits required
CLEARANCE = 0.0      # m, obstruction inflation (body clearance)

NEI = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]


def _read_scene(out_dir):
    stage = Usd.Stage.Open(os.path.join(out_dir, "geometry.usd"))
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_])
    walk, obstr, manning, exits = [], [], [], []
    for prim in stage.Traverse():
        if not prim.HasAttribute("feed:tag"):
            continue
        cls = prim.GetAttribute("feed:class").Get()
        tag = prim.GetAttribute("feed:tag").Get()
        db = prim.GetAttribute("feed:dbId").Get()
        r = cache.ComputeWorldBound(prim).ComputeAlignedRange()
        mn, mx = r.GetMin(), r.GetMax()
        rect = (mn[0], mx[0], mn[1], mx[1])
        cx, cy = (mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2
        if cls in WALKABLE:
            walk.append(rect)
        elif cls in MANNING:
            manning.append({"tag": tag, "dbId": db, "path": str(prim.GetPath()), "xy": (cx, cy)})
        elif cls in EXITS:
            exits.append({"tag": tag, "xy": (cx, cy)})
        else:
            obstr.append(rect)
    return walk, obstr, manning, exits


def _build_grid(walk, obstr):
    x0 = min(r[0] for r in walk); x1 = max(r[1] for r in walk)
    y0 = min(r[2] for r in walk); y1 = max(r[3] for r in walk)

    def inside(rects, x, y, pad=0.0):
        return any(r[0] - pad <= x <= r[1] + pad and r[2] - pad <= y <= r[3] + pad for r in rects)

    cells = set()
    ni = int((x1 - x0) / CELL) + 1
    nj = int((y1 - y0) / CELL) + 1
    for i in range(ni):
        for j in range(nj):
            x = x0 + (i + 0.5) * CELL
            y = y0 + (j + 0.5) * CELL
            if inside(walk, x, y) and not inside(obstr, x, y, CLEARANCE):
                cells.add((i, j))
    return cells, x0, y0


def _to_cell(xy, x0, y0, cells):
    """Snap a world point to the nearest walkable cell (ring search)."""
    ci = int((xy[0] - x0) / CELL); cj = int((xy[1] - y0) / CELL)
    if (ci, cj) in cells:
        return (ci, cj)
    for radius in range(1, 200):
        best = None; bestd = None
        for di in range(-radius, radius + 1):
            for dj in range(-radius, radius + 1):
                c = (ci + di, cj + dj)
                if c in cells:
                    d = di * di + dj * dj
                    if bestd is None or d < bestd:
                        bestd, best = d, c
        if best:
            return best
    return None


def _width_map(cells):
    """Chebyshev distance transform -> corridor width per cell (multi-source BFS)."""
    half = {}
    dq = deque()
    for c in cells:
        if any((c[0] + di, c[1] + dj) not in cells for di, dj in NEI):
            half[c] = CELL; dq.append(c)          # boundary cell: one step from blocked
        else:
            half[c] = math.inf
    while dq:
        c = dq.popleft()
        for di, dj in NEI:
            n = (c[0] + di, c[1] + dj)
            if n in cells and half[n] > half[c] + CELL:
                half[n] = half[c] + CELL
                dq.append(n)
    return {c: 2 * h for c, h in half.items()}     # full corridor width


def _dijkstra(start, cells):
    dist = {start: 0.0}; prev = {}
    pq = [(0.0, start)]
    while pq:
        d, c = heapq.heappop(pq)
        if d > dist.get(c, math.inf):
            continue
        for di, dj in NEI:
            n = (c[0] + di, c[1] + dj)
            if n not in cells:
                continue
            step = CELL * (math.sqrt(2) if di and dj else 1.0)
            nd = d + step
            if nd < dist.get(n, math.inf):
                dist[n] = nd; prev[n] = c
                heapq.heappush(pq, (nd, n))
    return dist, prev


def _path(prev, start, goal):
    out = [goal]; c = goal
    while c != start:
        c = prev.get(c)
        if c is None:
            return []
        out.append(c)
    return out


def check(out_dir, max_travel=MAX_TRAVEL, min_width=MIN_WIDTH, min_egress=MIN_EGRESS):
    walk, obstr, manning, exits = _read_scene(out_dir)
    cells, x0, y0 = _build_grid(walk, obstr)
    width = _width_map(cells)
    exit_cells = [(e["tag"], _to_cell(e["xy"], x0, y0, cells)) for e in exits]

    findings = []

    def add(mp, subtype, severity, detail):
        findings.append({
            "issueId": f"escape_{len(findings) + 1:05d}",
            "type": "escape_route", "subtype": subtype, "severity": severity,
            "dbIds": [mp["dbId"]], "tags": [mp["tag"]], "primPaths": [mp["path"]],
            "detail": detail,
        })

    for mp in manning:
        start = _to_cell(mp["xy"], x0, y0, cells)
        if start is None:
            add(mp, "unreachable", "hard", {"reason": "not on any walkable surface"})
            continue
        dist, prev = _dijkstra(start, cells)

        reach = [(t, c, dist[c]) for t, c in exit_cells if c is not None and c in dist]
        if not reach:
            add(mp, "unreachable", "hard", {"reachableExits": 0})
            continue

        reach.sort(key=lambda r: r[2])
        nearest_tag, nearest_cell, nearest_d = reach[0]

        if nearest_d > max_travel:
            add(mp, "travel_distance", "hard",
                {"nearestExit": nearest_tag, "distance_m": round(nearest_d, 1), "max_m": max_travel})

        path = _path(prev, start, nearest_cell)
        if path:
            w = min(width[c] for c in path)
            if w < min_width:
                add(mp, "corridor_width", "hard",
                    {"viaExit": nearest_tag, "minWidth_m": round(w, 2), "required_m": min_width})

        if len(reach) < min_egress:
            add(mp, "single_egress", "soft",
                {"reachableExits": len(reach), "required": min_egress})

    result = {"project_out": out_dir, "issueCount": len(findings), "issues": findings}
    with open(os.path.join(out_dir, "escape.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)

    print(f"{len(findings)} escape finding(s) over {len(manning)} manned point(s), "
          f"{len(exits)} exit(s), {len(cells)} walkable cells -> "
          f"{os.path.join(out_dir, 'escape.json')}")
    for f in findings:
        sev = f["severity"].upper()
        print(f"  [{sev}] {f['tags'][0]}: {f['subtype']}  {f['detail']}")
    return result


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "out")
    res = check(out)
    sys.exit(1 if any(i["severity"] == "hard" for i in res["issues"]) else 0)
