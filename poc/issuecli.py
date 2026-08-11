"""issuecli — query & review the Engineering-Database issue register (doc 05).

A small operator/engineer CLI over engineering.db: list and inspect validation issues,
filter them, and record dispositions (accept / resolve / reopen).

Examples:
  python issuecli.py summary
  python issuecli.py list --status open
  python issuecli.py list --area 12 --severity hard
  python issuecli.py list --tag V-8001
  python issuecli.py show ed8059d87dfc
  python issuecli.py accept ed80 --note "Agreed deviation: reroute in detail design"
  python issuecli.py resolve a666
  python issuecli.py reopen a666
  python issuecli.py equipment --area 80

DB defaults to the writeback demo; override with --db PATH (or env FEED_ENGDB).
"""
import argparse
import json
import os
import sys

import engdb

DEFAULT_DB = os.environ.get(
    "FEED_ENGDB",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "out_writeback_demo", "engineering.db"),
)

STATUS_TINT = {"open": "open", "accepted": "accepted", "resolved": "resolved"}


def _areas_for(issue, eqmap):
    return sorted({eqmap[d]["area"] for d in json.loads(issue["db_ids"])
                   if d in eqmap and eqmap[d]["area"]})


def _matches(issue, eqmap, args):
    if args.status and issue["status"] != args.status:
        return False
    if args.type and issue["type"] != args.type:
        return False
    if args.severity and issue["severity"] != args.severity:
        return False
    if args.tag and args.tag not in json.loads(issue["tags"]):
        return False
    if args.db_id and args.db_id not in json.loads(issue["db_ids"]):
        return False
    if args.area and args.area not in _areas_for(issue, eqmap):
        return False
    return True


def cmd_summary(conn, args):
    by_status = engdb.summary(conn)
    rows = conn.execute("SELECT type, status, COUNT(*) n FROM issues GROUP BY type, status").fetchall()
    total = sum(by_status.values())
    print(f"Engineering-DB issue register — {total} issue(s)")
    print("  by status:  " + ("  ".join(f"{k}={v}" for k, v in sorted(by_status.items())) or "(none)"))
    by_type = {}
    for r in rows:
        by_type.setdefault(r["type"], {})[r["status"]] = r["n"]
    print("  by type:")
    for t, sts in sorted(by_type.items()):
        print(f"    {t:<14} " + "  ".join(f"{k}={v}" for k, v in sorted(sts.items())))


def cmd_list(conn, args):
    eqmap = engdb.equipment_map(conn)
    issues = [i for i in engdb.list_issues(conn) if _matches(i, eqmap, args)]
    if not issues:
        print("no matching issues.")
        return
    print(f"{'FINGERPRINT':<13} {'TYPE':<13} {'SEV':<5} {'STATUS':<9} {'AREA':<6} TAGS")
    print("-" * 78)
    for i in issues:
        areas = ",".join(_areas_for(i, eqmap)) or "-"
        tags = ", ".join(json.loads(i["tags"]))
        print(f"{i['fingerprint']:<13} {i['type']:<13} {i['severity']:<5} "
              f"{i['status']:<9} {areas:<6} {tags}")
    print(f"\n{len(issues)} issue(s).")


def cmd_show(conn, args):
    i = engdb.get_issue(conn, args.fingerprint)
    if not i:
        print(f"no issue matching '{args.fingerprint}' (ambiguous prefix or unknown).")
        return 1
    eqmap = engdb.equipment_map(conn)
    print(f"Issue {i['fingerprint']}")
    print(f"  type/subtype : {i['type']} / {i['subtype']}")
    print(f"  severity     : {i['severity']}")
    print(f"  status       : {i['status']}")
    if i["note"]:
        print(f"  note         : {i['note']}")
    print(f"  detail       : {i['detail']}")
    print(f"  first/last run: {i['first_seen_run']}  ..  {i['last_seen_run']}")
    print(f"  revisions    : {i['first_seen_revision']} -> {i['last_seen_revision']}")
    print("  equipment:")
    for d in json.loads(i["db_ids"]):
        e = eqmap.get(d)
        if e:
            print(f"    {e['tag']:<14} dbId={d}  class={e['class']}  area={e['area']}  {e['prim_path']}")
        else:
            print(f"    (dbId {d} not in equipment registry)")
    return 0


def _dispose(conn, args, status):
    i = engdb.get_issue(conn, args.fingerprint)
    if not i:
        print(f"no issue matching '{args.fingerprint}'.")
        return 1
    note = getattr(args, "note", None)
    if note is None:
        note = i["note"]   # keep existing note if none supplied
    engdb.set_disposition(conn, i["fingerprint"], status, note)
    print(f"{i['fingerprint']}  {i['status']} -> {status}" + (f"  ({note})" if note else ""))
    return 0


def cmd_equipment(conn, args):
    rows = engdb.list_equipment(conn, area=args.area)
    if not rows:
        print("no equipment.")
        return
    print(f"{'TAG':<16} {'CLASS':<16} {'AREA':<6} {'DBID':<12} PRIM")
    print("-" * 76)
    for e in rows:
        print(f"{e['tag']:<16} {e['class']:<16} {(e['area'] or '-'):<6} {e['db_id']:<12} {e['prim_path']}")
    print(f"\n{len(rows)} item(s).")


def build_parser():
    p = argparse.ArgumentParser(prog="issuecli", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", default=DEFAULT_DB, help="path to engineering.db")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("summary", help="counts by status and type")

    pl = sub.add_parser("list", help="list issues with filters")
    pl.add_argument("--status"); pl.add_argument("--type"); pl.add_argument("--severity")
    pl.add_argument("--tag"); pl.add_argument("--area"); pl.add_argument("--db-id", dest="db_id")

    ps = sub.add_parser("show", help="full detail of one issue")
    ps.add_argument("fingerprint")

    for name, helptext in (("accept", "mark accepted (agreed deviation)"),
                           ("resolve", "mark resolved"),
                           ("reopen", "reopen")):
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("fingerprint")
        if name != "reopen":
            sp.add_argument("--note", default=None)

    pe = sub.add_parser("equipment", help="list the equipment registry")
    pe.add_argument("--area")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if not os.path.exists(args.db):
        print(f"no register at {args.db}\n(run a check pipeline first, e.g. "
              f"python demo_writeback.py, or pass --db PATH)", file=sys.stderr)
        return 2
    conn = engdb.connect(args.db)
    try:
        if args.cmd == "summary":
            return cmd_summary(conn, args) or 0
        if args.cmd == "list":
            return cmd_list(conn, args) or 0
        if args.cmd == "show":
            return cmd_show(conn, args) or 0
        if args.cmd == "equipment":
            return cmd_equipment(conn, args) or 0
        if args.cmd in ("accept", "resolve", "reopen"):
            return _dispose(conn, args, {"accept": "accepted", "resolve": "resolved",
                                         "reopen": "open"}[args.cmd]) or 0
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
