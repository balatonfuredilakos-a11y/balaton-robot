
import json
import os
import argparse
from pathlib import Path
from urllib.parse import urlsplit
from getpass import getpass

import psycopg2
from psycopg2.extras import Json

uri = os.getenv("ALERT_DB_URI")

if not uri:
    if os.getenv("GITHUB_ACTIONS") == "true":
        raise SystemExit("Missing ALERT_DB_URI")
    uri = getpass("Database URI: ")

u = urlsplit(uri)

if (
    u.username != "alert_importer.ycjlrsitciksxcmxvztf"
    or u.hostname != "aws-1-eu-west-1.pooler.supabase.com"
    or u.port != 5432
    or u.path != "/postgres"
    or not u.password
):
    raise SystemExit("Invalid database connection settings")

p = argparse.ArgumentParser()
p.add_argument("file")
a = p.parse_args()

d = json.loads(Path(a.file).read_text(encoding="utf-8"))

with psycopg2.connect(
    uri,
    sslmode="require",
    connect_timeout=15
) as conn:
    with conn.cursor() as c:
        for r in d["alert_runs"]:
            c.execute(
                """
                INSERT INTO alert_intelligence.alert_runs
                (run_id, mode, started_at, finished_at, status, details)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    r["run_id"],
                    r["mode"],
                    r["started_at"],
                    r["finished_at"],
                    r["status"],
                    Json(r["details"])
                )
            )

        added = 0

        for r in d["alert_candidates"]:
            c.execute(
                """
                INSERT INTO alert_intelligence.alert_candidates
                (candidate_id, run_id, source_url, payload, status)
                VALUES (%s, %s, %s, %s, 'HOLD')
                ON CONFLICT DO NOTHING
                """,
                (
                    r["candidate_id"],
                    r["run_id"],
                    r["source_url"],
                    Json(r["payload"])
                )
            )
            added += c.rowcount

print("SIKERES IMPORT; uj jeloltek:", added)

