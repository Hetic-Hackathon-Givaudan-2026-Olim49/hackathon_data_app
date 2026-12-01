"""Appel LLM avec sortie JSON contrainte et validée par Pydantic, multi-fournisseur.

- Fournisseurs : Mistral (défaut, hébergé en Europe), Groq, Ollama (local). Ordre :
  `settings.provider_chain()` = LLM_PROVIDER puis LLM_FALLBACK.
- Bascule automatique vers le fournisseur suivant si l'un renvoie une erreur (réseau, 5xx,
  clé absente ou refusée, offre non activée) ou un dépassement de quota (429) persistant.
  Chaque bascule est journalisée et remontée dans le `Diagnostic`.
- Limite de débit par fournisseur (Mistral gratuit : 1 requête / s) ; sur 429, attente
  (en-tête Retry-After, sinon pause croissante) et nouvelle tentative.
- Sortie contrainte : JSON Schema (`response_format` pour Mistral, `format` pour Ollama ;
  mode JSON + schéma dans le prompt pour Groq). Validation Pydantic identique pour tous,
  avec une nouvelle tentative si elle échoue (l'erreur est renvoyée au modèle).
- Cache disque des réponses valides (clé = fournisseur + modèle + messages + schéma).

Données envoyées : uniquement les prompts construits par les étapes 3 et 5 et les jugements
de regroupement (contenu d'actualités publiques). Aucune donnée saisie par un utilisateur
(commentaires des commerciaux, profils…) ne doit transiter par ce module.
"""

from __future__ import annotations

import copy
import json
import logging
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from veille import settings
from veille.collect.cache import DiskCache
from veille.ratelimit import RateLimiter

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_cache = DiskCache(settings.CACHE_DIR / "llm")
_limiters = {p: RateLimiter(settings.PROVIDER_MIN_INTERVAL_S[p], p) for p in settings.LLM_PROVIDERS}

ENDPOINTS = {
    "mistral": "https://api.mistral.ai/v1/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
}


class LLMError(RuntimeError):
    """Sortie invalide après la nouvelle tentative."""


class LLMUnavailable(LLMError):
    """Aucun fournisseur LLM utilisable (tous en erreur, non configurés ou quota épuisé)."""


class ProviderError(RuntimeError):
    """Erreur d'un fournisseur : déclenche la bascule vers le suivant."""

    def __init__(self, message: str, durable: bool = False):
        super().__init__(message)
        self.durable = durable  # clé refusée / offre non activée : inutile de réessayer tout de suite


# Fournisseur écarté temporairement après un refus durable (401, 402, 403) : évite un appel
# inutile par requête tant que la clé ou l'offre n'est pas corrigée.
DISABLE_S = 600
_disabled_until: dict[str, float] = {}


@dataclass
class LLMStats:
    """Compteurs remontés dans le `Diagnostic` de l'API (évaluation : % de JSON valides)."""

    valides: int = 0
    invalides: int = 0
    erreurs: list[str] = field(default_factory=list)
    fournisseurs: Counter = field(default_factory=Counter)  # "mistral:mistral-medium-latest" → nb d'appels
    bascules: list[str] = field(default_factory=list)


def schema_with_enums(model: type[BaseModel], enums: dict[str, list[str]] | None = None) -> dict:
    """JSON Schema du modèle, en imposant une liste de valeurs à certains champs de type liste.

    Ex. `{"categories_produits": [...]}` force le LLM à choisir dans le vocabulaire contrôlé.
    """
    schema = copy.deepcopy(model.model_json_schema())
    for name, values in (enums or {}).items():
        prop = schema.get("properties", {}).get(name)
        if prop and prop.get("type") == "array":
            prop["items"] = {"type": "string", "enum": values}
    return schema


# ----------------------------------------------------------------------------------------
# Fournisseurs
# ----------------------------------------------------------------------------------------
def api_key(provider: str) -> str | None:
    return {"mistral": settings.MISTRAL_API_KEY, "groq": settings.GROQ_API_KEY}.get(provider)


