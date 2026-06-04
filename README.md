# MétéoReport — Application serverless OpenFaaS

> TP noté OpenFaaS — workflow serverless en ≥ 3 fonctions interconnectées, avec
> API externe, base de données, secrets, monitoring Prometheus et auto-scaling.

## 1. Objectif

Une startup veut lancer rapidement un MVP en architecture **serverless**.
**MétéoReport** génère et archive des rapports météo : à partir d'un simple nom
de ville, l'application résout les coordonnées, récupère la météo, construit un
rapport structuré et le persiste en base — le tout via des fonctions OpenFaaS
autonomes orchestrées en HTTP.

## 2. Architecture & workflow

```
   Navigateur ──► ┌──────────┐  (page HTML servie par le gateway, même origine)
                  │  web-ui  │  bonus : interface web serverless
                  └────┬─────┘
                       │ fetch()  /function/fetch-city · /function/list-reports
                       │          · /function/pdf-generate ──► PDF téléchargé
        POST {"city":"Paris"}
                │
                ▼
        ┌───────────────┐   API externe : Open-Meteo Geocoding
        │  fetch-city   │──────────────► (lat/lon, pays)
        └───────┬───────┘
                │ HTTP REST (gateway interne)
                ▼
        ┌───────────────┐   API externe : Open-Meteo Forecast
        │ weather-enrich│──────────────► (température, vent, condition…)
        └───────┬───────┘
                │ HTTP REST (gateway interne)
                ▼
        ┌───────────────┐        ┌──────────────┐
        │ store-report  │───────►│  PostgreSQL  │  ConfigMap (DB/USER) + Secret (password)
        └───────────────┘ INSERT └──────┬───────┘
                                        │ SELECT
        ┌───────────────┐               │
        │ list-reports  │◄──────────────┘   (lecture / bonus)
        └───────────────┘
```

| Fonction | Rôle | Spécificité couverte |
|----------|------|----------------------|
| **fetch-city** | Point d'entrée, géocode la ville, orchestre la suite | API externe + orchestration HTTP |
| **weather-enrich** | Récupère et structure la météo | API externe + appel inter-fonctions |
| **store-report** | Insère le rapport en base | Base de données + **secret** |
| **list-reports** | Liste les derniers rapports (bonus) | Base de données (lecture) |
| **pdf-generate** | Génère le rapport en PDF (bonus) | Transformation stateless, PDF en Python pur |
| **web-ui** | Sert l'interface web (bonus) | Front serverless, même origine (pas de CORS) |

**Communication inter-fonctions** : appels HTTP REST via le gateway interne
(`http://gateway.openfaas:8080/function/<nom>`). Un chemin **asynchrone** via le
broker **NATS** intégré est aussi disponible (`/async-function/<nom>`).

## 3. Couverture des contraintes du sujet

| Contrainte | Où / comment |
|-----------|--------------|
| ≥ 3 fonctions autonomes | 6 fonctions (`functions/`) : 4 métier + PDF + UI |
| Communication inter-fonctions HTTP **et** broker | HTTP via gateway + async NATS (`/async-function/`) |
| API externe | Open-Meteo (géocodage + prévisions) dans 2 fonctions |
| Base de données | PostgreSQL (`deploy/postgres.yaml`) via psycopg2 |
| Secrets **et ConfigMap** | Secret OpenFaaS `pg-password` (mot de passe fonctions) ; côté base, **ConfigMap** `postgres-config` (DB/USER non sensibles) + **Secret** `postgres-credentials` (password) ; config fonctions par env dans `stack.yml` |
| Documentation + scripts de test | ce README + `scripts/` (curl, Postman) |
| Monitoring Prometheus | Prometheus intégré OpenFaaS + requêtes PromQL fournies |
| Auto-scaling | labels `com.openfaas.scale.*` dans `stack.yml` + `load-test.sh` |
| Bonus | **rapport PDF** (`pdf-generate`), **interface web** (`web-ui`), async NATS, état persistant (PVC), fonction de lecture |

## 4. Arborescence

