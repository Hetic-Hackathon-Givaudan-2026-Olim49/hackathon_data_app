"""Construit la démo figée (data/demo/) à partir du jeu d'évaluation et des réponses Groq en cache.

À quoi il sert
    La démo présentée au jury repose sur les 20 actualités de eval/reference_set.json (texte complet
    relu sur la page), analysées par Groq (openai/gpt-oss-120b) lors de l'évaluation V3 du 01/12.
    Ce script reconstruit data/demo/ et data/demo_news.json à partir des réponses LLM déjà en cache
    (data/cache/llm/), SANS AUCUN NOUVEL APPEL LLM : il rejoue l'entrée exacte de POST /analyze
    (titre et texte relus sur la page), puis les règles de `python -m veille.demo build` (filtre,
    regroupement par événement, analyse du meneur de chaque groupe, contrôles de l'étape 5 inchangés).
    Aucune fiche n'est retouchée : les 52 fiches sont celles notées dans eval/hypotheses_to_rate.csv.

Garantie « aucun appel »
    veille.llm.call_provider est remplacé par une fonction qui lève une exception : une réponse
    absente du cache (page modifiée depuis l'évaluation, cache effacé) fait échouer la construction,
    et la démo existante n'est pas modifiée.

Comment le lancer (depuis la racine du dépôt, cache data/cache/llm/ présent)
    LLM_PROVIDER=groq LLM_FALLBACK=none GROQ_API_KEY= MISTRAL_API_KEY= \
        python scripts/demo_eval_groq.py --dry-run      # compte les réponses en cache, n'écrit rien
    LLM_PROVIDER=groq LLM_FALLBACK=none GROQ_API_KEY= MISTRAL_API_KEY= \
        python scripts/demo_eval_groq.py                # écrit data/demo/ et data/demo_news.json

    Réseau nécessaire (relecture des pages), Ollama nécessaire (embeddings bge-m3 du filtre).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "eval")]

import json
import logging
from datetime import datetime, timezone

from veille import llm, settings
from veille.models import AnalyzeRequest

DRY = "--dry-run" in sys.argv
MISSES = []


def no_call(provider, model, messages, schema, name):
    MISSES.append(name)
    raise llm.LLMUnavailable(f"appel LLM interdit (hors cache) : {provider}/{model} {name}", durable=True)


llm.call_provider = no_call

from veille import cluster, demo, match as step4  # noqa: E402
from veille.filter import get_filter  # noqa: E402
from veille.models import AnalyzeResponse, Diagnostic, OpportunitiesResponse  # noqa: E402
from veille.pipeline import _filter_languages, build_item, run_on_item  # noqa: E402

from run_eval import annotated_entries, request_body  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s — %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
print("fournisseur", settings.LLM_PROVIDER, "repli", settings.provider_chain())

entries = annotated_entries()
built = []
for e in entries:
    item, text, origine, notes = build_item(AnalyzeRequest.model_validate(request_body(e)))
    built.append((e["id"], item, text, origine, notes))
    print(e["id"], origine, len(text), item.titre[:70])
items = [b[1] for b in built]

filt = get_filter(_filter_languages(sorted({i.langue for i in items})))
vectors = filt.embedder([filt.text_of(i) for i in items])
results = filt.apply(items, vectors=vectors)
ranked = sorted(range(len(items)), key=lambda k: -results[k].score)
kept = [k for k in ranked if results[k].retenue]
def _aware(i):  # regroupement seulement : les dates du jeu d'éval sont sans fuseau
    return i.model_copy(update={"date": i.date.replace(tzinfo=timezone.utc)}) if i.date and i.date.tzinfo is None else i
groups = [[kept[j] for j in g] for g in cluster.group_in_memory([_aware(items[k]) for k in kept], [vectors[k] for k in kept])]
group_of = {g[0]: g for g in groups}
leaders = {g[0] for g in groups}
print(f"retenues {len(kept)}/{len(items)}, groupes {len(groups)} :",
      [[built[m][0] for m in g] for g in groups])

reference = step4.load_reference()
diag, fiches, responses, per_item = Diagnostic(), [], [], {}
for k in ranked:
    nid, item, text, origine, notes = built[k]
    item_diag = Diagnostic(erreurs=list(notes))
    response = AnalyzeResponse(mode="demo", actualite=item, filtre=results[k], diagnostic=item_diag)
    if k in leaders:
        analysis, companies, item_fiches = run_on_item(item, results[k], text, reference, item_diag, text_origin=origine)
        members = group_of[k]
        if len(members) > 1:
            groupe = cluster.groupe_of([items[m] for m in members])
            item_fiches = [f.model_copy(update={"groupe": groupe}) for f in item_fiches]
        response.analyse, response.entreprises, response.fiches = analysis, companies, item_fiches
        fiches.extend(item_fiches)
        per_item[nid] = len(item_fiches)
        for attr in ("json_valides", "json_invalides"):
            setattr(diag, attr, getattr(diag, attr) + getattr(item_diag, attr))
        diag.rejets_validation.extend(item_diag.rejets_validation)
        diag.erreurs.extend(item_diag.erreurs)
        diag.bascules_llm.extend(item_diag.bascules_llm)
        for tag, n in item_diag.llm_fournisseurs.items():
            diag.llm_fournisseurs[tag] = diag.llm_fournisseurs.get(tag, 0) + n
    responses.append(response)

print("appels hors cache :", len(MISSES), MISSES)
print("fiches par actualité :", per_item, "total", len(fiches))
print("rejets :", diag.rejets_validation)
print("fournisseurs :", diag.llm_fournisseurs, "erreurs :", diag.erreurs)
if MISSES or diag.erreurs and any("interdit" in e for e in diag.erreurs):
    sys.exit("Appel(s) hors cache : démo NON écrite.")
if DRY:
    sys.exit(0)

for old in demo.ANALYZE_DIR.glob("*.json"):
    old.unlink()
for r in responses:
    demo._write(demo.ANALYZE_DIR / f"{r.actualite.id}.json", r)
demo.NEWS_PATH.write_text(json.dumps({
    "_doc": "Jeu d'évaluation (eval/reference_set.json, 20 actualités réelles, texte complet relu sur la page), "
            "analysé par Groq (openai/gpt-oss-120b) lors de l'évaluation V3 du 2026-12-01 ; démo reconstruite le "
            f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC à partir des réponses en cache, sans nouvel appel LLM. "
            "Jeu figé pour DEMO_MODE.",
    "actualites": [json.loads(i.model_dump_json()) for i in items],
}, ensure_ascii=False, indent=1), encoding="utf-8")
demo._write(demo.OPPORTUNITIES_PATH, OpportunitiesResponse(
    mode="demo", requete=None, periode="jeu d'évaluation", langues=sorted({i.langue for i in items}),
    genere_le=datetime.now(timezone.utc), nb_collectees=len(items), nb_retenues=len(kept), fiches=fiches, diagnostic=diag))
print("démo écrite :", len(responses), "actualités,", len(fiches), "fiches")
