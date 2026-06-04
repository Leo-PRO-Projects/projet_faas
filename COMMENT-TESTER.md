# Comment tester MétéoReport

> Aide-mémoire ultra-court : que lancer quand tu veux vérifier que tout marche.

## ⚡ La commande unique

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run-all.ps1
```

Elle fait tout automatiquement :
1. vérifie qu'OpenFaaS + les 7 pods (6 fonctions + PostgreSQL) tournent ;
2. (re)lance les `port-forward` gateway `:8080` et prometheus `:9090` si besoin ;
3. se connecte avec `faas-cli` ;
4. exécute le **healthcheck des 14 contrôles** et affiche `OK / KO`.

✅ Résultat attendu : **14 OK / 0 KO**.
*(Les accents mal affichés dans la console sont normaux — affichage UTF‑8, sans impact.)*

---

## Quel script selon la situation

| Situation | Commande |
|-----------|----------|
| **Tout est déjà déployé** → lancer + vérifier | `scripts\run-all.ps1` |
| Vérifier seulement (port-forwards déjà ouverts) | `scripts\healthcheck.ps1` |
| Tester le workflow à la main (curl détaillé) | `bash scripts/test-workflow.sh Paris` |
| Tester l'auto-scaling sous charge | `bash scripts/load-test.sh` |
| **Repartir de zéro** (rien d'installé) | voir « Déploiement complet » plus bas |

---

## Déploiement complet (cluster vierge)

À ne faire que si OpenFaaS n'est pas installé du tout :

```powershell
$env:PATH = "c:\projet-tom_FAAS\.bin;" + $env:PATH ; $env:HOME = $env:USERPROFILE

# 1. OpenFaaS
helm upgrade --install openfaas openfaas/openfaas -n openfaas --create-namespace `
  --set functionNamespace=openfaas-fn --set faasnetes.imagePullPolicy=IfNotPresent

# 2. Port-forward du gateway (laisser tourner, ou run-all.ps1 s'en charge)
Start-Process kubectl -ArgumentList "port-forward","-n","openfaas","svc/gateway","8080:8080"

# 3. Connexion
$pw = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String(
  (kubectl get secret -n openfaas basic-auth -o jsonpath="{.data.basic-auth-password}")))
faas-cli login --username admin --password "$pw" --gateway http://127.0.0.1:8080

# 4. Base de données + secret
kubectl apply -f deploy\postgres.yaml
faas-cli secret create pg-password --from-literal="meteo_dev_password_change_me" --gateway http://127.0.0.1:8080

# 5. Images + déploiement des fonctions
faas-cli template store pull python3-http
.\scripts\build-images.ps1                 # build + push ttl.sh + génère stack.ttlsh.yml
faas-cli deploy -f stack.ttlsh.yml --gateway http://127.0.0.1:8080

# 6. Vérifier que tout marche
.\scripts\run-all.ps1
```

---

## Tester une ville à la main

```powershell
curl.exe -s -X POST http://127.0.0.1:8080/function/fetch-city `
  -H "Content-Type: application/json" -d '{\"city\":\"Bordeaux\"}'

curl.exe -s "http://127.0.0.1:8080/function/list-reports?limit=5"
```

## Interface web (dans le navigateur)

Ouvrir **<http://127.0.0.1:8080/function/web-ui>** : saisir une ville → la carte météo
s'affiche et le tableau des derniers rapports se met à jour. (Page servie en serverless
par la fonction `web-ui`, même origine que les autres fonctions → pas de CORS.)
Le bouton **« 📄 Télécharger le PDF »** appelle `pdf-generate` et télécharge le rapport.

---

## En cas de souci

| Symptôme | Cause probable | Solution |
|----------|----------------|----------|
| `connection refused` sur `:8080` | port-forward fermé | relancer `scripts\run-all.ps1` (il le rouvre) |
| déploiement refusé « only allows public images » | images expirées sur ttl.sh (24 h) | relancer `.\scripts\build-images.ps1` puis `faas-cli deploy -f stack.ttlsh.yml` |
| pod fonction `Pending`/`ImagePullBackOff` | image ttl.sh expirée | idem ci-dessus |
| `faas-cli login` échoue | mauvais mot de passe | recopier le bloc « Connexion » ci-dessus |

> Détail complet des tests point par point : voir **`VERIFICATION.md`**.
