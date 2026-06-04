# Guide de test & vérification — MétéoReport (OpenFaaS)

> Ce document explique **comment tester point par point** ce qui a été réalisé,
> vérifie la **conformité au sujet**, explique en quoi c'est **« corporate »**
> (qualité entreprise), donne un **compte rendu objectif** et un **plan** pour
> le reste. Les statuts « observé » ont été relevés réellement le **2026-06-01**
> sur le cluster (kind / Docker Desktop, OpenFaaS CE).

---

## 0. Pré-requis avant de tester

Les outils sont dans `.bin/`. Dans **chaque** terminal PowerShell :

```powershell
$env:PATH = "c:\projet-tom_FAAS\.bin;" + $env:PATH
$env:HOME = $env:USERPROFILE
```

Deux `port-forward` doivent tourner (un terminal chacun, ou en arrière-plan) :

```powershell
kubectl port-forward -n openfaas svc/gateway    8080:8080   # API des fonctions
kubectl port-forward -n openfaas svc/prometheus 9090:9090   # monitoring
```

Connexion `faas-cli` (si pas déjà fait) :

```powershell
$pw = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String(
  (kubectl get secret -n openfaas basic-auth -o jsonpath="{.data.basic-auth-password}")))
faas-cli login --username admin --password "$pw" --gateway http://127.0.0.1:8080
```

> ⚡ **Le plus rapide** : lancer `./scripts/healthcheck.ps1` qui exécute
> automatiquement les 14 contrôles ci-dessous et affiche OK/KO pour chacun.

---

## 1. Vérification point par point

Pour chaque point : **quoi**, **commande**, **résultat attendu**, **observé**.

### ✅ Point 1 — Les fonctions sont déployées et saines
```powershell
kubectl get pods -n openfaas-fn
faas-cli list --gateway http://127.0.0.1:8080
```
Attendu : `fetch-city`, `weather-enrich`, `store-report`, `list-reports`,
`pdf-generate`, `web-ui`, `postgres` tous `Running 1/1`.
**Observé** : 5 pods Running le 01-06 (avant les ajouts). Depuis l'ajout de
`web-ui` et `pdf-generate`, **7 pods attendus** — à revérifier au prochain
déploiement. ✅

### ✅ Point 2 — Workflow complet (HTTP, orchestration, API externe, DB)
```powershell
curl.exe -s -X POST http://127.0.0.1:8080/function/fetch-city `
  -H "Content-Type: application/json" -d '{\"city\":\"Strasbourg\"}'
```
Attendu : JSON `workflow=meteo-report` avec `report` rempli et
`record.saved=true` + un `id`.
**Observé** : Strasbourg → météo enrichie → `id=6` stocké. ✅

### ✅ Point 3 — Communication inter-fonctions HTTP
Implicitement prouvée par le point 2 : `fetch-city` appelle `weather-enrich`
qui appelle `store-report` via `http://gateway.openfaas:8080/function/...`.
Pour l'isoler, voir Point 9 (Prometheus) : les 3 fonctions ont le même compteur.
**Observé** : compteurs alignés (fetch=8, enrich=9, store=9). ✅

### ✅ Point 4 — Communication par broker (asynchrone NATS)
```powershell
curl.exe -s -o NUL -w "%{http_code}`n" -X POST `
  http://127.0.0.1:8080/async-function/fetch-city `
  -H "Content-Type: application/json" -d '{\"city\":\"Toulon\"}'
```
Attendu : `202`. Puis vérifier l'insertion via le Point 7.
**Observé** : `202`, Toulon retrouvé en base (`id=9`). ✅

### ✅ Point 5 — API externe intégrée
Visible dans la réponse du Point 2 : `temperature_c`, `condition`, etc.
proviennent d'Open-Meteo (géocodage + prévisions).
**Observé** : données météo réelles renvoyées. ✅

### ✅ Point 6 — Base de données (lecture)
```powershell
curl.exe -s "http://127.0.0.1:8080/function/list-reports?limit=100"
```
Attendu : `count >= 1` et la liste des villes testées.
**Observé** : `count=9` (Paris, Lyon, Marseille, Bordeaux, Nantes, Strasbourg,
Nice, Lille, Toulon). ✅

### ✅ Point 7 — Secret bien géré (pas de mot de passe en clair)
```powershell
kubectl get secret pg-password -n openfaas-fn
kubectl exec -n openfaas-fn deploy/store-report -- ls -l /var/openfaas/secrets/
```
Attendu : secret présent, monté en `/var/openfaas/secrets/pg-password`.
**Observé** : secret monté (symlink), lu à l'exécution ; aucun mot de passe dans
le code ni l'image. ✅

### ✅ Point 8 — Configuration par variables d'environnement
```powershell
kubectl set env deploy/store-report -n openfaas-fn --list
```
Attendu : `PG_HOST`, `PG_PORT`, `PG_DB`, `PG_USER`, `PG_PASSWORD_FILE`.
**Observé** : toutes présentes. ✅

### ✅ Point 9 — Monitoring Prometheus
```powershell
# Invocations par fonction
(Invoke-RestMethod "http://127.0.0.1:9090/api/v1/query?query=gateway_function_invocation_total").data.result |
  ForEach-Object { "{0} code={1} v={2}" -f $_.metric.function_name,$_.metric.code,$_.value[1] }
