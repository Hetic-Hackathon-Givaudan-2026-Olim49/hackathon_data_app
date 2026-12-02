"""Réglages de la brique « Veille par impact ».

Tout passe par des variables d'environnement (voir `.env.example`). Un fichier `.env`
à la racine du repo est chargé s'il existe, sans écraser les variables déjà définies.

Ce module s'appelle `settings` (et non `config`) pour ne pas entrer en conflit avec
`rag/config.py`, importé par le pont vers le RAG existant.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
RAG_DIR = ROOT_DIR / "rag"
DATA_DIR = ROOT_DIR / "data"
EVAL_DIR = ROOT_DIR / "eval"

try:  # python-dotenv est optionnel : sans lui, seules les variables du shell comptent
    from dotenv import load_dotenv

    load_dotenv(ROOT_DIR / ".env", override=False)
except ImportError:  # pragma: no cover
    pass


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "oui", "on"}


def _float(name: str, default: float | None) -> float | None:
    raw = os.getenv(name, "").strip()
    return float(raw) if raw else default


def _list(name: str, default: str) -> list[str]:
    return [x.strip().lower() for x in os.getenv(name, default).split(",") if x.strip()]


# --- LLM d'analyse (étapes 3 et 5) : fournisseur hébergé + bascule -----------------
# LLM_PROVIDER = fournisseur principal ; LLM_FALLBACK = suivants, dans l'ordre, en cas d'erreur
# ou de quota épuisé. LLM_MODEL = modèle du fournisseur PRINCIPAL ; chaque fournisseur de
# secours utilise <FOURNISSEUR>_MODEL.
LLM_PROVIDERS = ("mistral", "groq", "ollama")
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "mistral").strip().lower()
LLM_FALLBACK = _list("LLM_FALLBACK", "groq,ollama")
MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY", "").strip() or None
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip() or None
PROVIDER_MODELS = {
    "mistral": os.getenv("MISTRAL_MODEL", "mistral-medium-latest"),
    "groq": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
    "ollama": os.getenv("OLLAMA_MODEL", "qwen3:8b"),
}
if os.getenv("LLM_MODEL", "").strip():
    PROVIDER_MODELS[LLM_PROVIDER] = os.getenv("LLM_MODEL", "").strip()
LLM_MODEL = PROVIDER_MODELS.get(LLM_PROVIDER, "")
# Intervalle minimal entre deux appels (offre gratuite Mistral : 1 requête / s ; Groq : 30 / min)
PROVIDER_MIN_INTERVAL_S = {
    "mistral": float(os.getenv("MISTRAL_MIN_INTERVAL_S", "1.1")),
    "groq": float(os.getenv("GROQ_MIN_INTERVAL_S", "2.1")),
    "ollama": 0.0,
}
LLM_MAX_RETRIES_429 = int(os.getenv("LLM_MAX_RETRIES_429", "3"))
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.1"))
LLM_TIMEOUT_S = float(os.getenv("LLM_TIMEOUT_S", "180"))


def provider_chain() -> list[str]:
    """Fournisseur principal puis secours, sans doublon ni nom inconnu."""
    chain = [LLM_PROVIDER, *LLM_FALLBACK]
    return [p for i, p in enumerate(chain) if p in LLM_PROVIDERS and p not in chain[:i]]


def is_hosted(provider: str) -> bool:
    return provider in ("mistral", "groq")


# --- Embeddings (toujours locaux, via Ollama) ---------------------------------------
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")

# --- Modes ---------------------------------------------------------------------------
DEMO_MODE = _bool("DEMO_MODE")    # rejoue les sorties figées de data/demo/ (aucun réseau)
DUMMY_MODE = _bool("DUMMY_MODE")  # réponses factices conformes au contrat (aucun calcul)

# --- Collecte --------------------------------------------------------------------------
NEWS_LANGUAGES = _list("NEWS_LANGUAGES", "french")  # "french", "english", "french,english"
GNEWS_API_KEY = os.getenv("GNEWS_API_KEY", "").strip() or None
GDELT_URL = os.getenv("GDELT_URL", "https://api.gdeltproject.org/api/v2/doc/doc")
GDELT_MIN_INTERVAL_S = float(os.getenv("GDELT_MIN_INTERVAL_S", "10"))
HTTP_TIMEOUT_S = float(os.getenv("HTTP_TIMEOUT_S", "20"))
ARTICLE_TIMEOUT_S = float(os.getenv("ARTICLE_TIMEOUT_S", "8"))
CACHE_DIR = Path(os.getenv("CACHE_DIR", DATA_DIR / "cache"))

# --- Filtre ----------------------------------------------------------------------------
FILTER_THRESHOLD = float(os.getenv("FILTER_THRESHOLD", "0.50"))
FILTER_THRESHOLD_BY_LANG = {
    "french": _float("FILTER_THRESHOLD_FR", None),
    "english": _float("FILTER_THRESHOLD_EN", None),
}


def threshold_for(language: str | None) -> float:
    """Seuil du filtre pour une langue (surcharge par langue, sinon seuil global)."""
    override = FILTER_THRESHOLD_BY_LANG.get((language or "").lower())
    return override if override is not None else FILTER_THRESHOLD


# --- Base vectorielle (même dossier que le RAG existant, collections distinctes) ------
CHROMA_DIR = Path(os.getenv("VEILLE_CHROMA_DIR", RAG_DIR / "chroma_db"))
FAMILIES_COLLECTION = "veille_familles"
COMPANIES_COLLECTION = "veille_entreprises"

# --- Stockage persistant (SQLite) : profils, articles, résultats, retours -----------
DB_PATH = Path(os.getenv("VEILLE_DB", DATA_DIR / "veille.db"))

# --- Collecte continue ------------------------------------------------------------------
# Thread dans le process de l'API (ou `python -m veille.worker`). Jamais en DEMO_MODE / DUMMY_MODE.
CONTINUOUS_MODE = _bool("CONTINUOUS_MODE")
COLLECT_INTERVAL_MINUTES = float(os.getenv("COLLECT_INTERVAL_MINUTES", "15"))  # rythme de mise à jour de GDELT
# Recouvrement entre passages. GDELT indexe avec retard (mesuré le 2026-12-01 : ~2 h 15 entre la
# `seendate` d'un article et sa disponibilité dans l'API) : une fenêtre plus courte perdrait ces articles.
# Les articles déjà vus sont ignorés (identifiant = URL normalisée) : seuls les nouveaux sont traités.
COLLECT_OVERLAP_MINUTES = float(os.getenv("COLLECT_OVERLAP_MINUTES", "180"))
COLLECT_INITIAL_HOURS = float(os.getenv("COLLECT_INITIAL_HOURS", "24"))        # 1er passage (aucun horodatage)
COLLECT_MAX_ARTICLES = int(os.getenv("COLLECT_MAX_ARTICLES", "75"))            # par requête et par langue

# --- Regroupement par événement ---------------------------------------------------------
# Deux articles du même événement : similarité bge-m3 des titres ≥ seuil, sur une fenêtre de temps.
CLUSTER_WINDOW_HOURS = float(os.getenv("CLUSTER_WINDOW_HOURS", "72"))
# Seuil par défaut : 0,75, calibré sur la démo figée (2026-12-01). Un seuil appliqué depuis /admin/clusters
# (stocké en base) a priorité ; il n'est jamais modifié automatiquement.
CLUSTER_THRESHOLD = float(os.getenv("CLUSTER_THRESHOLD", "0.75"))
# Paires « incertaines » présentées pour annotation humaine dans /admin/clusters
CLUSTER_REVIEW_MIN = float(os.getenv("CLUSTER_REVIEW_MIN", "0.62"))
CLUSTER_REVIEW_MAX = float(os.getenv("CLUSTER_REVIEW_MAX", "0.88"))

# --- Étape 5 ---------------------------------------------------------------------------
MAX_COMPANIES_PER_NEWS = int(os.getenv("MAX_COMPANIES_PER_NEWS", "5"))

# --- API -------------------------------------------------------------------------------
API_HOST = os.getenv("API_HOST", "0.0.0.0")
API_PORT = int(os.getenv("API_PORT", "8001"))  # 8000 reste au RAG histoire (rag/api.py)
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
# Back-office (/admin…) : jeton obligatoire ; vide = back-office fermé (403). Jamais affiché ni journalisé.
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "").strip() or None


def summary() -> dict:
    """Réglages effectifs, sans aucun secret (exposés par /health)."""
    return {
        "llm_provider": LLM_PROVIDER,
        "llm_model": LLM_MODEL,
        "llm_chain": [f"{p}:{PROVIDER_MODELS[p]}" for p in provider_chain()],
        "llm_keys": {"mistral": MISTRAL_API_KEY is not None, "groq": GROQ_API_KEY is not None},
        "embed_model": EMBED_MODEL,
        "ollama_host": OLLAMA_HOST,
        "news_languages": NEWS_LANGUAGES,
        "filter_threshold": FILTER_THRESHOLD,
        "filter_threshold_by_lang": {k: v for k, v in FILTER_THRESHOLD_BY_LANG.items() if v is not None},
        "demo_mode": DEMO_MODE,
        "dummy_mode": DUMMY_MODE,
        "gnews_enabled": GNEWS_API_KEY is not None,
    }
