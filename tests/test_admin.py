"""Back-office : protection par jeton, menu commun, pages branchées sur l'existant."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import veille.match
from veille import cluster, repository, settings
from veille.models import (
    Actualite,
    EntrepriseConcernee,
    FicheOpportunite,
    HypotheseOpportunite,
    ResultatFiltre,
    Signal,
    Source,
)
from tests.conftest import ADMIN_HEADERS, ADMIN_TOKEN

ADMIN_PAGES = ["/admin", "/admin/sante", "/admin/clusters", "/admin/retours"]
ADMIN_JSON = ["/admin/kpis", "/admin/sante/data", "/admin/clusters/data", "/admin/retours/data"]
T0 = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def tmp_db(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "veille.db")
    monkeypatch.setattr(veille.match, "load_reference", lambda: [])


@pytest.fixture
def client():
    from veille.api import app

    return TestClient(app)


def _article(n: int) -> Actualite:
    item = Actualite(id=f"a{n}", titre=f"Titre {n}", url=f"https://m{n}.fr/{n}", media=f"m{n}.fr", date=T0)
    repository.save_article(item, ResultatFiltre(retenue=True, famille="tendances_gout_odorat", score=0.7, seuil=0.5),
                            repository.ANALYSEE)
    fiche = FicheOpportunite(
        id=f"a{n}--nestle", signal=Signal(titre=item.titre, media=item.media, date=item.date, url=item.url),
        famille="tendances_gout_odorat", score_filtre=0.7, ce_que_ca_implique="", faits=[], chaine_impact=[],
        entreprise=EntrepriseConcernee(nom="Nestlé", raison="r", source="https://off/n", score=1),
        opportunite=HypotheseOpportunite(entreprise="Nestlé"), question_a_poser="", confiance="moyen",
        sources=[Source(type="article", libelle="a", url=item.url)])
    repository.save_fiches(item.id, [fiche])
    return item


# ---- Jeton ---------------------------------------------------------------------------------
@pytest.mark.parametrize("path", ADMIN_PAGES + ADMIN_JSON)
def test_every_admin_route_requires_the_token(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"X-Admin-Token": "faux"}).status_code == 401
    assert client.get(path, headers=ADMIN_HEADERS).status_code == 200


def test_posts_are_protected_too(client):
    assert client.post("/admin/clusters/seuil", json={"seuil": 0.7}).status_code == 401
    assert client.post("/admin/clusters/avis", json={"cle": "x|y", "meme": True}).status_code == 401


def test_empty_token_closes_the_back_office(client, monkeypatch):
    monkeypatch.setattr(settings, "ADMIN_TOKEN", None)
    r = client.get("/admin", headers={"X-Admin-Token": ""})
    assert r.status_code == 403 and "ADMIN_TOKEN" in r.json()["detail"]


def test_browser_login_sets_cookie_and_strips_token_from_url(client):
    r = client.get(f"/admin/sante?token={ADMIN_TOKEN}&debut=2026-11-01", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin/sante?debut=2026-11-01"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/admin" in cookie
    assert client.get("/admin/retours").status_code == 200  # le cookie suffit ensuite
    assert client.get("/admin/deconnexion").status_code == 200
    assert client.get("/admin/retours").status_code == 401
    assert client.get("/admin?token=faux", follow_redirects=False).status_code == 401


def test_commercial_routes_stay_open(client):
    assert client.get("/profiles").status_code == 200
    assert client.get("/report").status_code == 200


# ---- Menu et pages -------------------------------------------------------------------------
def test_every_page_has_the_common_menu(client):
    for path in ADMIN_PAGES:
        page = client.get(path, headers=ADMIN_HEADERS).text
        assert all(f'href="{p}"' in page for p in ADMIN_PAGES) and "Déconnexion" in page
        assert 'src="http' not in page and "<link" not in page  # autonome


def test_feedback_page_lists_opinion_comment_date_and_fiche(client):
    _article(1)
    repository.save_feedback("a1--nestle", False, "Déjà en discussion", "tout")
    repository.save_feedback("a1--nestle", True, None, None)
    data = client.get("/admin/retours/data", headers=ADMIN_HEADERS).json()
    assert data["nb_retours"] == 2
    latest, older = data["retours"]
    assert latest["utile"] is True and latest["dernier"] is True and older["dernier"] is False
    assert older["commentaire"] == "Déjà en discussion" and older["entreprise"] == "Nestlé"
    assert older["titre_signal"] == "Titre 1" and older["fiche_id"] == "a1--nestle"
    page = client.get("/admin/retours", headers=ADMIN_HEADERS).text
    assert "Déjà en discussion" in page and "Titre 1" in page and "remplacé par un avis plus récent" in page


def test_health_page_lists_passages(client):
    repository.record_passage(T0, None, 10, 8, 3, 1, [{"source": "gdelt", "langue": "french", "issue": "refus",
                                                       "articles": 0, "tentative": 1}], ["GDELT : refus"])
    data = client.get("/admin/sante/data", params={"debut": "2026-11-30", "fin": "2026-12-01"},
                      headers=ADMIN_HEADERS).json()
    [p] = data["passages"]
    assert p["nb_collectes"] == 10 and p["issues"][0]["issue"] == "refus" and p["type"] == "continu"
    assert "articles_par_source" in data["sante"]
    page = client.get("/admin/sante", params={"debut": "2026-11-30", "fin": "2026-12-01"}, headers=ADMIN_HEADERS).text
    assert "gdelt : refus 1" in page and "GDELT : refus" in page


def test_duplicates_reported_by_sales_are_listed(client):
    a1, a2 = _article(1), _article(2)
    key = cluster.record_pair(cluster._row(a1), cluster._row(a2), 0.6, "doublon")
    cluster.annotate(key, True, "humain", cluster.DOUBLON_NOTE)
    data = client.get("/admin/clusters/data", headers=ADMIN_HEADERS).json()
    assert [d["cle"] for d in data["doublons"]] == ["a1|a2"] and data["paires"] == []
    page = client.get("/admin/clusters", headers=ADMIN_HEADERS).text
    assert "Doublons signalés par les commerciaux (1)" in page and "sous le seuil" in page


@pytest.mark.parametrize("route", ["/report", "/admin/kpis"])
def test_inverted_period_is_rejected_with_explicit_message(route):
    from veille.api import app

    client = TestClient(app, headers=ADMIN_HEADERS)
    r = client.get(route, params={"debut": "2026-12-31", "fin": "2026-11-01"})
    assert r.status_code == 422
    assert "Période inversée" in r.json()["detail"] and "2026-12-31" in r.json()["detail"]
    # Bornes égales, dans l'ordre, ou une seule borne : acceptées.
    for params in ({"debut": "2026-12-01", "fin": "2026-12-01"}, {"debut": "2026-11-01", "fin": "2026-12-31"},
                   {"debut": "2026-12-31"}, {"fin": "2026-11-01"}):
        assert client.get(route, params=params).status_code == 200, params


def test_kpis_date_only_end_covers_the_day_before_order_check():
    from veille.api import app

    client = TestClient(app, headers=ADMIN_HEADERS)
    r = client.get("/admin/kpis", params={"debut": "2026-12-01T12:00", "fin": "2026-12-01"})
    assert r.status_code == 200
