"""Retours des commerciaux (étape 5) : stockage, KPI, et aucune fuite vers le LLM."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from veille import kpi, repository, settings
from veille.models import (
    Actualite,
    EntrepriseConcernee,
    FicheOpportunite,
    HypotheseOpportunite,
    ResultatFiltre,
    Signal,
    Source,
)

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def client(monkeypatch, tmp_path):
    from veille.api import app

    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "veille.db")
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    monkeypatch.setattr(settings, "DUMMY_MODE", False)
    item = Actualite(id="a1", titre="T", url="https://m.fr/1", langue="french")
    fiche = FicheOpportunite(
        id="a1--nestle", signal=Signal(titre="T", media="m", date=None, url=item.url),
        famille="reglementation_sensorielle", score_filtre=0.6, ce_que_ca_implique="", faits=[], chaine_impact=[],
        entreprise=EntrepriseConcernee(nom="Nestlé", raison="r", source="https://off/n", score=1),
        opportunite=HypotheseOpportunite(entreprise="Nestlé", division_givaudan="Taste & Wellbeing"),
        question_a_poser="", confiance="moyen", sources=[Source(type="article", libelle="a", url=item.url)])
    filtre = ResultatFiltre(retenue=True, famille="reglementation_sensorielle", score=0.6, seuil=0.5)
    repository.save_result(item, filtre, repository.ANALYSEE, [fiche])
    return TestClient(app)


def test_feedback_is_stored_and_feeds_the_kpi(client):
    r = client.post("/opportunities/a1--nestle/feedback", json={"utile": True, "profil_id": "tout"})
    assert r.status_code == 201 and r.json()["utile"] is True and r.json()["profil_id"] == "tout"
    client.post("/opportunities/a1--nestle/feedback", json={"utile": False, "commentaire": "hors portefeuille"})
    t = kpi.compute().total
    assert (t.fiches_notees, t.fiches_utiles, t.taux_fiches_utiles_pct) == (1, 0, 0.0)  # le dernier avis compte


def test_feedback_errors(client, monkeypatch):
    assert client.post("/opportunities/inconnue/feedback", json={"utile": True}).status_code == 404
    assert client.post("/opportunities/a1--nestle/feedback", json={"utile": True, "profil_id": "x"}).status_code == 404
    assert client.post("/opportunities/a1--nestle/feedback", json={"commentaire": "sans avis"}).status_code == 422
    assert client.post("/opportunities/a1--nestle/feedback",
                       json={"utile": True, "commentaire": "x" * 1001}).status_code == 422
    assert client.post("/opportunities/a1--nestle/feedback?dummy=true", json={"utile": True}).status_code == 201
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    assert client.post("/opportunities/a1--nestle/feedback", json={"utile": True}).status_code == 409


def test_feedback_table_holds_no_personal_field():
    from veille import store

    table = next(s for s in store.SCHEMA if "CREATE TABLE IF NOT EXISTS retours" in s)
    columns = set(re.findall(r"^\s+(\w+) ", table, re.M))
    assert columns == {"id", "fiche_id", "profil_id", "utile", "commentaire", "cree_le"}


def test_feedback_never_reaches_the_llm():
    """Aucun module qui construit des prompts ou appelle le LLM ne lit les retours."""
    for name in ("llm", "analyze", "opportunities", "pipeline", "worker", "prompting"):
        source = (ROOT / "veille" / f"{name}.py").read_text(encoding="utf-8")
        for access in ("FROM retours", "RetourEntree", "save_feedback", ".commentaire", '["commentaire"]'):
            assert access not in source, f"{name} lit les retours ({access})"
