"""Connecteur GDELT DOC 2.0 (gratuit, sans clé).

Doc : https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/
- mode=artlist, format=json ; la langue est filtrée dans la requête (`sourcelang:french`) ;
- GDELT demande au plus ~1 requête / 5 s : limiteur global + backoff si GDELT le signale
  (il répond alors HTTP 200 avec un message texte au lieu du JSON) ;
- les réponses sont mises en cache sur disque (TTL configurable).
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import httpx

from veille import settings
from veille.collect.base import NewsSource, news_id
from veille.collect.cache import DiskCache
from veille.models import Actualite
from veille.ratelimit import RateLimiter  # noqa: F401  (réexporté : tests et compatibilité)

log = logging.getLogger(__name__)

_RATE_LIMIT_MARKER = "limit requests"


class GdeltError(RuntimeError):
    pass


_LIMITER = RateLimiter(settings.GDELT_MIN_INTERVAL_S, "GDELT")


def _parse_date(raw: str | None) -> datetime | None:
    try:
        return datetime.strptime(raw, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc) if raw else None
    except ValueError:
        return None


def parse_articles(payload: dict) -> list[Actualite]:
    """Convertit la réponse JSON `artlist` de GDELT en `Actualite`."""
    items = []
    for art in payload.get("articles") or []:
        url, title = art.get("url"), (art.get("title") or "").strip()
        if not url or not title:
            continue
        items.append(Actualite(
            id=news_id(url),
            titre=title,
            url=url,
            media=art.get("domain") or "inconnu",
            date=_parse_date(art.get("seendate")),
            langue=(art.get("language") or "inconnu").lower(),
            pays_media=art.get("sourcecountry") or "inconnu",
            source_api="gdelt",
        ))
    return items


# Issue d'une requête, distinguée dans les journaux et les KPI de collecte :
ARTICLES, VIDE, REFUS = "articles", "vide", "refus"


class GdeltSource(NewsSource):
    """Trois issues possibles par requête (attribut `last_outcome`) :
    - "articles" : réponse JSON avec des articles ;
    - "vide"     : corps vide ou `{}` — aucun résultat sur la fenêtre, c'est normal ;
    - "refus"    : limite de débit (message en TEXTE BRUT « Please limit requests to one every
                   5 seconds… », ou HTTP 429) persistante, requête refusée ou erreur. Lève GdeltError :
                   jamais confondu avec « zéro article ».
    Au moins GDELT_MIN_INTERVAL_S (5 s) entre deux requêtes, via un limiteur partagé par toutes les
    instances : les requêtes des différentes familles et langues d'un même passage sont espacées.
    """

    name = "gdelt"

    def __init__(self, client: httpx.Client | None = None, cache: DiskCache | None = None,
                 limiter: RateLimiter | None = None, max_retries: int = 2, sleep=time.sleep):
        self.client = client or httpx.Client(timeout=settings.HTTP_TIMEOUT_S,
                                             headers={"User-Agent": "veille-par-impact/2.0"})
        self.cache = cache if cache is not None else DiskCache(settings.CACHE_DIR / "gdelt", ttl_s=3600)
        self.limiter = limiter or _LIMITER
        self.max_retries = max_retries
        self.sleep = sleep
        self.last_outcome: str | None = None

    def build_params(self, query: str, language: str, timespan: str, max_records: int,
                     since: datetime | None = None) -> dict:
        full_query = f"{query} sourcelang:{language}" if language else query
        params = {
            "query": full_query,
            "mode": "artlist",
            "format": "json",
            "maxrecords": str(min(max(max_records, 1), 250)),
            "sort": "datedesc",
        }
        if since is not None:  # collecte continue : uniquement depuis le dernier passage
            params["startdatetime"] = since.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")
        else:
            params["timespan"] = timespan
        return params

    def _fetch(self, params: dict) -> dict:
        for attempt in range(self.max_retries + 1):
            self.limiter.wait()
            try:
                response = self.client.get(settings.GDELT_URL, params=params)
            except httpx.HTTPError as exc:
                if attempt == self.max_retries:
                    self.last_outcome = REFUS
                    raise GdeltError(f"GDELT injoignable : {exc}") from exc
                log.warning("GDELT : erreur réseau (%s), nouvel essai.", exc.__class__.__name__)
                continue
            text = response.text.strip()
            if response.status_code == 429 or _RATE_LIMIT_MARKER in text[:200].lower():
                if attempt == self.max_retries:
                    self.last_outcome = REFUS
                    raise GdeltError("GDELT : limite de débit dépassée après plusieurs essais (réponse texte brut).")
                backoff = max(settings.GDELT_MIN_INTERVAL_S, 5.0) * 2 ** attempt  # 5 s, 10 s, 20 s…
                log.warning("GDELT : limite de débit (« %s »), attente %.0f s (essai %d/%d).",
                            text[:60], backoff, attempt + 1, self.max_retries)
                self.sleep(backoff)
                continue
            if response.status_code >= 400:
                self.last_outcome = REFUS
                raise GdeltError(f"GDELT HTTP {response.status_code} : {text[:200]}")
            if not text:
                return {}  # corps vide : aucun résultat
            try:
                return response.json()
            except ValueError as exc:
                # Requête refusée (mot trop court, syntaxe…) : GDELT répond en texte brut
                self.last_outcome = REFUS
                raise GdeltError(f"GDELT a refusé la requête : {text[:200]}") from exc
        raise GdeltError("GDELT : échec après plusieurs essais.")  # pragma: no cover

    def search(self, query: str, language: str, timespan: str = "7d", max_records: int = 50,
               since: datetime | None = None) -> list[Actualite]:
        self.last_outcome = None
        params = self.build_params(query, language, timespan, max_records, since)
        use_cache = since is None  # fenêtres glissantes de la collecte continue : jamais rejouées
        key = DiskCache.key("gdelt", params)
        payload = self.cache.get(key) if use_cache else None
        if payload is None:
            log.info("GDELT ← %s (%s, %s)", query[:80], language, params.get("timespan") or f"depuis {since:%H:%M}")
            payload = self._fetch(params)
            if use_cache:
                self.cache.set(key, payload)
        else:
            log.info("GDELT (cache) ← %s (%s, %s)", query[:80], language, timespan)
        items = parse_articles(payload)
        self.last_outcome = ARTICLES if items else VIDE
        log.info("GDELT → %s (%d articles)", self.last_outcome, len(items))
        return items
