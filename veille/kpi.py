"""KPI back-office : calcul sur la base SQLite et page HTML autonome (GET /admin).

Rattachement à un jour : la date de COLLECTE de l'article (UTC) pour tout ce qui en découle
(pertinence, fiches, entreprises, santé) ; la date du RETOUR pour les fiches jugées utiles ;
la date du PASSAGE pour les réponses GDELT.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from veille import repository, store
from veille.models import INCONNU, FicheOpportunite, KpiPeriode, KpiResponse, SanteCollecte

DEFINITIONS = {
    "taux_pertinence_pct": "Articles retenus par le filtre (étape 2) / articles collectés. Dépend du seuil (0,50) "
                           "et des profils actifs ; un article pertinent mais non ciblé n'est pas compté.",
    "taux_correspondance_pct": "Actualités retenues ET traitées ayant au moins une opportunité validée (contrôles de "
                               "l'étape 5 passés) rattachée à une division Givaudan / actualités retenues traitées. "
                               "Les actualités encore en file ne sont pas au dénominateur.",
    "entreprises_avec_opportunite": "Entreprises distinctes avec au moins une opportunité justifiée (raison de "
                                    "jointure + source http). Ne dit rien de la qualité de l'hypothèse.",
    "entreprises_sourcees_pct": "Garde-fou : vaut 100 % par construction (une fiche sans source est impossible). "
                                "Une valeur inférieure signalerait une régression.",
    "taux_fiches_utiles_pct": "Fiches jugées utiles / fiches notées par les commerciaux (dernier avis par fiche). "
                              "Biais : seules les fiches lues et notées comptent.",
    "fiches_titre_seul_pct": "Fiches dont le LLM n'a lu que le titre (page inaccessible, Google News) : confiance "
                             "plafonnée à « moyen ».",
    "gdelt_issues": "Réponses GDELT à la 1re tentative : articles, vide (aucun résultat, normal) ou refus "
                    "(limite de débit, erreur).",
    "gdelt_secondes_tentatives": "Requêtes refusées à la 1re tentative, retentées en fin de passage avant de "
                                 "basculer sur Google News : issue de cette 2e tentative.",
    "bascules_llm": "Nombre de bascules vers un fournisseur de secours, par fournisseur quitté.",
}

_BASCULE = re.compile(r"bascule (\w+) →")


def pct(num: int, den: int) -> float | None:
    return round(100 * num / den, 1) if den else None


def _day(value: str | None) -> str:
    return (value or "")[:10]


def _load(debut: datetime, fin: datetime) -> tuple[list, list, list, list]:
    lo, hi = repository.iso(debut), repository.iso(fin)
    with store.connect() as conn:
        articles = conn.execute(
            "SELECT id, collecte_le, statut, retenue, COALESCE(source_api, json_extract(data, '$.source_api')) AS source_api, "
            "texte_analyse, llm_fournisseurs, bascules_llm, cluster_id "
            "FROM articles WHERE collecte_le BETWEEN ? AND ?", (lo, hi)).fetchall()
        fiches = conn.execute(
            "SELECT f.id, f.article_id, f.data, a.collecte_le, a.texte_analyse FROM fiches f "
            "JOIN articles a ON a.id = f.article_id WHERE a.collecte_le BETWEEN ? AND ?", (lo, hi)).fetchall()
        retours = conn.execute(
            "SELECT fiche_id, utile, cree_le FROM retours WHERE cree_le BETWEEN ? AND ? ORDER BY cree_le",
            (lo, hi)).fetchall()
        passages = conn.execute("SELECT debut, issues FROM passages WHERE debut BETWEEN ? AND ?", (lo, hi)).fetchall()
    return articles, fiches, retours, passages


def _compute(jour: str | None, articles, fiches, retours, passages) -> KpiPeriode:
    k = KpiPeriode(jour=jour)
    k.articles_collectes = len(articles)
    k.articles_pertinents = sum(a["retenue"] for a in articles)
    k.taux_pertinence_pct = pct(k.articles_pertinents, k.articles_collectes)

    parsed = [(row, FicheOpportunite.model_validate_json(row["data"])) for row in fiches]
    done = (repository.ANALYSEE, repository.ERREUR, repository.REGROUPEE)
    traitees = [a for a in articles if a["retenue"] and a["statut"] in done]
    with_division = {row["article_id"] for row, f in parsed if f.opportunite.division_givaudan != INCONNU}
    groups_ok = {a["cluster_id"] for a in articles if a["id"] in with_division and a["cluster_id"]}
    k.actualites_retenues_traitees = len(traitees)
    # Un article regroupé partage l'analyse (et les opportunités) du meneur de son groupe.
    k.actualites_avec_opportunite_division = sum(
        a["id"] in with_division or (a["statut"] == repository.REGROUPEE and a["cluster_id"] in groups_ok)
        for a in traitees)
    k.taux_correspondance_pct = pct(k.actualites_avec_opportunite_division, k.actualites_retenues_traitees)

    companies = {f.entreprise.nom for _, f in parsed}
    sourced = {f.entreprise.nom for _, f in parsed if f.entreprise.raison and f.entreprise.source.startswith("http")}
    k.entreprises_avec_opportunite = len(sourced)
    k.entreprises_sourcees_pct = pct(len(sourced), len(companies))

    k.fiches = len(parsed)
    latest = {r["fiche_id"]: bool(r["utile"]) for r in retours}  # trié par date : le dernier avis l'emporte
    k.fiches_notees, k.fiches_utiles = len(latest), sum(latest.values())
    k.taux_fiches_utiles_pct = pct(k.fiches_utiles, k.fiches_notees)

    calls, switches = Counter(), Counter()
    for a in articles:
        calls.update(json.loads(a["llm_fournisseurs"] or "{}"))
        switches.update(m.group(1) for b in json.loads(a["bascules_llm"] or "[]") if (m := _BASCULE.search(b)))
    gdelt, retries = Counter(), Counter()
    for p in passages:
        for o in json.loads(p["issues"] or "[]"):
            if o["source"] == "gdelt":
                (retries if o.get("tentative", 1) == 2 else gdelt)[o["issue"]] += 1
    k.sante = SanteCollecte(
        articles_par_source=dict(Counter(a["source_api"] or INCONNU for a in articles)),
        # Seules les fiches dont on sait ce que le LLM a lu (bases antérieures : non mesuré)
        fiches_titre_seul_pct=pct(sum(row["texte_analyse"] == "titre" for row, _ in parsed),
                                  sum(row["texte_analyse"] is not None for row, _ in parsed)),
        gdelt_issues={issue: gdelt.get(issue, 0) for issue in ("articles", "vide", "refus")},
        gdelt_secondes_tentatives={issue: retries.get(issue, 0) for issue in ("articles", "vide", "refus")},
        articles_regroupes=sum(a["statut"] == repository.REGROUPEE for a in articles),
        bascules_llm=dict(switches), appels_llm_par_fournisseur=dict(calls),
    )
    return k


def compute(debut: datetime | None = None, fin: datetime | None = None) -> KpiResponse:
    fin = fin or repository.now()
    debut = debut or fin - timedelta(days=30)
    articles, fiches, retours, passages = _load(debut, fin)
    days = sorted({_day(a["collecte_le"]) for a in articles} | {_day(r["cree_le"]) for r in retours}
                  | {_day(p["debut"]) for p in passages})
    by = defaultdict(lambda: ([], [], [], []))
    for a in articles:
        by[_day(a["collecte_le"])][0].append(a)
    for f in fiches:
        by[_day(f["collecte_le"])][1].append(f)
    for r in retours:
        by[_day(r["cree_le"])][2].append(r)
    for p in passages:
        by[_day(p["debut"])][3].append(p)
    return KpiResponse(
        debut=debut, fin=fin, genere_le=repository.now(), articles_en_attente=repository.pending_count(),
        total=_compute(None, articles, fiches, retours, passages),
        par_jour=[_compute(d, *by[d]) for d in days], definitions=DEFINITIONS,
    )


# ----------------------------------------------------------------------------------------
# Page HTML (aucune dépendance externe : SVG généré côté serveur)
# ----------------------------------------------------------------------------------------
def _fmt(v) -> str:
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:.1f}".replace(".", ",") + " %"
    if isinstance(v, dict):
        return ", ".join(f"{k} {n}" for k, n in v.items()) or "–"
    return str(v)


def _chart(title: str, days: list[str], series: list[tuple[str, list[float | None], str]], unit: str = "") -> str:
    """Petit graphique en lignes, en SVG ; une couleur par série, légende directe."""
    w, h, left, right, top, bottom = 420, 230, 44, 110, 32, 30
    values = [v for _, vals, _ in series for v in vals if v is not None]
    vmax = max(values + [1]) if unit != "%" else 100
    pw, ph = w - left - right, h - top - bottom
    x = (lambda i: left + (pw * i / (len(days) - 1) if len(days) > 1 else pw / 2))
    y = (lambda v: top + ph - ph * v / vmax)
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(title)}">',
             f'<text x="{left}" y="18" class="t">{html.escape(title)}</text>']
    for frac in (0, 0.5, 1):
        gy = top + ph - ph * frac
        parts.append(f'<line x1="{left}" x2="{left + pw}" y1="{gy}" y2="{gy}" class="g"/>'
                     f'<text x="{left - 6}" y="{gy + 4}" class="a" text-anchor="end">{vmax * frac:.0f}{unit}</text>')
    for i, d in enumerate(days):
        if len(days) <= 8 or i in (0, len(days) - 1) or i % max(1, len(days) // 6) == 0:
            parts.append(f'<text x="{x(i)}" y="{h - 8}" class="a" text-anchor="middle">{d[5:]}</text>')
    for name, vals, color in series:
        pts = [(x(i), y(v)) for i, v in enumerate(vals) if v is not None]
        if not pts:
            continue
        parts.append(f'<polyline fill="none" stroke="{color}" stroke-width="2" points="'
                     + " ".join(f"{px:.1f},{py:.1f}" for px, py in pts) + '"/>')
        parts += [f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3" fill="{color}"/>' for px, py in pts]
        lx, ly = pts[-1]
        parts.append(f'<text x="{lx + 8}" y="{ly + 4}" class="l" fill="{color}">{html.escape(name)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def render_html(k: KpiResponse) -> str:
    days = [d.jour for d in k.par_jour]
    t = k.total
    cards = [("Articles collectés", t.articles_collectes), ("Taux de pertinence", t.taux_pertinence_pct),
             ("Taux de correspondance", t.taux_correspondance_pct),
             ("Entreprises avec opportunité", t.entreprises_avec_opportunite),
             ("Entreprises sourcées", t.entreprises_sourcees_pct), ("Fiches utiles", t.taux_fiches_utiles_pct),
             ("En attente (file)", k.articles_en_attente), ("Fiches sur titre seul", t.sante.fiches_titre_seul_pct)]
    rows = "".join(
        f"<tr><td>{d.jour}</td><td>{d.articles_collectes}</td><td>{d.articles_pertinents}</td>"
        f"<td>{_fmt(d.taux_pertinence_pct)}</td><td>{_fmt(d.taux_correspondance_pct)}</td>"
        f"<td>{d.entreprises_avec_opportunite}</td><td>{d.fiches}</td><td>{_fmt(d.taux_fiches_utiles_pct)}</td>"
        f"<td>{_fmt(d.sante.articles_par_source)}</td><td>{_fmt(d.sante.gdelt_issues)}<br>"
        f"<small>2e essai : {_fmt(d.sante.gdelt_secondes_tentatives)}</small></td>"
        f"<td>{_fmt(d.sante.bascules_llm)}</td><td>{_fmt(d.sante.appels_llm_par_fournisseur)}</td></tr>"
        for d in reversed(k.par_jour))
    charts = ""
    if days:
        charts = (_chart("Articles par jour", days, [
                      ("collectés", [d.articles_collectes for d in k.par_jour], "var(--c1)"),
                      ("pertinents", [d.articles_pertinents for d in k.par_jour], "var(--c2)")])
                  + _chart("Taux par jour", days, [
                      ("correspondance", [d.taux_correspondance_pct for d in k.par_jour], "var(--c1)"),
                      ("fiches utiles", [d.taux_fiches_utiles_pct for d in k.par_jour], "var(--c3)")], unit="%")
                  + _chart("Réponses GDELT par jour", days, [
                      ("refus", [d.sante.gdelt_issues.get("refus", 0) for d in k.par_jour], "var(--c4)"),
                      ("vides", [d.sante.gdelt_issues.get("vide", 0) for d in k.par_jour], "var(--c2)"),
                      ("avec articles", [d.sante.gdelt_issues.get("articles", 0) for d in k.par_jour], "var(--c1)")]))
    defs = "".join(f"<dt>{html.escape(n)}</dt><dd>{html.escape(v)}</dd>" for n, v in k.definitions.items())
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Veille — KPI</title>
<style>
:root {{ --bg:#fff; --fg:#1d1d1f; --mute:#6e6e73; --line:#e5e5ea; --card:#f5f5f7;
  --c1:#2563eb; --c2:#16a34a; --c3:#d97706; --c4:#dc2626; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#111113; --fg:#f2f2f7; --mute:#a1a1aa; --line:#2c2c30;
  --card:#1c1c1f; --c1:#60a5fa; --c2:#4ade80; --c3:#fbbf24; --c4:#f87171; }} }}
body {{ font: 14px/1.45 system-ui, sans-serif; background: var(--bg); color: var(--fg); margin: 0 auto;
  padding: 16px; max-width: 1100px; }}
h1 {{ font-size: 20px; margin: 0 0 4px; }} .sub {{ color: var(--mute); margin-bottom: 16px; }}
form {{ display: flex; gap: 8px; flex-wrap: wrap; align-items: end; margin-bottom: 16px; }}
input, button {{ font: inherit; padding: 4px 8px; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 8px; margin-bottom: 16px; }}
.card {{ background: var(--card); border-radius: 8px; padding: 10px; }}
.card b {{ display: block; font-size: 20px; }} .card span {{ color: var(--mute); font-size: 12px; }}
.charts {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; }}
svg {{ width: 100%; height: auto; }} svg .t {{ font-weight: 600; fill: var(--fg); font-size: 15px; }}
svg .g {{ stroke: var(--line); }} svg .a {{ fill: var(--mute); font-size: 12px; }} svg .l {{ font-size: 13px; }}
.wrap {{ overflow-x: auto; }} table {{ border-collapse: collapse; width: 100%; font-size: 12px; margin-top: 16px; }}
th, td {{ border-bottom: 1px solid var(--line); padding: 6px; text-align: left; vertical-align: top; }}
dt {{ font-weight: 600; margin-top: 8px; }} dd {{ margin: 0; color: var(--mute); }}
</style></head><body>
<h1>Veille par impact — KPI</h1>
<div class="sub">Du {k.debut:%Y-%m-%d} au {k.fin:%Y-%m-%d} (UTC) · généré le {k.genere_le:%Y-%m-%d %H:%M} ·
<a href="/admin/kpis?debut={k.debut:%Y-%m-%d}&amp;fin={k.fin:%Y-%m-%d}">JSON</a></div>
<form method="get" action="/admin"><label>Début<br><input type="date" name="debut" value="{k.debut:%Y-%m-%d}"></label>
<label>Fin<br><input type="date" name="fin" value="{k.fin:%Y-%m-%d}"></label><button>Afficher</button></form>
<div class="cards">{"".join(f'<div class="card"><b>{_fmt(v)}</b><span>{html.escape(n)}</span></div>' for n, v in cards)}</div>
<div class="charts">{charts or "<p>Aucune donnée sur la période.</p>"}</div>
<div class="wrap"><table><thead><tr><th>Jour</th><th>Collectés</th><th>Pertinents</th><th>Pertinence</th>
<th>Correspondance</th><th>Entreprises</th><th>Fiches</th><th>Utiles</th><th>Sources</th><th>GDELT</th>
<th>Bascules LLM</th><th>Appels LLM</th></tr></thead><tbody>{rows}</tbody></table></div>
<h2 style="font-size:16px;margin-top:24px">Définitions et limites</h2><dl>{defs}</dl>
</body></html>"""
