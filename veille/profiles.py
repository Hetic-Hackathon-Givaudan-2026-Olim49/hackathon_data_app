"""Profils de ciblage : stockage (SQLite), union pour le pipeline, filtrage à la restitution.

Principe : le pipeline tourne UNE fois pour tous les commerciaux, sur l'union des profils
actifs (un seul passage du modèle par actualité), puis chaque commercial ne voit que les
fiches de son profil. Sur un critère, une liste vide signifie « tout ».

Limite assumée : l'union se fait critère par critère. Avec un profil « réglementation ×
Taste & Wellbeing » et un autre « matières premières × Fragrance & Beauty », une actualité
« réglementation × Fragrance & Beauty » est analysée alors qu'aucun profil ne la verra.
C'est du calcul en trop, jamais une fiche montrée à tort.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass

from veille import store, vocab
from veille.models import INCONNU, FicheOpportunite, ProfilCiblage, ProfilCiblageEntree

DEFAULT_ID = "tout"


class ProfilIntrouvable(KeyError):
    pass


class ProfilProtege(ValueError):
    pass


# ----------------------------------------------------------------------------------------
# Stockage
# ----------------------------------------------------------------------------------------
def _save(conn, profil: ProfilCiblage) -> None:
    conn.execute("INSERT OR REPLACE INTO profils (id, data) VALUES (?, ?)", (profil.id, profil.model_dump_json()))


def ensure_default() -> None:
    """Crée le profil « tout » (aucune restriction, actif) s'il n'existe pas."""
    with store.connect() as conn:
        if conn.execute("SELECT 1 FROM profils WHERE id = ?", (DEFAULT_ID,)).fetchone() is None:
            _save(conn, ProfilCiblage(id=DEFAULT_ID, nom="Tout (aucune restriction)"))


def list_profiles() -> list[ProfilCiblage]:
    ensure_default()
    with store.connect() as conn:
        rows = conn.execute("SELECT data FROM profils ORDER BY id").fetchall()
    profiles = [ProfilCiblage.model_validate_json(r["data"]) for r in rows]
    return sorted(profiles, key=lambda p: (p.id != DEFAULT_ID, p.nom.lower()))


def get_profile(profil_id: str) -> ProfilCiblage:
    ensure_default()
    with store.connect() as conn:
        row = conn.execute("SELECT data FROM profils WHERE id = ?", (profil_id,)).fetchone()
    if row is None:
        raise ProfilIntrouvable(profil_id)
    return ProfilCiblage.model_validate_json(row["data"])


def create_profile(entree: ProfilCiblageEntree) -> ProfilCiblage:
    profil = ProfilCiblage(id=uuid.uuid4().hex[:8], **entree.model_dump())
    with store.connect() as conn:
        _save(conn, profil)
    return profil


def update_profile(profil_id: str, entree: ProfilCiblageEntree) -> ProfilCiblage:
    get_profile(profil_id)  # 404 si absent
    profil = ProfilCiblage(id=profil_id, **entree.model_dump())
    with store.connect() as conn:
        _save(conn, profil)
    return profil


def delete_profile(profil_id: str) -> None:
    if profil_id == DEFAULT_ID:
        raise ProfilProtege("Le profil « tout » ne peut pas être supprimé (désactivez-le avec PUT, actif=false).")
    get_profile(profil_id)
    with store.connect() as conn:
        conn.execute("DELETE FROM profils WHERE id = ?", (profil_id,))


# ----------------------------------------------------------------------------------------
# Union pour le pipeline
# ----------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Ciblage:
    """Ce que le pipeline doit couvrir. None = aucune restriction ; ensemble vide = rien."""

    familles: frozenset[str] | None = None
    divisions: frozenset[str] | None = None
    types: frozenset[str] | None = None

    @property
    def rien(self) -> bool:
        return self.familles is not None and not self.familles

    def categories(self) -> frozenset[str] | None:
        """Catégories produits des divisions ciblées (étape 4)."""
        if self.divisions is None:
            return None
        return frozenset(c for c, spec in vocab.categories().items() if spec["division"] in self.divisions)


TOUT = Ciblage()


def _union(values: list[list[str]]) -> frozenset[str] | None:
    if any(not v for v in values):  # un profil sans restriction sur ce critère : tout
        return None
    return frozenset(x for v in values for x in v)


def union(profiles: list[ProfilCiblage]) -> Ciblage:
    active = [p for p in profiles if p.actif]
    if not active:
        return Ciblage(frozenset(), frozenset(), frozenset())
    return Ciblage(
        familles=_union([p.familles for p in active]),
        divisions=_union([p.divisions for p in active]),
        types=_union([p.types_opportunite for p in active]),
    )


def current() -> Ciblage:
    return union(list_profiles())


# ----------------------------------------------------------------------------------------
# Filtrage à la restitution
# ----------------------------------------------------------------------------------------
def fiche_divisions(fiche: FicheOpportunite) -> set[str]:
    """Division de l'opportunité ; à défaut, celles des catégories de l'entreprise."""
    if fiche.opportunite.division_givaudan != INCONNU:
        return {fiche.opportunite.division_givaudan}
    cats = vocab.categories()
    return {cats[c]["division"] for c in fiche.entreprise.categories if c in cats}


def matches(fiche: FicheOpportunite, profil: ProfilCiblage) -> bool:
    if profil.familles and fiche.famille not in profil.familles:
        return False
    if profil.types_opportunite and fiche.opportunite.type_opportunite not in profil.types_opportunite:
        return False
    if profil.divisions and not (fiche_divisions(fiche) & set(profil.divisions)):
        return False
    return True


def filter_fiches(fiches: list[FicheOpportunite], profil: ProfilCiblage | None) -> list[FicheOpportunite]:
    return fiches if profil is None else [f for f in fiches if matches(f, profil)]


def dumps(ciblage: Ciblage) -> str:
    """Forme lisible (journaux)."""
    def fmt(v):
        return "tout" if v is None else (sorted(v) or "rien")
    return json.dumps({"familles": fmt(ciblage.familles), "divisions": fmt(ciblage.divisions),
                       "types": fmt(ciblage.types)}, ensure_ascii=False)
