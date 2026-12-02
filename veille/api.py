"""API « Veille par impact ».

Lancement (depuis la racine du repo) :
    python -m veille.api
    # ou : uvicorn veille.api:app --host 0.0.0.0 --port 8001
Swagger : http://localhost:8001/docs   — contrat brut : /openapi.json

Modes (variables d'environnement, ou `?dummy=true` par requête) :
- DUMMY_MODE=true : réponses factices conformes au contrat, aucun calcul ;
- DEMO_MODE=true  : rejoue les sorties précalculées de data/demo/, sans réseau ;
- sinon           : pipeline live (GDELT + Ollama).
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware

from datetime import datetime, timedelta, timezone

from veille import __version__, admin_clusters, admin_pages, admin_ui, check_env, cluster, demo, dummy, kpi, profiles, repository, settings, worker
from veille.models import (
    AnalyzeRequest,
    AnalyzeResponse,
    HealthResponse,
    Mode,
    OpportunitiesResponse,
    ProfilCiblage,
    KpiResponse,
    ProfilCiblageEntree,
    AvisPaire,
    Doublon,
    ReportResponse,
    SeuilRegroupement,
    RetourEntree,
    RetourReponse,
)

logging.basicConfig(level=settings.LOG_LEVEL, format="%(asctime)s %(levelname)-7s %(name)s — %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("veille.api")

# Exemples OpenAPI générés à partir du mode dummy : ils sont donc toujours conformes au contrat.
_EX_ANALYZE = dummy.analyze(AnalyzeRequest(url="https://example.org/dummy/article")).model_dump(mode="json")
_EX_OPPORTUNITIES = dummy.opportunities("édulcorant", "7d", ["french"]).model_dump(mode="json")


@asynccontextmanager
async def lifespan(app: FastAPI):
    report = check_env.check()
    check_env.log_report(report)
    app.state.env_report = report
    profiles.ensure_default()  # crée data/veille.db et le profil « tout » au premier lancement
    log.info("API prête — mode %s — réglages : %s", _default_mode(), settings.summary())
    background = worker.start_thread()  # CONTINUOUS_MODE=true (jamais en démo / dummy)
    yield
    if background:
        background[1].set()
        background[0].join(timeout=10)


app = FastAPI(
    title="Veille par impact — API",
    version=__version__,
    lifespan=lifespan,
    description=(
        "Brique Data du hackathon Givaudan (thématique 01). Détecte les actualités qui impactent "
        "les produits des clients **sans forcément les citer**, puis propose des hypothèses "
        "d'opportunités sourcées.\n\n"
        "Pipeline : **1. collecte** (GDELT) → **2. filtre** (embeddings, sans LLM) → "
        "**3. analyse implicite** (LLM) → **4. jointure entreprises** (déterministe) → "
        "**5. hypothèses d'opportunités** (LLM).\n\n"
        "Chaque fiche contient ses `sources` (article + base d'entreprises). Les champs `faits` "
        "sont vérifiables ; `chaine_impact` et `opportunite` sont des hypothèses avec une `confiance`.\n\n"
        "**Mode dummy** : ajoutez `?dummy=true` à n'importe quel endpoint (ou `DUMMY_MODE=true`) "
        "pour obtenir une réponse factice conforme au contrat.\n\n"
        "**Via ngrok** : ajoutez l'en-tête `ngrok-skip-browser-warning: 1` aux appels programmatiques."
    ),
    openapi_tags=[
        {"name": "veille", "description": "Pipeline de veille par impact."},
        {"name": "profils", "description": "Profils de ciblage des commerciaux. Le pipeline tourne une seule "
                                            "fois sur l'union des profils actifs ; `profil_id` filtre la restitution."},
        {"name": "back-office", "description": "Back-office Data (KPI, santé de la collecte, regroupement, retours). "
                                               "Jeton obligatoire : en-tête `X-Admin-Token` (ou /admin?token=… dans un navigateur)."},
        {"name": "système", "description": "État du service."},
    ],
)

# Le front de l'équipe Tech peut être servi depuis n'importe quel domaine (ngrok, localhost…).
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
# Back-office : toutes les routes /admin… exigent le jeton ADMIN_TOKEN (voir veille/admin_ui.py).
app.middleware("http")(admin_ui.guard)


def _default_mode() -> Mode:
    if settings.DUMMY_MODE:
        return "dummy"
    return "demo" if settings.DEMO_MODE else "live"


def _mode(dummy_param: bool) -> Mode:
    return "dummy" if dummy_param else _default_mode()


def _pipeline():
    """Import tardif : le mode dummy ne dépend ni d'Ollama ni de ChromaDB."""
    try:
        from veille import pipeline
    except ImportError as exc:
        raise HTTPException(501, f"Pipeline indisponible ({exc}). Utilisez `?dummy=true` en attendant.") from exc
    return pipeline


