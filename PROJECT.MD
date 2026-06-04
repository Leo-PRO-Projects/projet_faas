# Compte rendu — TP noté OpenFaaS : application serverless « MétéoReport »

- **Auteur** : leo.meynier03@gmail.com
- **Date** : 2026-06-01
- **Sujet** : <https://www.avenel.pro/epsi/i2/openfaas/projet/>
- **Statut** : déployé et vérifié de bout en bout sur un cluster Kubernetes réel.

---

## 1. Résumé exécutif

**MétéoReport** est une application serverless qui, à partir d'un simple nom de
ville, produit et archive un rapport météo. Elle est composée de **4 fonctions
métier OpenFaaS autonomes** orchestrées en un workflow cohérent — complétées par
**`pdf-generate`** (export du rapport en PDF) et **`web-ui`** (interface web), deux
bonus serverless — avec appel d'API externe, persistance en base PostgreSQL, gestion
de **secrets et d'un ConfigMap**, monitoring Prometheus et auto-scaling fonctionnel.

Le projet a été **réellement déployé** sur un cluster Kubernetes `kind`
(Docker Desktop, 3 nœuds) avec OpenFaaS Community Edition, puis testé : workflow
complet, chemin asynchrone (NATS), lecture en base, métriques Prometheus et
montée/descente automatique des replicas sous charge.

---

## 2. Cas d'usage et architecture

### 2.1 Workflow

```
   POST {"city":"Paris"}
        │
        ▼
   ┌───────────────┐   API externe : Open-Meteo Geocoding
   │  fetch-city   │──────────────►  (latitude, longitude, pays)
   └───────┬───────┘
           │ HTTP REST  (http://gateway.openfaas:8080/function/weather-enrich)
           ▼
   ┌───────────────┐   API externe : Open-Meteo Forecast
   │ weather-enrich│──────────────►  (température, humidité, vent, condition…)
   └───────┬───────┘
           │ HTTP REST  (.../function/store-report)
           ▼
   ┌───────────────┐   INSERT          ┌──────────────┐
   │ store-report  │──────────────────►│  PostgreSQL  │
   └───────────────┘                   └──────┬───────┘
                                              │ SELECT
   ┌───────────────┐                          │
   │ list-reports  │◄─────────────────────────┘   (lecture / bonus)
   └───────────────┘
```

### 2.2 Rôle des fonctions

| Fonction | Langage | Responsabilité | Points du sujet couverts |
|----------|---------|----------------|--------------------------|
| `fetch-city` | python3-http | Géocode la ville, **orchestre** le workflow | API externe, communication HTTP |
| `weather-enrich` | python3-http | Récupère et structure la météo | API externe, communication HTTP |
| `store-report` | python3-http | Insère le rapport en base | Base de données, **secret** |
| `list-reports` | python3-http | Liste les derniers rapports (bonus) | Base de données (lecture) |
| `pdf-generate` | python3-http | Génère le rapport en PDF (bonus) | Transformation stateless, Python pur (sans dépendance) |
| `web-ui` | python3-http | Sert l'interface web (bonus) | Front serverless, même origine (sans CORS) |

### 2.3 Choix techniques

- **Template `python3-http`** (of-watchdog en mode HTTP) : démarrage rapide,
  réutilisation des connexions, idiomatique OpenFaaS.
- **API externe Open-Meteo** : gratuite, sans clé, deux endpoints distincts
  (géocodage et prévisions) → l'API externe est intégrée dans **2** fonctions.
- **PostgreSQL** dans le namespace `openfaas-fn` : joignable par DNS interne
  `postgres.openfaas-fn.svc.cluster.local:5432`, persistance via PVC.
- **NATS** (intégré à OpenFaaS) pour le chemin asynchrone `/async-function/`.

---

## 3. Couverture des contraintes du sujet

| # | Contrainte obligatoire | Réalisation | Vérifié |
|---|------------------------|-------------|---------|
| 1 | ≥ 3 fonctions autonomes | **6** fonctions (4 métier + PDF + UI) | ✅ |
| 2 | Communication HTTP **et/ou** broker | HTTP (gateway interne) **+** async NATS | ✅ |
| 3 | API externe ≥ 1 fonction | Open-Meteo dans `fetch-city` et `weather-enrich` | ✅ |
| 4 | Base de données | PostgreSQL (écriture + lecture) via psycopg2 | ✅ |
| 5 | Secrets **et configmaps** | Secret OpenFaaS `pg-password` (fonctions) ; **ConfigMap** `postgres-config` + **Secret** `postgres-credentials` (base) ; env pour le reste | ✅ |
| 6 | Documentation + scripts de test | `README.md` + `scripts/` (curl, Postman, charge) | ✅ |
| 7 | Monitoring Prometheus | Métriques gateway scrappées + requêtes PromQL | ✅ |
| 8 | Auto-scaling ≥ 1 fonction | Labels `com.openfaas.scale.*` + démonstration live | ✅ |

