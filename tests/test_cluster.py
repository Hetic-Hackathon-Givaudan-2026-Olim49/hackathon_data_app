"""Regroupement par événement (étape 3) et calibrage du seuil (D)."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ADMIN_HEADERS

import veille.match
from veille import cluster, pipeline, profiles, repository, settings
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

T0 = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)
FILTRE = ResultatFiltre(retenue=True, famille="matieres_premieres_aromatiques", score=0.7, seuil=0.5)


@pytest.fixture(autouse=True)
def tmp_db(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "veille.db")
    monkeypatch.setattr(settings, "CLUSTER_THRESHOLD", 0.8)
    monkeypatch.setattr(veille.match, "load_reference", lambda: [])


def _item(n, media="m.fr", date=T0):
    return Actualite(id=f"a{n}", titre=f"Titre {n}", url=f"https://{media}/{n}", media=media, langue="french", date=date)


V_CACAO, V_CACAO_BIS, V_VANILLE = [1.0, 0.0, 0.0], [0.95, 0.31, 0.0], [0.0, 0.0, 1.0]  # cos(cacao, bis) ≈ 0.95
V_PROCHE = [0.75, 0.66, 0.0]  # cos(cacao, proche) ≈ 0.75 : zone incertaine, sous le seuil


def _stored(item, vector):
    repository.save_article(item, FILTRE, repository.EN_ATTENTE)
    return cluster.assign(item, vector)


# ---- Rattachement --------------------------------------------------------------------------
def test_same_event_joins_group_other_event_founds_one():
    assert _stored(_item(1), V_CACAO) == "a1"
    assert _stored(_item(2, "autre.fr"), V_CACAO_BIS) == "a1"
    assert _stored(_item(3), V_VANILLE) == "a3"


def test_outside_time_window_founds_a_new_group():
    _stored(_item(1), V_CACAO)
    late = _item(2, date=T0 + timedelta(hours=settings.CLUSTER_WINDOW_HOURS + 1))
    assert _stored(late, V_CACAO_BIS) == "a2"


def test_uncertain_pairs_are_recorded_for_review():
    _stored(_item(1), V_CACAO)
    _stored(_item(2), V_PROCHE)  # 0.75 : pas regroupé, mais paire à annoter
    [pair] = cluster.review_queue()
    assert pair["cle"] == "a1|a2" and 0.74 < pair["similarite"] < 0.76
    assert cluster.cluster_of("a2") == "a2"


def test_applied_threshold_wins_over_default():
    cluster.apply_threshold(0.7)
    _stored(_item(1), V_CACAO)
    assert _stored(_item(2), V_PROCHE) == "a1"


# ---- Une analyse LLM par groupe ------------------------------------------------------------
def _fiche(item, entreprise="Nestlé"):
    return FicheOpportunite(
        id=f"{item.id}--{entreprise.lower()}", signal=Signal(titre=item.titre, media=item.media, date=item.date, url=item.url),
        famille="matieres_premieres_aromatiques", score_filtre=0.7, ce_que_ca_implique="", faits=[], chaine_impact=[],
        entreprise=EntrepriseConcernee(nom=entreprise, raison="r", source="https://off/x", score=1),
        opportunite=HypotheseOpportunite(entreprise=entreprise, division_givaudan="Taste & Wellbeing"),
        question_a_poser="", confiance="moyen", sources=[Source(type="article", libelle="a", url=item.url)])


def test_worker_analyses_one_article_per_group(monkeypatch):
    from veille import worker

    calls = []

    def fake_run(item, *a, **k):
        calls.append(item.id)
        return Analyse(faits=[], hypotheses=AnalyseImpact()), [], [_fiche(item)]

    monkeypatch.setattr(pipeline, "run_on_item", fake_run)
    _stored(_item(1), V_CACAO)
    _stored(_item(2, "autre.fr"), V_CACAO_BIS)
    _stored(_item(3), V_VANILLE)
    w = worker.Worker()
    while w.process_next():
        pass
    # a1 et a2 : même événement, un seul des deux passe par le LLM (le mieux noté ; ici, scores égaux)
    assert len(calls) == 2 and "a3" in calls and len({"a1", "a2"} & set(calls)) == 1
    other = ({"a1", "a2"} - set(calls)).pop()
    with repository.store.connect() as conn:
        assert conn.execute("SELECT statut FROM articles WHERE id = ?", (other,)).fetchone()[0] == repository.REGROUPEE


# ---- Restitution : une fiche par événement, groupe informatif --------------------------------
def test_report_one_fiche_per_event_with_group_sources_and_unchanged_order():
    for n, media, vector in ((1, "m.fr", V_CACAO), (2, "autre.fr", V_CACAO_BIS), (3, "m.fr", V_VANILLE)):
        item = _item(n, media)
        _stored(item, vector)
        repository.save_fiches(item.id, [_fiche(item)])  # fiches en double (avant regroupement)
    rows = repository.list_fiches_with_groups()
    fiches = cluster.one_per_event(rows)
    assert len(fiches) == 2
    cacao = next(f for f in fiches if f.groupe)
    assert cacao.groupe.nb_articles == 2 and cacao.groupe.nb_medias == 2 and len(cacao.groupe.sources) == 2
    # L'ordre suit les lignes d'entrée : la taille du groupe ne change jamais la priorité.
    kept_order = [r[0].id for r in rows if r[0].id in {f.id for f in fiches}]
    assert [f.id for f in fiches] == kept_order


def test_in_memory_grouping_and_on_demand_pipeline(monkeypatch):
    items = [_item(1), _item(2, "autre.fr"), _item(3)]
    vectors = {"Titre 1": V_CACAO, "Titre 2": V_CACAO_BIS, "Titre 3": V_VANILLE}

    class F:
        text_of = staticmethod(lambda i: i.titre)
        embedder = staticmethod(lambda texts: [vectors[t] for t in texts])

        def apply(self, its, familles=None, vectors=None):
            return [FILTRE.model_copy(update={"score": 0.9 - 0.1 * k}) for k in range(len(its))]

    calls = []

    def fake_run(item, *a, **k):
        calls.append(item.id)
        return Analyse(faits=[], hypotheses=AnalyseImpact()), [], [_fiche(item)]

    monkeypatch.setattr(pipeline, "collect", lambda *a, **k: (items, []))
    monkeypatch.setattr(pipeline, "get_filter", lambda langs: F())
    monkeypatch.setattr(pipeline, "run_on_item", fake_run)
    monkeypatch.setattr(profiles, "current", lambda: profiles.TOUT)
    resp = pipeline.opportunities(None, "7d", ["french"], 10, 10, 5)
    assert sorted(calls) == ["a1", "a3"] and len(resp.fiches) == 2
    grouped = next(f for f in resp.fiches if f.groupe)
    assert grouped.groupe.nb_medias == 2 and {s.url for s in grouped.groupe.sources} == {items[0].url, items[1].url}


# ---- Calibrage -----------------------------------------------------------------------------
def test_best_threshold_minimises_errors_and_prefers_human():
    pairs = [{"similarite": s, "meme": m, "source": "llm"} for s, m in
             ((0.95, True), (0.90, True), (0.84, True), (0.78, False), (0.72, False))]
    assert cluster.best_threshold(pairs) == {"seuil": 0.81, "erreurs": 0, "paires": 5, "humaines": 0}
    _stored(_item(1), V_CACAO)
    _stored(_item(2), V_PROCHE)
    cluster.annotate("a1|a2", False, "llm")
    cluster.annotate("a1|a2", True, "humain")
    [p] = cluster.labelled_pairs()
    assert p["meme"] is True and p["source"] == "humain"
    assert cluster.review_queue() == []  # déjà annotée par un humain


def test_admin_cluster_endpoints_and_duplicate_signal():
    from veille.api import app

    client = TestClient(app, headers=ADMIN_HEADERS)
    a1, a2 = _item(1), _item(2, "autre.fr")
    _stored(a1, V_CACAO)
    _stored(a2, V_PROCHE)
    cluster.annotate("a1|a2", False, "llm", "deux faits distincts")
    page = client.get("/admin/clusters")
    assert page.status_code == 200 and "Titre 1" in page.text and "deux faits distincts" in page.text
    assert 'src="http' not in page.text and "<link" not in page.text  # autonome
    assert client.post("/admin/clusters/avis", json={"cle": "x|y", "meme": True}).status_code == 404
    assert client.post("/admin/clusters/avis", json={"cle": "a1|a2", "meme": True}).status_code == 204
    before = cluster.threshold()
    assert client.get("/admin/clusters/data").json()["proposition"]["humaines"] == 1
    assert cluster.threshold() == before  # jamais modifié automatiquement
    assert client.post("/admin/clusters/seuil", json={"seuil": 0.74}).json()["seuil_applique"] == 0.74
    # Bouton « doublon » côté commerciaux
    repository.save_fiches(a1.id, [_fiche(a1)])
    repository.save_fiches(a2.id, [_fiche(a2, "Danone")])
    r = client.post("/opportunities/a1--nestlé/doublon", json={"fiche_id": "a2--danone"})
    assert r.status_code == 201 and r.json()["cle"] == "a1|a2"
    assert client.post("/opportunities/a1--nestlé/doublon", json={"fiche_id": "absente"}).status_code == 404


def test_comparison_with_leader_only_prevents_chaining():
    # A–B ≈ 0.80, B–C ≈ 0.80, mais A–C ≈ 0.28 : C ne doit pas rejoindre le groupe de A via B.
    a, b, c = [1.0, 0.0, 0.0], [0.8, 0.6, 0.0], [0.28, 0.96, 0.0]
    items = [_item(1), _item(2), _item(3)]
    assert cluster.group_in_memory(items, [a, b, c], seuil=0.79) == [[0, 1], [2]]
    _stored(items[0], a)
    _stored(items[1], b)
    assert _stored(items[2], c) == "a3"
