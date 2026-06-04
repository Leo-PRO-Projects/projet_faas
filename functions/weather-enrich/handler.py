"""weather-enrich — Enrichissement météo du workflow MétéoReport.

Responsabilité :
  1. Recevoir une localisation (latitude / longitude / ville / pays).
  2. Appeler l'API EXTERNE de prévisions Open-Meteo pour récupérer la météo
     courante et les prévisions du jour.
  3. Construire un rapport structuré.
  4. Transmettre ce rapport à la fonction `store-report` (HTTP REST via gateway)
     pour persistance en base de données.
"""
import json
import os
from datetime import datetime, timezone

import requests

FORECAST_URL = os.getenv("FORECAST_URL", "https://api.open-meteo.com/v1/forecast")
GATEWAY_URL = os.getenv("GATEWAY_URL", "http://gateway.openfaas:8080")
ORCHESTRATE = os.getenv("ORCHESTRATE", "true").lower() == "true"
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "10"))

# Codes WMO -> description lisible (sous-ensemble courant).
WMO = {
    0: "Ciel dégagé", 1: "Plutôt dégagé", 2: "Partiellement nuageux", 3: "Couvert",
    45: "Brouillard", 48: "Brouillard givrant", 51: "Bruine légère", 53: "Bruine",
    55: "Bruine dense", 61: "Pluie faible", 63: "Pluie", 65: "Pluie forte",
    71: "Neige faible", 73: "Neige", 75: "Neige forte", 80: "Averses",
    81: "Averses modérées", 82: "Averses violentes", 95: "Orage", 96: "Orage + grêle",
}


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


def _fetch_weather(lat, lon, tz):
    resp = requests.get(
        FORECAST_URL,
        params={
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
            "timezone": tz or "auto",
            "forecast_days": 1,
        },
        timeout=HTTP_TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()


def handle(event, context):
    loc = _load_json(event)
    lat, lon = loc.get("latitude"), loc.get("longitude")
    if lat is None or lon is None:
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "latitude/longitude requis"}),
            "headers": {"Content-Type": "application/json"},
        }

    try:
        wx = _fetch_weather(lat, lon, loc.get("timezone"))
    except requests.RequestException as exc:
        return {
            "statusCode": 502,
            "body": json.dumps({"error": "forecast upstream failed", "detail": str(exc)}),
            "headers": {"Content-Type": "application/json"},
        }

    cur = wx.get("current", {})
    daily = wx.get("daily", {})
    code = cur.get("weather_code")
    report = {
        "city": loc.get("city"),
        "country": loc.get("country"),
        "latitude": lat,
        "longitude": lon,
        "temperature_c": cur.get("temperature_2m"),
        "humidity_pct": cur.get("relative_humidity_2m"),
        "wind_kmh": cur.get("wind_speed_10m"),
        "weather_code": code,
        "condition": WMO.get(code, "Inconnu"),
        "temp_max_c": (daily.get("temperature_2m_max") or [None])[0],
        "temp_min_c": (daily.get("temperature_2m_min") or [None])[0],
        "precipitation_mm": (daily.get("precipitation_sum") or [None])[0],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    if not ORCHESTRATE:
        return {
            "statusCode": 200,
            "body": json.dumps({"step": "weather-enrich", "report": report}),
            "headers": {"Content-Type": "application/json"},
        }

    # Communication inter-fonctions : persistance via store-report.
    try:
        saved = requests.post(
            f"{GATEWAY_URL}/function/store-report",
            json=report,
            timeout=HTTP_TIMEOUT,
        )
        saved.raise_for_status()
        stored = saved.json()
    except requests.RequestException as exc:
        # On renvoie quand même le rapport, en signalant l'échec de stockage.
        return {
            "statusCode": 207,
            "body": json.dumps(
                {"report": report, "stored": False, "detail": str(exc)}
            ),
            "headers": {"Content-Type": "application/json"},
        }

    return {
        "statusCode": 200,
        "body": json.dumps({"report": report, "stored": True, "record": stored}),
        "headers": {"Content-Type": "application/json"},
    }
