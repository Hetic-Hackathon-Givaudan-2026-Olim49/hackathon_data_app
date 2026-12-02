"""Étape 1 — collecte : une requête par famille et par langue, fusion, déduplication.

Stratégie de sources :
- GDELT est la source principale ;
- si GDELT échoue pour une requête (limite de débit, panne), Google News RSS prend le relais
  pour CETTE requête (même interface, même cache, même déduplication) ;
- si AUCUNE requête GDELT du passage ne ramène d'article (toutes « vide », ou refusées), Google
  News complète les requêtes vides : un GDELT muet sur tout un passage est traité comme un refus ;
- GNews (si GNEWS_API_KEY est défini) s'ajoute aux résultats pour enrichir les descriptions.
"""

from __future__ import annotations

import logging
from datetime import datetime

from veille import settings
from veille.collect.base import NewsSource, deduplicate
from veille.models import Actualite

log = logging.getLogger(__name__)


def default_queries(language: str) -> list[str]:
    """Requêtes par défaut des 4 familles (data/families.json) pour une langue."""
    from veille.filter import HORS_PERIMETRE, load_families

    return [spec["requetes_gdelt"][language] for name, spec in load_families().items()
            if name != HORS_PERIMETRE and language in spec.get("requetes_gdelt", {})]


def get_sources() -> tuple[NewsSource, NewsSource | None, list[NewsSource]]:
    """(principale, repli, complémentaires)."""
    from veille.collect.gdelt import GdeltSource
    from veille.collect.googlenews import GoogleNewsSource

    extra: list[NewsSource] = []
    if settings.GNEWS_API_KEY:
        try:
            from veille.collect.gnews import GNewsSource

            extra.append(GNewsSource(settings.GNEWS_API_KEY))
        except ImportError:
            log.info("Connecteur GNews non disponible dans cette version.")
    return GdeltSource(), GoogleNewsSource(), extra


def _search(source: NewsSource, q: str, language: str, timespan: str, max_records: int,
            since: datetime | None = None, outcomes: list[dict] | None = None, tentative: int = 1) -> list[Actualite]:
    def note(issue: str, n: int) -> None:
        if outcomes is not None:
            outcomes.append({"source": source.name, "langue": language, "issue": issue, "articles": n,
                             "tentative": tentative})
    try:
        items = (source.search(q, language, timespan, max_records) if since is None
                 else source.search(q, language, timespan, max_records, since=since))
    except Exception:
        note("refus", 0)
        raise
    note(getattr(source, "last_outcome", None) or ("articles" if items else "vide"), len(items))
    return items


def collect(query: str | None, languages: list[str], timespan: str, max_records: int,
            sources: tuple[NewsSource, NewsSource | None, list[NewsSource]] | None = None,
            since: datetime | None = None, outcomes: list[dict] | None = None,
            ) -> tuple[list[Actualite], list[str]]:
    """Retourne (actualités dédupliquées, erreurs/avertissements). Une panne n'arrête pas la collecte.

    `since`    : collecte continue, uniquement les articles depuis cet instant.
    `outcomes` : si fourni, reçoit l'issue de chaque requête (articles / vide / refus, et `tentative`
                 1 ou 2) pour les KPI.

    Une requête refusée par la source principale n'est pas basculée tout de suite : elle est
    retentée une seconde fois EN FIN DE PASSAGE (le temps écoulé laisse retomber la limite de débit),
    et ce n'est qu'en cas de second refus qu'elle passe au repli (Google News).

    Si aucune requête de la source principale n'a ramené d'article sur tout le passage, les requêtes
    revenues vides passent elles aussi au repli (même logique que pour un refus).
    """
    primary, fallback, extra = sources if sources is not None else get_sources()
    kw = {"since": since, "outcomes": outcomes}
    items: list[Actualite] = []
    errors: list[str] = []
    deferred: list[tuple[str, str]] = []
    empty: list[tuple[str, str]] = []  # requêtes de la source principale revenues sans article
    primary_found = 0
    for language in languages:
        for q in ([query] if query else default_queries(language)):
            try:
                found = _search(primary, q, language, timespan, max_records, **kw)
                items.extend(found)
                primary_found += len(found)
                if not found:
                    empty.append((language, q))
            except Exception as exc:  # limite de débit, réseau, requête refusée…
                log.warning("Collecte %s (%s) en échec : %s — nouvel essai en fin de passage.",
                            primary.name, language, exc)
                deferred.append((language, q))
            for source in extra:
                try:
                    items.extend(_search(source, q, language, timespan, max_records, **kw))
                except Exception as exc:
                    log.warning("Collecte %s (%s) en échec : %s", source.name, language, exc)
                    errors.append(f"{source.name}/{language} : {exc}")
    for language, q in deferred:
        try:
            found = _search(primary, q, language, timespan, max_records, tentative=2, **kw)
            items.extend(found)
            primary_found += len(found)
            if not found:
                empty.append((language, q))
            log.info("Collecte %s (%s) : seconde tentative réussie.", primary.name, language)
            continue
        except Exception as exc:
            log.warning("Collecte %s (%s) : seconde tentative en échec : %s", primary.name, language, exc)
            errors.append(f"{primary.name}/{language} : {exc} (2 tentatives)")
        if fallback is not None:
            try:
                items.extend(_search(fallback, q, language, timespan, max_records, **kw))
                errors[-1] += f" → repli {fallback.name} OK"
            except Exception as exc2:
                log.error("Repli %s (%s) en échec : %s", fallback.name, language, exc2)
                errors.append(f"{fallback.name}/{language} : {exc2}")
    if empty and not primary_found and fallback is not None:
        log.warning("Collecte %s : aucune requête n'a ramené d'article (%d vides) — repli %s.",
                    primary.name, len(empty), fallback.name)
        errors.append(f"{primary.name} : aucune requête n'a ramené d'article ({len(empty)} vides) "
                      f"→ repli {fallback.name}")
        for language, q in empty:
            try:
                items.extend(_search(fallback, q, language, timespan, max_records, **kw))
            except Exception as exc2:
                log.error("Repli %s (%s) en échec : %s", fallback.name, language, exc2)
                errors.append(f"{fallback.name}/{language} : {exc2}")
    unique = deduplicate(items)
    log.info("Collecte : %d articles, %d après déduplication.", len(items), len(unique))
    return unique, errors
