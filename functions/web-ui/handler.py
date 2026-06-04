"""web-ui — Interface web (serverless) du workflow MétéoReport.

Responsabilité : servir une page HTML+JS autonome qui pilote le workflow depuis
un navigateur. La page est rendue par cette fonction OpenFaaS et donc servie par
le gateway sous /function/web-ui : elle est en MÊME ORIGINE que les autres
fonctions (/function/fetch-city, /function/list-reports), ce qui évite toute
problématique CORS.

  - Saisie d'une ville  -> POST /function/fetch-city  -> carte rapport météo
  - Au chargement / bouton "rafraîchir" -> GET /function/list-reports -> tableau

Aucune dépendance externe : tout est inline (HTML + CSS + JS vanilla).
"""

PAGE = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>MétéoReport — Interface</title>
  <style>
    :root { --bg:#0f172a; --card:#1e293b; --accent:#38bdf8; --text:#e2e8f0; --muted:#94a3b8; }
    * { box-sizing: border-box; }
    body { margin:0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
           background: var(--bg); color: var(--text); }
    header { padding: 28px 20px 12px; text-align:center; }
    header h1 { margin:0; font-size: 1.7rem; }
    header p { margin:6px 0 0; color: var(--muted); }
    main { max-width: 880px; margin: 0 auto; padding: 16px 20px 60px; }
    .row { display:flex; gap:10px; margin: 18px 0; }
    input[type=text] { flex:1; padding:12px 14px; border-radius:10px; border:1px solid #334155;
                       background:#0b1220; color:var(--text); font-size:1rem; }
    button { padding:12px 18px; border:0; border-radius:10px; background:var(--accent);
             color:#03283a; font-weight:600; cursor:pointer; font-size:1rem; }
    button.secondary { background:#334155; color:var(--text); }
    button:disabled { opacity:.5; cursor:default; }
    .card { background:var(--card); border:1px solid #334155; border-radius:14px;
            padding:18px 20px; margin-top:14px; }
    .card h2 { margin:0 0 4px; font-size:1.25rem; }
    .card .sub { color:var(--muted); margin-bottom:14px; }
    .grid { display:grid; grid-template-columns: repeat(auto-fit, minmax(120px,1fr)); gap:12px; }
    .metric { background:#0b1220; border-radius:10px; padding:12px; text-align:center; }
    .metric .v { font-size:1.4rem; font-weight:700; }
    .metric .l { color:var(--muted); font-size:.8rem; margin-top:2px; }
    .err { background:#3b1d1d; border:1px solid #7f1d1d; color:#fecaca; }
    table { width:100%; border-collapse:collapse; margin-top:8px; }
    th, td { text-align:left; padding:8px 10px; border-bottom:1px solid #334155; font-size:.92rem; }
    th { color:var(--muted); font-weight:600; }
    .muted { color:var(--muted); }
    .badge { display:inline-block; padding:2px 8px; border-radius:999px; background:#0b1220;
             border:1px solid #334155; font-size:.8rem; }
    h3.section { margin: 28px 0 6px; font-size:1.05rem; color:var(--accent); }
  </style>
</head>
<body>
  <header>
    <h1>🌦️ MétéoReport</h1>
    <p>Workflow serverless OpenFaaS — géocodage → météo → archivage PostgreSQL</p>
  </header>
  <main>
    <div class="row">
      <input id="city" type="text" placeholder="Nom d'une ville (ex. Toulouse)" autofocus>
      <button id="go">Générer le rapport</button>
    </div>
    <div id="result"></div>

    <div style="text-align:center; margin-top:18px">
      <img class="meteo-illustration" src="data:image/jpeg;base64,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"
           alt="Illustration MétéoReport"
           style="max-width:180px; width:60%; border-radius:14px; border:1px solid #334155">
    </div>
    <h3 class="section">Derniers rapports archivés</h3>
    <div class="row" style="margin-top:6px">
      <span id="count" class="badge">—</span>
      <span style="flex:1"></span>
      <button id="refresh" class="secondary">Rafraîchir</button>
    </div>
    <div id="list"><p class="muted">Chargement…</p></div>
  </main>

  <script>
    const $ = (id) => document.getElementById(id);
    let lastReport = null;

    function metric(value, label, unit="") {
      const v = (value === null || value === undefined) ? "—" : value + unit;
      return `<div class="metric"><div class="v">${v}</div><div class="l">${label}</div></div>`;
    }

    async function generate() {
      const city = $("city").value.trim();
      if (!city) { $("city").focus(); return; }
      $("go").disabled = true;
      $("result").innerHTML = `<div class="card"><p class="muted">Appel du workflow pour « ${city} »…</p></div>`;
      try {
        const res = await fetch("/function/fetch-city", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ city })
        });
        const data = await res.json();
        if (!res.ok || data.error) {
          $("result").innerHTML = `<div class="card err"><b>Erreur :</b> ${data.error || ("HTTP " + res.status)}</div>`;
        } else {
          const r = (data.result && data.result.report) || {};
          const stored = data.result && data.result.stored;
          lastReport = r;
          $("result").innerHTML = `
            <div class="card">
              <h2>${r.city || city} <span class="muted" style="font-size:1rem">${r.country || ""}</span></h2>
              <div class="sub">${r.condition || ""} · généré le ${(r.generated_at || "").replace("T"," ").slice(0,16)}
                · ${stored ? '<span class="badge">archivé ✅</span>' : '<span class="badge">non archivé ⚠️</span>'}</div>
              <div class="grid">
                ${metric(r.temperature_c, "Température", " °C")}
                ${metric(r.humidity_pct, "Humidité", " %")}
                ${metric(r.wind_kmh, "Vent", " km/h")}
                ${metric(r.temp_max_c, "Max jour", " °C")}
                ${metric(r.temp_min_c, "Min jour", " °C")}
                ${metric(r.precipitation_mm, "Précip.", " mm")}
              </div>
              <div class="row" style="margin-top:14px;margin-bottom:0">
                <button id="pdf" class="secondary">📄 Télécharger le PDF</button>
              </div>
            </div>`;
          const pdfBtn = $("pdf");
          if (pdfBtn) pdfBtn.addEventListener("click", downloadPdf);
        }
      } catch (e) {
        $("result").innerHTML = `<div class="card err"><b>Erreur réseau :</b> ${e.message}</div>`;
      } finally {
        $("go").disabled = false;
        loadList();
      }
    }

    async function downloadPdf() {
      if (!lastReport) return;
      const btn = $("pdf");
      if (btn) { btn.disabled = true; btn.textContent = "Génération du PDF…"; }
      try {
        const res = await fetch("/function/pdf-generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(lastReport)
        });
        const data = await res.json();
        if (!res.ok || !data.pdf_base64) { alert("Erreur PDF : " + (data.error || ("HTTP " + res.status))); return; }
        const bin = atob(data.pdf_base64);
        const bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        const url = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
        const a = document.createElement("a");
        a.href = url; a.download = data.filename || "rapport.pdf";
        document.body.appendChild(a); a.click(); a.remove();
        URL.revokeObjectURL(url);
      } catch (e) {
        alert("Erreur réseau PDF : " + e.message);
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = "📄 Télécharger le PDF"; }
      }
    }

    async function loadList() {
      try {
        const res = await fetch("/function/list-reports?limit=10");
        const data = await res.json();
        const rows = (data.reports || []);
        $("count").textContent = (data.count ?? rows.length) + " rapport(s)";
        if (!rows.length) { $("list").innerHTML = '<p class="muted">Aucun rapport pour l\\'instant.</p>'; return; }
        let html = "<table><thead><tr><th>#</th><th>Ville</th><th>Pays</th><th>Temp.</th><th>Condition</th><th>Archivé</th></tr></thead><tbody>";
        for (const r of rows) {
          html += `<tr>
            <td class="muted">${r.id}</td><td>${r.city || ""}</td><td class="muted">${r.country || ""}</td>
            <td>${r.temperature_c ?? "—"} °C</td><td>${r.condition || ""}</td>
            <td class="muted">${(r.stored_at || "").replace("T"," ").slice(0,16)}</td></tr>`;
        }
        $("list").innerHTML = html + "</tbody></table>";
      } catch (e) {
        $("list").innerHTML = `<p class="err" style="padding:10px;border-radius:8px">Lecture impossible : ${e.message}</p>`;
      }
    }

    $("go").addEventListener("click", generate);
    $("city").addEventListener("keydown", (e) => { if (e.key === "Enter") generate(); });
    $("refresh").addEventListener("click", loadList);
    loadList();
  </script>
</body>
</html>"""


def handle(event, context):
    return {
        "statusCode": 200,
        "body": PAGE,
        "headers": {"Content-Type": "text/html; charset=utf-8"},
    }
