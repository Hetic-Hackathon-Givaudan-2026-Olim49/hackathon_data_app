"""Orchestration du pipeline (étapes 1 à 5) et assemblage des fiches finales."""

from __future__ import annotations

import logging
import re
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup
from fastapi import HTTPException

from veille import analyze as step3
from veille import demo, match as step4, opportunities as step5, settings
from veille.collect import collect
from veille.collect.article import extract_text, fallback_text, fetch_article_text
from veille.collect.base import news_id
from veille.filter import get_filter, load_families
from veille.llm import LLMError, LLMStats, LLMUnavailable
from veille import cluster, profiles, repository
from veille.profiles import TOUT, Ciblage
from veille.models import (
    Actualite,
    AnalyzeRequest,
    AnalyzeResponse,
    Diagnostic,
    EntrepriseConcernee,
    FicheOpportunite,
    HypotheseOpportunite,
    Mode,
    ProfilCiblage,
    OpportunitiesResponse,
    ResultatFiltre,
    Signal,
    Source,
    Analyse,
)

log = logging.getLogger(__name__)


# ----------------------------------------------------------------------------------------
# Entrée de /analyze
# ----------------------------------------------------------------------------------------
def _media_of(url: str) -> str:
    return urlsplit(url).netloc.lower().removeprefix("www.") or "inconnu"


MAX_TITLE_LEN = 300  # titre saisi, utilisé seulement en repli


def fetch_page(url: str) -> tuple[str | None, str | None]:
    """(titre, texte) lus sur la page publique de l'article ; (None, None) si elle est inaccessible.
    Le texte vaut None s'il est trop court (paywall, consentement cookies, page JavaScript)."""
    if "news.google.com" in url:  # redirection JavaScript : la page n'est pas l'article
        return None, None
    try:
        response = httpx.get(url, timeout=settings.ARTICLE_TIMEOUT_S, follow_redirects=True,
                             headers={"User-Agent": "Mozilla/5.0 (compatible; veille-par-impact/2.0)"})
        response.raise_for_status()
    except httpx.HTTPError as exc:
        log.info("Page inaccessible (%s) : %s", exc.__class__.__name__, url)
        return None, None
    soup = BeautifulSoup(response.text, "html.parser")
    og = soup.find("meta", property="og:title")
    title = (og.get("content") if og else None) or (soup.title.string if soup.title else None)
    title = title.strip() if title and len(title.strip()) >= 3 else None
    text = extract_text(response.text)
    return title, (text if len(text) >= 200 else None)


def build_item(req: AnalyzeRequest) -> tuple[Actualite, str, str, list[str]]:
    """(actualité, texte à analyser, origine du texte, remarques pour le diagnostic).

    Le titre et le texte sont relus sur la page publique de l'article. Les champs saisis ne
    servent qu'en repli : le titre (tronqué à MAX_TITLE_LEN) si la page est inaccessible ; le
    texte uniquement avec un LLM local (jamais envoyé à un fournisseur hébergé).
    """
    notes: list[str] = []
    if req.actualite:
        a = req.actualite
        url = str(a.url)
        page_title, page_text = fetch_page(url)
        if page_title:
            titre = page_title
        else:
            titre = a.titre.strip()[:MAX_TITLE_LEN]
            notes.append("Titre relu impossible (page inaccessible) : titre saisi utilisé en repli.")
        item = Actualite(
            id=news_id(url), titre=titre, url=url, media=a.media or _media_of(url), date=a.date,
            langue=(a.langue or settings.NEWS_LANGUAGES[0]).lower(), source_api="manuel",
        )
        if page_text:
            if a.texte:
                notes.append("`texte` fourni ignoré : texte relu sur la page de l'article.")
            return item, page_text, "article", notes
        if a.texte and not settings.is_hosted(settings.LLM_PROVIDER):
            return item, a.texte, "fourni", notes
        if a.texte:
            notes.append("`texte` fourni ignoré (fournisseur LLM hébergé) : analyse sur le titre seul.")
        return item, fallback_text(item), "titre", notes
    url = str(req.url)
    page_title, page_text = fetch_page(url)
    if not page_title:
        raise HTTPException(502, "Titre introuvable : page inaccessible ou sans titre. "
                                 "Fournissez plutôt `actualite` avec le titre (utilisé en repli).")
    item = Actualite(id=news_id(url), titre=page_title, url=url, media=_media_of(url),
                     langue=settings.NEWS_LANGUAGES[0], source_api="manuel")
    if page_text:
        return item, page_text, "article", notes
    return item, fallback_text(item), "titre", notes


