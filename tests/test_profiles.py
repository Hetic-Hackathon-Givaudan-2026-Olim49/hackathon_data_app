"""Profils de ciblage : stockage, union pour le pipeline, filtrage à la restitution."""

import pytest
from fastapi.testclient import TestClient

from veille import pipeline, profiles, settings
from veille.filter import HORS_PERIMETRE, FamilyFilter
from veille.match import match
from veille.models import (
    Actualite,
    AnalyseImpact,
    EntrepriseConcernee,
    FicheOpportunite,
    HypotheseOpportunite,
    ProfilCiblage,
    ProfilCiblageEntree,
    Signal,
    Source,
)
from veille.opportunities import validate


@pytest.fixture(autouse=True)
def tmp_db(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "veille.db")


def _p(**kw):
    return ProfilCiblage(id=kw.pop("id", "x"), nom=kw.pop("nom", "P"), **kw)


# ---- Stockage ----------------------------------------------------------------------------
def test_default_profile_exists_and_is_protected():
    [tout] = profiles.list_profiles()
    assert tout.id == "tout" and tout.actif and not tout.familles
    with pytest.raises(profiles.ProfilProtege):
        profiles.delete_profile("tout")


def test_crud_roundtrip():
    created = profiles.create_profile(ProfilCiblageEntree(nom="Boissons", divisions=["Taste & Wellbeing"]))
    assert profiles.get_profile(created.id).nom == "Boissons"
    updated = profiles.update_profile(created.id, ProfilCiblageEntree(nom="Boissons", actif=False))
    assert updated.actif is False and updated.divisions == []
    profiles.delete_profile(created.id)
    with pytest.raises(profiles.ProfilIntrouvable):
        profiles.get_profile(created.id)


def test_api_profiles_endpoints():
    client = TestClient(__import__("veille.api", fromlist=["app"]).app)
    r = client.post("/profiles", json={"nom": "Réglementation", "familles": ["reglementation_sensorielle"]})
    assert r.status_code == 201
    pid = r.json()["id"]
    assert {p["id"] for p in client.get("/profiles").json()} == {"tout", pid}
    assert client.put(f"/profiles/{pid}", json={"nom": "R2"}).json()["nom"] == "R2"
    assert client.post("/profiles", json={"nom": "x", "familles": ["inconnue"]}).status_code == 422
    assert client.delete("/profiles/tout").status_code == 409
    assert client.delete(f"/profiles/{pid}").status_code == 204
    assert client.get(f"/profiles/{pid}").status_code == 404
    assert client.get("/opportunities", params={"dummy": "true", "profil_id": "absent"}).status_code == 404


# ---- Union -------------------------------------------------------------------------------
def test_union_unrestricted_profile_means_everything():
    c = profiles.union([_p(familles=["reglementation_sensorielle"]), _p()])
    assert c == profiles.TOUT


def test_union_of_restricted_profiles_and_inactive_ignored():
    c = profiles.union([
        _p(familles=["reglementation_sensorielle"], divisions=["Taste & Wellbeing"], types_opportunite=["reformulation"]),
        _p(familles=["matieres_premieres_aromatiques"], divisions=["Taste & Wellbeing"], types_opportunite=["lancement"]),
        _p(actif=False),  # inactif : n'élargit rien
    ])
    assert c.familles == {"reglementation_sensorielle", "matieres_premieres_aromatiques"}
    assert c.types == {"reformulation", "lancement"}
    assert "boissons_sans_alcool" in c.categories() and "parfumerie_fine" not in c.categories()


def test_no_active_profile_targets_nothing():
    assert profiles.union([_p(actif=False)]).rien


# ---- Étape 2 : meilleure famille parmi les familles ciblées --------------------------------
REFS = [("reglementation_sensorielle", "french", [1.0, 0.0, 0.0]),
        ("matieres_premieres_aromatiques", "french", [0.0, 1.0, 0.0]),
        (HORS_PERIMETRE, "french", [0.0, 0.0, 1.0])]
VECTORS = {"additif et vanille": [0.9, 0.6, 0.0], "additif": [1.0, 0.05, 0.0]}


def _filter():
    return FamilyFilter(REFS, lambda texts: [VECTORS[t] for t in texts])


def _item(t):
    return Actualite(id=t, titre=t, url=f"https://x/{t}", langue="french")


def test_filter_picks_best_targeted_family(monkeypatch):
    monkeypatch.setattr(settings, "FILTER_THRESHOLD", 0.5)
    [r] = _filter().apply([_item("additif et vanille")], {"matieres_premieres_aromatiques"})
    assert r.retenue and r.famille == "matieres_premieres_aromatiques" and r.visee


