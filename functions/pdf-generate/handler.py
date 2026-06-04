"""pdf-generate — Génération du rapport météo en PDF (fonction de transformation).

Responsabilité : recevoir un rapport météo (JSON) et produire un document **PDF**
d'une page. C'est une fonction *stateless* de transformation (pattern serverless
« transform ») : elle ne touche ni à l'API externe ni à la base — elle met en forme
une donnée déjà construite par `weather-enrich`.

Contraintes techniques prises en compte :
  - Image de base Alpine (musl) : on évite toute dépendance native (Pillow,
    reportlab…). Le PDF est généré **en Python pur**, sans aucune dépendance.
  - Le template `python3-http` corrompt les corps binaires (`str(body)` dans
    index.py). On renvoie donc le PDF **encodé en base64 dans du JSON** ; le client
    (interface web) le décode pour déclencher le téléchargement.

Sortie : { "filename": "...", "content_type": "application/pdf", "pdf_base64": "..." }
Pour récupérer le fichier en CLI :
    curl ... | jq -r .pdf_base64 | base64 -d > rapport.pdf
"""
import base64
import json
import re


def _load_json(event):
    body = getattr(event, "body", None)
    if isinstance(body, (bytes, bytearray)):
        body = body.decode("utf-8")
    if not body:
        return {}
    try:
        return json.loads(body)
    except (ValueError, TypeError):
        return {}


def _fmt(value):
    """Affichage lisible d'une valeur potentiellement absente."""
    if value is None:
        return "—"
    return str(value)


def _slug(text):
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "rapport").strip().lower())
    return s.strip("-") or "rapport"


def _esc(text):
    """Échappe les caractères spéciaux d'une chaîne littérale PDF."""
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _pdf_bytes(title, subtitle, rows):
    """Construit un PDF d'une page (texte) en Python pur, sans dépendance.

    Polices standard Helvetica / Helvetica-Bold avec WinAnsiEncoding : les
    accents et le tiret cadratin sont rendus via un encodage cp1252.
    """
    # --- Flux de contenu (instructions de dessin de texte) ---
    parts = []
    y = 790
    parts.append("BT /F2 22 Tf 50 %d Td (%s) Tj ET" % (y, _esc(title)))
    y -= 18
    parts.append("BT /F1 10 Tf 50 %d Td (%s) Tj ET" % (y, _esc(subtitle)))
    y -= 14
    parts.append("0.6 0.6 0.6 RG 50 %d m 545 %d l S" % (y, y))  # filet séparateur
    y -= 26
    for row in rows:
        parts.append("BT /F1 13 Tf 50 %d Td (%s) Tj ET" % (y, _esc(row)))
        y -= 24
    content = ("\n".join(parts)).encode("cp1252", "replace")

    # --- Objets PDF ---
    objs = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]"
        b"/Resources<</Font<</F1 5 0 R/F2 6 0 R>>>>/Contents 4 0 R>>",
        b"<</Length %d>>\nstream\n" % len(content) + content + b"\nendstream",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold/Encoding/WinAnsiEncoding>>",
    ]

    out = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"

    xref_pos = len(out)
    size = len(objs) + 1
    out += b"xref\n0 %d\n" % size
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (size, xref_pos)
    return out


def handle(event, context):
    report = _load_json(event)
    if not report.get("city"):
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "rapport invalide (city manquant)"}),
            "headers": {"Content-Type": "application/json"},
        }

    rows = [
        "Ville : %s (%s)" % (report.get("city"), report.get("country") or "—"),
        "Température : %s °C" % _fmt(report.get("temperature_c")),
        "Humidité : %s %%" % _fmt(report.get("humidity_pct")),
        "Vent : %s km/h" % _fmt(report.get("wind_kmh")),
        "Condition : %s" % (report.get("condition") or "—"),
        "Min / Max du jour : %s °C  /  %s °C"
        % (_fmt(report.get("temp_min_c")), _fmt(report.get("temp_max_c"))),
        "Précipitations : %s mm" % _fmt(report.get("precipitation_mm")),
        "Généré le : %s" % (report.get("generated_at") or "—"),
    ]
    pdf = _pdf_bytes(
        "MétéoReport — %s" % report.get("city"),
        "Rapport météo généré par le workflow serverless OpenFaaS",
        rows,
    )

    return {
        "statusCode": 200,
        "body": json.dumps(
            {
                "filename": "meteo-%s.pdf" % _slug(report.get("city")),
                "content_type": "application/pdf",
                "pdf_base64": base64.b64encode(pdf).decode("ascii"),
            }
        ),
        "headers": {"Content-Type": "application/json"},
    }
