"""Vérifie l'environnement : Ollama (embeddings) et fournisseurs LLM utilisables.

Lancé automatiquement au démarrage de l'API (sans bloquer : l'API démarre en mode
dégradé et /health indique quoi faire). Utilisable aussi seul :

    python -m veille.check_env      # code de sortie 0 si tout est prêt, 1 sinon

Aucun appel payant ni consommateur de quota : pour Mistral et Groq, seule la présence
de la clé est vérifiée.
"""

from __future__ import annotations

import logging
import sys

import httpx

from veille import settings

log = logging.getLogger(__name__)


def _same_model(wanted: str, available: str) -> bool:
    """`bge-m3` correspond à `bge-m3:latest` ; `qwen3:8b` doit correspondre exactement."""
    if ":" not in wanted:
        wanted += ":latest"
    if ":" not in available:
        available += ":latest"
    return wanted == available


def check() -> dict:
    """Retourne {ok, ollama_joignable, modeles_presents, modeles_manquants, llm_disponibles, messages}."""
    result = {
        "ok": False,
        "ollama_host": settings.OLLAMA_HOST,
        "ollama_joignable": False,
        "modeles_presents": [],
        "modeles_manquants": [],
        "llm_disponibles": [],
        "messages": [],
    }
    available: list[str] = []
    try:
        response = httpx.get(f"{settings.OLLAMA_HOST.rstrip('/')}/api/tags", timeout=5)
        response.raise_for_status()
        available = [m["name"] for m in response.json().get("models", [])]
        result["ollama_joignable"] = True
    except (httpx.HTTPError, ValueError) as exc:
        result["messages"].append(
            f"Ollama ne répond pas sur {settings.OLLAMA_HOST} ({exc.__class__.__name__}) : il reste nécessaire "
            "pour les embeddings. Installez-le (https://ollama.com) puis lancez-le, ou corrigez OLLAMA_HOST."
        )

    # Embeddings : toujours locaux, obligatoires en mode live.
    embed_ok = any(_same_model(settings.EMBED_MODEL, a) for a in available)
    if embed_ok:
        result["modeles_presents"].append(settings.EMBED_MODEL)
    else:
        result["modeles_manquants"].append(settings.EMBED_MODEL)
        if result["ollama_joignable"]:
            result["messages"].append(f"Modèle EMBED_MODEL='{settings.EMBED_MODEL}' absent : "
                                      f"exécutez `ollama pull {settings.EMBED_MODEL}`.")

    # LLM : au moins un fournisseur de la chaîne doit être utilisable.
    for provider in settings.provider_chain():
        model = settings.PROVIDER_MODELS[provider]
        if provider == "ollama":
            if any(_same_model(model, a) for a in available):
                result["modeles_presents"].append(model)
                result["llm_disponibles"].append(f"ollama:{model}")
            elif result["ollama_joignable"]:
                result["messages"].append(f"Secours Ollama : modèle '{model}' absent (`ollama pull {model}`).")
        elif {"mistral": settings.MISTRAL_API_KEY, "groq": settings.GROQ_API_KEY}[provider]:
            result["llm_disponibles"].append(f"{provider}:{model}")
        else:
            result["messages"].append(f"{provider} : clé {provider.upper()}_API_KEY absente de .env "
                                      "(fournisseur ignoré).")
    if not result["llm_disponibles"]:
        result["messages"].append("Aucun fournisseur LLM utilisable : les étapes 3 et 5 échoueront.")
    result["ok"] = embed_ok and bool(result["llm_disponibles"])
    return result


def log_report(report: dict) -> None:
    if report["ok"]:
        log.info("Environnement OK — embeddings %s (Ollama %s) — LLM : %s", settings.EMBED_MODEL,
                 report["ollama_host"], " → ".join(report["llm_disponibles"]))
    for message in report["messages"]:
        log.warning(message)
    if report["ok"]:
        return
    if settings.DEMO_MODE or settings.DUMMY_MODE:
        log.warning("DEMO_MODE / DUMMY_MODE actif : l'API fonctionne quand même (sorties précalculées).")
    else:
        log.warning("Mode live dégradé : /analyze et /opportunities échoueront tant que ce n'est pas corrigé.")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    report = check()
    log_report(report)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