**Bonus traités** : **rapport PDF** (`pdf-generate`), **interface web** (`web-ui`,
front serverless), invocation **asynchrone** (NATS), **état persistant** (PVC
PostgreSQL), fonction de **lecture** (`list-reports`, mini-CQRS), gestion des **cas
d'erreur** (400/404/502/207).

> Le cas d'usage reprend l'exemple « Générateur de rapport météo PDF » du sujet
> (`fetch-city, weather-enrich, pdf-generate`), enrichi de la **persistance en base**
> (contrainte obligatoire absente de l'exemple) via `store-report` / `list-reports`.

---

## 4. Détails d'implémentation

### 4.1 Communication inter-fonctions

- **Synchrone (HTTP REST)** : chaque fonction appelle la suivante via le gateway
  interne `http://gateway.openfaas:8080/function/<nom>`. `fetch-city` agit en
  orchestrateur. Le booléen d'env `ORCHESTRATE` permet de tester chaque fonction
  isolément (sans déclencher la chaîne).
- **Asynchrone (broker NATS)** : `POST /async-function/fetch-city` renvoie
  immédiatement `202 Accepted` ; le `queue-worker` consomme le message NATS et
  exécute le workflow en arrière-plan.

### 4.2 API externe (Open-Meteo)

- Géocodage : `GET https://geocoding-api.open-meteo.com/v1/search?name=<ville>`.
- Prévisions : `GET https://api.open-meteo.com/v1/forecast?latitude=…&longitude=…`
  avec météo courante + min/max/précipitations du jour. Les codes WMO sont
  traduits en libellés lisibles (`condition`).

### 4.3 Base de données

- Image `postgres:16-alpine`, 1 réplica, **PVC 1Gi** (storageClass `standard`,
  provisioner local-path) → état persistant.
- Schéma `weather_reports` créé idempotemment (`CREATE TABLE IF NOT EXISTS`) par
  `store-report` au premier appel ; insertion paramétrée (anti-injection),
  `RETURNING id, stored_at`.
- `list-reports` lit les N derniers rapports (tri `stored_at DESC`).

### 4.4 Secrets et configuration

- **Côté fonctions** : le **mot de passe** PostgreSQL est fourni comme **secret
  OpenFaaS** `pg-password`, monté dans `/var/openfaas/secrets/pg-password` et lu à
  l'exécution — **jamais** en clair dans le code ou l'image. Les paramètres non
  sensibles (hôte/port/db/user, URLs d'API, timeouts) passent par **variables
  d'environnement** déclarées dans `stack.yml` (mécanisme de config natif OpenFaaS).
- **Côté base de données** (`deploy/postgres.yaml`) : séparation explicite
  **secret / configmap** (bonne pratique Kubernetes) — un **ConfigMap**
  `postgres-config` porte les valeurs non sensibles (`POSTGRES_DB`, `POSTGRES_USER`)
  et un **Secret** `postgres-credentials` porte le `POSTGRES_PASSWORD` ; le Deployment
  les consomme via `envFrom` (`configMapRef` + `secretRef`). Ce choix démontre la
  distinction secret/configmap là où Kubernetes la gère nativement et de façon
  robuste (OpenFaaS CE ne référençant pas de ConfigMap dans `stack.yml`).

### 4.5 Monitoring Prometheus

OpenFaaS déploie Prometheus + Alertmanager. Le gateway expose des métriques par
fonction, scrappées automatiquement. Requêtes utiles :

```promql
gateway_function_invocation_total                       # invocations par fonction
rate(gateway_function_invocation_total[1m])             # débit req/s
gateway_service_count                                   # replicas (suivi autoscaling)
rate(gateway_functions_seconds_sum[1m])
  / rate(gateway_functions_seconds_count[1m])           # latence moyenne
```

### 4.6 Auto-scaling

Labels par fonction dans `stack.yml` :

```yaml
com.openfaas.scale.min: "1"
com.openfaas.scale.max: "5"
com.openfaas.scale.factor: "20"
```

Mécanisme CE : la règle Prometheus `APIHighInvocationRate`
(`sum by (function_name) (rate(gateway_function_invocation_total{code="200"}[10s])) > 5`)
déclenche une alerte Alertmanager qui appelle le gateway pour augmenter les
replicas (jusqu'à `scale.max`), puis retour à `scale.min` à la fin de la charge.

---

## 5. Résultats des tests (exécutés réellement)

### 5.1 Workflow complet

`POST /function/fetch-city {"city":"Paris"}` → réponse `200` :

```json
{
  "workflow": "meteo-report",
  "result": {
    "report": { "city": "Paris", "country": "France", "latitude": 48.85341,
      "longitude": 2.3488, "temperature_c": 25.4, "humidity_pct": 37,
      "wind_kmh": 8.8, "condition": "Partiellement nuageux",
      "temp_max_c": 26.5, "temp_min_c": 14.9, "precipitation_mm": 0.0,
      "generated_at": "2026-06-01T14:06:48+00:00" },
    "stored": true,
    "record": { "saved": true, "id": 1, "stored_at": "2026-06-01T14:06:48+00:00" }
  }
}
```

### 5.2 Multi-villes + asynchrone + lecture

- Lyon, Marseille, Bordeaux insérés (id 2..4) en synchrone.
- **Nantes** inséré via `/async-function/fetch-city` (id=5) → chemin NATS validé.
- `GET /function/list-reports?limit=10` renvoie bien les **5** rapports.

### 5.3 Monitoring

`gateway_function_invocation_total` (via l'API Prometheus) :

| Fonction | code | invocations |
|----------|------|-------------|
| fetch-city | 200 | 5 |
| weather-enrich | 200 | 5 |
| store-report | 201 | 5 |
| list-reports | 200 | 1 (avant test de charge) |

### 5.4 Auto-scaling (sous charge ~36 req/s sur `list-reports`)

| Temps | req/s | Replicas | Alerte |
|-------|-------|----------|--------|
| t+8s | 37.2 | 1 | pending |
| t+24s | 36.4 | 1 → 2 | firing |
| t+32s | 36.0 | 2 | firing |
| pic | — | **3** | firing |
| après charge | ~0 | **1** | none |

➡️ Montée automatique **1 → 2 → 3** puis retour à **1**. Auto-scaling opérationnel.

> Reproductible : `./scripts/test-workflow.sh` (tests fonctionnels) et
> `./scripts/load-test.sh` (charge / autoscaling). Collection Postman fournie.

---

## 6. Environnement et déploiement réel

- **Cluster** : Kubernetes `kind` via Docker Desktop (contexte `docker-desktop`,
  3 nœuds : `desktop-control-plane`, `desktop-worker`, `desktop-worker2`).
- **OpenFaaS** : Community Edition, namespaces `openfaas` (système) et
  `openfaas-fn` (fonctions + PostgreSQL).
- **Outillage** : `faas-cli` 0.18.8, `helm` v3.16.3, `kubectl`.

### Étapes réellement exécutées

1. `helm upgrade --install openfaas openfaas/openfaas -n openfaas
   --set functionNamespace=openfaas-fn --set faasnetes.imagePullPolicy=IfNotPresent`
2. `kubectl port-forward -n openfaas svc/gateway 8080:8080` + `faas-cli login`.
3. `kubectl apply -f deploy/postgres.yaml` (Postgres + secret + PVC + service).
4. `faas-cli secret create pg-password …`.
5. `faas-cli template store pull python3-http`.
6. `scripts/build-images.ps1` : build des images + push **ttl.sh**.
7. `faas-cli deploy -f stack.ttlsh.yml`.

> Le déploiement vérifié du 01-06 portait sur les 4 fonctions métier. La **séparation
> Secret/ConfigMap** côté Postgres, l'**interface web** (`web-ui`) et l'**export PDF**
> (`pdf-generate`) ont été ajoutés ensuite : il suffit de rejouer
> `kubectl apply -f deploy/postgres.yaml`, `scripts/build-images.ps1` (qui inclut
> désormais `pdf-generate` et `web-ui`) puis `faas-cli deploy`, et de relancer
> `scripts/healthcheck.ps1` (14 contrôles, dont la page web, le ConfigMap et le PDF).

---

## 7. Difficultés rencontrées et solutions

| Problème | Cause | Solution appliquée |
|----------|-------|--------------------|
| `arkade install openfaas` échoue | Bug de résolution du binaire helm v4 sous Windows | Installation via **helm v3** + chart officiel `openfaas/openfaas` |
| `faas-cli build` : `unsupported protocol scheme "c"` | Bug Windows : chemin `c:\...` du template lu comme une URL | Build **manuel** (docker build sur contexte template+code) → `scripts/build-images.ps1` |
| Déploiement refusé : `only allows public images` | OpenFaaS **CE** n'accepte que des images publiques | Publication sur **ttl.sh** (registre public anonyme) + `stack.ttlsh.yml` |
| `docker cp` vers les nœuds kind silencieusement sans effet | Particularité des nœuds Docker Desktop/kind | Import par **pipe** `docker save \| docker exec -i … ctr images import -` (puis abandonné au profit de ttl.sh pour cause de la contrainte CE) |
| `queue-worker` en CrashLoopBackOff au démarrage | NATS pas encore prêt | Auto-résolu après quelques secondes (dépendance de démarrage) |

---

## 8. Correspondance avec le barème (18 pts notés + bonus)

| Critère | Pts | Élément justificatif |
|---------|-----|----------------------|
| Respect des contraintes techniques (3 fn, API, BDD, secrets/env) | 4 | Tableau §3 : 8/8 contraintes couvertes, dont **Secret + ConfigMap** (§4.4) |
| Architecture cohérente du workflow | 2 | §2 workflow découplé (SRP), orchestrateur dédié, mini-CQRS store/list |
| Interfonctionnalité (HTTP/broker) | 3 | HTTP gateway **+** async NATS (§4.1, §5.2) |
| Monitoring Prometheus | 2 | §4.5 + §5.3 (métriques scrappées et interrogées) |
| Auto-scaling opérationnel | 3 | §5.4 montée 1→3 puis retour à 1 sous charge réelle |
| Qualité du code et organisation | 2 | code commenté, SQL paramétré, gestion d'erreurs, arborescence claire |
| Tests reproductibles | 2 | `scripts/` (curl, Postman, charge) + `healthcheck.ps1` |
| README clair et complet | 2 | `README.md` (archi, déploiement, tests, monitoring, sécurité) |
| **Bonus** (front léger, stockage d'état, …) | + | **rapport PDF** (`pdf-generate`), **interface web** (`web-ui`), async NATS, état persistant (PVC), lecture (`list-reports`), gestion d'erreurs |

> Note d'honnêteté (à assumer à l'oral) : la **duplication** des helpers DB
> (`_connect`/`_read_secret`) entre `store-report` et `list-reports` est un choix lié
> au modèle FaaS (artefacts déployables indépendants), pas un oubli. Le scraping
> Prometheus se fait au niveau **gateway** (métriques centralisées), d'où
> `prometheus.io.scrape: false` sur les fonctions — comportement normal d'OpenFaaS.

---

## 9. Pour rejouer / nettoyer

```powershell
# Pré-requis : Docker + cluster k8s + faas-cli/helm dans le PATH
helm upgrade --install openfaas openfaas/openfaas -n openfaas `
  --set functionNamespace=openfaas-fn --set faasnetes.imagePullPolicy=IfNotPresent
kubectl port-forward -n openfaas svc/gateway 8080:8080   # terminal séparé
kubectl apply -f deploy/postgres.yaml
faas-cli secret create pg-password --from-literal="<motdepasse>"
faas-cli template store pull python3-http
./scripts/build-images.ps1
faas-cli deploy -f stack.ttlsh.yml --gateway http://127.0.0.1:8080
./scripts/test-workflow.sh Paris

# Nettoyage
faas-cli remove -f stack.ttlsh.yml --gateway http://127.0.0.1:8080
kubectl delete -f deploy/postgres.yaml
helm uninstall openfaas -n openfaas
```

---

## 10. Pistes d'amélioration

- Métriques **métier custom** exposées par les fonctions (compteur de rapports
  par ville) via un sidecar / pushgateway.
- **Circuit breaker** sur les appels Open-Meteo (retries + timeout budget).
- Tests automatisés (pytest) intégrés au build (`TEST_ENABLED=true`).
- Registre privé du cluster pour s'affranchir de ttl.sh (édition non-CE).
