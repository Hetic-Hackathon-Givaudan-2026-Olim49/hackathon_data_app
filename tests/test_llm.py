"""Tests du client LLM multi-fournisseur (aucun appel réseau : transports simulés)."""

import httpx
import pytest
from pydantic import BaseModel

from veille import llm, settings
from veille.collect.cache import DiskCache


class Sortie(BaseModel):
    valeur: str


OK_BODY = {"choices": [{"message": {"content": '{"valeur": "ok"}'}}]}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "_cache", DiskCache(tmp_path))
    monkeypatch.setattr(settings, "MISTRAL_API_KEY", "cle-test")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "cle-test")
    for limiter in llm._limiters.values():
        monkeypatch.setattr(limiter, "min_interval_s", 0)
    monkeypatch.setattr(llm, "_disabled_until", {})


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_mistral_uses_json_schema_and_bearer_key():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.read()
        return httpx.Response(200, json=OK_BODY)

    out = llm._call_hosted("mistral", "mistral-medium-latest", [{"role": "user", "content": "x"}],
                           Sortie.model_json_schema(), "Sortie", client=_client(handler))
    assert out == '{"valeur": "ok"}'
    assert seen["auth"] == "Bearer cle-test"
    assert b'"json_schema"' in seen["body"] and b'"mistral-medium-latest"' in seen["body"]


def test_429_waits_then_retries():
    calls, sleeps = [], []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "2"})
        return httpx.Response(200, json=OK_BODY)

    llm._call_hosted("mistral", "m", [], {}, "S", client=_client(handler), sleep=sleeps.append)
    assert len(calls) == 2 and sleeps == [2.0]


def test_persistent_429_raises_provider_error(monkeypatch):
    monkeypatch.setattr(settings, "LLM_MAX_RETRIES_429", 2)
    sleeps = []
    with pytest.raises(llm.ProviderError, match="429"):
        llm._call_hosted("mistral", "m", [], {}, "S", client=_client(lambda r: httpx.Response(429)),
                         sleep=sleeps.append)
    assert len(sleeps) == 2 and sleeps[1] > sleeps[0]  # pause croissante


def test_missing_key_raises_provider_error(monkeypatch):
    monkeypatch.setattr(settings, "MISTRAL_API_KEY", None)
    with pytest.raises(llm.ProviderError, match="clé API absente"):
        llm._call_hosted("mistral", "m", [], {}, "S", client=_client(lambda r: httpx.Response(200, json=OK_BODY)))


def test_fallback_on_error_is_logged_in_stats(monkeypatch):
    def fake_call(provider, model, messages, schema, name):
        if provider == "mistral":
            raise llm.ProviderError("mistral HTTP 402 : offre non activée")
        return '{"valeur": "secours"}'

    monkeypatch.setattr(llm, "call_provider", fake_call)
    stats = llm.LLMStats()
    out = llm.generate(Sortie, [{"role": "user", "content": "x"}], stats, chain=["mistral", "groq", "ollama"])
    assert out.valeur == "secours"
    assert len(stats.bascules) == 1 and "mistral → groq" in stats.bascules[0]
    assert list(stats.fournisseurs) == [f"groq:{settings.PROVIDER_MODELS['groq']}"]


def test_unconfigured_provider_is_skipped(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", None)
    used = []

    def fake_call(provider, model, messages, schema, name):
        used.append(provider)
        return '{"valeur": "ok"}'

    monkeypatch.setattr(llm, "call_provider", fake_call)
    llm.generate(Sortie, [], chain=["groq", "ollama"])
    assert used == ["ollama"]


def test_all_providers_down_raises_unavailable(monkeypatch):
    def fake_call(*args):
        raise llm.ProviderError("panne")

    monkeypatch.setattr(llm, "call_provider", fake_call)
    with pytest.raises(llm.LLMUnavailable):
        llm.generate(Sortie, [], chain=["mistral", "ollama"])


def test_invalid_json_is_retried_then_cached_per_provider(monkeypatch):
    answers = iter(['{"autre": 1}', '{"valeur": "ok"}'])
    calls = []

    def fake_call(provider, model, messages, schema, name):
        calls.append(provider)
        return next(answers)

    monkeypatch.setattr(llm, "call_provider", fake_call)
    stats = llm.LLMStats()
    assert llm.generate(Sortie, [{"role": "user", "content": "x"}], stats, chain=["mistral"]).valeur == "ok"
    assert stats.invalides == 1 and stats.valides == 1
    # 2e appel identique : servi par le cache, aucun appel réseau
    llm.generate(Sortie, [{"role": "user", "content": "x"}], chain=["mistral"])
    assert calls == ["mistral", "mistral"]


def test_cache_key_differs_by_provider_but_ollama_keeps_v2_key():
    msgs, schema = [{"role": "user", "content": "x"}], {}
    assert llm.cache_key("mistral", "m", msgs, schema) != llm.cache_key("groq", "m", msgs, schema)
    assert llm.cache_key("ollama", "qwen3:8b", msgs, schema) == DiskCache.key("qwen3:8b", msgs, schema)


def test_provider_chain_dedup_and_unknown(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "mistral")
    monkeypatch.setattr(settings, "LLM_FALLBACK", ["mistral", "inconnu", "ollama"])
    assert settings.provider_chain() == ["mistral", "ollama"]


def test_durable_refusal_disables_provider_temporarily(monkeypatch):
    used = []

    def fake_call(provider, model, messages, schema, name):
        used.append(provider)
        if provider == "mistral":
            raise llm.ProviderError("mistral HTTP 402", durable=True)
        return '{"valeur": "ok"}'

    monkeypatch.setattr(llm, "call_provider", fake_call)
    llm.generate(Sortie, [{"role": "user", "content": "a"}], chain=["mistral", "ollama"])
    llm.generate(Sortie, [{"role": "user", "content": "b"}], chain=["mistral", "ollama"])
    assert used == ["mistral", "ollama", "ollama"]  # Mistral n'est pas retenté au 2e appel