```
.
├── functions/
│   ├── fetch-city/      (handler.py, requirements.txt)
│   ├── weather-enrich/
│   ├── store-report/
│   ├── list-reports/
│   ├── pdf-generate/          # génère le rapport PDF (bonus), Python pur
│   └── web-ui/                # interface web (bonus), page HTML inline
├── deploy/
│   └── postgres.yaml          # base + ConfigMap + Secret + PVC + service
├── scripts/
│   ├── install-openfaas.sh    # arkade + faas-cli + OpenFaaS
│   ├── deploy-all.sh          # déploiement complet
│   ├── test-workflow.sh       # tests curl reproductibles
│   ├── load-test.sh           # charge pour l'auto-scaling
│   └── MeteoReport.postman_collection.json
├── stack.yml                  # définition OpenFaaS des 6 fonctions
├── README.md
├── PROJECT.MD                 # compte rendu
└── PROGRESS.MD                # suivi d'avancement
```

## 5. Prérequis

- Docker + un cluster Kubernetes (testé sur **kind** via Docker Desktop).
- `kubectl` configuré sur le bon contexte.
- `arkade` et `faas-cli` (installés par `scripts/install-openfaas.sh`).

## 6. Déploiement

```bash
# 1) Outillage + OpenFaaS
./scripts/install-openfaas.sh

# 2) Port-forward du gateway (terminal séparé, à laisser ouvert)
kubectl port-forward -n openfaas svc/gateway 8080:8080

# 3) Connexion faas-cli
PASSWORD=$(kubectl get secret -n openfaas basic-auth \
  -o jsonpath="{.data.basic-auth-password}" | base64 --decode)
echo "$PASSWORD" | faas-cli login --username admin \
  --password-stdin --gateway http://127.0.0.1:8080

# 4) Déploiement complet (Postgres + secret + build + import images + deploy)
./scripts/deploy-all.sh

# 5) Vérification
faas-cli list --gateway http://127.0.0.1:8080
kubectl get pods -n openfaas-fn
```

> **Note kind / Community Edition / Windows** (vécu lors du déploiement réel) :
> - OpenFaaS **CE refuse les images non publiques** (`the Community Edition
>   license agreement only allows public images`). Les images locales importées
>   dans containerd sont donc rejetées au déploiement.
> - **Solution retenue** : publier les images sur **ttl.sh** (registre public
>   anonyme et éphémère) puis déployer `stack.ttlsh.yml`.
> - `faas-cli build` est **cassé sous Windows** (il lit le chemin du template
>   `c:\...` comme une URL). On contourne avec `scripts/build-images.ps1`
>   (docker build manuel à partir du template + push ttl.sh).
>
> **Build + déploiement réellement utilisés :**
> ```powershell
> faas-cli template store pull python3-http
> ./scripts/build-images.ps1            # build + push ttl.sh + génère stack.ttlsh.yml
> faas-cli deploy -f stack.ttlsh.yml --gateway http://127.0.0.1:8080
> ```
> Sous Linux/macOS avec un registre classique : `faas-cli up -f stack.yml`
> (build + push + deploy) après avoir préfixé les `image:` par votre registre.

## 7. Tests

```bash
# Suite de tests curl (workflow complet, fonctions isolées, async, erreurs)
./scripts/test-workflow.sh Paris

# Exemple manuel
curl -s -X POST http://127.0.0.1:8080/function/fetch-city \
  -H 'Content-Type: application/json' -d '{"city":"Toulouse"}' | jq

# Lecture des rapports stockés
curl -s 'http://127.0.0.1:8080/function/list-reports?limit=5' | jq
```

Collection **Postman** : importer `scripts/MeteoReport.postman_collection.json`
(variable `gateway` = `http://127.0.0.1:8080`).

### Interface web (bonus)

Une page web pilote le workflow depuis un navigateur. Elle est **servie par une
fonction OpenFaaS** (`web-ui`) — donc par le gateway lui-même, en **même origine**
que les autres fonctions, ce qui évite toute configuration CORS. Même le front est
ainsi *serverless*.

```
http://127.0.0.1:8080/function/web-ui
```

Saisir une ville → la carte météo s'affiche (température, vent, min/max, condition)
et le tableau des derniers rapports archivés se met à jour. Sous le capot, la page
appelle `POST /function/fetch-city` puis `GET /function/list-reports` en `fetch()`.

Le bouton **« 📄 Télécharger le PDF »** appelle `POST /function/pdf-generate` avec le
rapport courant et déclenche le téléchargement du document.

