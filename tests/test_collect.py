"""Tests du connecteur (étape 1) : parsing GDELT / Google News, déduplication, limite de débit, repli."""

import time

import httpx
import pytest

from veille.collect import collect
from veille.collect.base import NewsSource, deduplicate, normalize_title, normalize_url
from veille.collect.cache import DiskCache
from veille.collect.gdelt import GdeltError, GdeltSource, RateLimiter, parse_articles
from veille.collect.googlenews import parse_rss, to_when
from veille.models import Actualite

GDELT_PAYLOAD = {"articles": [
    {"url": "https://www.example.fr/a?utm_source=x", "title": "Le prix du cacao s'envole", "seendate": "20261110T081500Z",
     "domain": "example.fr", "language": "French", "sourcecountry": "France"},
    {"url": "https://example.fr/sans-titre", "title": ""},
]}


def _item(url, titre):
    return Actualite(id=url, titre=titre, url=url)


def test_parse_articles():
    items = parse_articles(GDELT_PAYLOAD)
    assert len(items) == 1  # l'article sans titre est ignoré
    a = items[0]
    assert a.media == "example.fr" and a.langue == "french" and a.date.year == 2026 and a.source_api == "gdelt"


def test_normalize_url_and_title():
    assert normalize_url("http://www.Example.fr/a/?utm_source=x&id=3#top") == "https://example.fr/a?id=3"
    assert normalize_title("Le prix du Cacao s'envole ! - Le Monde") == "le prix du cacao s envole"


def test_deduplicate_by_url_and_title():
    items = [
        _item("https://example.fr/a", "Le prix du cacao s'envole"),
        _item("https://www.example.fr/a/?utm_medium=rss", "Autre titre"),          # même URL
        _item("https://autre.fr/b", "Le prix du cacao s'envole - Autre Média"),     # même titre
        _item("https://autre.fr/c", "Un autre sujet"),
    ]
    assert [i.url for i in deduplicate(items)] == ["https://example.fr/a", "https://autre.fr/c"]


def test_rate_limiter_spacing():
    limiter = RateLimiter(0.2)
    start = time.monotonic()
    for _ in range(3):
        limiter.wait()
    assert time.monotonic() - start >= 0.4


def _gdelt(handler, tmp_path, retries=1):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GdeltSource(client=client, cache=DiskCache(tmp_path), limiter=RateLimiter(0), max_retries=retries)


def test_gdelt_search_uses_language_and_cache(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=GDELT_PAYLOAD)

    source = _gdelt(handler, tmp_path)
    assert len(source.search("cacao", "french", "7d", 10)) == 1
    assert "sourcelang:french" in calls[0].url.params["query"]
    assert calls[0].url.params["mode"] == "artlist" and calls[0].url.params["format"] == "json"
    source.search("cacao", "french", "7d", 10)
    assert len(calls) == 1  # deuxième appel servi par le cache


def test_gdelt_rate_limit_message_raises(tmp_path):
    source = _gdelt(lambda r: httpx.Response(200, text="Please limit requests to one every 5 seconds"), tmp_path)
    source.sleep = lambda s: None
    with pytest.raises(GdeltError):
        source.search("cacao", "french")


def test_gdelt_empty_body_means_no_result(tmp_path):
    assert _gdelt(lambda r: httpx.Response(200, text=""), tmp_path).search("cacao", "french") == []


RSS = """<rss><channel><item><title>Vanille : les prix flambent - Le Média</title>
<link>https://news.google.com/rss/articles/abc</link><pubDate>Tue, 10 Nov 2026 08:00:00 GMT</pubDate>
<source url="https://www.lemedia.fr">Le Média</source></item></channel></rss>"""


def test_parse_google_news_rss():
    [item] = parse_rss(RSS, "french")
    assert item.titre == "Vanille : les prix flambent" and item.media == "lemedia.fr"
    assert item.source_api == "googlenews" and item.date.day == 10


