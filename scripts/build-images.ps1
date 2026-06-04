# ============================================================================
#  build-images.ps1 — Construction des images sous Windows + publication ttl.sh
#
#  Pourquoi ce script ?
#   - `faas-cli build` est cassé sous Windows (il interprète le chemin du
#     template "c:\..." comme une URL -> "unsupported protocol scheme c").
#   - OpenFaaS *Community Edition* refuse les images non publiques ; on publie
#     donc sur ttl.sh (registre public anonyme, éphémère) pour le déploiement.
#
#  Le script :
#   1. Prépare un contexte de build par fonction (template + code) dans .\build
#   2. docker build -> meteo-<fn>:latest
#   3. tag + push vers ttl.sh/meteo-<fn>-<suffixe>:24h
#   4. génère stack.ttlsh.yml prêt pour `faas-cli deploy`
#
#  Prérequis : Docker, le template récupéré (faas-cli template store pull python3-http)
# ============================================================================
param([string]$Ttl = "24h")

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$tpl = "template\python3-http"
if (-not (Test-Path $tpl)) { throw "Template manquant. Lancer: faas-cli template store pull python3-http" }

$fns = "fetch-city","weather-enrich","store-report","list-reports","pdf-generate","web-ui"
$sfx = ([guid]::NewGuid().ToString("N")).Substring(0,8)

foreach ($fn in $fns) {
  $b = "build\$fn"
  if (Test-Path $b) { Remove-Item -Recurse -Force $b }
  New-Item -ItemType Directory -Force $b | Out-Null
  Copy-Item -Recurse -Force "$tpl\*" "$b\"
  New-Item -ItemType Directory -Force "$b\function" | Out-Null
  Copy-Item -Force "functions\$fn\handler.py"       "$b\function\handler.py"
  Copy-Item -Force "functions\$fn\requirements.txt" "$b\function\requirements.txt"

  Write-Host "==> build meteo-$fn:latest"
  docker build -t "meteo-$fn`:latest" $b | Out-Null

  $remote = "ttl.sh/meteo-$fn-$sfx`:$Ttl"
  docker tag "meteo-$fn`:latest" $remote
  Write-Host "==> push $remote"
  docker push $remote | Out-Null
}

# Génère stack.ttlsh.yml depuis stack.yml
$s = Get-Content "stack.yml" -Raw
foreach ($fn in $fns) {
  $s = $s -replace "meteo-$fn`:latest", "ttl.sh/meteo-$fn-$sfx`:$Ttl"
}
$s | Out-File -Encoding utf8 "stack.ttlsh.yml"
Write-Host "`nOK. Déployer avec : faas-cli deploy -f stack.ttlsh.yml --gateway http://127.0.0.1:8080"
