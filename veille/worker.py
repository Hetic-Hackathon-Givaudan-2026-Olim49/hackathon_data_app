"""Collecte continue : un passage toutes les COLLECT_INTERVAL_MINUTES, puis analyse en file d'attente.

    python -m veille.worker           # boucle continue (sans l'API)
    python -m veille.worker --once    # un passage de collecte puis vide la file, et s'arrête
    CONTINUOUS_MODE=true python -m veille.api   # même boucle, dans un thread de l'API

Un passage :
1. collecte les articles vus par GDELT depuis le dernier passage (horodatage persistant en SQLite),
   avec COLLECT_OVERLAP_MINUTES (180) de recouvrement : GDELT rend un article consultable environ
   2 h après sa `seendate`. Les articles déjà en base sont ignorés : seuls les nouveaux sont traités ;
2. ignore les articles déjà vus, filtre les nouveaux (étape 2, union des profils actifs) ;
3. place les retenus dans la file d'attente (SQLite, statut « en_attente »).

La file est traitée en SÉQUENCE, un article à la fois, par score décroissant : tous les articles
pertinents sont analysés, au rythme permis par le fournisseur LLM. Aucun plafond par passage :
si la file n'est pas vide quand le passage suivant arrive, la collecte s'exécute (même thread,
jamais deux analyses en parallèle) et les nouveaux articles rejoignent la file.

Si le LLM est indisponible, l'article reste en attente et la file est reprise plus tard. Si la
collecte ou le filtre échoue, l'horodatage n'avance pas : la fenêtre sera couverte au passage suivant.
"""

from __future__ import annotations

import argparse
import logging
import threading
from datetime import datetime, timedelta

from fastapi import HTTPException

from veille import cluster, profiles, repository, settings
from veille.repository import ANALYSEE, ERREUR, REGROUPEE, now

log = logging.getLogger(__name__)

STATE_LAST = "derniere_collecte"
LLM_RETRY_S = 60


