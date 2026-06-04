"""list-reports — Lecture des rapports (fonction bonus / état persistant).

Responsabilité : interroger PostgreSQL et retourner les N derniers rapports
météo stockés. Démontre le chemin de lecture de la base et complète le workflow
(CQRS minimal : écriture via store-report, lecture via list-reports).
"""
import json
import os

import psycopg2
import psycopg2.extras

PG_HOST = os.getenv("PG_HOST", "postgres.openfaas-fn.svc.cluster.local")
PG_PORT = int(os.getenv("PG_PORT", "5432"))
PG_DB = os.getenv("PG_DB", "meteo")
PG_USER = os.getenv("PG_USER", "meteo")
SECRET_PATH = os.getenv("PG_PASSWORD_FILE", "/var/openfaas/secrets/pg-password")
DEFAULT_LIMIT = int(os.getenv("DEFAULT_LIMIT", "20"))

SELECT_SQL = """
SELECT id, city, country, temperature_c, condition, generated_at, stored_at
FROM weather_reports
ORDER BY stored_at DESC
LIMIT %s;
"""


def _read_secret():
    try:
        with open(SECRET_PATH, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return os.getenv("PG_PASSWORD", "")


def _connect():
    return psycopg2.connect(
        host=PG_HOST, port=PG_PORT, dbname=PG_DB,
        user=PG_USER, password=_read_secret(), connect_timeout=5,
    )


def handle(event, context):
    query = getattr(event, "query", {}) or {}
    try:
        limit = max(1, min(int(query.get("limit", DEFAULT_LIMIT)), 200))
    except (TypeError, ValueError):
        limit = DEFAULT_LIMIT

    try:
        conn = _connect()
        with conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(SELECT_SQL, (limit,))
            rows = cur.fetchall()
        conn.close()
    except psycopg2.Error as exc:
        return {
            "statusCode": 500,
            "body": json.dumps({"error": "db error", "detail": str(exc)}),
            "headers": {"Content-Type": "application/json"},
        }

    # Sérialisation des timestamps.
    for r in rows:
        for k in ("generated_at", "stored_at"):
            if r.get(k) is not None:
                r[k] = r[k].isoformat()

    return {
        "statusCode": 200,
        "body": json.dumps({"count": len(rows), "reports": rows}),
        "headers": {"Content-Type": "application/json"},
    }