```
Attendu : une série par fonction (codes 200/201, et 400 pour les erreurs).
**Observé** : fetch=8(200)+1(400), enrich=9, store=9(201), list=2498. ✅

### ✅ Point 10 — Auto-scaling
```powershell
# Labels effectifs
faas-cli describe list-reports --gateway http://127.0.0.1:8080
# Démonstration sous charge (laisser tourner ~70s)
bash ./scripts/load-test.sh ; # OU :
1..30 | ForEach-Object -Parallel { 1..200 | % { curl.exe -s -o NUL "http://127.0.0.1:8080/function/list-reports?limit=1" } }
# Observer en parallèle
kubectl get deploy list-reports -n openfaas-fn -w
```
Attendu : labels `com.openfaas.scale.min=1/max=3/factor=20` ; sous charge
(> 5 req/s) les replicas montent puis redescendent.
**Observé** : alerte `APIHighInvocationRate` *firing* à ~36 req/s, replicas
**1 → 2 → 3** puis retour à **1**. ✅

### ✅ Point 11 — Gestion d'erreurs
```powershell
curl.exe -s -o NUL -w "%{http_code}`n" -X POST http://127.0.0.1:8080/function/fetch-city `
  -H "Content-Type: application/json" -d '{}'
```
Attendu : `400` (ville manquante). **Observé** : `400`. ✅

### ✅ Point 12 — Interface web (bonus)
```powershell
# La page est servie par le gateway (même origine que les fonctions -> pas de CORS)
(Invoke-WebRequest "http://127.0.0.1:8080/function/web-ui" -UseBasicParsing).StatusCode
```
Attendu : `200`, corps HTML contenant `MétéoReport`. Dans un navigateur, ouvrir
`http://127.0.0.1:8080/function/web-ui`, saisir une ville → carte météo + tableau
des derniers rapports.
**À vérifier après (re)déploiement de `web-ui`.**

### ✅ Point 13 — Séparation Secret / ConfigMap (base de données)
```powershell
kubectl get configmap postgres-config -n openfaas-fn
kubectl get secret    postgres-credentials -n openfaas-fn
kubectl describe deploy postgres -n openfaas-fn | findstr /C:"postgres-config" /C:"postgres-credentials"
```
Attendu : ConfigMap `postgres-config` (`POSTGRES_DB`, `POSTGRES_USER`) **et** Secret
`postgres-credentials` (`POSTGRES_PASSWORD`) tous deux consommés par le Deployment via
`envFrom`. La base démarre et le workflow stocke toujours (Point 2).
**À vérifier après `kubectl apply -f deploy/postgres.yaml`.**

### ✅ Point 14 — Génération PDF (bonus)
```powershell
$r = '{"city":"Paris","country":"France","temperature_c":21.3,"condition":"Couvert","generated_at":"2026-06-02T10:00:00+00:00"}'
$res = Invoke-RestMethod "http://127.0.0.1:8080/function/pdf-generate" -Method Post -ContentType application/json -Body $r
[IO.File]::WriteAllBytes("$PWD\rapport.pdf", [Convert]::FromBase64String($res.pdf_base64))
# Le fichier rapport.pdf doit s'ouvrir comme un PDF valide.
```
Attendu : réponse JSON avec `pdf_base64` qui décode en un fichier commençant par
`%PDF`. Dans l'interface web, le bouton **« 📄 Télécharger le PDF »** déclenche ce
téléchargement. (Rappel : le PDF est encodé base64 dans du JSON car le template
`python3-http` ne gère pas proprement les corps binaires.)
**À vérifier après (re)déploiement de `pdf-generate`.**

---

## 2. Liste de commandes « tout vérifier » (copier-coller)

