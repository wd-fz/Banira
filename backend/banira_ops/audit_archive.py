"""Fixed host-only exports and retention for the independent audit volume."""

import argparse
import json
import sqlite3
import time
from contextlib import closing

AUTHENTICATION = "SELECT id, at, actor, event, result FROM audit"
BUSINESS = "SELECT id, at, actor, teacher, method, path, reason, status, changes FROM business_audit"
DATABASE = "/var/lib/banira-ops/identity.sqlite3"
LIMIT = 4000


def export(connection):
    connection.row_factory = sqlite3.Row
    return {
        "schemaVersion": 1,
        "exportedAt": int(time.time()),
        "recordLimit": LIMIT,
        "authentication": [dict(row) for row in connection.execute(
            AUTHENTICATION + " ORDER BY id DESC LIMIT ?", (LIMIT,),
        )],
        "business": [dict(row) for row in connection.execute(
            BUSINESS + " ORDER BY at DESC, rowid DESC LIMIT ?", (LIMIT,),
        )],
    }


def prune(connection, days):
    if not 7 <= days <= 3650:
        raise ValueError("Audit retention must be between 7 and 3650 days")
    now = int(time.time())
    cutoff = now - days * 86400
    with connection:
        removed = connection.execute("DELETE FROM audit WHERE at < ?", (cutoff,)).rowcount
        removed += connection.execute("DELETE FROM business_audit WHERE at < ?", (cutoff,)).rowcount
        connection.execute("INSERT INTO audit(at,event,result) VALUES (?, ?, ?)", (now, "host-audit-retention", "applied"))
    return {"removed": removed, "cutoff": cutoff}


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("export")
    commands.add_parser("prune").add_argument("days", type=int, choices=range(7, 3651), metavar="DAYS")
    args = parser.parse_args()
    mode = "ro" if args.action == "export" else "rw"
    with closing(sqlite3.connect(f"file:{DATABASE}?mode={mode}", uri=True, timeout=10)) as connection:
        result = export(connection) if args.action == "export" else prune(connection, args.days)
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
