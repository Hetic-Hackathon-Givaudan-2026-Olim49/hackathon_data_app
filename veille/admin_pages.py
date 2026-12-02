"""Pages du back-office sans calcul propre : santé de la collecte et retours des commerciaux.

Affichage seul de données existantes (table `passages`, santé déjà calculée par veille.kpi,
table `retours`). Aucune nouvelle métrique.
"""

from __future__ import annotations

import html
from collections import Counter

from veille import admin_ui
from veille.admin_ui import fmt, link
from veille.models import KpiResponse


def _when(value: str | None) -> str:
    return html.escape((value or "–")[:16].replace("T", " "))


def _issues(issues: list[dict]) -> str:
    """Réponses des sources pour un passage : « gdelt : articles 3, refus 1 (2e essai : articles 1) »."""
    by_source: dict[str, tuple[Counter, Counter]] = {}
    for o in issues:
        first, second = by_source.setdefault(o.get("source", "?"), (Counter(), Counter()))
        (second if o.get("tentative", 1) == 2 else first)[o.get("issue", "?")] += 1
    parts = []
    for source, (first, second) in by_source.items():
        txt = f"{html.escape(source)} : {fmt(dict(first))}"
        if second:
            txt += f" <span class=m>(2e essai : {fmt(dict(second))})</span>"
        parts.append(txt)
    return "<br>".join(parts) or "–"


def render_sante(k: KpiResponse, passages: list[dict]) -> str:
    s = k.total.sante
    cards = [("En attente (file)", k.articles_en_attente), ("Articles collectés", k.total.articles_collectes),
             ("Articles regroupés", s.articles_regroupes), ("Fiches sur titre seul", s.fiches_titre_seul_pct)]
    totals = [("Articles par source", s.articles_par_source),
              ("Réponses GDELT (1re tentative)", s.gdelt_issues),
              ("Requêtes GDELT retentées en fin de passage (2e tentative)", s.gdelt_secondes_tentatives),
              ("Appels LLM par fournisseur", s.appels_llm_par_fournisseur),
              ("Bascules LLM (par fournisseur quitté)", s.bascules_llm)]
    rows = "".join(
        f"<tr><td>{_when(p['debut'])}<br><span class=m>→ {_when(p['fin'])}</span></td><td>{html.escape(p['type'])}</td>"
        f"<td>{_when(p['depuis'])}</td><td>{p['nb_collectes']}</td><td>{p['nb_nouveaux']}</td><td>{p['nb_retenus']}</td>"
        f"<td>{p['nb_non_vises']}</td><td>{_issues(p['issues'])}</td>"
        f"<td>{'<br>'.join(html.escape(e) for e in p['erreurs']) or '–'}</td></tr>" for p in passages)
    table = ("<table><thead><tr><th>Passage</th><th>Type</th><th>Collecte depuis</th><th>Collectés</th>"
             "<th>Nouveaux</th><th>Retenus</th><th>Non visés</th><th>Réponses des sources</th><th>Erreurs</th>"
             f"</tr></thead><tbody>{rows}</tbody></table>" if passages
             else "<p>Aucun passage de collecte sur la période.</p>")
    q = f"debut={k.debut:%Y-%m-%d}&amp;fin={k.fin:%Y-%m-%d}"
    body = f"""<h1>Santé de la collecte</h1>
<div class="sub">Du {k.debut:%Y-%m-%d} au {k.fin:%Y-%m-%d} (UTC) · <a href="/admin/sante/data?{q}">JSON</a></div>
<form method="get" action="/admin/sante"><label>Début<br><input type="date" name="debut" value="{k.debut:%Y-%m-%d}"></label>
<label>Fin<br><input type="date" name="fin" value="{k.fin:%Y-%m-%d}"></label><button>Afficher</button></form>
<div class="cards">{"".join(f'<div class="card"><b>{fmt(v)}</b><span>{html.escape(n)}</span></div>' for n, v in cards)}</div>
<div class="wrap"><table><tbody>{"".join(f"<tr><th>{html.escape(n)}</th><td>{fmt(v)}</td></tr>" for n, v in totals)}</tbody></table></div>
<h2>Passages ({len(passages)})</h2>
<div class="m">« continu » : collecte en arrière-plan ; « demande » : appel à /opportunities. « Non visés » :
articles pertinents qu'aucun profil actif ne cible. Refus GDELT : limite de débit ou erreur ; la requête est
retentée en fin de passage, puis Google News prend le relais. Si aucune requête GDELT d'un passage
ne ramène d'article, Google News complète aussi les requêtes vides.</div>
<div class="wrap">{table}</div>
<h2>Définitions</h2><dl>{"".join(f"<dt>{html.escape(n)}</dt><dd>{html.escape(v)}</dd>" for n, v in k.definitions.items()
                                  if n in ("fiches_titre_seul_pct", "gdelt_issues", "gdelt_secondes_tentatives", "bascules_llm"))}</dl>"""
    return admin_ui.page("Veille — santé de la collecte", "/admin/sante", body)


def render_retours(rows: list[dict], debut: str | None, fin: str | None) -> str:
    lines = "".join(
        f"<tr><td>{_when(r['cree_le'])}</td>"
        f"<td class={'ok' if r['utile'] else 'ko'}>{'Utile' if r['utile'] else 'Pas utile'}"
        f"{'' if r['dernier'] else '<br><span class=m>remplacé par un avis plus récent</span>'}</td>"
        f"<td>{html.escape(r['commentaire'] or '–')}</td><td>{html.escape(r['profil_id'] or '–')}</td>"
        f"<td>{html.escape(r['entreprise'] or '–')}</td>"
        f"<td>{link(r['titre_signal'] or r['fiche_id'], r['url_signal'])}<br><span class=m>{html.escape(r['fiche_id'])}"
        f" · signal du {_when(r['date_signal'])[:10]}</span></td></tr>" for r in rows)
    table = ("<table><thead><tr><th>Date</th><th>Avis</th><th>Commentaire</th><th>Profil</th><th>Entreprise</th>"
             f"<th>Fiche concernée</th></tr></thead><tbody>{lines}</tbody></table>" if rows
             else "<p>Aucun retour sur la période.</p>")
    q = "&amp;".join(f"{n}={html.escape(v)}" for n, v in (("debut", debut), ("fin", fin)) if v)
    body = f"""<h1>Retours des commerciaux</h1>
<div class="sub">{len(rows)} avis, les plus récents d'abord · <a href="/admin/retours/data{'?' + q if q else ''}">JSON</a></div>
<form method="get" action="/admin/retours"><label>Début<br><input type="date" name="debut" value="{html.escape(debut or '')}"></label>
<label>Fin<br><input type="date" name="fin" value="{html.escape(fin or '')}"></label><button>Afficher</button></form>
<div class="m">Tous les avis sont conservés ; le KPI « fiches utiles » retient le dernier avis de chaque fiche.
Les commentaires ne sont jamais envoyés au LLM.</div>
<div class="wrap">{table}</div>"""
    return admin_ui.page("Veille — retours des commerciaux", "/admin/retours", body)
