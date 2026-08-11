"""Step 7 (Export): Engineering-DB fixture -> tagged OpenUSD.

Implements doc 01 §6. Deterministic prim paths from (area, unit, tag); identity
carried in the `feed:` namespace; placeholder box geometry sized from the datasheet.
Runs on a laptop with `usd-core` (no RTX / no Omniverse).
"""
import json
import os
import re
import sys

from pxr import Usd, UsdGeom, Sdf, Gf, Kind


def sanitize(tag: str) -> str:
    """Tag -> valid USD prim name. The real tag is preserved in feed:tag;
    never reverse-parse the tag from the prim name (doc 01 §3.1)."""
    name = re.sub(r"\W", "_", tag)
    if name and name[0].isdigit():
        name = "_" + name
    return name


def prim_path(area: str, unit: str, tag: str) -> str:
    """Pure function of (area, unit, tag) -> stable path (doc 01 §6 determinism)."""
    return f"/Plant/Area_{area}/Unit_{unit}/{sanitize(tag)}"


def export(fixture_path: str, out_dir: str) -> str:
    with open(fixture_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)

    os.makedirs(out_dir, exist_ok=True)

    # Back up the previous identity manifest so migrate_tags.py can diff old vs new
    # by dbId and detect renames (doc 01 §8 item 1).
    manifest_path = os.path.join(out_dir, "manifest.json")
    if os.path.exists(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as fh:
            prev = fh.read()
        with open(os.path.join(out_dir, "manifest.prev.json"), "w", encoding="utf-8") as fh:
            fh.write(prev)

    geom_path = os.path.join(out_dir, "geometry.usd")
    stage = Usd.Stage.CreateNew(geom_path)

    UsdGeom.SetStageMetersPerUnit(stage, float(data.get("metersPerUnit", 1.0)))
    up = str(data.get("upAxis", "Z")).upper()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z if up == "Z" else UsdGeom.Tokens.y)

    plant = UsdGeom.Xform.Define(stage, "/Plant")
    Usd.ModelAPI(plant.GetPrim()).SetKind(Kind.Tokens.assembly)
    stage.SetDefaultPrim(plant.GetPrim())

    revision = str(data.get("revision", "A"))
    seen = {}
    manifest = {"revision": revision, "objects": []}

    for obj in data["objects"]:
        tag = obj["tag"]
        db_id = obj.get("dbId", tag)
        area, unit = str(obj["area"]), str(obj["unit"])

        UsdGeom.Xform.Define(stage, f"/Plant/Area_{area}")
        Usd.ModelAPI(stage.GetPrimAtPath(f"/Plant/Area_{area}")).SetKind(Kind.Tokens.group)
        UsdGeom.Xform.Define(stage, f"/Plant/Area_{area}/Unit_{unit}")
        Usd.ModelAPI(stage.GetPrimAtPath(f"/Plant/Area_{area}/Unit_{unit}")).SetKind(Kind.Tokens.group)

        path = prim_path(area, unit, tag)
        if path in seen:
            print(f"WARNING: prim path collision {path}: {seen[path]} vs {tag} "
                  f"(tag sanitization clash)", file=sys.stderr)
        seen[path] = tag

        xf = UsdGeom.Xform.Define(stage, path)
        prim = xf.GetPrim()
        Usd.ModelAPI(prim).SetKind(Kind.Tokens.component)

        # --- feed: identity (doc 01 §2/§4) ---
        prim.CreateAttribute("feed:tag", Sdf.ValueTypeNames.String).Set(tag)
        prim.CreateAttribute("feed:class", Sdf.ValueTypeNames.Token).Set(obj["class"])
        prim.CreateAttribute("feed:dbId", Sdf.ValueTypeNames.String).Set(db_id)
        prim.CreateAttribute("feed:area", Sdf.ValueTypeNames.String).Set(area)
        prim.CreateAttribute("feed:revision", Sdf.ValueTypeNames.String).Set(revision)
        if "status" in obj:   # brownfield: 'new' | 'existing' | 'demolish'
            prim.CreateAttribute("feed:status", Sdf.ValueTypeNames.Token).Set(obj["status"])
        env = obj.get("maintEnvelope")   # pull/withdrawal clearance box (doc 01 §4)
        if env:
            prim.CreateAttribute("feed:maintEnvelopeOffset",
                                 Sdf.ValueTypeNames.Float3).Set(Gf.Vec3f(*env["offset"]))
            prim.CreateAttribute("feed:maintEnvelopeSize",
                                 Sdf.ValueTypeNames.Float3).Set(Gf.Vec3f(*env["size"]))
        ddir = obj.get("dischargeDir")   # relief discharge direction (doc 01 §5)
        if ddir:
            prim.CreateAttribute("feed:dischargeDir",
                                 Sdf.ValueTypeNames.Float3).Set(Gf.Vec3f(*ddir))
        if "installSeq" in obj:          # constructability (doc 04 §6)
            prim.CreateAttribute("feed:installSeq",
                                 Sdf.ValueTypeNames.Int).Set(int(obj["installSeq"]))
        swept = obj.get("installSweptVolume")
        if swept:
            prim.CreateAttribute("feed:installSweptOffset",
                                 Sdf.ValueTypeNames.Float3).Set(Gf.Vec3f(*swept["offset"]))
            prim.CreateAttribute("feed:installSweptSize",
                                 Sdf.ValueTypeNames.Float3).Set(Gf.Vec3f(*swept["size"]))
        prim.SetCustomDataByKey("feed:tag", tag)  # mirror for metadata-only readers

        manifest["objects"].append(
            {"dbId": db_id, "tag": tag, "primPath": path, "class": obj["class"], "area": area})

        # --- placeholder geometry: unit cube scaled to datasheet dims (doc 01 §5) ---
        # xformOp order T,R,S -> local box is scaled, then rotated, then placed.
        cx, cy, cz = obj["center"]
        sx, sy, sz = obj["size"]
        xf.AddTranslateOp().Set(Gf.Vec3d(float(cx), float(cy), float(cz)))
        rot = obj.get("rotationDeg")
        if rot:
            xf.AddRotateXYZOp().Set(Gf.Vec3f(float(rot[0]), float(rot[1]), float(rot[2])))
        xf.AddScaleOp().Set(Gf.Vec3f(float(sx), float(sy), float(sz)))
        UsdGeom.Cube.Define(stage, path + "/Geom").GetSizeAttr().Set(1.0)

    # --- DEXPI-derived topology (doc 03 §4): connected items must not be flagged
    # as clashes at the joint. Recorded in the manifest and as USD relationships. ---
    path_by_db = {o["dbId"]: o["primPath"] for o in manifest["objects"]}
    connections = []
    for pair in data.get("connections", []):
        a, b = pair[0], pair[1]
        connections.append([a, b])
        if a in path_by_db and b in path_by_db:
            rel = stage.GetPrimAtPath(path_by_db[a]).CreateRelationship(
                "feed:connectedTo", custom=True)
            rel.AddTarget(Sdf.Path(path_by_db[b]))
    manifest["connections"] = connections

    stage.GetRootLayer().Save()
    print(f"wrote {geom_path}  ({len(data['objects'])} tagged objects)")

    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    print(f"wrote {manifest_path}  (identity: dbId -> tag/primPath)")

    # Root layer composing geometry; clash step prepends validation.usd (doc 01 §3.2).
    twin_path = os.path.join(out_dir, "twin.usda")
    root = Usd.Stage.CreateNew(twin_path)
    root.GetRootLayer().subLayerPaths = ["geometry.usd"]
    root.GetRootLayer().Save()
    print(f"wrote {twin_path}")
    return geom_path


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    fixture = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "fixtures", "equipment.json")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, "out")
    export(fixture, out)