@app.get("/health", response_model=HealthResponse, tags=["système"])
def health(dummy: bool = Query(False, description="Ignoré : présent pour l'homogénéité des appels.")):
    """État du service : Ollama, modèles, mode actif, réglages effectifs (sans secret)."""
    report = check_env.check()
    collections: dict[str, int] = {}
    if report["ollama_joignable"] and _default_mode() == "live":
        try:
            from veille import rag_bridge

            client = rag_bridge.chroma_client()
            names = {c.name for c in client.list_collections()}
            for name in (settings.FAMILIES_COLLECTION, settings.COMPANIES_COLLECTION):
                collections[name] = client.get_collection(name).count() if name in names else 0
        except Exception as exc:  # ChromaDB absente ou corrompue : on le signale sans planter
            report["messages"].append(f"ChromaDB illisible : {exc}")
    ok = report["ok"] or _default_mode() != "live"
    return HealthResponse(
        statut="ok" if ok else "degrade",
        mode=_default_mode(),
        version=__version__,
        ollama={k: report[k] for k in ("ollama_host", "ollama_joignable", "modeles_presents", "modeles_manquants")},
        reglages={**settings.summary(), "llm_disponibles": report["llm_disponibles"]},
        collections=collections,
        messages=report["messages"],
    )


@app.post(
    "/analyze",
    response_model=AnalyzeResponse,
    tags=["veille"],
    responses={200: {"content": {"application/json": {"example": _EX_ANALYZE}}},
               422: {"description": "Requête invalide (ni `actualite` ni `url`, ou les deux)."},
               502: {"description": "Ollama ou la source d'actualité a échoué."}},
)
def analyze(req: AnalyzeRequest, dummy: bool = Query(False, description="Réponse factice conforme au contrat.")):
    """Analyse **une** actualité (objet `actualite` ou simple `url`) à travers les étapes 2 à 5.

    Si le filtre l'écarte, la réponse contient le score mais pas d'analyse (sauf `forcer=true`).
    """
    mode = _mode(dummy)
    if mode == "dummy":
        return dummy_module.analyze(req)
    start = time.perf_counter()
    response = _pipeline().analyze(req, mode=mode)
    response.diagnostic.duree_s = round(time.perf_counter() - start, 2)
    return response


@app.get(
    "/opportunities",
    response_model=OpportunitiesResponse,
    tags=["veille"],
    responses={200: {"content": {"application/json": {"example": _EX_OPPORTUNITIES}}},
               502: {"description": "Ollama ou GDELT a échoué."}},
)
def opportunities(
    q: str | None = Query(None, description="Mots-clés GDELT. Vide : requêtes par défaut des 4 familles.",
                          examples=["édulcorant"]),
    periode: str = Query("7d", pattern=r"^\d+(min|h|d|w|m)$", description="Fenêtre GDELT : 24h, 3d, 7d, 2w…"),
    langues: str | None = Query(None, description="Ex. `french,english`. Défaut : NEWS_LANGUAGES."),
    max_articles: int = Query(50, ge=1, le=250, description="Articles collectés par requête et par langue."),
    max_fiches: int = Query(20, ge=1, le=100),
    max_actualites: int = Query(5, ge=1, le=30, description="Actualités retenues analysées par le LLM. "
                                "Les autres restent comptées dans `nb_retenues`."),
    profil_id: str | None = Query(None, description="Ne renvoie que les fiches de ce profil (voir /profiles). "
                                  "Vide : toutes les fiches.", examples=["tout"]),
    dummy: bool = Query(False, description="Réponse factice conforme au contrat."),
):
    """Pipeline complet sur une requête et une période : collecte → filtre → analyse → jointure → hypothèses.

    En mode live, compter environ une minute par actualité analysée (LLM local). En mode démo, la réponse
    figée est renvoyée telle quelle (les paramètres sont ignorés).
    """
    lang_list = [x.strip().lower() for x in langues.split(",")] if langues else settings.NEWS_LANGUAGES
    profil = _profile_or_404(profil_id) if profil_id else None
    mode = _mode(dummy)
    if mode == "dummy":
        response = dummy_module.opportunities(q, periode, lang_list)
    else:
        start = time.perf_counter()
        response = _pipeline().opportunities(q, periode, lang_list, max_articles, max_fiches, max_actualites,
                                             mode=mode, profil=profil)
        response.diagnostic.duree_s = round(time.perf_counter() - start, 2)
    # Filtrage à la restitution (idempotent ; nécessaire pour les modes démo et dummy)
    response.fiches = profiles.filter_fiches(response.fiches, profil)
    response.profil_id = profil.id if profil else None
    return response


