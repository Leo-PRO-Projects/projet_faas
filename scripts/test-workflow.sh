#!/usr/bin/env bash
# ============================================================================
#  Tests reproductibles du workflow MétéoReport (curl).
#  Prérequis : port-forward actif (gateway sur $GATEWAY).
#  Usage : ./scripts/test-workflow.sh [ville]
# ============================================================================
set -euo pipefail

GATEWAY="${GATEWAY:-http://127.0.0.1:8080}"
CITY="${1:-Paris}"

hr() { printf '\n────────────────────────────────────────\n'; }

hr; echo "TEST 1 — Workflow complet via fetch-city (ville = $CITY)"
curl -s -X POST "$GATEWAY/function/fetch-city" \
  -H 'Content-Type: application/json' \
  -d "{\"city\": \"$CITY\"}" | tee /tmp/mr_workflow.json
echo

hr; echo "TEST 2 — fetch-city isolé (?city= en query)"
curl -s "$GATEWAY/function/fetch-city?city=$CITY"
echo

hr; echo "TEST 3 — weather-enrich isolé (coordonnées de Lyon)"
curl -s -X POST "$GATEWAY/function/weather-enrich" \
  -H 'Content-Type: application/json' \
  -d '{"city":"Lyon","country":"France","latitude":45.75,"longitude":4.85,"timezone":"Europe/Paris"}'
echo

hr; echo "TEST 4 — list-reports (lecture en base)"
curl -s "$GATEWAY/function/list-reports?limit=5"
echo

hr; echo "TEST 5 — Invocation ASYNCHRONE (NATS) du workflow"
curl -s -i -X POST "$GATEWAY/async-function/fetch-city" \
  -H 'Content-Type: application/json' \
  -d "{\"city\": \"Marseille\"}" | head -n 1
echo

hr; echo "TEST 6 — Cas d'erreur : ville manquante (attendu 400)"
curl -s -o /dev/null -w "HTTP %{http_code}\n" -X POST "$GATEWAY/function/fetch-city" \
  -H 'Content-Type: application/json' -d '{}'

hr; echo "Tests terminés."
