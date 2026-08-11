"""Synthetic point-cloud generator for the brownfield demo.

Stands in for a laser scan of the existing facility: samples points on the surfaces of
the 'asbuilt' boxes (axis-aligned) with Gaussian noise and writes an .xyz file
(one 'x y z' per line, the common scan interchange form).
"""
import random


def generate(asbuilt, path, density=400, noise=0.01, seed=0):
    rng = random.Random(seed)
    lines = []
    for box in asbuilt:
        cx, cy, cz = box["center"]
        hx, hy, hz = (s / 2.0 for s in box["size"])
        half = (hx, hy, hz)
        center = (cx, cy, cz)
        for _ in range(density):
            face = rng.randrange(6)
            axis, sign = face // 2, (-1 if face % 2 == 0 else 1)
            local = [rng.uniform(-h, h) for h in half]
            local[axis] = sign * half[axis]
            pt = [center[k] + local[k] + rng.gauss(0, noise) for k in range(3)]
            lines.append(f"{pt[0]:.4f} {pt[1]:.4f} {pt[2]:.4f}")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"wrote {path}  ({len(lines)} scan points from {len(asbuilt)} as-built solids)")
    return path


def load(path):
    pts = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) == 3:
                pts.append((float(parts[0]), float(parts[1]), float(parts[2])))
    return pts
