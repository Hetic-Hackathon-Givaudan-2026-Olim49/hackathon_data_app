"""KPI back-office : définitions calculées sur une base fictive maîtrisée."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ADMIN_HEADERS

from veille import kpi, repository, settings, store
from veille.models import (
    Actualite,
    Diagnostic,
    EntrepriseConcernee,
    FicheOpportunite,
    HypotheseOpportunite,
    ResultatFiltre,
    Signal,
    Source,
)

DAY1 = datetime(2026, 11, 30, 10, tzinfo=timezone.utc)
DAY2 = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def tmp_db(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "veille.db")


def _item(n, source="gdelt"):
    return Actualite(id=f"a{n}", titre=f"T{n}", url=f"https://m.fr/{n}", langue="french", source_api=source)


def _filtre(retenue):
    return ResultatFiltre(retenue=retenue, famille="reglementation_sensorielle", score=0.6 if retenue else 0.3, seuil=0.5)


def _fiche(item, entreprise, division="Taste & Wellbeing"):
    return FicheOpportunite(
        id=f"{item.id}--{entreprise}", signal=Signal(titre=item.titre, media="m", date=None, url=item.url),
        famille="reglementation_sensorielle", score_filtre=0.6, ce_que_ca_implique="", faits=[], chaine_impact=[],
        entreprise=EntrepriseConcernee(nom=entreprise, raison="catégorie commune", source="https://off/x", score=1),
        opportunite=HypotheseOpportunite(entreprise=entreprise, division_givaudan=division),
        question_a_poser="", confiance="moyen", sources=[Source(type="article", libelle="a", url=item.url)])


def _feed():
    # Jour 1 : 4 collectés (2 GDELT, 2 Google News), 3 retenus dont 1 encore en file.
    diag_titre = Diagnostic(texte_analyse="titre", llm_fournisseurs={"groq:gpt": 3},
                            bascules_llm=["3a-faits : bascule mistral → groq (402)"])
    diag_article = Diagnostic(texte_analyse="article", llm_fournisseurs={"groq:gpt": 2, "ollama:qwen3:8b": 1},
                              bascules_llm=["5-opportunites : bascule groq → ollama (429)"])
    a1, a2, a3, a4 = _item(1), _item(2, "googlenews"), _item(3, "googlenews"), _item(4)
    repository.save_article(a1, _filtre(True), repository.EN_ATTENTE, when=DAY1)
    repository.save_fiches(a1.id, [_fiche(a1, "Nestlé"), _fiche(a1, "Danone")])
    repository.mark(a1.id, repository.ANALYSEE, diag=diag_article)
    repository.save_article(a2, _filtre(True), repository.EN_ATTENTE, when=DAY1)  # analysée, sans division
    repository.save_fiches(a2.id, [_fiche(a2, "Nestlé", division="inconnu")])
    repository.mark(a2.id, repository.ANALYSEE, diag=diag_titre)
    repository.save_article(a3, _filtre(True), repository.EN_ATTENTE, when=DAY1)  # toujours en file
    repository.save_article(a4, _filtre(False), repository.ECARTEE, when=DAY1)
    # Jour 2 : 1 collecté, écarté.
    repository.save_article(_item(5), _filtre(False), repository.ECARTEE, when=DAY2)
    with store.connect() as conn:  # retours : a1--Nestlé utile puis inutile (le dernier compte), a1--Danone utile
        for fiche_id, utile, minute in (("a1--Nestlé", 1, 1), ("a1--Danone", 1, 2), ("a1--Nestlé", 0, 3)):
            conn.execute("INSERT INTO retours (fiche_id, profil_id, utile, commentaire, cree_le) VALUES (?, ?, ?, ?, ?)",
                         (fiche_id, "tout", utile, None, repository.iso(DAY1.replace(minute=minute))))
    repository.record_passage(DAY1, None, 4, 4, 3, 0,
                              [{"source": "gdelt", "langue": "french", "issue": i, "articles": 0}
                               for i in ("articles", "vide", "refus", "refus")]
                              + [{"source": "gdelt", "langue": "french", "issue": "articles", "articles": 3,
                                  "tentative": 2}]
                              + [{"source": "googlenews", "langue": "french", "issue": "articles", "articles": 2}], [])


def test_kpi_definitions_on_controlled_data():
    _feed()
    k = kpi.compute(datetime(2026, 11, 29, tzinfo=timezone.utc), datetime(2026, 12, 2, tzinfo=timezone.utc))
    t = k.total
    assert (t.articles_collectes, t.articles_pertinents, t.taux_pertinence_pct) == (5, 3, 60.0)
    # 2 retenues traitées (a3 en file exclue), 1 seule avec une opportunité rattachée à une division
    assert (t.actualites_retenues_traitees, t.actualites_avec_opportunite_division, t.taux_correspondance_pct) == (2, 1, 50.0)
    assert t.entreprises_avec_opportunite == 2 and t.entreprises_sourcees_pct == 100.0
    assert (t.fiches, t.fiches_notees, t.fiches_utiles, t.taux_fiches_utiles_pct) == (3, 2, 1, 50.0)
    assert k.articles_en_attente == 1
    s = t.sante
    assert s.articles_par_source == {"gdelt": 3, "googlenews": 2}
    assert s.fiches_titre_seul_pct == pytest.approx(33.3)
    assert s.gdelt_issues == {"articles": 1, "vide": 1, "refus": 2}
    assert s.gdelt_secondes_tentatives == {"articles": 1, "vide": 0, "refus": 0}
    assert s.bascules_llm == {"mistral": 1, "groq": 1}
    assert s.appels_llm_par_fournisseur == {"groq:gpt": 5, "ollama:qwen3:8b": 1}
    assert [d.jour for d in k.par_jour] == ["2026-11-30", "2026-12-01"]
    assert k.par_jour[1].articles_collectes == 1 and k.par_jour[1].taux_pertinence_pct == 0.0


def test_admin_endpoints_and_date_only_end_covers_the_day():
    from veille.api import app

    _feed()
    client = TestClient(app, headers=ADMIN_HEADERS)
    r = client.get("/admin/kpis", params={"debut": "2026-12-01", "fin": "2026-12-01"}).json()
    assert r["total"]["articles_collectes"] == 1 and "taux_correspondance_pct" in r["definitions"]
    page = client.get("/admin", params={"debut": "2026-11-30", "fin": "2026-12-01"})
    assert page.status_code == 200 and "<svg" in page.text and "Taux de correspondance" in page.text
    assert "<script" not in page.text and "<link" not in page.text and 'src="http' not in page.text  # autonome