def test_to_when():
    assert to_when("7d") == "7d" and to_when("2w") == "14d" and to_when("24h") == "24h" and to_when("x") == "7d"


class _Fixed(NewsSource):
    def __init__(self, name, items=None, fail=False):
        self.name, self.items, self.fail = name, items or [], fail

    def search(self, query, language, timespan, max_records):
        if self.fail:
            raise RuntimeError("limite de débit")
        return list(self.items)


def test_collect_falls_back_when_primary_fails():
    fallback = _Fixed("secours", [_item("https://x.fr/1", "Titre un")])
    items, errors = collect("cacao", ["french"], "7d", 10, sources=(_Fixed("gdelt", fail=True), fallback, []))
    assert [i.url for i in items] == ["https://x.fr/1"]
    assert "repli secours OK" in errors[0]


# ---- B. GDELT : trois issues distinctes ---------------------------------------------------
from datetime import datetime, timezone  # noqa: E402

from veille.collect import gdelt as gdelt_module  # noqa: E402


def test_gdelt_outcome_articles(tmp_path):
    source = _gdelt(lambda r: httpx.Response(200, json=GDELT_PAYLOAD), tmp_path)
    assert len(source.search("cacao", "french")) == 1 and source.last_outcome == "articles"


def test_gdelt_outcome_empty_object_is_normal_not_an_error(tmp_path):
    source = _gdelt(lambda r: httpx.Response(200, json={}), tmp_path)
    assert source.search("cacao", "french") == [] and source.last_outcome == "vide"
    source = _gdelt(lambda r: httpx.Response(200, text=""), tmp_path / "b")
    assert source.search("cacao", "french") == [] and source.last_outcome == "vide"


def test_gdelt_rate_limit_text_waits_at_least_5s_growing_then_retries(tmp_path):
    answers = iter([httpx.Response(200, text="Please limit requests to one every 5 seconds or contact..."),
                    httpx.Response(200, text="Please limit requests to one every 5 seconds or contact..."),
                    httpx.Response(200, json=GDELT_PAYLOAD)])
    sleeps = []
    source = _gdelt(lambda r: next(answers), tmp_path, retries=2)
    source.sleep = sleeps.append
    assert len(source.search("cacao", "french")) == 1 and source.last_outcome == "articles"
    assert sleeps[0] >= 5 and sleeps[1] > sleeps[0]


def test_gdelt_persistent_rate_limit_is_a_refusal_not_zero_articles(tmp_path):
    outcomes = []
    source = _gdelt(lambda r: httpx.Response(200, text="Please limit requests to one every 5 seconds"), tmp_path)
    source.sleep = lambda s: None
    items, errors = collect("cacao", ["french"], "7d", 10, sources=(source, None, []), outcomes=outcomes)
    assert items == [] and errors
    assert outcomes == [{"source": "gdelt", "langue": "french", "issue": "refus", "articles": 0, "tentative": 1},
                        {"source": "gdelt", "langue": "french", "issue": "refus", "articles": 0, "tentative": 2}]


class _Seq(NewsSource):
    """Source qui échoue pour les requêtes de `fail_first` au 1er appel seulement."""

    def __init__(self, name, fail_first=()):
        self.name, self.fail_first, self.calls = name, set(fail_first), []

    def search(self, query, language, timespan, max_records):
        self.calls.append(query)
        if query in self.fail_first:
            self.fail_first.discard(query)
            raise RuntimeError("limite de débit")
        return [_item(f"https://x.fr/{query}", f"Titre {query}")]