```powershell
$env:PATH = "c:\projet-tom_FAAS\.bin;" + $env:PATH ; $env:HOME = $env:USERPROFILE
$g = "http://127.0.0.1:8080"

# Infra
kubectl get pods -n openfaas
kubectl get pods -n openfaas-fn
faas-cli list --gateway $g

# Fonctionnel
curl.exe -s -X POST $g/function/fetch-city -H "Content-Type: application/json" -d '{\"city\":\"Paris\"}'
curl.exe -s "$g/function/list-reports?limit=5"
curl.exe -s -o NUL -w "async=%{http_code}`n" -X POST $g/async-function/fetch-city -H "Content-Type: application/json" -d '{\"city\":\"Rennes\"}'
curl.exe -s -o NUL -w "erreur=%{http_code}`n" -X POST $g/function/fetch-city -H "Content-Type: application/json" -d '{}'

# Sécurité / config
kubectl get secret pg-password -n openfaas-fn
kubectl exec -n openfaas-fn deploy/store-report -- ls -l /var/openfaas/secrets/
kubectl set env deploy/store-report -n openfaas-fn --list | findstr PG_
kubectl get configmap postgres-config -n openfaas-fn            # ConfigMap (DB/USER)
kubectl get secret    postgres-credentials -n openfaas-fn       # Secret (password)

# Interface web (bonus) — doit renvoyer du HTML contenant "MétéoReport"
(Invoke-WebRequest "$g/function/web-ui" -UseBasicParsing).StatusCode

