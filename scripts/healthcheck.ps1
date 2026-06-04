# ============================================================================
#  healthcheck.ps1 — Vérifie automatiquement que MétéoReport est OK.
#  Exécute les 14 contrôles du guide VERIFICATION.md et affiche OK / KO.
#  Pré-requis : port-forward gateway (8080) et prometheus (9090) actifs.
# ============================================================================
$ErrorActionPreference = "SilentlyContinue"
$env:PATH = "c:\projet-tom_FAAS\.bin;" + $env:PATH
$env:HOME = $env:USERPROFILE
$g = "http://127.0.0.1:8080"
$prom = "http://127.0.0.1:9090"
$pass = 0; $fail = 0
function Check($name, [bool]$ok, $detail="") {
  if ($ok) { Write-Host ("[ OK ] {0} {1}" -f $name, $detail) -ForegroundColor Green; $script:pass++ }
  else     { Write-Host ("[ KO ] {0} {1}" -f $name, $detail) -ForegroundColor Red;   $script:fail++ }
}

Write-Host "`n=== Healthcheck MétéoReport ===`n"

# 1. Pods
$fnpods = (kubectl get pods -n openfaas-fn --no-headers) -split "`n" | Where-Object { $_ -match "Running" }
Check "1. Pods openfaas-fn Running" ($fnpods.Count -ge 7) "($($fnpods.Count) pods)"

# 2. faas list
$list = faas-cli list --gateway $g 2>&1 | Out-String
Check "2. Fonctions enregistrées" ($list -match "fetch-city" -and $list -match "weather-enrich" -and $list -match "store-report" -and $list -match "list-reports" -and $list -match "pdf-generate" -and $list -match "web-ui")

# 3-5. Workflow complet (HTTP + orchestration + API externe + DB)
$wf = try { Invoke-RestMethod "$g/function/fetch-city" -Method Post -ContentType application/json -Body '{"city":"Paris"}' -TimeoutSec 40 } catch { $null }
Check "3. Workflow complet (Paris)" ($wf.result.record.saved -eq $true) "id=$($wf.result.record.id)"
Check "4. API externe (données météo)" ($null -ne $wf.result.report.temperature_c) "temp=$($wf.result.report.temperature_c)°C"

# 6. Async NATS
$code = curl.exe -s -o NUL -w "%{http_code}" -X POST "$g/async-function/fetch-city" -H "Content-Type: application/json" -d '{\"city\":\"Rennes\"}'
Check "5. Async NATS (202)" ($code -eq "202") "HTTP $code"

# 7. Lecture DB
$lr = try { Invoke-RestMethod "$g/function/list-reports?limit=100" -TimeoutSec 20 } catch { $null }
Check "6. Lecture base de données" ($lr.count -ge 1) "count=$($lr.count)"

# 8. Secret monté
$sec = kubectl exec -n openfaas-fn deploy/store-report -- ls /var/openfaas/secrets/pg-password 2>$null
Check "7. Secret pg-password monté" ($LASTEXITCODE -eq 0 -or $sec -match "pg-password")

# 9. Variables d'env
$envs = kubectl set env deploy/store-report -n openfaas-fn --list 2>$null | Out-String
Check "8. Variables d'environnement" ($envs -match "PG_HOST" -and $envs -match "PG_PASSWORD_FILE")

# 10. Prometheus
$metric = (Invoke-RestMethod "$prom/api/v1/query?query=gateway_function_invocation_total" -TimeoutSec 10).data.result
Check "9. Monitoring Prometheus" ($metric.Count -ge 1) "($($metric.Count) séries)"

# 11. Labels autoscaling
$desc = faas-cli describe list-reports --gateway $g 2>&1 | Out-String
Check "10. Labels auto-scaling" ($desc -match "com.openfaas.scale.max")

# 12. Gestion erreur
$err = curl.exe -s -o NUL -w "%{http_code}" -X POST "$g/function/fetch-city" -H "Content-Type: application/json" -d '{}'
Check "11. Gestion d'erreur (400)" ($err -eq "400") "HTTP $err"

# 13. Interface web servie (bonus)
#     Marqueur ASCII (fetch-city) pour rester robuste à l'encodage du script (PS 5.1).
$web = try { Invoke-WebRequest "$g/function/web-ui" -TimeoutSec 15 -UseBasicParsing } catch { $null }
Check "12. Interface web (HTML 200)" ($null -ne $web -and $web.StatusCode -eq 200 -and $web.Content -match "function/fetch-city") "HTTP $($web.StatusCode)"

# 14. ConfigMap postgres-config (bonus config)
$cm = kubectl get configmap postgres-config -n openfaas-fn -o name 2>$null
Check "13. ConfigMap postgres-config" ($LASTEXITCODE -eq 0 -and $cm -match "postgres-config")

# 15. Génération PDF (bonus) — le corps doit décoder en un PDF (%PDF)
$sample = '{"city":"Test","country":"FR","temperature_c":20,"humidity_pct":50,"wind_kmh":10,"condition":"Ciel degage","temp_min_c":12,"temp_max_c":22,"generated_at":"2026-06-02T10:00:00+00:00"}'
$pdfres = try { Invoke-RestMethod "$g/function/pdf-generate" -Method Post -ContentType application/json -Body $sample -TimeoutSec 20 } catch { $null }
$pdfOk = $false
if ($pdfres -and $pdfres.pdf_base64) {
  try {
    $bytes = [Convert]::FromBase64String($pdfres.pdf_base64)
    $pdfOk = ($bytes.Length -gt 4) -and ([Text.Encoding]::ASCII.GetString($bytes[0..3]) -eq "%PDF")
  } catch { $pdfOk = $false }
}
Check "14. Génération PDF (%PDF)" $pdfOk "$($pdfres.filename)"

Write-Host ("`n=== Résultat : {0} OK / {1} KO ===" -f $pass, $fail) -ForegroundColor Cyan
if ($fail -gt 0) { exit 1 }
