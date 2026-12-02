"""Règles de l'étape 5, vérifiées après coup sans LLM (en plus des consignes du prompt).

1. Goût, odeur, formulation : une hypothèse qui porte sur l'emballage ou la communication est rejetée.
2. Sens de la variation : si les faits utilisés vont dans un seul sens (hausse OU baisse), une
   hypothèse qui affirme le sens opposé, sans jamais reprendre celui des faits, est rejetée. Seuls
   comptent les sens portant sur un prix, une production ou une demande (même proposition) ; une
   action de l'entreprise (« augmenter le dosage ») n'est pas un sens de marché.
3. Aucune prémisse absente des faits : un nombre (chiffre, pourcentage, année) cité dans l'hypothèse
   ou la question client doit figurer dans les faits ou la date de l'article ; sinon rejet.
4. Fenêtre d'action datée : elle doit découler d'une date ou d'une durée présente dans les faits.
   Sans date dans les faits, ou avec une année qui n'y figure pas, elle est remplacée par
   « inconnu » (l'opportunité est conservée, la correction est tracée).

Ces contrôles sont volontairement simples (listes de mots, nombres) : ils attrapent les écarts
nets, pas les nuances. Ils complètent la relecture humaine, ils ne la remplacent pas.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime

from veille.models import INCONNU


def _norm(text: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text)


# ---- 1. Goût, odeur, formulation ----------------------------------------------------------
OFF_TOPIC = ("emballage", "packaging", "conditionnement", "communication", "marketing", "publicite",
             "publicitaire", "storytelling", "image de marque")


def off_topic_terms(text: str) -> list[str]:
    """Termes d'emballage ou de communication présents dans le texte."""
    t = _norm(text)
    return [w for w in OFF_TOPIC if re.search(rf"\b{re.escape(w)}", t)]


# ---- 2. Sens de la variation --------------------------------------------------------------
UP = ("hausse", "augment", "flamb", "envol", "grimp", "bond", "record", "progress", "renchier", "plus cher")
DOWN = ("baisse", "diminu", "chute", "recul", "effondr", "repli", "moins cher", "degringol")
# Un sens ne compte que s'il porte sur un marché : prix, production, demande (et leurs proches).
MARKET = ("prix", "cours", "cotation", "tarif", "cout", "production", "recolte", "rendement", "offre",
          "demande", "vente", "consommation", "stock", "volume", "export", "import", "approvisionnement")
# Actions de l'entreprise (« augmenter le dosage », « diminuer la dose ») : jamais un sens de marché.
ACTIONS = ("augmenter", "diminuer", "baisser", "hausser")
_CLAUSE = re.compile(r"[.;:!?](?:\s|$)|\n")


def _has(stems: tuple[str, ...], clause: str) -> bool:
    return any(re.search(rf"\b{w}", clause) for w in stems)


def directions(text: str) -> set[str]:
    """Sens (hausse / baisse) affirmés sur un marché : un mot de variation et un mot de marché dans la
    même proposition, hors verbes d'action de l'entreprise à l'infinitif."""
    found = set()
    for clause in _CLAUSE.split(_norm(text)):
        if not _has(MARKET, clause):
            continue
        clause = re.sub(rf"\b(?:{'|'.join(ACTIONS)})\b", " ", clause)
        if _has(UP, clause):
            found.add("hausse")
        if _has(DOWN, clause):
            found.add("baisse")
    return found


def direction_conflict(hypothesis: str, facts_text: str) -> str | None:
    """Sens affirmé à tort, ou None. Seulement si les faits vont dans un seul sens."""
    facts_dir = directions(facts_text)
    if len(facts_dir) != 1:
        return None
    hyp_dir = directions(hypothesis)
    (fact,) = facts_dir
    opposite = "baisse" if fact == "hausse" else "hausse"
    return opposite if opposite in hyp_dir and fact not in hyp_dir else None


# ---- 3. Aucune prémisse absente : nombres ---------------------------------------------------
_NUMBER = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")


def numbers(text: str) -> set[str]:
    return {n.replace(",", ".") for n in _NUMBER.findall(text)}


def unsupported_numbers(text: str, facts_text: str, article_date: datetime | None) -> list[str]:
    allowed = numbers(facts_text)
    if article_date:
        allowed |= {str(article_date.year), str(article_date.day), str(article_date.month)}
    return sorted(numbers(text) - allowed)


# ---- 4. Fenêtre d'action datée --------------------------------------------------------------
_MONTHS = ("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre",
           "novembre", "decembre", "january", "february", "march", "april", "june", "july", "august",
           "september", "october", "november", "december")
_WORD_NUMBERS = r"(?:un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|quinze|dix-huit|vingt)"
_UNITS = r"(?:jours?|semaines?|mois|ans?|annees?|trimestres?|days?|weeks?|months?|years?)"
_TIME = re.compile(rf"\b(?:19|20)\d\d\b|\b\d+\s*{_UNITS}\b|\b{_WORD_NUMBERS}\s+{_UNITS}\b|\b(?:{'|'.join(_MONTHS)})\b")
_YEAR = re.compile(r"\b(?:19|20)\d\d\b")


def has_time_reference(text: str) -> bool:
    return bool(_TIME.search(_norm(text)))


def window_problem(window: str, facts_text: str, article_date: datetime | None) -> str | None:
    """Pourquoi la fenêtre doit être remplacée par « inconnu », ou None si elle est acceptable."""
    if not window or _norm(window).strip() == INCONNU:
        return None
    if not has_time_reference(facts_text):
        return "aucune date ni durée dans les faits"
    allowed = set(_YEAR.findall(facts_text)) | ({str(article_date.year)} if article_date else set())
    extra = sorted(set(_YEAR.findall(window)) - allowed)
    return f"année absente des faits : {', '.join(extra)}" if extra else None