@app.get("/report", response_model=ReportResponse, tags=["veille"],
         responses={422: {"description": "Paramètre invalide, ou période inversée (debut > fin)."}})
def report(
    profil_id: str | None = Query(None, description="Ne renvoie que les fiches de ce profil.", examples=["tout"]),
    debut: datetime | None = Query(None, description="Date du signal ≥ debut (ISO 8601).", examples=["2026-11-01"]),
    fin: datetime | None = Query(None, description="Date du signal ≤ fin (ISO 8601).", examples=["2026-12-31"]),
    limite: int = Query(100, ge=1, le=1000),
    dummy: bool = Query(False, description="Réponse factice conforme au contrat."),
):
    """Fiches déjà calculées (collecte continue + appels à la demande), sans relancer le pipeline.

    Lecture seule et instantanée. En mode démo : les fiches du jeu figé.
    """
    profil = _profile_or_404(profil_id) if profil_id else None
    debut, fin = _check_order(_utc(debut), _utc(fin))
    mode = _mode(dummy)
    pending = 0
    if mode == "dummy":
        fiches = dummy_module.opportunities(None, "7d", settings.NEWS_LANGUAGES).fiches
    elif mode == "demo":
        fiches = demo.replay_opportunities(None, "7d", settings.NEWS_LANGUAGES).fiches
    else:
        # Une seule fiche par événement et par entreprise, avec la liste des sources du groupe.
        fiches = cluster.one_per_event(repository.list_fiches_with_groups(debut, fin))
        pending = repository.pending_count()
    if mode != "live":  # jeux figés : filtrage par date en mémoire
        fiches = [f for f in fiches if _in_window(f.signal.date, debut, fin)]
    fiches = profiles.filter_fiches(fiches, profil)[:limite]
    return ReportResponse(mode=mode, profil_id=profil.id if profil else None, debut=debut, fin=fin,
                          genere_le=datetime.now(timezone.utc), nb_fiches=len(fiches),
                          articles_en_attente=pending, fiches=fiches)


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _check_order(debut: datetime | None, fin: datetime | None) -> tuple[datetime | None, datetime | None]:
    """422 explicite si la période est inversée (sinon : réponse vide sans explication)."""
    if debut is not None and fin is not None and debut > fin:
        raise HTTPException(422, f"Période inversée : debut ({debut.isoformat()}) est postérieur à fin "
                                 f"({fin.isoformat()}). Inversez les deux dates.")
    return debut, fin


def _in_window(date: datetime | None, debut: datetime | None, fin: datetime | None) -> bool:
    if date is None:
        return debut is None and fin is None
    date = _utc(date)
    return (debut is None or date >= debut) and (fin is None or date <= fin)


@app.post("/opportunities/{fiche_id}/feedback", response_model=RetourReponse, status_code=201, tags=["veille"],
          responses={404: {"description": "Fiche ou profil inconnu."},
                     409: {"description": "Mode démo : les fiches figées ne sont pas en base."}})
def feedback(fiche_id: str, retour: RetourEntree, dummy: bool = Query(False, description="Réponse factice.")):
    """Avis d'un commercial sur une fiche (`id` d'une fiche de /report ou /opportunities) : utile ou non.

    Alimente le KPI « fiches jugées utiles » (dernier avis par fiche). Aucune donnée personnelle n'est
    stockée en dehors d'un identifiant de profil facultatif ; le commentaire n'est jamais envoyé au LLM.
    """
    mode = _mode(dummy)
    if retour.profil_id:
        _profile_or_404(retour.profil_id)
    if mode == "dummy":
        return RetourReponse(id=0, fiche_id=fiche_id, utile=retour.utile, profil_id=retour.profil_id,
                             cree_le=datetime.now(timezone.utc))
    if mode == "demo":
        raise HTTPException(409, "Mode démo : les fiches figées ne sont pas en base, le retour n'est pas enregistré.")
    if not repository.fiche_exists(fiche_id):
        raise HTTPException(404, f"Fiche inconnue : {fiche_id}. Voir GET /report.")
    return repository.save_feedback(fiche_id, retour.utile, retour.commentaire, retour.profil_id)