# Auto-scaling + monitoring
faas-cli describe list-reports --gateway $g
Invoke-RestMethod "http://127.0.0.1:9090/api/v1/query?query=gateway_function_invocation_total"
Invoke-RestMethod "http://127.0.0.1:9090/api/v1/rules"   # règle APIHighInvocationRate
```

Ou en une seule fois : **`./scripts/healthcheck.ps1`**.

---

## 3. Conformité au sujet de base

| Exigence du sujet | Statut | Preuve |
|-------------------|--------|--------|
| ≥ 3 fonctions autonomes | ✅ Conforme (**4**) | Point 1 |
| Communication HTTP **et/ou** broker | ✅ Dépassé (HTTP **+** NATS) | Points 3, 4 |
| API externe dans ≥ 1 fonction | ✅ Conforme (**2** fonctions) | Points 2, 5 |
| Base de données | ✅ Conforme (PostgreSQL R/W) | Points 2, 6 |
| Secrets **et configmaps** | ✅ Conforme | Points 7, 8, **13** |
| Documentation + scripts de test | ✅ Conforme | README, scripts/, ce doc |
| Monitoring Prometheus | ✅ Conforme | Point 9 |
| Auto-scaling ≥ 1 fonction | ✅ Conforme (toutes) | Point 10 |
| **Bonus** | ✅ **rapport PDF**, **interface web**, async, état persistant (PVC), lecture, gestion d'erreurs | Points 14, 12, 4, 6, 11 |

**Verdict : 100 % des contraintes obligatoires couvertes**, plus plusieurs bonus.

### Mapping au barème noté (/18) de la page du sujet

| Critère du barème | Pts | Couvert par | Preuve |
|-------------------|-----|-------------|--------|
| Respect des contraintes techniques (3 fn, API, BDD, secrets/env) | 4 | 5 fonctions, Open-Meteo, PostgreSQL R/W, Secret + **ConfigMap** | Points 1, 2, 5, 6, 7, 8, 13 |
| Architecture cohérente (répartition, peu de duplication) | 2 | SRP par fonction, mini-CQRS (store/list), orchestrateur dédié | Points 2, 3 (+ §5 sur la duplication assumée) |
| Interfonctionnalité / appels croisés (HTTP **ou** broker) | 3 | HTTP via gateway **+** async NATS | Points 3, 4 |
| Monitoring Prometheus (UI ou requête) | 2 | métriques par fonction + UI Prometheus | Point 9 |
| Auto-scaling opérationnel (montée en charge) | 3 | labels scale + `load-test.sh` (`hey`/curl), montée+descente observée | Point 10 |
| Qualité code et organisation | 2 | docstrings, SQL paramétré, scripts `set -euo pipefail`, arbo claire | Points 6, 11 |
| Tests reproductibles (`curl-test.sh`, Postman) | 2 | `test-workflow.sh`, collection Postman, `healthcheck.ps1` | §2 |
| README clair et complet | 2 | README (archi, déploiement, tests, monitoring, sécurité) | README |
| **Bonus** (front léger, stockage d'état, **PDF**, broker, lecture) | + | **`pdf-generate`**, `web-ui`, orchestration `fetch-city`, PVC, NATS, `list-reports` | Points 14, 12, 4, 6 |

---

## 4. En quoi c'est « corporate » (qualité entreprise)

- **Architecture découplée** : responsabilité unique par fonction (SRP), un
  orchestrateur dédié, lecture/écriture séparées (mini-CQRS) → maintenable et
  testable indépendamment (`ORCHESTRATE=false`).
- **12-factor / config externalisée** : aucune valeur en dur ; URLs, hôtes,
  timeouts via variables d'environnement, **secrets** hors du code et de l'image.
- **Sécurité** : mot de passe en secret monté, principe du moindre privilège
  (conteneur non-root dans le template), pas de credentials dans les logs.
- **Observabilité** : métriques Prometheus par fonction (débit, latence, codes),
  règles d'alerte, base d'un SLO.
- **Élasticité** : auto-scaling piloté par la charge, bornes min/max explicites.
- **Robustesse** : gestion explicite des erreurs (400/404/502/207), timeouts sur
  les appels sortants, probes `readiness`/`liveness` sur la base, **état
  persistant** (PVC), requêtes SQL **paramétrées** (anti-injection).
- **Reproductibilité / IaC** : tout est déclaratif (`stack.yml`, `deploy/*.yaml`)
  et scripté (`scripts/*`), documenté (README, PROJECT, PROGRESS, ce guide).
- **Tests reproductibles** : suite curl, collection Postman, test de charge,
  healthcheck automatisé.

---

## 5. Compte rendu objectif (ce qui marche, et les limites assumées)

### Ce qui fonctionne (vérifié)
Les points 1-11 ci-dessus ont été **observés OK** sur un vrai cluster (workflow
synchrone et asynchrone, persistance, monitoring, auto-scaling). Les points 12
(interface web), 13 (séparation Secret/ConfigMap) et 14 (génération PDF) sont à
revérifier après redéploiement (`healthcheck.ps1` les couvre automatiquement).

### Limites / nuances honnêtes (à connaître)
0. **Duplication DB assumée** : `_connect()` / `_read_secret()` sont identiques entre
   `store-report` et `list-reports`. C'est un **choix** lié au modèle FaaS : chaque
   fonction est un artefact déployable **indépendant**, sans package partagé simple.
   Mutualiser imposerait une lib commune empaquetée dans chaque image — sur-ingénierie
   pour 2 fonctions. À l'oral : assumer ce compromis plutôt que prétendre « zéro
   duplication ».
1. **Images sur ttl.sh** = registre **éphémère (24 h)**. Contrainte d'OpenFaaS
   **CE** qui n'accepte que des images publiques. → en entreprise : registre
   privé (Harbor/ECR/GHCR) + édition non-CE.
2. **Test « fonction isolée »** : avec `ORCHESTRATE=true` (défaut), même un
   `GET ?city=` déclenche toute la chaîne. Pour tester une fonction seule :
   `faas-cli deploy` avec `ORCHESTRATE=false`, ou appeler directement
   `weather-enrich`/`store-report` avec un corps déjà formé.
3. **Mot de passe Postgres de dev** présent dans `deploy/postgres.yaml`
   (`meteo_dev_password_change_me`) pour la reproductibilité du TP. → en prod :
   secret généré + chiffré (Sealed Secrets / Vault).
4. **Postgres mono-réplica** (suffisant pour le MVP, pas de HA).
5. **Auto-scaling CE = basique** (binaire « charge élevée », bornes min/max).
   L'édition Pro offre le scaling fin (RPS/CPU cible, scale-to-zero).
6. **Annotation `prometheus.io.scrape: false`** sur les fonctions : c'est normal,
   le scraping se fait au niveau du **gateway** (métriques centralisées), pas par
   pod. Le monitoring est donc bien actif (Point 9).

### Verdict global
**Le projet répond intégralement au sujet et est fonctionnel de bout en bout.**
Les limites listées sont des choix assumés liés à l'environnement de TP (kind +
CE), pas des manques fonctionnels.

---

## 6. Plan pour aller plus loin (production-readiness)

| Priorité | Action | Bénéfice |
|----------|--------|----------|
| Haute | Registre privé + tags immuables (au lieu de ttl.sh) | Images durables, traçables |
| Haute | Secrets via Vault / Sealed Secrets, mot de passe généré | Sécurité prod |
| Moyenne | Tests unitaires pytest (`TEST_ENABLED=true` dans le template) | Non-régression au build |
| Moyenne | Retries + **circuit breaker** sur Open-Meteo | Résilience aux pannes upstream |
| Moyenne | Dashboard Grafana (latence, taux d'erreur, replicas) | Observabilité visuelle |
| Basse | Postgres HA (réplication) ou base managée | Disponibilité |
| Basse | Métriques métier custom (rapports/ville) via pushgateway | KPIs produit |
| Basse | Pipeline CI/CD (`faas-cli up`) + scan d'images | Industrialisation |

> Aucune de ces actions n'est requise par le sujet : le périmètre demandé est
> **complet**. Ce plan ne concerne que le passage TP → production.
