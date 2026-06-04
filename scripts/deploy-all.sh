#!/usr/bin/env bash
# ============================================================================
#  Déploie l'application MétéoReport de bout en bout :
#    - PostgreSQL (+ secret)                       dans le namespace openfaas-fn
#    - secret OpenFaaS `pg-password`
#    - build des 6 fonctions (4 métier + PDF + interface web)
#    - import des images dans les nœuds kind (containerd, sans registre distant)
#    - déploiement des fonctions
#
#  Prérequis : OpenFaaS installé, port-forward actif et `faas-cli login` effectué.
#  Variables :
#    PG_PASSWORD   mot de passe Postgres (défaut: valeur de dev du manifest)
#    KIND_NODES    liste des conteneurs nœuds (défaut: nœuds Docker Desktop)
#    GATEWAY       URL du gateway (défaut: http://127.0.0.1:8080)
# ============================================================================
set -euo pipefail

export PATH="$PATH:$HOME/.arkade/bin"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PG_PASSWORD="${PG_PASSWORD:-meteo_dev_password_change_me}"
KIND_NODES="${KIND_NODES:-desktop-control-plane desktop-worker desktop-worker2}"
GATEWAY="${GATEWAY:-http://127.0.0.1:8080}"
IMAGES="meteo-fetch-city meteo-weather-enrich meteo-store-report meteo-list-reports meteo-pdf-generate meteo-web-ui"

echo "==> 1/6 Déploiement de PostgreSQL"
kubectl apply -f deploy/postgres.yaml
kubectl rollout status -n openfaas-fn deploy/postgres --timeout=240s

echo "==> 2/6 Création du secret OpenFaaS pg-password"
faas-cli secret create pg-password --from-literal="$PG_PASSWORD" --gateway "$GATEWAY" \
  || echo "   (le secret existe déjà, on continue)"

echo "==> 3/6 Récupération du template python3-http"
faas-cli template store pull python3-http || true

echo "==> 4/6 Build des fonctions"
faas-cli build -f stack.yml

echo "==> 5/6 Import des images dans les nœuds kind"
for img in $IMAGES; do
  tar="/tmp/${img}.tar"
  docker save "${img}:latest" -o "$tar"
  for node in $KIND_NODES; do
    docker cp "$tar" "${node}:/tmp/${img}.tar"
    docker exec "$node" ctr -n k8s.io images import "/tmp/${img}.tar"
  done
  rm -f "$tar"
done

echo "==> 6/6 Déploiement des fonctions"
faas-cli deploy -f stack.yml --gateway "$GATEWAY"

echo
echo "Terminé. Vérifier l'état :"
echo "  faas-cli list --gateway $GATEWAY"
echo "  kubectl get pods -n openfaas-fn"
