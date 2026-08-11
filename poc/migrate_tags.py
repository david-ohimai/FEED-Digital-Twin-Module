"""Tag-rename migration (README risk #1, doc 01 §8 item 1).

Problem: prim paths and the human tag both derive from the tag, so renaming an
equipment tag in the DB moves geometry to a new path and would orphan every existing
validation issue attached to the old tag/path.

Solution: identity continuity rides on the IMMUTABLE `dbId`, not the mutable tag.
On a design change we:
  1. diff the previous identity manifest vs the new one BY dbId,
  2. detect renames (same dbId, changed tag/path),
  3. re-key existing issues in clashes.json to the new tag + primPath (keeping
     issueId and any engineer disposition),
  4. regenerate validation.usd markers onto the new prim paths,
  5. append every event to an append-only migration_log.json.

Removed dbIds are NOT silently dropped: their issues are marked 'orphaned' for human
review. Runs on a laptop with `usd-core`.
"""
import json
import os
import sys
from datetime import datetime, timezone

from pxr import Usd, Sdf


def _load(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _index_by_dbid(manifest):
    return {o["dbId"]: o for o in (manifest or {}).get("objects", [])}


def regenerate_validation_layer(out_dir, issues):
    """Rebuild validation.usd markers from the (migrated) issue register, so markers
    sit on the CURRENT prim paths. validation.usd is a projection of the issue
    register; the register (clashes.json) is the durable record."""
    vstage = Usd.Stage.CreateNew(os.path.join(out_dir, "validation.usd"))
    for issue in issues:
        for path in issue.get("primPaths", []):
            ov = vstage.OverridePrim(path)
            ov.CreateAttribute("feed:hasIssue", Sdf.ValueTypeNames.Bool).Set(True)
            ov.SetCustomDataByKey("feed:issueId", issue["issueId"])
    vstage.GetRootLayer().Save()

    twin_path = os.path.join(out_dir, "twin.usda")
    twin = Usd.Stage.Open(twin_path)
    subs = list(twin.GetRootLayer().subLayerPaths)
    if "validation.usd" not in subs:
        twin.GetRootLayer().subLayerPaths.insert(0, "validation.usd")
        twin.GetRootLayer().Save()


def migrate(out_dir):
    prev = _load(os.path.join(out_dir, "manifest.prev.json"))
    new = _load(os.path.join(out_dir, "manifest.json"))
    if prev is None or new is None:
        print("no previous manifest — nothing to migrate (first export).")
        return {"renames": [], "removed": [], "added": [], "issuesUpdated": 0}

    old_idx, new_idx = _index_by_dbid(prev), _index_by_dbid(new)

    renames, removed, added = [], [], []
    for db_id, old in old_idx.items():
        if db_id not in new_idx:
            removed.append({"dbId": db_id, "tag": old["tag"], "primPath": old["primPath"]})
            continue
        cur = new_idx[db_id]
        if cur["tag"] != old["tag"] or cur["primPath"] != old["primPath"]:
            renames.append({
                "dbId": db_id,
                "oldTag": old["tag"], "newTag": cur["tag"],
                "oldPath": old["primPath"], "newPath": cur["primPath"],
            })
    for db_id in new_idx:
        if db_id not in old_idx:
            added.append({"dbId": db_id, "tag": new_idx[db_id]["tag"]})

    rename_by_db = {r["dbId"]: r for r in renames}
    removed_dbs = {r["dbId"] for r in removed}

    # --- re-key existing issues by dbId (preserving issueId + disposition) ---
    register = _load(os.path.join(out_dir, "clashes.json"), {"issues": []})
    issues = register.get("issues", [])
    issues_updated = 0
    for issue in issues:
        changed = False
        for i, db_id in enumerate(issue.get("dbIds", [])):
            if db_id in rename_by_db:
                r = rename_by_db[db_id]
                issue["tags"][i] = r["newTag"]
                issue["primPaths"][i] = r["newPath"]
                changed = True
            elif db_id in removed_dbs:
                issue["status"] = "orphaned"   # object deleted; needs human review
                changed = True
        if changed:
            issues_updated += 1

    register["issues"] = issues
    if renames or removed:
        register["lastMigration"] = datetime.now(timezone.utc).isoformat()
    with open(os.path.join(out_dir, "clashes.json"), "w", encoding="utf-8") as fh:
        json.dump(register, fh, indent=2)

    # --- regenerate USD markers onto current paths ---
    if renames or removed:
        regenerate_validation_layer(out_dir, issues)

    # --- append-only audit log ---
    log_path = os.path.join(out_dir, "migration_log.json")
    log = _load(log_path, {"events": []})
    ts = datetime.now(timezone.utc).isoformat()
    for r in renames:
        log["events"].append({"ts": ts, "event": "rename", **r})
    for r in removed:
        log["events"].append({"ts": ts, "event": "removed", **r})
    for a in added:
        log["events"].append({"ts": ts, "event": "added", **a})
    with open(log_path, "w", encoding="utf-8") as fh:
        json.dump(log, fh, indent=2)

    # --- report ---
    for r in renames:
        print(f"  RENAME  {r['dbId']}: {r['oldTag']} -> {r['newTag']}")
    for r in removed:
        print(f"  REMOVED {r['dbId']}: {r['tag']} (issues marked orphaned)")
    for a in added:
        print(f"  ADDED   {a['dbId']}: {a['tag']}")
    print(f"{len(renames)} rename(s), {len(removed)} removal(s), {len(added)} addition(s); "
          f"{issues_updated} existing issue(s) re-keyed.")
    return {"renames": renames, "removed": removed, "added": added,
            "issuesUpdated": issues_updated}


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "out")
    migrate(out)
