"""Collecte continue (étape 2) et rapport : horodatage persistant, file séquentielle sans plafond."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import veille.collect
import veille.filter
import veille.match
import veille.pipeline
from veille import repository, settings, worker
from veille.models import (
    Actualite,
    Analyse,
    AnalyseImpact,
    EntrepriseConcernee,
    FicheOpportunite,
    HypotheseOpportunite,
    ResultatFiltre,
    Signal,
    Source,
)


@pytest.fixture(autouse=True)
def tmp_db(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "veille.db")
    monkeypatch.setattr(veille.match, "load_reference", lambda: [])


def _item(n, date=None):
    return Actualite(id=f"a{n}", titre=f"Titre {n}", url=f"https://m.fr/{n}", langue="french", date=date)


class FakeFilter:
    """Score = numéro de l'article / 100 ; retenu si ≥ 0.5. Vecteurs orthogonaux : aucun regroupement."""

    @staticmethod
    def text_of(item):
        return item.id

    @staticmethod
    def embedder(texts):
        return [[1.0 if k == int(t[1:]) else 0.0 for k in range(120)] for t in texts]

    def apply(self, items, familles=None, vectors=None):
        out = []
        for i in items:
            score = int(i.id[1:]) / 100
            out.append(ResultatFiltre(retenue=score >= 0.5, famille="reglementation_sensorielle", score=score, seuil=0.5))
        return out


def _fiche(item, entreprise="E", date=None):
    return FicheOpportunite(
        id=f"{item.id}--{entreprise.lower()}", signal=Signal(titre=item.titre, media="m", date=date, url=item.url),
        famille="reglementation_sensorielle", score_filtre=0.6, ce_que_ca_implique="", faits=[], chaine_impact=[],
        entreprise=EntrepriseConcernee(nom=entreprise, raison="r", source="https://s", score=1),
        opportunite=HypotheseOpportunite(entreprise=entreprise, type_opportunite="reformulation",
                                         division_givaudan="Taste & Wellbeing"),
        question_a_poser="", confiance="moyen", sources=[Source(type="article", libelle="a", url=item.url)])


@pytest.fixture
def fake_pipeline(monkeypatch):
    batches = []

    def fake_collect(query, languages, timespan, max_records, since=None, outcomes=None):
        batches.append(since)
        if outcomes is not None:
            outcomes.append({"source": "gdelt", "langue": "french", "issue": "articles", "articles": 3})
        return [_item(40), _item(70), _item(90)], []

    analysed = []

    def fake_run(item, filtre, text, reference, diag, ciblage=None, **kw):
        analysed.append(item.id)
        return Analyse(faits=[], hypotheses=AnalyseImpact()), [], [_fiche(item)]

    monkeypatch.setattr(veille.collect, "collect", fake_collect)
    monkeypatch.setattr(veille.filter, "get_filter", lambda langs: FakeFilter())
    monkeypatch.setattr(veille.pipeline, "run_on_item", fake_run)
    return batches, analysed


def test_first_pass_uses_initial_window_then_persisted_timestamp(fake_pipeline):
    batches, _ = fake_pipeline
    before = repository.now()
    assert worker.Worker().collect_once() == 2  # 70 et 90 retenus, 40 écarté
    assert before - batches[0] >= timedelta(hours=settings.COLLECT_INITIAL_HOURS) - timedelta(seconds=5)
    worker.Worker().collect_once()  # nouvelle instance : l'horodatage vient de SQLite
    last = datetime.fromisoformat(repository.get_state(worker.STATE_LAST))
    assert batches[1] <= last and last - batches[1] <= timedelta(minutes=settings.COLLECT_OVERLAP_MINUTES, seconds=5)


def test_already_seen_articles_are_not_queued_twice(fake_pipeline):
    worker.Worker().collect_once()
    assert worker.Worker().collect_once() == 0 and repository.pending_count() == 2


def test_all_sources_refused_does_not_advance_timestamp(monkeypatch, fake_pipeline):
    def refused(query, languages, timespan, max_records, since=None, outcomes=None):
        outcomes.append({"source": "gdelt", "langue": "french", "issue": "refus", "articles": 0})
        return [], ["gdelt : limite de débit"]

    monkeypatch.setattr(veille.collect, "collect", refused)
    worker.Worker().collect_once()
    assert repository.get_state(worker.STATE_LAST) is None


def test_queue_is_processed_sequentially_by_score_without_cap(monkeypatch, fake_pipeline):
    _, analysed = fake_pipeline
    many = [_item(n) for n in range(50, 100)]  # 50 articles retenus : aucun plafond par passage
    monkeypatch.setattr(veille.collect, "collect", lambda *a, **k: (many, []))
    worker.Worker().run(once=True)
    assert analysed == [f"a{n}" for n in range(99, 49, -1)]
    assert repository.pending_count() == 0 and len(repository.list_fiches()) == 50


def test_llm_unavailable_keeps_article_pending(monkeypatch, fake_pipeline):
    worker.Worker().collect_once()

    def down(*a, **k):
        raise HTTPException(502, "aucun fournisseur LLM")

    monkeypatch.setattr(veille.pipeline, "run_on_item", down)
    w = worker.Worker()
    assert w.process_next() is False and repository.pending_count() == 2
    assert w.process_next() is False  # en pause : pas de nouvel essai immédiat


def test_continuous_mode_disabled_in_demo(monkeypatch):
    monkeypatch.setattr(settings, "CONTINUOUS_MODE", True)
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    assert not worker.enabled() and worker.start_thread() is None


def test_report_reads_stored_fiches_with_profile_and_dates(monkeypatch):
    from veille.api import app

    monkeypatch.setattr(settings, "DEMO_MODE", False)
    monkeypatch.setattr(settings, "DUMMY_MODE", False)
    old, recent = datetime(2026, 10, 1, tzinfo=timezone.utc), datetime(2026, 11, 20, tzinfo=timezone.utc)
    filtre = ResultatFiltre(retenue=True, famille="reglementation_sensorielle", score=0.6, seuil=0.5)
    for n, date in ((1, old), (2, recent)):
        item = _item(n, date)
        repository.save_result(item, filtre, repository.ANALYSEE, [_fiche(item, date=date)])
    repository.save_article(_item(3), filtre, repository.EN_ATTENTE)
    client = TestClient(app)
    r = client.get("/report").json()
    assert r["nb_fiches"] == 2 and r["articles_en_attente"] == 1 and r["fiches"][0]["id"] == "a2--e"
    assert [f["id"] for f in client.get("/report", params={"debut": "2026-11-01"}).json()["fiches"]] == ["a2--e"]
    pid = client.post("/profiles", json={"nom": "F&B", "divisions": ["Fragrance & Beauty"]}).json()["id"]
    assert client.get("/report", params={"profil_id": pid}).json()["nb_fiches"] == 0