def test_refused_query_is_retried_at_end_of_pass_before_fallback(monkeypatch):
    import veille.collect as collect_module

    monkeypatch.setattr(collect_module, "default_queries", lambda lang: ["q1", "q2", "q3"])
    primary, fallback, outcomes = _Seq("gdelt", fail_first={"q1"}), _Seq("secours"), []
    items, errors = collect(None, ["french"], "7d", 10, sources=(primary, fallback, []), outcomes=outcomes)
    assert primary.calls == ["q1", "q2", "q3", "q1"]  # q1 retentée en fin de passage
    assert fallback.calls == [] and len(items) == 3 and errors == []
    assert [(o["issue"], o["tentative"]) for o in outcomes] == [("refus", 1), ("articles", 1), ("articles", 1),
                                                                 ("articles", 2)]


class _Empty(NewsSource):
    """Source qui répond « vide » (aucun résultat) à certaines requêtes, des articles aux autres."""

    def __init__(self, name, empty_for=None):
        self.name, self.empty_for, self.calls = name, empty_for, []

    def search(self, query, language, timespan, max_records):
        self.calls.append(query)
        if self.empty_for is None or query in self.empty_for:
            return []
        return [_item(f"https://x.fr/{self.name}/{query}", f"Titre {self.name} {query}")]


def test_all_empty_primary_pass_falls_back_like_a_refusal(monkeypatch):
    """Nuit du 02/12 : GDELT répond « aucun résultat » à toutes les requêtes au lieu de refuser."""
    import veille.collect as collect_module

    monkeypatch.setattr(collect_module, "default_queries", lambda lang: ["q1", "q2"])
    primary, fallback, outcomes = _Empty("gdelt"), _Empty("secours", empty_for=set()), []
    items, errors = collect(None, ["french", "english"], "7d", 10, sources=(primary, fallback, []),
                            outcomes=outcomes)
    assert primary.calls == ["q1", "q2", "q1", "q2"] and fallback.calls == ["q1", "q2", "q1", "q2"]
    assert len(items) == 2  # dédupliqués par titre et URL entre les deux langues
    assert errors == ["gdelt : aucune requête n'a ramené d'article (4 vides) → repli secours"]
    assert [o["source"] for o in outcomes].count("secours") == 4


def test_partly_empty_primary_pass_does_not_fall_back(monkeypatch):
    """Une requête vide parmi d'autres qui ramènent des articles est normale : pas de repli."""
    import veille.collect as collect_module

    monkeypatch.setattr(collect_module, "default_queries", lambda lang: ["q1", "q2"])
    primary, fallback = _Empty("gdelt", empty_for={"q2"}), _Empty("secours", empty_for=set())
    items, errors = collect(None, ["french"], "7d", 10, sources=(primary, fallback, []))
    assert fallback.calls == [] and len(items) == 1 and errors == []


def test_empty_plus_refused_pass_falls_back_for_both(monkeypatch):
    import veille.collect as collect_module

    class _Mixed(_Empty):
        def search(self, query, language, timespan, max_records):
            self.calls.append(query)
            if query == "q1":
                raise RuntimeError("limite de débit")
            return []

    monkeypatch.setattr(collect_module, "default_queries", lambda lang: ["q1", "q2"])
    primary, fallback = _Mixed("gdelt"), _Empty("secours", empty_for=set())
    items, errors = collect(None, ["french"], "7d", 10, sources=(primary, fallback, []))
    assert primary.calls == ["q1", "q2", "q1"] and fallback.calls == ["q1", "q2"] and len(items) == 2


def test_gdelt_instances_share_one_5s_limiter():
    assert gdelt_module.GdeltSource().limiter is gdelt_module.GdeltSource().limiter
    assert gdelt_module._LIMITER.min_interval_s >= 5


def test_gdelt_since_uses_startdatetime_not_timespan(tmp_path):
    seen = []
    source = _gdelt(lambda r: seen.append(r) or httpx.Response(200, json={}), tmp_path)
    source.search("cacao", "french", since=datetime(2026, 12, 1, 8, 30, tzinfo=timezone.utc))
    assert seen[0].url.params["startdatetime"] == "20261201083000" and "timespan" not in seen[0].url.params