### Rapport PDF (bonus)

La fonction `pdf-generate` produit un PDF d'une page à partir d'un rapport JSON. Le
PDF est **généré en Python pur** (aucune dépendance → build fiable sur l'image Alpine)
et renvoyé **encodé en base64 dans du JSON** (le template `python3-http` ne supporte
pas proprement les corps binaires). En CLI :

```bash
curl -s -X POST http://127.0.0.1:8080/function/pdf-generate \
  -H 'Content-Type: application/json' \
  -d '{"city":"Paris","country":"France","temperature_c":21.3,"condition":"Couvert","generated_at":"2026-06-02T10:00:00+00:00"}' \
  | jq -r .pdf_base64 | base64 -d > rapport.pdf
```

Exemple de réponse du workflow complet :

```json
{
  "workflow": "meteo-report",
  "result": {
    "report": {
      "city": "Paris", "country": "France",
      "temperature_c": 21.3, "humidity_pct": 55, "wind_kmh": 12.4,
      "condition": "Partiellement nuageux", "temp_max_c": 24.1, "temp_min_c": 14.2,
      "generated_at": "2026-06-01T12:00:00+00:00"
    },
    "stored": true,
    "record": { "saved": true, "id": 1, "stored_at": "2026-06-01T12:00:01+00:00" }
  }
}
```

## 8. Monitoring Prometheus

OpenFaaS déploie Prometheus dans le namespace `openfaas`. Le gateway expose
automatiquement des métriques par fonction.

```bash
# Accès à Prometheus
kubectl port-forward -n openfaas svc/prometheus 9090:9090
# puis http://127.0.0.1:9090
```

Requêtes PromQL utiles :

```promql
# Nombre d'invocations par fonction
gateway_function_invocation_total

# Débit (req/s) sur 1 min
rate(gateway_function_invocation_total[1m])

# Replicas courants (suivi de l'auto-scaling)
gateway_service_count

# Latence moyenne d'exécution
rate(gateway_functions_seconds_sum[1m])
  / rate(gateway_functions_seconds_count[1m])
```

## 9. Auto-scaling

Configuré par labels dans `stack.yml` (OpenFaaS CE — scaling basé sur le débit) :

```yaml
labels:
  com.openfaas.scale.min: "1"
  com.openfaas.scale.max: "5"
  com.openfaas.scale.factor: "20"
```

Démonstration :

```bash
# Générer de la charge
./scripts/load-test.sh 2000 25

# Observer la montée en replicas
watch -n1 'kubectl get deploy/weather-enrich -n openfaas-fn'
```

Le gateway émet une alerte de débit élevé qui déclenche l'augmentation du nombre
de replicas (jusqu'à `scale.max`), puis le retour à `scale.min` après la charge.

## 10. Sécurité / configuration

- **Aucun secret en clair** dans le code ou les images.
- Le mot de passe PostgreSQL est monté côté fonctions comme **secret OpenFaaS** dans
  `/var/openfaas/secrets/pg-password` et lu à l'exécution.
- **Séparation secret / ConfigMap côté base de données** (`deploy/postgres.yaml`) :
  - **ConfigMap** `postgres-config` → données **non sensibles** (`POSTGRES_DB`,
    `POSTGRES_USER`) ;
  - **Secret** `postgres-credentials` → donnée **sensible** (`POSTGRES_PASSWORD`).
  Le Deployment Postgres les consomme via `envFrom` (`configMapRef` + `secretRef`).
- Les paramètres non sensibles côté fonctions (hôtes, URLs d'API, timeouts) sont passés
  par **variables d'environnement** (`stack.yml`) — mécanisme de configuration natif
  d'OpenFaaS (modèle 12-factor).

> Note : OpenFaaS CE ne référence pas de `ConfigMap` directement dans `stack.yml`
> (la config des fonctions passe par le bloc `environment:`). La séparation
> Secret/ConfigMap est donc démontrée sur le Deployment PostgreSQL, où c'est
> l'idiome Kubernetes standard et robuste aux redéploiements.

## 11. Nettoyage

```bash
faas-cli remove -f stack.yml --gateway http://127.0.0.1:8080
kubectl delete -f deploy/postgres.yaml
arkade uninstall openfaas   # ou: helm uninstall openfaas -n openfaas
```
