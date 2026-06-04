# ============================================================================
#  run-all.ps1 — Point d'entrée unique : s'assure que tout tourne, puis vérifie.
#
#  Ce que fait le script :
#   1. Met faas-cli/kubectl (.bin) dans le PATH.
#   2. Vérifie qu'OpenFaaS et les fonctions sont déployés (sinon explique quoi faire).
#   3. (Re)lance les port-forward gateway:8080 et prometheus:9090 si besoin.
#   4. Lance le healthcheck des 14 contrôles et affiche OK/KO.
#
#  Usage :
#     powershell -ExecutionPolicy Bypass -File scripts\run-all.ps1
# ============================================================================
$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path -Parent $PSScriptRoot
$env:PATH = "$root\.bin;" + $env:PATH
$env:HOME = $env:USERPROFILE

function Test-Port($port) {
  try { (New-Object Net.Sockets.TcpClient).Connect("127.0.0.1", $port); return $true } catch { return $false }
}
function Ensure-PortForward($svc, $port) {
  if (Test-Port $port) { Write-Host "  port $port déjà ouvert" -ForegroundColor DarkGray; return }
  Write-Host "  démarrage port-forward $svc -> $port ..." -ForegroundColor Yellow
  Start-Process -WindowStyle Hidden kubectl -ArgumentList "port-forward","-n","openfaas","svc/$svc","$port`:$port"
  for ($i=0; $i -lt 20 -and -not (Test-Port $port); $i++) { Start-Sleep -Milliseconds 500 }
}

Write-Host "`n=== 1. Vérification du déploiement ===" -ForegroundColor Cyan
$ns = kubectl get ns openfaas -o name 2>$null
if (-not $ns) {
  Write-Host "OpenFaaS n'est PAS installé. Déployer d'abord :" -ForegroundColor Red
  Write-Host "  helm upgrade --install openfaas openfaas/openfaas -n openfaas --create-namespace ``"
  Write-Host "    --set functionNamespace=openfaas-fn --set faasnetes.imagePullPolicy=IfNotPresent"
  Write-Host "  .\scripts\build-images.ps1  ; puis  faas-cli deploy -f stack.ttlsh.yml"
  exit 1
}
$fns = (kubectl get pods -n openfaas-fn --no-headers 2>$null) -split "`n" | Where-Object { $_ -match "Running" }
Write-Host ("  pods openfaas-fn Running : {0}" -f $fns.Count)
if ($fns.Count -lt 7) {
  Write-Host "Fonctions/Postgres non déployés. Lancer :" -ForegroundColor Red
  Write-Host "  kubectl apply -f deploy\postgres.yaml"
  Write-Host "  .\scripts\build-images.ps1  ; puis  faas-cli deploy -f stack.ttlsh.yml"
  exit 1
}

Write-Host "`n=== 2. Port-forward (gateway + prometheus) ===" -ForegroundColor Cyan
Ensure-PortForward "gateway"    8080
Ensure-PortForward "prometheus" 9090

Write-Host "`n=== 3. Connexion faas-cli ===" -ForegroundColor Cyan
$pw = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String(
  (kubectl get secret -n openfaas basic-auth -o jsonpath="{.data.basic-auth-password}")))
faas-cli login --username admin --password "$pw" --gateway http://127.0.0.1:8080 2>&1 | Out-Null
Write-Host "  connecté."

Write-Host "`n=== 4. Healthcheck ===" -ForegroundColor Cyan
& "$PSScriptRoot\healthcheck.ps1"
