"""store-report — Persistance du workflow MétéoReport.

Responsabilité :
  1. Recevoir un rapport météo (JSON).
  2. Se connecter à PostgreSQL (BASE DE DONNÉES).
  3. Insérer le rapport et retourner l'enregistrement persisté (id + timestamp).

Sécurité : le mot de passe de la base est lu depuis un SECRET OpenFaaS monté
dans /var/openfaas/secrets/pg-password (jamais en clair dans le code ou l'image).
Les autres paramètres non sensibles viennent de variables d'environnement.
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

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS weather_reports (
    id              SERIAL PRIMARY KEY,
    city            TEXT,
    country         TEXT,
    latitude        DOUBLE PRECISION,
    longitude       DOUBLE PRECISION,
    temperature_c   DOUBLE PRECISION,
    humidity_pct    DOUBLE PRECISION,
    wind_kmh        DOUBLE PRECISION,
    condition       TEXT,
    temp_max_c      DOUBLE PRECISION,
    temp_min_c      DOUBLE PRECISION,
    precipitation_mm DOUBLE PRECISION,
    generated_at    TIMESTAMPTZ,
    stored_at       TIMESTAMPTZ DEFAULT now()
);
"""

INSERT_SQL = """
INSERT INTO weather_reports
    (city, country, latitude, longitude, temperature_c, humidity_pct, wind_kmh,
     condition, temp_max_c, temp_min_c, precipitation_mm, generated_at)
VALUES
    (%(city)s, %(country)s, %(latitude)s, %(longitude)s, %(temperature_c)s,
     %(humidity_pct)s, %(wind_kmh)s, %(condition)s, %(temp_max_c)s, %(temp_min_c)s,
     %(precipitation_mm)s, %(generated_at)s)
RETURNING id, stored_at;
"""


def _read_secret():
    try:
        with open(SECRET_PATH, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        # repli sur une variable d'env (utile en test local hors OpenFaaS)
        return os.getenv("PG_PASSWORD", "")


def _connect():
    return psycopg2.connect(
        host=PG_HOST, port=PG_PORT, dbname=PG_DB,
        user=PG_USER, password=_read_secret(), connect_timeout=5,
    )


def _load_json(event):
    body = getattr(event, "body", None)
    if isinstance(body, (bytes, bytearray)):
        body = body.decode("utf-8")
    if not body:
        return {}
    try:
        return json.loads(body)
    except (ValueError, TypeError):
        return {}


def handle(event, context):
    report = _load_json(event)
    if not report.get("city"):
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "rapport invalide (city manquant)"}),
            "headers": {"Content-Type": "application/json"},
        }

    # On ne garde que les colonnes connues pour éviter les KeyError.
    cols = [
        "city", "country", "latitude", "longitude", "temperature_c", "humidity_pct",
        "wind_kmh", "condition", "temp_max_c", "temp_min_c", "precipitation_mm",
        "generated_at",
    ]
    params = {c: report.get(c) for c in cols}

    try:
        conn = _connect()
        with conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(CREATE_SQL)
            cur.execute(INSERT_SQL, params)
            row = cur.fetchone()
        conn.close()
    except psycopg2.Error as exc:
        return {
            "statusCode": 500,
            "body": json.dumps({"error": "db error", "detail": str(exc)}),
            "headers": {"Content-Type": "application/json"},
        }

    return {
        "statusCode": 201,
        "body": json.dumps(
            {"saved": True, "id": row["id"], "stored_at": row["stored_at"].isoformat()}
        ),
        "headers": {"Content-Type": "application/json"},
    }
