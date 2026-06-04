"""weather-enrich — Enrichissement météo du workflow MétéoReport.

Responsabilité :
  1. Recevoir une localisation (latitude / longitude / ville / pays).
  2. Appeler l'API EXTERNE de prévisions Open-Meteo pour récupérer la météo
     courante et les prévisions du jour.
  3. En cas d'indisponibilité d'Open-Meteo (panne, 5xx, timeout), basculer
     automatiquement sur l'API de secours MET Norway (résilience / fallback).
  4. Construire un rapport structuré.
  5. Transmettre ce rapport à la fonction `store-report` (HTTP REST via gateway)
     pour persistance en base de données.
"""
import json
import os
from datetime import datetime, timezone

import requests

FORECAST_URL = os.getenv("FORECAST_URL", "https://api.open-meteo.com/v1/forecast")
# API de secours : MET Norway (gratuite, sans clé, exige un User-Agent identifiant).
FALLBACK_URL = os.getenv(
    "FALLBACK_URL", "https://api.met.no/weatherapi/locationforecast/2.0/compact"
)
# MET Norway exige un User-Agent identifiant (app + contact) ; les UA génériques
# ou de type "example.com" sont rejetés en 403.
FALLBACK_UA = os.getenv("FALLBACK_UA", "MeteoReportTP/1.0 leo.meynier03@gmail.com")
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

# Symboles MET Norway -> code WMO le plus proche (pour réutiliser le libellé ci-dessus).
METNO_SYMBOL_TO_WMO = {
    "clearsky": 0, "fair": 1, "partlycloudy": 2, "cloudy": 3, "fog": 45,
    "lightrain": 61, "rain": 63, "heavyrain": 65, "lightrainshowers": 80,
    "rainshowers": 81, "heavyrainshowers": 82, "lightsnow": 71, "snow": 73,
    "heavysnow": 75, "sleet": 71, "thunderstorm": 95,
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


def _fetch_openmeteo(lat, lon, tz):
    """Source principale — Open-Meteo. Renvoie le JSON brut Open-Meteo."""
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


def _symbol_to_wmo(symbol):
    """Convertit un symbol_code MET Norway (ex. 'partlycloudy_day') en code WMO."""
    if not symbol:
        return None
    base = symbol.split("_", 1)[0]
    return METNO_SYMBOL_TO_WMO.get(base)


def _fetch_metno(lat, lon):
    """Source de secours — MET Norway. Normalisé au format Open-Meteo."""
    resp = requests.get(
        FALLBACK_URL,
        params={"lat": lat, "lon": lon},
        headers={"User-Agent": FALLBACK_UA},
        timeout=HTTP_TIMEOUT,
    )
    resp.raise_for_status()
    series = resp.json().get("properties", {}).get("timeseries", [])
    if not series:
        raise requests.RequestException("met.no: timeseries vide")

    now = series[0]["data"]
    inst = now.get("instant", {}).get("details", {})
    nxt = now.get("next_1_hours") or now.get("next_6_hours") or {}
    symbol = nxt.get("summary", {}).get("symbol_code")

    # Max / min / précipitations sur les prochaines 24 h.
    window = series[:24]
    temps = [
        s["data"]["instant"]["details"].get("air_temperature")
        for s in window
        if s["data"]["instant"]["details"].get("air_temperature") is not None
    ]
    precip = sum(
        ((s["data"].get("next_1_hours") or {}).get("details") or {}).get(
            "precipitation_amount", 0
        )
        or 0
        for s in window
    )
    wind_ms = inst.get("wind_speed")
    return {
        "current": {
            "temperature_2m": inst.get("air_temperature"),
            "relative_humidity_2m": inst.get("relative_humidity"),
            # MET Norway renvoie le vent en m/s : conversion en km/h.
            "wind_speed_10m": round(wind_ms * 3.6, 1) if wind_ms is not None else None,
            "weather_code": _symbol_to_wmo(symbol),
        },
        "daily": {
            "temperature_2m_max": [max(temps)] if temps else [None],
            "temperature_2m_min": [min(temps)] if temps else [None],
            "precipitation_sum": [round(precip, 1)],
        },
    }


def _fetch_weather(lat, lon, tz):
    """Tente Open-Meteo, bascule sur MET Norway en cas d'échec.

    Renvoie (données_au_format_open_meteo, source).
    """
    try:
        return _fetch_openmeteo(lat, lon, tz), "open-meteo"
    except requests.RequestException as exc:
        print(
            f"[weather-enrich] Open-Meteo indisponible ({exc}); "
            f"bascule sur le fallback MET Norway",
            flush=True,
        )
        return _fetch_metno(lat, lon), "met.no (fallback)"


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
        wx, source = _fetch_weather(lat, lon, loc.get("timezone"))
    except requests.RequestException as exc:
        # Les deux sources ont échoué.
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
            "body": json.dumps({"step": "weather-enrich", "source": source, "report": report}),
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
                {"report": report, "source": source, "stored": False, "detail": str(exc)}
            ),
            "headers": {"Content-Type": "application/json"},
        }

    return {
        "statusCode": 200,
        "body": json.dumps(
            {"report": report, "source": source, "stored": True, "record": stored}
        ),
        "headers": {"Content-Type": "application/json"},
    }