# ----------------------------------------------------------------------------------------
# Back-office : KPI
# ----------------------------------------------------------------------------------------
def _period(debut: datetime | None, fin: datetime | None) -> tuple[datetime | None, datetime | None]:
    """Une date sans heure en `fin` couvre toute la journée."""
    debut, fin = _utc(debut), _utc(fin)
    if fin is not None and (fin.hour, fin.minute, fin.second, fin.microsecond) == (0, 0, 0, 0):
        fin = fin + timedelta(days=1) - timedelta(microseconds=1)
    return debut, fin


@app.get("/admin/kpis", response_model=KpiResponse, tags=["back-office"],
         responses={422: {"description": "Paramètre invalide, ou période inversée (debut > fin)."}})
def admin_kpis(
    debut: datetime | None = Query(None, description="Début (ISO 8601). Défaut : fin − 30 jours.", examples=["2026-11-01"]),
    fin: datetime | None = Query(None, description="Fin (ISO 8601, une date seule couvre la journée). Défaut : maintenant.",
                                 examples=["2026-12-01"]),
):
    """KPI par jour et sur la période : pertinence, correspondance actualité / offre, entreprises,
    fiches utiles, et santé de la collecte (sources, réponses GDELT, bascules LLM, file d'attente).
    Les définitions et limites de chaque KPI sont renvoyées dans `definitions`."""
    return kpi.compute(*_check_order(*_period(debut, fin)))


@app.get("/admin", response_class=HTMLResponse, tags=["back-office"])
def admin_page(debut: datetime | None = Query(None), fin: datetime | None = Query(None)):
    """Page HTML autonome (tableau + courbes par jour), sans dépendance externe."""
    return HTMLResponse(kpi.render_html(kpi.compute(*_period(debut, fin))))


# ----------------------------------------------------------------------------------------
# Back-office : calibrage du regroupement par événement
# ----------------------------------------------------------------------------------------
@app.get("/admin/clusters", response_class=HTMLResponse, tags=["back-office"])
def admin_clusters_page():
    """Paires incertaines à annoter (même événement / différent), proposition du LLM, seuil proposé
    et bouton « appliquer ce seuil ». Page autonome."""
    return HTMLResponse(admin_clusters.render())


@app.get("/admin/clusters/data", tags=["back-office"])
def admin_clusters_data():
    """Même contenu que la page, en JSON : seuil appliqué, seuil proposé, paires à annoter, doublons signalés."""
    return {"seuil_applique": cluster.threshold(), "seuil_defaut": settings.CLUSTER_THRESHOLD,
            "proposition": cluster.best_threshold(cluster.labelled_pairs()), "paires": cluster.review_queue(),
            "doublons": cluster.duplicate_pairs()}


@app.post("/admin/clusters/avis", status_code=204, tags=["back-office"])
def admin_clusters_avis(avis: AvisPaire):
    """Avis humain sur une paire (source = « humain », prioritaire sur l'avis du LLM)."""
    if not cluster.pair_exists(avis.cle):
        raise HTTPException(404, f"Paire inconnue : {avis.cle}")
    cluster.annotate(avis.cle, avis.meme, "humain")


@app.post("/admin/clusters/seuil", tags=["back-office"])
def admin_clusters_seuil(body: SeuilRegroupement):
    """Applique un seuil de regroupement (action explicite : jamais automatique)."""
    cluster.apply_threshold(body.seuil)
    return {"seuil_applique": cluster.threshold()}


# ----------------------------------------------------------------------------------------
# Back-office : santé de la collecte et retours des commerciaux (affichage de l'existant)
# ----------------------------------------------------------------------------------------
@app.get("/admin/sante/data", tags=["back-office"])
def admin_sante_data(debut: datetime | None = Query(None, description="Début (ISO 8601). Défaut : fin − 30 jours."),
                     fin: datetime | None = Query(None, description="Fin (ISO 8601). Défaut : maintenant."),
                     limite: int = Query(100, ge=1, le=500, description="Passages renvoyés au plus.")):
    """Santé de la collecte : totaux de la période (calculés par les KPI) et passages de collecte."""
    k = kpi.compute(*_period(debut, fin))
    return {"debut": k.debut, "fin": k.fin, "articles_en_attente": k.articles_en_attente, "sante": k.total.sante,
            "passages": repository.list_passages(k.debut, k.fin, limite)}


@app.get("/admin/sante", response_class=HTMLResponse, tags=["back-office"])
def admin_sante_page(debut: datetime | None = Query(None), fin: datetime | None = Query(None)):
    """Page HTML : passages de collecte, réponses des sources, bascules et appels LLM."""
    k = kpi.compute(*_period(debut, fin))
    return HTMLResponse(admin_pages.render_sante(k, repository.list_passages(k.debut, k.fin)))


