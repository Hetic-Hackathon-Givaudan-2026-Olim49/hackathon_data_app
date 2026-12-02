"""Règles de l'étape 5 : un test par règle (prompt + contrôle après coup)."""

from datetime import datetime, timezone

from veille import opportunities, rules5
from veille.models import EntrepriseConcernee, Fait, HypotheseOpportunite
from veille.opportunities import validate

COMPANIES = [EntrepriseConcernee(nom="Nestlé", raison="r", source="https://off/n", score=1)]
ARTICLE_DATE = datetime(2026, 11, 12, tzinfo=timezone.utc)


def _facts(*enonces):
    return [Fait(enonce=e, citation=e, source_url="https://a") for e in enonces]


def _opp(hypothese, fenetre="inconnu", question="Comment ajustez-vous vos recettes ?", faits=(0,)):
    return HypotheseOpportunite(entreprise="Nestlé", type_opportunite="reformulation",
                                division_givaudan="Taste & Wellbeing", hypothese=hypothese,
                                fenetre_action=fenetre, question_client=question, faits_utilises=list(faits))


def _run(opp, facts):
    rejects = []
    kept = validate([opp], COMPANIES, len(facts), [], rejects, None, facts, ARTICLE_DATE)
    return kept, rejects


def test_rule_taste_smell_formulation_never_packaging_or_communication():
    facts = _facts("Le prix du cacao a atteint un record historique.")
    kept, rejects = _run(_opp("Nestlé pourrait revoir l'emballage de ses tablettes."), facts)
    assert kept == [] and "hors goût" in rejects[0]
    kept, _ = _run(_opp("Nestlé pourrait lancer une campagne de communication sur le cacao."), facts)
    assert kept == []
    kept, _ = _run(_opp("Nestlé pourrait reformuler ses tablettes avec un arôme cacao pour garder le goût."), facts)
    assert len(kept) == 1


def test_rule_variation_direction_copied_from_facts():
    facts = _facts("Le prix de la vanille a augmenté fortement.")
    kept, rejects = _run(_opp("La baisse du prix de la vanille pourrait inciter Nestlé à en ajouter."), facts)
    assert kept == [] and "sens de variation" in rejects[0]
    # Reprendre le sens des faits reste permis, même si l'hypothèse parle ensuite de réduire une dose
    kept, _ = _run(_opp("La hausse du prix de la vanille pourrait pousser Nestlé à réduire la dose."), facts)
    assert len(kept) == 1
    assert rules5.direction_conflict("baisse attendue", "hausse puis baisse des prix") is None  # faits ambigus


def test_rule_variation_ignores_company_actions_n03():
    # Cas réel (évaluation V3, n03 vanille) : rejeté à tort avant la correction.
    facts = _facts("Le prix fixé pour la vanille verte est de 10 000 ariary/kg en 2026.",
                   "Le prix du girofle malgache est d'environ 5,85 USD/kg, en baisse de 6 % sur un an.")
    hyp = ("Nestlé pourrait réduire l'utilisation de vanille verte en raison des coûts élevés et augmenter "
           "l'utilisation de girofle malgache comme note épicée, tout en conservant l'équilibre gustatif.")
    assert rules5.directions(" ".join(f.enonce for f in facts)) == {"baisse"}
    assert rules5.directions(hyp) == set()  # « augmenter l'utilisation » : action, pas un prix
    kept, rejects = _run(_opp(hyp, faits=(0, 1)), facts)
    assert len(kept) == 1 and rejects == []
    # Un vrai contresens sur le prix du girofle reste rejeté.
    kept, rejects = _run(_opp("La hausse du prix du girofle pourrait pousser Nestlé vers la vanille.", faits=(1,)), facts)
    assert kept == [] and "sens de variation" in rejects[0]
    # Un mot de variation sans prix, production ni demande ne compte pas.
    assert rules5.directions("Nestlé pourrait augmenter la part d'arôme.") == set()