class Worker:
    def __init__(self, stop: threading.Event | None = None):
        self.stop = stop or threading.Event()
        self.llm_down_until: datetime | None = None

    # ---- Collecte ---------------------------------------------------------------------
    def since(self, start: datetime) -> datetime:
        last = repository.get_state(STATE_LAST)
        if last:
            return datetime.fromisoformat(last) - timedelta(minutes=settings.COLLECT_OVERLAP_MINUTES)
        return start - timedelta(hours=settings.COLLECT_INITIAL_HOURS)

    def collect_once(self) -> int:
        """Un passage de collecte. Retourne le nombre d'articles ajoutés à la file."""
        from veille.collect import collect
        from veille.filter import get_filter
        from veille.pipeline import _filter_languages

        start = now()
        since = self.since(start)
        issues: list[dict] = []
        items, errors = collect(None, settings.NEWS_LANGUAGES, "1d", settings.COLLECT_MAX_ARTICLES,
                                since=since, outcomes=issues)
        known = repository.known_ids([i.id for i in items])
        new = [i for i in items if i.id not in known]
        retenus = non_vises = 0
        try:
            if new:
                ciblage = profiles.current()
                filt = get_filter(_filter_languages(settings.NEWS_LANGUAGES))
                vectors = filt.embedder([filt.text_of(i) for i in new])
                results = filt.apply(new, ciblage.familles, vectors=vectors)
                for item, filtre, vector in zip(new, results, vectors):
                    repository.save_article(item, filtre, repository.statut_for(filtre), when=start)
                    if filtre.retenue:  # regroupement par événement (même embedding que le filtre)
                        cluster.assign(item, vector)
                    retenus += filtre.retenue
                    non_vises += not filtre.visee
        except Exception as exc:  # embeddings indisponibles : on n'avance pas l'horodatage
            log.error("Collecte continue : filtre indisponible (%s) ; fenêtre reprise au prochain passage.", exc)
            errors.append(f"filtre : {exc}")
            repository.record_passage(start, since, len(items), 0, 0, 0, issues, errors)
            return 0
        all_refused = bool(issues) and all(o["issue"] == "refus" for o in issues)
        if not all_refused:  # si toutes les sources ont refusé, on retentera la même fenêtre
            repository.set_state(STATE_LAST, repository.iso(start))
        repository.record_passage(start, since, len(items), len(new), retenus, non_vises, issues, errors)
        log.info("Passage : %d collectés depuis %s, %d nouveaux, %d en file (%d non ciblés) ; file : %d.",
                 len(items), f"{since:%Y-%m-%d %H:%M}", len(new), retenus, non_vises, repository.pending_count())
        return retenus

    # ---- File d'attente ---------------------------------------------------------------
    def process_next(self) -> bool:
        """Analyse l'article le mieux noté de la file. False si la file est vide ou le LLM indisponible."""
        from veille import match as step4
        from veille.models import Diagnostic
        from veille.pipeline import run_on_item

        if self.llm_down_until and now() < self.llm_down_until:
            return False
        nxt = repository.next_pending()
        if nxt is None:
            return False
        item, filtre = nxt
        group = cluster.cluster_of(item.id)
        if group and cluster.analysed_in_group(group, item.id):
            # Même événement qu'un article déjà analysé : une seule analyse LLM par groupe.
            repository.mark(item.id, REGROUPEE)
            log.info("File : « %s » regroupé avec %s (pas de nouvelle analyse).", item.titre[:60], group)
            return True
        diag = Diagnostic()
        try:
            analysis, _, fiches = run_on_item(item, filtre, None, step4.load_reference(), diag, profiles.current())
        except HTTPException as exc:  # aucun fournisseur LLM : l'article reste en attente
            log.warning("File : LLM indisponible (%s) ; reprise dans %d s.", exc.detail, LLM_RETRY_S)
            self.llm_down_until = now() + timedelta(seconds=LLM_RETRY_S)
            return False
        except Exception as exc:
            log.exception("File : échec sur « %s ».", item.titre[:80])
            repository.mark(item.id, ERREUR, str(exc)[:300])
            return True
        if analysis is None:  # sortie LLM invalide : tracée, on passe au suivant
            repository.mark(item.id, ERREUR, "; ".join(diag.erreurs)[:300], diag=diag)
            return True
        repository.save_fiches(item.id, fiches)
        repository.mark(item.id, ANALYSEE, diag=diag)
        log.info("File : « %s » → %d fiche(s) ; reste %d.", item.titre[:60], len(fiches), repository.pending_count())
        return True

    # ---- Boucle -----------------------------------------------------------------------
    def run(self, once: bool = False) -> None:
        interval = timedelta(minutes=settings.COLLECT_INTERVAL_MINUTES)
        next_collect = now()
        while not self.stop.is_set():
            if now() >= next_collect:
                try:
                    self.collect_once()
                except Exception:  # une panne ne doit jamais arrêter la boucle
                    log.exception("Collecte continue : passage en échec.")
                next_collect = now() + interval
            worked = self.process_next()
            if once and not worked:
                return
            if not worked:  # file vide ou LLM indisponible : on attend le prochain événement
                wait = min((next_collect - now()).total_seconds(), LLM_RETRY_S)
                self.stop.wait(max(wait, 1))


def enabled() -> bool:
    return settings.CONTINUOUS_MODE and not settings.DEMO_MODE and not settings.DUMMY_MODE


def start_thread() -> tuple[threading.Thread, threading.Event] | None:
    """Démarre la boucle dans un thread de l'API si CONTINUOUS_MODE=true (jamais en démo / dummy)."""
    if not enabled():
        if settings.CONTINUOUS_MODE:
            log.info("CONTINUOUS_MODE ignoré : DEMO_MODE ou DUMMY_MODE actif.")
        return None
    stop = threading.Event()
    thread = threading.Thread(target=Worker(stop).run, name="collecte-continue", daemon=True)
    thread.start()
    log.info("Collecte continue démarrée : un passage toutes les %.0f min.", settings.COLLECT_INTERVAL_MINUTES)
    return thread, stop


def main() -> None:
    logging.basicConfig(level=settings.LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s — %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description="Collecte continue (veille par impact).")
    parser.add_argument("--once", action="store_true", help="un passage, vide la file, puis s'arrête")
    args = parser.parse_args()
    if settings.DEMO_MODE or settings.DUMMY_MODE:
        raise SystemExit("Collecte continue désactivée en DEMO_MODE / DUMMY_MODE.")
    profiles.ensure_default()
    try:
        Worker().run(once=args.once)
    except KeyboardInterrupt:
        log.info("Arrêt demandé.")


if __name__ == "__main__":
    main()
