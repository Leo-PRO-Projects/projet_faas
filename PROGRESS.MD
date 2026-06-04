# PROGRESS — Suivi d'avancement du projet OpenFaaS

> Ce fichier trace l'avancement étape par étape. Il est mis à jour au fur et à mesure.
> Légende : ✅ terminé · 🔄 en cours · ⏳ à faire · ⚠️ bloqué/partiel

Dernière mise à jour : 2026-06-02

## Vision globale

Projet : **MétéoReport** — workflow serverless OpenFaaS générant et stockant des
rapports météo à partir d'un nom de ville. Au moins 3 fonctions interconnectées,
API externe, base de données, secrets, monitoring Prometheus, auto-scaling.

## Étapes

| # | Étape | Statut | Notes |
|---|-------|--------|-------|
| 0 | Analyse du sujet + conception architecture | ✅ | Cas d'usage = rapport météo (Open-Meteo) |
| 1 | Structure du projet + fichiers de suivi | 🔄 | PROGRESS.MD / PROJECT.MD |
| 2 | Fonctions serverless (code) | ⏳ | fetch-city, weather-enrich, store-report, list-reports |
| 3 | stack.yml OpenFaaS (secrets, env, autoscaling) | ⏳ | |
| 4 | Manifests PostgreSQL | ⏳ | deployment + schema init |
| 5 | Scripts de test (bash/curl/Postman/charge) | ⏳ | |
| 6 | README.md complet | ⏳ | |
| 1 | Structure du projet + fichiers de suivi | ✅ | |
| 2 | Fonctions serverless (code) | ✅ | 4 fonctions Python |
| 3 | stack.yml OpenFaaS | ✅ | secrets, env, autoscaling |
| 4 | Manifests PostgreSQL | ✅ | deployment + PVC + secret |
| 5 | Scripts de test | ✅ | bash/curl/Postman/charge |
| 6 | README.md complet | ✅ | |
| 7 | Install OpenFaaS sur cluster kind | ✅ | helm v3 (contournement bug arkade) |
| 8 | Déploiement DB + fonctions + vérif workflow | ✅ | workflow OK, 5 rapports stockés |
| 9 | Compte rendu final PROJECT.MD | ✅ | |

> Le tableau « Étapes » initial reste ci-dessus ; statuts consolidés ici.

## Résultats de vérification (réels)

- **Workflow complet** : `POST /function/fetch-city {"city":"Paris"}` →
  géocodage (Open-Meteo) → météo enrichie → insertion DB (id=1). ✅
- **Multi-villes** : Lyon, Marseille, Bordeaux insérés (id 2..4). ✅
- **Async NATS** : Nantes inséré via `/async-function/fetch-city` (id=5). ✅
- **Lecture DB** : `list-reports` renvoie les 5 rapports. ✅
- **Prometheus** : `gateway_function_invocation_total` exposé par fonction
  (fetch-city=5, weather-enrich=5, store-report=5, list-reports=1). ✅
- **Auto-scaling** : charge ~36 req/s sur `list-reports` → alerte
  `APIHighInvocationRate` *firing* → replicas **1 → 2 → 3**, puis retour à **1**
  après arrêt de la charge. ✅

### Étape 10 — Guide de test & vérification (2026-06-01)
- Ajout de `VERIFICATION.md` : test point par point, conformité au sujet,
  aspects « corporate », compte rendu objectif, limites assumées, plan
  d'amélioration, liste de commandes de contrôle.
- Ajout de `scripts/healthcheck.ps1` (11 contrôles automatisés).
- **Healthcheck exécuté : 11 OK / 0 KO.** Conformité au sujet : 8/8 contraintes
  obligatoires + bonus. Limites documentées (ttl.sh éphémère, CE basique,
  mot de passe de dev) — choix assumés liés à l'environnement de TP.

### Étape 11 — Couverture pleine du barème (2026-06-02)
- **ConfigMap** : `deploy/postgres.yaml` scindé en ConfigMap `postgres-config`
  (DB/USER non sensibles) + Secret `postgres-credentials` (password) → couvre
  littéralement la contrainte « secrets **et** configmaps ».
- **Interface web (bonus)** : fonction `web-ui` (`python3-http`) servant une page
  HTML+JS via le gateway (même origine, pas de CORS) →
  `http://127.0.0.1:8080/function/web-ui`.
- **Export PDF (bonus)** : fonction `pdf-generate` (`python3-http`) générant le
  rapport météo en **PDF en Python pur** (aucune dépendance → build fiable sur Alpine),
  renvoyé en base64 dans du JSON (le template ne gère pas le binaire). Bouton de
  téléchargement intégré à l'interface web. Reprend l'exemple « rapport météo PDF »
  du sujet, en plus de la persistance en base.
- Scripts mis à jour (`build-images.ps1`, `deploy-all.sh`, `run-all.ps1`,
  `healthcheck.ps1` → **14 contrôles**, seuil pods ≥ 7).
- Docs re-mappées sur le **barème /18** de la page du sujet (le « 25 points » du
  journal du 01-06 était une lecture initiale ; la page note 18 pts + bonus).
- ⏳ À rejouer sur le cluster : `kubectl apply -f deploy/postgres.yaml`,
  `build-images.ps1`, `faas-cli deploy`, puis `healthcheck.ps1` (14 OK attendus).

## Journal détaillé

### 2026-06-01
- Consultation du sujet sur avenel.pro : TP noté OpenFaaS, 25 points.
- Inventaire de l'environnement :
  - Docker Desktop 29.2.1, cluster Kubernetes **kind** (3 nœuds, contexte `docker-desktop`).
  - `kubectl` OK ; **pas** de faas-cli, arkade, helm, kind CLI, go.
  - Namespace `openfaas` absent → OpenFaaS à installer.
- Décision d'architecture : workflow météo en 4 fonctions Python (`python3-http`).
- Début de la création des artefacts du projet.