def configured(provider: str) -> bool:
    return provider == "ollama" or api_key(provider) is not None


def cache_key(provider: str, model: str, messages: list[dict], schema: dict) -> str:
    # Ollama garde l'ancienne clé (modèle seul) : le cache de la V2 reste valable.
    tag = model if provider == "ollama" else f"{provider}:{model}"
    return DiskCache.key(tag, messages, schema)


def _request_body(provider: str, model: str, messages: list[dict], schema: dict, name: str) -> dict:
    body = {"model": model, "messages": messages, "temperature": settings.LLM_TEMPERATURE}
    if provider == "mistral":
        body["response_format"] = {"type": "json_schema",
                                   "json_schema": {"name": name, "schema": schema, "strict": True}}
    else:  # groq : mode JSON (compatible avec tous ses modèles) + schéma dans le prompt système
        hint = "Le JSON doit respecter ce JSON Schema :\n" + json.dumps(schema, ensure_ascii=False)
        msgs = [dict(m) for m in messages]
        if msgs and msgs[0]["role"] == "system":
            msgs[0]["content"] += "\n\n" + hint
        else:
            msgs.insert(0, {"role": "system", "content": hint})
        body["messages"] = msgs
        body["response_format"] = {"type": "json_object"}
    return body


def _retry_after(response: httpx.Response, attempt: int, base: float) -> float:
    raw = response.headers.get("retry-after")
    try:
        return max(float(raw), base) if raw else max(base, 1.0) * 2 ** attempt
    except ValueError:
        return max(base, 1.0) * 2 ** attempt


def _call_hosted(provider: str, model: str, messages: list[dict], schema: dict, name: str,
                 client: httpx.Client | None = None, sleep=time.sleep) -> str:
    key = api_key(provider)
    if not key:
        raise ProviderError(f"{provider} : clé API absente ({provider.upper()}_API_KEY)")
    body = _request_body(provider, model, messages, schema, name)
    own = client is None
    client = client or httpx.Client(timeout=settings.LLM_TIMEOUT_S)
    try:
        for attempt in range(settings.LLM_MAX_RETRIES_429 + 1):
            _limiters[provider].wait()
            try:
                response = client.post(ENDPOINTS[provider], json=body,
                                       headers={"Authorization": f"Bearer {key}"})
            except httpx.HTTPError as exc:
                raise ProviderError(f"{provider} injoignable ({exc.__class__.__name__})") from exc
            if response.status_code == 429:
                if attempt == settings.LLM_MAX_RETRIES_429:
                    raise ProviderError(f"{provider} : quota dépassé (429) après {attempt + 1} essais")
                delay = _retry_after(response, attempt, settings.PROVIDER_MIN_INTERVAL_S[provider])
                log.warning("%s : limite de débit (429), attente %.1f s (essai %d/%d).",
                            provider, delay, attempt + 1, settings.LLM_MAX_RETRIES_429)
                sleep(delay)
                continue
            if response.status_code >= 400:
                # Le message d'erreur du fournisseur ne contient pas la clé ; on le tronque quand même.
                raise ProviderError(f"{provider} HTTP {response.status_code} : {response.text[:200]}",
                                    durable=response.status_code in (401, 402, 403))
            try:
                return response.json()["choices"][0]["message"]["content"] or ""
            except (ValueError, KeyError, IndexError) as exc:
                raise ProviderError(f"{provider} : réponse inattendue") from exc
        raise ProviderError(f"{provider} : échec après plusieurs essais")  # pragma: no cover
    finally:
        if own:
            client.close()


def _call_ollama(model: str, messages: list[dict], schema: dict) -> str:
    import ollama

    try:
        response = ollama.Client(host=settings.OLLAMA_HOST, timeout=settings.LLM_TIMEOUT_S).chat(
            model=model, messages=messages, format=schema, think=False,
            options={"temperature": settings.LLM_TEMPERATURE, "num_ctx": 8192},
        )
    except Exception as exc:  # modèle absent, connexion refusée, timeout…
        raise ProviderError(f"ollama ({model}) indisponible sur {settings.OLLAMA_HOST} : {exc}") from exc
    return response.message.content or ""