def test_rule_variation_known_limit_n15_n03():
    """LIMITE CONNUE (évaluation V3 Groq, notée non plausible) : la règle laisse passer ces contresens.

    n15 : le recul du cacao n'est exprimé que par des chiffres (3 895 $/t contre un pic de 12 906 $/t),
    sans mot de baisse ; le seul sens détecté dans les faits est la hausse des friandises (« 4 % plus
    cher »), sur un autre produit. L'hypothèse « hausse du coût du cacao » paraît donc cohérente.
    n03 : « maîtriser les coûts » n'affirme aucun sens ; rien à comparer.
    Les corriger demanderait de comparer des nombres et de rattacher chaque sens à son produit :
    hors de portée d'une règle simple. Si ce test échoue, la règle a progressé : mettre à jour le README.
    """
    n15 = _facts(
        "Le 1er juin 2026, le prix du cacao était d'environ 3 895 dollars la tonne sur les marchés de Londres et New York.",
        "En décembre 2024, le prix du cacao avait atteint un pic de 12 906 dollars la tonne.",
        "Pour Pâques 2026, les friandises chocolatées coûtaient en moyenne 4 % plus cher qu'un an plus tôt "
        "et 36 % plus cher qu'en 2022, selon l'UFC Que Choisir.")
    hyp = ("Nestlé pourrait être amené à réduire la teneur en cacao ou à ajuster le profil aromatique de ses "
           "produits chocolatés pour compenser la hausse du coût du cacao.")
    assert rules5.directions(" ".join(f.enonce for f in n15)) == {"hausse"}  # friandises, pas le cacao
    kept, rejects = _run(_opp(hyp, faits=(0, 1, 2)), n15)
    assert len(kept) == 1 and rejects == []  # contresens non détecté
    n03 = _facts("Le prix plancher fixé pour la vanille verte est de 10 000 ariary/kg en 2026.")
    hyp = "Nestlé pourrait ajuster le dosage de vanille verte afin de maîtriser les coûts."
    assert rules5.directions(hyp) == set()
    kept, _ = _run(_opp(hyp), n03)
    assert len(kept) == 1


def test_rule_no_premise_absent_from_facts():
    facts = _facts("La production de cacao pourrait chuter de 25 % en Côte d'Ivoire.")
    kept, rejects = _run(_opp("Nestlé pourrait substituer 40 % du cacao par un arôme."), facts)
    assert kept == [] and "prémisse absente" in rejects[0] and "40" in rejects[0]
    kept, _ = _run(_opp("Avec une chute de 25 %, Nestlé pourrait sécuriser un arôme cacao."), facts)
    assert len(kept) == 1
    kept, _ = _run(_opp("Nestlé pourrait reformuler.", question="Quelles gammes 2031 sont concernées ?"), facts)
    assert kept == []  # la question client est aussi contrôlée


def test_rule_action_window_computed_from_fact_dates():
    no_date = _facts("Le prix de la vanille a augmenté fortement.")
    [opp], rejects = _run(_opp("Nestlé pourrait sécuriser un arôme vanille.", fenetre="0-3 mois"), no_date)
    assert opp.fenetre_action == "inconnu" and "aucune date" in rejects[0]  # conservée, fenêtre corrigée
    dated = _facts("L'interdiction entrera en vigueur en 2027, avec six mois pour écouler les stocks.")
    [opp], _ = _run(_opp("Nestlé pourrait reformuler ses recettes.", fenetre="avant l'entrée en vigueur (2027)"), dated)
    assert opp.fenetre_action == "avant l'entrée en vigueur (2027)"
    [opp], rejects = _run(_opp("Nestlé pourrait reformuler ses recettes.", fenetre="avant fin 2029"), dated)
    assert opp.fenetre_action == "inconnu" and "2029" in rejects[0]


def test_prompt_states_the_rules_and_fewshot_examples_respect_them():
    for words in ("GOÛT", "emballage", "Sens des variations", "Aucune prémisse absente", "dates ou durées"):
        assert words in opportunities.SYSTEM
    examples = [
        (["La Commission européenne interdit le dioxyde de titane (E171) comme additif alimentaire.",
          "Les fabricants ont six mois pour écouler leurs stocks."], opportunities.FEWSHOT[0][1]["opportunites"]),
        (["Les prix de la vanille ont augmenté de 40 %.", "Un cyclone a frappé Madagascar."],
         opportunities.FEWSHOT[1][1]["opportunites"]),
    ]
    for facts_text, opps in examples:
        facts = _facts(*facts_text)
        for raw in opps:
            opp = HypotheseOpportunite(**{**raw, "entreprise": "Nestlé"})
            rejects = []
            assert validate([opp], COMPANIES, len(facts), [], rejects, None, facts, None), rejects
            assert rejects == [], rejects
