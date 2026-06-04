"""fetch-city — Point d'entrée du workflow MétéoReport.

Responsabilité :
  1. Recevoir un nom de ville en entrée (JSON {"city": "Paris"}).
  2. Appeler une API EXTERNE de géocodage (Open-Meteo Geocoding) pour
     résoudre les coordonnées (latitude / longitude / pays).
  3. Orchestrer la suite du workflow en invoquant la fonction `weather-enrich`
     via le gateway OpenFaaS (communication inter-fonctions en HTTP REST).

Cette fonction joue le rôle d'orchestrateur synchrone du workflow.
"""
import json
import os

import requests

# --- Configuration via variables d'environnement (12-factor) ---------------
GEOCODING_URL = os.getenv(
    "GEOCODING_URL", "https://geocoding-api.open-meteo.com/v1/search"
)
GATEWAY_URL = os.getenv("GATEWAY_URL", "http://gateway.openfaas:8080")
# Permet de tester la fonction isolément sans déclencher la chaîne.
ORCHESTRATE = os.getenv("ORCHESTRATE", "true").lower() == "true"
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "10"))


def _parse_input(event):
    """Extrait le nom de ville depuis le corps JSON ou le paramètre ?city=."""
    city = None
    body = getattr(event, "body", None)
    if body:
        if isinstance(body, (bytes, bytearray)):
            body = body.decode("utf-8")
        try:
            payload = json.loads(body)
            city = payload.get("city")
        except (ValueError, TypeError):
            # corps non-JSON : on le considère comme la ville brute
            city = body.strip() or None
    if not city:
        # fallback sur la query string ?city=Paris
        query = getattr(event, "query", {}) or {}
        city = query.get("city")
    return city


def _geocode(city):
    """Appelle l'API externe de géocodage et retourne le premier résultat."""
    resp = requests.get(
        GEOCODING_URL,
        params={"name": city, "count": 1, "language": "fr", "format": "json"},
        timeout=HTTP_TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json()
    results = data.get("results") or []
    if not results:
        return None
    top = results[0]
    return {
        "city": top.get("name"),
        "country": top.get("country"),
        "latitude": top.get("latitude"),
        "longitude": top.get("longitude"),
        "timezone": top.get("timezone", "auto"),
    }


def handle(event, context):
    city = _parse_input(event)
    if not city:
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "champ 'city' manquant"}),
            "headers": {"Content-Type": "application/json"},
        }

    try:
        location = _geocode(city)
    except requests.RequestException as exc:
        return {
            "statusCode": 502,
            "body": json.dumps({"error": "geocoding upstream failed", "detail": str(exc)}),
            "headers": {"Content-Type": "application/json"},
        }

    if location is None:
        return {
            "statusCode": 404,
            "body": json.dumps({"error": f"ville introuvable: {city}"}),
            "headers": {"Content-Type": "application/json"},
        }

    # Sans orchestration : on renvoie juste la localisation (mode test unitaire).
    if not ORCHESTRATE:
        return {
            "statusCode": 200,
            "body": json.dumps({"step": "fetch-city", "location": location}),
            "headers": {"Content-Type": "application/json"},
        }

    # Communication inter-fonctions : appel HTTP REST de weather-enrich.
    try:
        nxt = requests.post(
            f"{GATEWAY_URL}/function/weather-enrich",
            json=location,
            timeout=HTTP_TIMEOUT + 10,
        )
        nxt.raise_for_status()
        downstream = nxt.json()
    except requests.RequestException as exc:
        return {
            "statusCode": 502,
            "body": json.dumps(
                {"error": "weather-enrich call failed", "detail": str(exc), "location": location}
            ),
            "headers": {"Content-Type": "application/json"},
        }

    return {
        "statusCode": 200,
        "body": json.dumps({"workflow": "meteo-report", "result": downstream}),
        "headers": {"Content-Type": "application/json"},
    }