@app.get("/admin/retours/data", tags=["back-office"])
def admin_retours_data(debut: datetime | None = Query(None, description="Retours à partir de cette date (ISO 8601)."),
                       fin: datetime | None = Query(None, description="Retours jusqu'à cette date (ISO 8601)."),
                       limite: int = Query(200, ge=1, le=1000)):
    """Retours des commerciaux (avis, commentaire, date, profil, fiche concernée), les plus récents d'abord."""
    rows = repository.list_feedback(*_period(debut, fin), limite)
    return {"nb_retours": len(rows), "retours": rows}


@app.get("/admin/retours", response_class=HTMLResponse, tags=["back-office"])
def admin_retours_page(debut: datetime | None = Query(None), fin: datetime | None = Query(None)):
    """Page HTML des retours des commerciaux."""
    rows = repository.list_feedback(*_period(debut, fin))
    return HTMLResponse(admin_pages.render_retours(rows, debut and f"{debut:%Y-%m-%d}", fin and f"{fin:%Y-%m-%d}"))


@app.get(admin_ui.LOGOUT_PATH, response_class=HTMLResponse, tags=["back-office"])
def admin_logout():
    """Efface le cookie du back-office (traité par le contrôle d'accès)."""
    return HTMLResponse("")


@app.post("/opportunities/{fiche_id}/doublon", status_code=201, tags=["veille"],
          responses={404: {"description": "Fiche inconnue."}, 422: {"description": "Même article."}})
def doublon(fiche_id: str, body: Doublon):
    """Signale que deux fiches décrivent le même événement. Crée une paire annotée « même
    événement » (source = humain), utilisée pour calibrer le seuil de regroupement."""
    a, b = repository.article_of_fiche(fiche_id), repository.article_of_fiche(body.fiche_id)
    if a is None or b is None:
        raise HTTPException(404, f"Fiche inconnue : {fiche_id if a is None else body.fiche_id}")
    if a["id"] == b["id"]:
        raise HTTPException(422, "Les deux fiches viennent du même article.")
    if a["embedding"] is None or b["embedding"] is None:
        from veille import rag_bridge

        a["embedding"], b["embedding"] = rag_bridge.embed([a["titre"], b["titre"]])
    key = cluster.record_pair(a, b, cluster.cosine(a["embedding"], b["embedding"]), "doublon")
    cluster.annotate(key, True, "humain", cluster.DOUBLON_NOTE)
    return {"cle": key}


# ----------------------------------------------------------------------------------------
# Profils de ciblage
# ----------------------------------------------------------------------------------------
def _profile_or_404(profil_id: str) -> ProfilCiblage:
    try:
        return profiles.get_profile(profil_id)
    except profiles.ProfilIntrouvable as exc:
        raise HTTPException(404, f"Profil inconnu : {profil_id}. Voir GET /profiles.") from exc


@app.get("/profiles", response_model=list[ProfilCiblage], tags=["profils"])
def list_profiles():
    """Tous les profils (le profil « tout », sans restriction, existe toujours)."""
    return profiles.list_profiles()


@app.post("/profiles", response_model=ProfilCiblage, status_code=201, tags=["profils"])
def create_profile(entree: ProfilCiblageEntree):
    """Crée un profil. Listes vides = aucune restriction sur ce critère. Aucune donnée personnelle."""
    return profiles.create_profile(entree)


@app.get("/profiles/{profil_id}", response_model=ProfilCiblage, tags=["profils"])
def get_profile(profil_id: str):
    return _profile_or_404(profil_id)


@app.put("/profiles/{profil_id}", response_model=ProfilCiblage, tags=["profils"])
def update_profile(profil_id: str, entree: ProfilCiblageEntree):
    """Remplace un profil (y compris « tout », qu'on peut désactiver avec `actif: false`)."""
    _profile_or_404(profil_id)
    return profiles.update_profile(profil_id, entree)


@app.delete("/profiles/{profil_id}", status_code=204, tags=["profils"])
def delete_profile(profil_id: str):
    _profile_or_404(profil_id)
    try:
        profiles.delete_profile(profil_id)
    except profiles.ProfilProtege as exc:
        raise HTTPException(409, str(exc)) from exc


# Le paramètre de requête s'appelle `dummy` : on garde un alias vers le module.
dummy_module = dummy


def main() -> None:
    import uvicorn

    uvicorn.run(
        "veille.api:app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        proxy_headers=True,          # derrière ngrok : respecte X-Forwarded-Proto/Host
        forwarded_allow_ips="*",
        log_level=settings.LOG_LEVEL.lower(),
    )


if __name__ == "__main__":
    main()
