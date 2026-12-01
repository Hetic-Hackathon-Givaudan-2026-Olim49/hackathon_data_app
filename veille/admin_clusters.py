"""Page GET /admin/clusters : annotation des paires incertaines et calibrage du seuil de regroupement.

Page autonome (aucune ressource externe) ; les boutons appellent les endpoints JSON de l'API.
"""

from __future__ import annotations

import html
import json

from veille import cluster, settings


def _link(title: str, media: str | None, url: str | None) -> str:
    label = html.escape(title)
    src = html.escape(media or "source inconnue")
    if url and url.startswith("http"):
        return f'{label}<br><a href="{html.escape(url)}" target="_blank" rel="noopener">{src}</a>'
    return f"{label}<br><span class=m>{src}</span>"


def render() -> str:
    current = cluster.threshold()
    proposal = cluster.best_threshold(cluster.labelled_pairs())
    queue = cluster.review_queue()
    if proposal:
        prop_html = (f"<b>{proposal['seuil']:.3f}</b> — {proposal['erreurs']} erreur(s) sur {proposal['paires']} paires "
                     f"annotées, dont {proposal['humaines']} par un humain (avis humain prioritaire sur celui du LLM). "
                     f'<button onclick="appliquer({proposal["seuil"]})">Appliquer ce seuil</button>')
    else:
        prop_html = "Aucune paire annotée : lancez <code>python -m veille.cluster preannoter --demo</code>."
    rows = []
    for p in queue:
        llm = {None: "–", 1: "même événement", 0: "différent"}[p["avis_llm"]]
        why = html.escape(p["justification_llm"] or "")
        rows.append(
            f'<tr id="r{html.escape(p["cle"])}"><td>{p["similarite"]:.3f}</td>'
            f"<td>{_link(p['titre_a'], p['media_a'], p['url_a'])}</td><td>{_link(p['titre_b'], p['media_b'], p['url_b'])}</td>"
            f'<td>{llm}<br><span class=m>{why}</span></td><td class=b>'
            f"<button onclick='avis({json.dumps(p['cle'])}, true)'>Même événement</button>"
            f"<button onclick='avis({json.dumps(p['cle'])}, false)'>Différent</button></td></tr>")
    table = ("<table><thead><tr><th>Similarité</th><th>Article A</th><th>Article B</th><th>Proposition du LLM</th>"
             f"<th>Votre avis</th></tr></thead><tbody>{''.join(rows)}</tbody></table>" if rows
             else "<p>Aucune paire incertaine à annoter pour l'instant.</p>")
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Veille — regroupement</title>
<style>
:root {{ --bg:#fff; --fg:#1d1d1f; --mute:#6e6e73; --line:#e5e5ea; --card:#f5f5f7; --acc:#2563eb; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#111113; --fg:#f2f2f7; --mute:#a1a1aa; --line:#2c2c30;
  --card:#1c1c1f; --acc:#60a5fa; }} }}
body {{ font: 14px/1.45 system-ui, sans-serif; background: var(--bg); color: var(--fg); margin: 0 auto;
  padding: 16px; max-width: 1100px; }}
h1 {{ font-size: 20px; margin: 0 0 4px; }} .m {{ color: var(--mute); font-size: 12px; }}
.card {{ background: var(--card); border-radius: 8px; padding: 12px; margin: 12px 0; }}
button {{ font: inherit; padding: 4px 10px; margin: 2px; cursor: pointer; }}
.wrap {{ overflow-x: auto; }} table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
th, td {{ border-bottom: 1px solid var(--line); padding: 8px 6px; text-align: left; vertical-align: top; }}
td.b {{ white-space: nowrap; }} a {{ color: var(--acc); }} tr.done {{ opacity: .35; }}
</style></head><body>
<h1>Regroupement par événement — calibrage</h1>
<div class="m">Deux articles du même événement sont regroupés si la similarité de leurs titres (bge-m3)
dépasse le seuil, sur une fenêtre de {settings.CLUSTER_WINDOW_HOURS:.0f} h. Ce jugement ne demande pas
d'expertise métier : chaque avis améliore le seuil. · <a href="/admin">KPI</a></div>
<div class="card">Seuil appliqué : <b>{current:.3f}</b> (défaut {settings.CLUSTER_THRESHOLD:.2f})<br>
Seuil proposé : {prop_html}<br><span class="m">Le seuil n'est jamais modifié automatiquement.</span></div>
<h2 style="font-size:16px">Paires incertaines (similarité {settings.CLUSTER_REVIEW_MIN:.2f} – {settings.CLUSTER_REVIEW_MAX:.2f}), sans avis humain</h2>
<div class="wrap">{table}</div>
<script>
async function avis(cle, meme) {{
  const r = await fetch('/admin/clusters/avis', {{method: 'POST', headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{cle: cle, meme: meme}})}});
  if (r.ok) {{ document.getElementById('r' + cle).classList.add('done'); }} else {{ alert('Échec : ' + r.status); }}
}}
async function appliquer(seuil) {{
  if (!confirm('Appliquer le seuil ' + seuil + ' au regroupement ?')) return;
  const r = await fetch('/admin/clusters/seuil', {{method: 'POST', headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{seuil: seuil}})}});
  if (r.ok) {{ location.reload(); }} else {{ alert('Échec : ' + r.status); }}
}}
</script></body></html>"""
