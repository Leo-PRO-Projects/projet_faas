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
