#!/usr/bin/env bash
# ============================================================================
#  Installe l'outillage (arkade, faas-cli) puis OpenFaaS Community Edition
#  sur le cluster Kubernetes courant (testé sur kind / Docker Desktop).
#
#  Particularité kind : on règle imagePullPolicy=IfNotPresent pour que les
#  images construites localement et importées dans containerd soient utilisées
#  sans tentative de pull vers un registre distant.
# ============================================================================
set -euo pipefail

export PATH="$PATH:$HOME/.arkade/bin"

echo "==> 1/4 arkade"
if ! command -v arkade >/dev/null 2>&1; then
  curl -sLS https://get.arkade.dev | sh || {
    echo "Installer arkade manuellement : https://github.com/alexellis/arkade"; exit 1; }
fi

echo "==> 2/4 faas-cli"
if ! command -v faas-cli >/dev/null 2>&1; then
  arkade get faas-cli
fi

echo "==> 3/4 Installation d'OpenFaaS (CE)"
arkade install openfaas \
  --set faasnetes.imagePullPolicy=IfNotPresent

echo "==> 4/4 Attente du déploiement du gateway"
kubectl rollout status -n openfaas deploy/gateway --timeout=240s

cat <<'EOF'

OpenFaaS est installé.

Étapes suivantes :
  1) Ouvrir un port-forward (à laisser tourner dans un terminal séparé) :
       kubectl port-forward -n openfaas svc/gateway 8080:8080

  2) Récupérer le mot de passe admin et se connecter :
       PASSWORD=$(kubectl get secret -n openfaas basic-auth \
         -o jsonpath="{.data.basic-auth-password}" | base64 --decode)
       echo "$PASSWORD" | faas-cli login --username admin \
         --password-stdin --gateway http://127.0.0.1:8080

  3) Déployer l'application :
       ./scripts/deploy-all.sh
EOF