def _filter_languages(extra: list[str] | None = None) -> tuple[str, ...]:
    available = {lang for name, spec in load_families().items() for lang in spec["descriptions"]}
    langs = list(dict.fromkeys(settings.NEWS_LANGUAGES + (extra or [])))
    return tuple(sorted(l for l in langs if l in available)) or ("french",)


# ----------------------------------------------------------------------------------------
# Fiches
# ----------------------------------------------------------------------------------------
def _slug(text: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def build_fiches(item: Actualite, filtre: ResultatFiltre, analysis: Analyse,
                 companies: list[EntrepriseConcernee], opps: list[HypotheseOpportunite]) -> list[FicheOpportunite]:
    by_name = {c.nom: c for c in companies}
    fiches = []
    for opp in opps:
        company = by_name[opp.entreprise]
        fiches.append(FicheOpportunite(
            id=f"{item.id}--{_slug(company.nom)}",
            signal=Signal(titre=item.titre, media=item.media, date=item.date, url=item.url),
            famille=filtre.famille,
            score_filtre=filtre.score,
            ce_que_ca_implique=analysis.hypotheses.resume,
            faits=analysis.faits,
            chaine_impact=analysis.hypotheses.chaine_impact,
            entreprise=company,
            opportunite=opp,
            question_a_poser=opp.question_client,
            confiance=opp.confiance,
            sources=[
                Source(type="article", libelle=f"{item.media} — {item.titre}", url=item.url),
                Source(type="base_entreprises", libelle=f"Référence {company.nom} (Open Food/Beauty Facts)",
                       url=company.source),
            ],
        ))
    return fiches


def select_diverse(kept: list[tuple[Actualite, ResultatFiltre]], n: int) -> list[tuple[Actualite, ResultatFiltre]]:
    """Les n meilleures actualités en alternant les familles (la meilleure de chaque famille d'abord),
    pour qu'une famille très représentée (ex. tendances parfum) n'occupe pas toutes les analyses."""
    by_family: dict[str, list] = {}
    for item, filtre in sorted(kept, key=lambda x: -x[1].score):
        by_family.setdefault(filtre.famille or "", []).append((item, filtre))
    queues = sorted(by_family.values(), key=lambda q: -q[0][1].score)
    selected = []
    while len(selected) < n and any(queues):
        for queue in queues:
            if queue and len(selected) < n:
                selected.append(queue.pop(0))
    return selected


def cap_confidence(value: str) -> str:
    return "moyen" if value == "élevé" else value


# ----------------------------------------------------------------------------------------
# Étapes 3 → 5 pour une actualité retenue
# ----------------------------------------------------------------------------------------
def run_on_item(item: Actualite, filtre: ResultatFiltre, text: str | None, reference: list[dict],
                diag: Diagnostic, ciblage: Ciblage = TOUT, text_origin: str = "fourni",
                ) -> tuple[Analyse | None, list[EntrepriseConcernee], list[FicheOpportunite]]:
    """Étapes 3 à 5 pour une actualité retenue, restreintes à l'union des profils actifs (`ciblage`)."""
    stats = LLMStats()
    try:
        if text is None:
            text, origine = fetch_article_text(item)
            log.info("Texte de « %s » : %s (%d car.)", item.titre[:60], origine, len(text))
        else:
            origine = text_origin
        diag.texte_analyse = origine
        analysis = step3.analyze(item, filtre.famille, text, stats, diag.rejets_validation)
        companies = step4.match(analysis.hypotheses, reference, limit=settings.MAX_COMPANIES_PER_NEWS,
                                title=item.titre, article_url=item.url, famille=filtre.famille,
                                categories_ciblees=ciblage.categories())
        log.info("Jointure : %d entreprise(s) pour « %s »", len(companies), item.titre[:60])
        opps = step5.hypothesize(item.titre, analysis, companies, reference, stats, diag.rejets_validation,
                                 types_cibles=ciblage.types, article_date=item.date)
        if origine == "titre":  # règle déterministe : un titre seul ne justifie jamais une confiance élevée
            analysis.hypotheses.confiance = cap_confidence(analysis.hypotheses.confiance)
            for opp in opps:
                opp.confiance = cap_confidence(opp.confiance)
        return analysis, companies, build_fiches(item, filtre, analysis, companies, opps)
    except LLMUnavailable as exc:
        raise HTTPException(502, str(exc)) from exc
    except LLMError as exc:
        log.error("LLM : %s", exc)
        diag.erreurs.append(str(exc))
        return None, [], []
    finally:
        merge_stats(diag, stats)


def _merge_diag(total: Diagnostic, part: Diagnostic) -> None:
    total.json_valides += part.json_valides
    total.json_invalides += part.json_invalides
    total.rejets_validation.extend(part.rejets_validation)
    total.erreurs.extend(part.erreurs)
    total.bascules_llm.extend(part.bascules_llm)
    total.texte_analyse = part.texte_analyse or total.texte_analyse
    for tag, n in part.llm_fournisseurs.items():
        total.llm_fournisseurs[tag] = total.llm_fournisseurs.get(tag, 0) + n


def merge_stats(diag: Diagnostic, stats: LLMStats) -> None:
    diag.json_valides += stats.valides
    diag.json_invalides += stats.invalides
    diag.erreurs.extend(stats.erreurs)
    diag.bascules_llm.extend(stats.bascules)
    for tag, n in stats.fournisseurs.items():
        diag.llm_fournisseurs[tag] = diag.llm_fournisseurs.get(tag, 0) + n


# ----------------------------------------------------------------------------------------
# Points d'entrée de l'API
# ----------------------------------------------------------------------------------------
def analyze(req: AnalyzeRequest, mode: Mode = "live") -> AnalyzeResponse:
    if mode == "demo":
        return demo.replay_analyze(req)
    item, text, origine, notes = build_item(req)
    diag = Diagnostic(erreurs=notes)
    ciblage = profiles.current()
    try:
        filtre = get_filter(_filter_languages([item.langue])).apply([item], ciblage.familles)[0]
    except Exception as exc:  # Ollama / ChromaDB indisponibles
        raise HTTPException(502, f"Filtre indisponible (embeddings {settings.EMBED_MODEL}) : {exc}") from exc
    response = AnalyzeResponse(mode=mode, actualite=item, filtre=filtre, diagnostic=diag)
    if not filtre.retenue and not req.forcer:
        why = "aucun profil actif ne cible sa famille" if not filtre.visee else "score ou hors périmètre"
        log.info("Écartée par le filtre (%s ; %.3f, seuil %.2f) : %s", why, filtre.score, filtre.seuil, item.titre)
        _persist(item, filtre, repository.statut_for(filtre), [])
        return response
    analysis, companies, fiches = run_on_item(item, filtre, text, step4.load_reference(), diag, ciblage, text_origin=origine)
    response.analyse, response.entreprises, response.fiches = analysis, companies, fiches
    _persist(item, filtre, repository.ANALYSEE if analysis else repository.ERREUR, fiches, diag)
    return response


def _set_cluster(article_ids: list[str], cluster_id: str) -> None:
    try:
        repository.set_cluster(article_ids, cluster_id)
    except Exception as exc:  # pragma: no cover
        log.warning("Groupe non enregistré (%s).", exc)


def _persist(item: Actualite, filtre: ResultatFiltre, statut: str, fiches: list[FicheOpportunite],
             diag: Diagnostic | None = None) -> None:
    """Les traitements à la demande alimentent le même stockage que la collecte continue
    (rapports, KPI, retours). Un échec de stockage ne fait jamais échouer la réponse."""
    try:
        repository.save_result(item, filtre, statut, fiches, diag)
    except Exception as exc:  # pragma: no cover - disque plein, base verrouillée…
        log.warning("Stockage impossible (%s) : résultat non enregistré.", exc)


def opportunities(query: str | None, timespan: str, languages: list[str], max_articles: int,
                  max_fiches: int, max_actualites: int = 5, mode: Mode = "live",
                  profil: ProfilCiblage | None = None) -> OpportunitiesResponse:
    """Pipeline sur l'union des profils actifs ; `profil` filtre uniquement la restitution."""
    if mode == "demo":
        return demo.replay_opportunities(query, timespan, languages)
    diag = Diagnostic()
    started, issues = repository.now(), []
    items, errors = collect(query, languages, timespan, max_articles, outcomes=issues)
    diag.erreurs.extend(errors)
    ciblage = profiles.current()
    try:
        filt = get_filter(_filter_languages(languages))
        vectors = filt.embedder([filt.text_of(i) for i in items]) if items else []
        results = filt.apply(items, ciblage.familles, vectors=vectors)
    except Exception as exc:
        raise HTTPException(502, f"Filtre indisponible (embeddings {settings.EMBED_MODEL}) : {exc}") from exc
    order = sorted((k for k, r in enumerate(results) if r.retenue), key=lambda k: -results[k].score)
    kept = [(items[k], results[k]) for k in order]
    # Regroupement par événement : une seule analyse par groupe, sur son article le mieux noté.
    groups = [[order[j] for j in g] for g in cluster.group_in_memory([items[k] for k in order],
                                                                      [vectors[k] for k in order])]
    group_of = {members[0]: members for members in groups}
    leaders = [(items[g[0]], results[g[0]]) for g in groups]
    log.info("Filtre : %d/%d retenues (%d pertinentes mais non ciblées), %d événements ; analyse des %d meilleurs. "
             "Ciblage : %s", len(kept), len(items), sum(not r.visee for r in results), len(groups),
             min(len(groups), max_actualites), profiles.dumps(ciblage))
    reference = step4.load_reference()
    fiches: list[FicheOpportunite] = []
    analysed: set[str] = set()
    index = {item.id: k for k, item in enumerate(items)}
    for item, filtre in select_diverse(leaders, max_actualites):
        item_diag = Diagnostic()
        analysis, _, item_fiches = run_on_item(item, filtre, None, reference, item_diag, ciblage)
        _merge_diag(diag, item_diag)
        analysed.add(item.id)
        members = group_of[index[item.id]]
        if len(members) > 1:  # informatif : n'intervient pas dans l'ordre des fiches
            groupe = cluster.groupe_of([items[k] for k in members])
            item_fiches = [f.model_copy(update={"groupe": groupe}) for f in item_fiches]
        _persist(item, filtre, repository.ANALYSEE if analysis else repository.ERREUR, item_fiches, item_diag)
        for k in members[1:]:
            _persist(items[k], results[k], repository.REGROUPEE, [])
        _set_cluster([items[k].id for k in members], item.id)
        analysed.update(items[k].id for k in members)
        fiches.extend(profiles.filter_fiches(item_fiches, profil))
        if len(fiches) >= max_fiches:
            break
    for item, filtre in zip(items, results):  # le reste est conservé pour les KPI
        if item.id not in analysed:
            _persist(item, filtre, repository.NON_ANALYSEE if filtre.retenue else repository.statut_for(filtre), [])
    try:
        repository.record_passage(started, None, len(items), len(items), len(kept),
                                  sum(not r.visee for r in results), issues, errors, type_="demande")
    except Exception as exc:  # pragma: no cover
        log.warning("Passage non enregistré (%s).", exc)
    return OpportunitiesResponse(
        mode=mode, profil_id=profil.id if profil else None, requete=query, periode=timespan, langues=languages, genere_le=datetime.now(timezone.utc),
        nb_collectees=len(items), nb_retenues=len(kept), fiches=fiches[:max_fiches], diagnostic=diag,
    )