def test_filter_relevant_but_not_targeted_is_not_retained(monkeypatch):
    monkeypatch.setattr(settings, "FILTER_THRESHOLD", 0.5)
    [r] = _filter().apply([_item("additif")], {"matieres_premieres_aromatiques"})
    assert not r.retenue and not r.visee
    [r] = _filter().apply([_item("additif")], frozenset())  # aucun profil actif
    assert not r.retenue and not r.visee and r.famille == "reglementation_sensorielle"


def test_pipeline_does_not_analyse_untargeted_news(monkeypatch):
    monkeypatch.setattr(settings, "FILTER_THRESHOLD", 0.5)
    items = [_item("additif"), _item("additif et vanille")]
    monkeypatch.setattr(pipeline, "collect", lambda *a, **k: (items, []))
    monkeypatch.setattr(pipeline, "get_filter", lambda langs: _filter())
    monkeypatch.setattr(pipeline.step4, "load_reference", lambda: [])
    monkeypatch.setattr(profiles, "current", lambda: profiles.Ciblage(familles=frozenset({"matieres_premieres_aromatiques"})))
    analysed = []
    monkeypatch.setattr(pipeline, "run_on_item", lambda item, *a: analysed.append(item.titre) or (None, [], []))
    resp = pipeline.opportunities(None, "7d", ["french"], 10, 10, 5)
    assert analysed == ["additif et vanille"] and resp.nb_retenues == 1


# ---- Étape 4 : divisions via leurs catégories ----------------------------------------------
COMPANIES = [
    {"nom": "Boissons SA", "marques": [], "categories": {"boissons_sans_alcool": 60}, "pays": {"FR": 50},
     "produits_echantillonnes": 100, "sources": [{"base": "Open Food Facts", "url": "https://off/b"}]},
    {"nom": "Beauté SA", "marques": [], "categories": {"parfumerie_fine": 20}, "pays": {"FR": 20},
     "produits_echantillonnes": 50, "sources": [{"base": "Open Beauty Facts", "url": "https://obf/b"}]},
]


def test_match_restricts_to_targeted_division_categories_but_keeps_cited_company():
    analysis = AnalyseImpact(categories_produits=["boissons_sans_alcool", "parfumerie_fine"], pays=["FR"])
    cats_tw = profiles.Ciblage(divisions=frozenset({"Taste & Wellbeing"})).categories()
    assert [c.nom for c in match(analysis, COMPANIES, categories_ciblees=cats_tw)] == ["Boissons SA"]
    cited = match(analysis, COMPANIES, title="Beauté SA lance un parfum", categories_ciblees=cats_tw)
    assert {c.nom for c in cited} == {"Boissons SA", "Beauté SA"}


# ---- Étape 5 : type non ciblé rejeté après coup ---------------------------------------------
def test_validate_rejects_untargeted_type_and_traces_it():
    companies = [EntrepriseConcernee(nom="Boissons SA", raison="r", source="https://off/b", score=1)]
    opps = [HypotheseOpportunite(entreprise="Boissons SA", type_opportunite="lancement", faits_utilises=[0])]
    rejects = []
    assert validate(opps, companies, 1, COMPANIES, rejects, frozenset({"reformulation"})) == []
    assert "type d'opportunité non ciblé" in rejects[0]
    assert len(validate(opps, companies, 1, COMPANIES, [], None)) == 1


# ---- Restitution ---------------------------------------------------------------------------
def _fiche(famille, type_opp, division, categories=()):
    return FicheOpportunite(
        id="f", signal=Signal(titre="t", media="m", date=None, url="https://a"), famille=famille, score_filtre=0.6,
        ce_que_ca_implique="", faits=[], chaine_impact=[],
        entreprise=EntrepriseConcernee(nom="E", raison="r", source="https://s", score=1, categories=list(categories)),
        opportunite=HypotheseOpportunite(entreprise="E", type_opportunite=type_opp, division_givaudan=division),
        question_a_poser="", confiance="moyen", sources=[Source(type="article", libelle="a", url="https://a")])


def test_restitution_filter_by_profile():
    fiches = [_fiche("reglementation_sensorielle", "reformulation", "Taste & Wellbeing"),
              _fiche("tendances_gout_odorat", "lancement", "Fragrance & Beauty"),
              _fiche("reglementation_sensorielle", "reformulation", "inconnu", ["parfumerie_fine"])]
    p = _p(familles=["reglementation_sensorielle"], divisions=["Fragrance & Beauty"])
    kept = profiles.filter_fiches(fiches, p)
    assert kept == [fiches[2]]  # division déduite des catégories de l'entreprise
    assert profiles.filter_fiches(fiches, None) == fiches
