#!/usr/bin/env bash
# ============================================================================
#  Génère de la charge sur weather-enrich pour déclencher l'AUTO-SCALING.
#  OpenFaaS CE scale en fonction du débit de requêtes (alerte gateway).
#  Observer en parallèle :
#     watch -n1 'kubectl get deploy/weather-enrich -n openfaas-fn'
#  ou : watch -n1 'faas-cli list --gateway http://127.0.0.1:8080'
#
#  Usage : ./scripts/load-test.sh [requetes] [concurrence]
# ============================================================================
set -euo pipefail

GATEWAY="${GATEWAY:-http://127.0.0.1:8080}"
TOTAL="${1:-2000}"
CONCURRENCY="${2:-25}"
PAYLOAD='{"city":"Lyon","country":"France","latitude":45.75,"longitude":4.85,"timezone":"Europe/Paris"}'

echo "Charge : $TOTAL requêtes, concurrence $CONCURRENCY -> $GATEWAY/function/weather-enrich"

if command -v hey >/dev/null 2>&1; then
  hey -n "$TOTAL" -c "$CONCURRENCY" -m POST \
    -H 'Content-Type: application/json' -d "$PAYLOAD" \
    "$GATEWAY/function/weather-enrich"
else
  echo "(hey non installé — repli sur boucle curl en arrière-plan)"
  i=0
  while [ "$i" -lt "$TOTAL" ]; do
    for _ in $(seq 1 "$CONCURRENCY"); do
      curl -s -o /dev/null -X POST "$GATEWAY/function/weather-enrich" \
        -H 'Content-Type: application/json' -d "$PAYLOAD" &
    done
    wait
    i=$((i + CONCURRENCY))
    printf '\r  %d/%d requêtes' "$i" "$TOTAL"
  done
  echo
fi

echo "Charge terminée. Vérifier le nombre de replicas :"
echo "  kubectl get deploy/weather-enrich -n openfaas-fn"