def call_provider(provider: str, model: str, messages: list[dict], schema: dict, name: str) -> str:
    """Un appel brut (texte JSON) ; lève ProviderError pour déclencher la bascule."""
    if provider == "ollama":
        return _call_ollama(model, messages, schema)
    return _call_hosted(provider, model, messages, schema, name)


# ----------------------------------------------------------------------------------------
# Point d'entrée
# ----------------------------------------------------------------------------------------
def _generate_with(provider: str, model_name: str, model: type[T], messages: list[dict], schema: dict,
                   stats: LLMStats, label: str) -> T:
    """Deux essais de validation chez un même fournisseur ; LLMError si les deux échouent."""
    attempt_messages = list(messages)
    for attempt in (1, 2):
        content = call_provider(provider, model_name, attempt_messages, schema, model.__name__)
        try:
            return model.model_validate_json(content)
        except ValidationError as exc:
            stats.invalides += 1
            short = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5])
            log.warning("%s : JSON invalide (%s, essai %d/2) : %s", label, provider, attempt, short)
            stats.erreurs.append(f"{label} : JSON invalide ({provider}, essai {attempt}) : {short}")
            attempt_messages = messages + [
                {"role": "assistant", "content": content},
                {"role": "user", "content": f"Ta réponse ne respecte pas le schéma ({short}). "
                                            "Renvoie uniquement un JSON valide et complet."},
            ]
    raise LLMError(f"{label} : sortie invalide après 2 essais ({provider}).")


def generate(model: type[T], messages: list[dict], stats: LLMStats | None = None,
             enums: dict[str, list[str]] | None = None, label: str = "llm", schema: dict | None = None,
             chain: list[str] | None = None) -> T:
    """Appelle le premier fournisseur disponible et retourne une instance validée de `model`.

    `schema` : JSON Schema imposé (par défaut celui de `model`, complété par `enums`).
    `chain`  : ordre des fournisseurs (défaut : settings.provider_chain()).
    """
    stats = stats if stats is not None else LLMStats()
    schema = schema if schema is not None else schema_with_enums(model, enums)
    chain = chain if chain is not None else settings.provider_chain()
    reasons = []
    for i, provider in enumerate(chain):
        model_name = settings.PROVIDER_MODELS[provider]
        tag = f"{provider}:{model_name}"
        key = cache_key(provider, model_name, messages, schema)
        cached = _cache.get(key)
        if cached is not None:
            try:
                result = model.model_validate(cached)
                stats.valides += 1
                stats.fournisseurs[tag] += 1
                log.info("%s : réponse en cache (%s).", label, tag)
                return result
            except ValidationError:
                log.warning("%s : entrée de cache invalide, régénération.", label)
        if not configured(provider):
            reasons.append(f"{provider} non configuré")
            continue
        if _disabled_until.get(provider, 0) > time.monotonic():
            reasons.append(f"{provider} écarté temporairement (refus durable récent)")
            continue
        try:
            result = _generate_with(provider, model_name, model, messages, schema, stats, label)
        except ProviderError as exc:
            reasons.append(str(exc))
            if exc.durable:
                _disabled_until[provider] = time.monotonic() + DISABLE_S
            nxt = next((p for p in chain[i + 1:] if configured(p)), None)
            message = f"{label} : bascule {provider} → {nxt or 'aucun'} ({exc})"
            log.warning(message)
            stats.bascules.append(message)
            continue
        stats.valides += 1
        stats.fournisseurs[tag] += 1
        _cache.set(key, json.loads(result.model_dump_json()))
        return result
    raise LLMUnavailable(f"{label} : aucun fournisseur LLM disponible ({' ; '.join(reasons)}).")
