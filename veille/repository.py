"""Accès aux données persistantes : articles, file d'attente, fiches, passages de collecte, état."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from veille import store
from veille.models import Actualite, Diagnostic, FicheOpportunite, ResultatFiltre, RetourReponse

EN_ATTENTE, ANALYSEE, ECARTEE, NON_VISEE, NON_ANALYSEE, ERREUR = (
    "en_attente", "analysee", "ecartee", "non_visee", "non_analysee", "erreur")
REGROUPEE = "regroupee"  # même événement qu'un article déjà analysé : pas de nouvel appel au LLM


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds") if dt else None


def statut_for(filtre: ResultatFiltre) -> str:
    if filtre.retenue:
        return EN_ATTENTE
    return NON_VISEE if not filtre.visee else ECARTEE


# ----------------------------------------------------------------------------------------
# Articles et file d'attente
# ----------------------------------------------------------------------------------------
def known_ids(ids: list[str]) -> set[str]:
    if not ids:
        return set()
    with store.connect() as conn:
        rows = conn.execute(f"SELECT id FROM articles WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()
    return {r["id"] for r in rows}


def save_article(item: Actualite, filtre: ResultatFiltre, statut: str, when: datetime | None = None) -> None:
    """Insère l'article ; s'il existe déjà, seul un passage à « analysee » met à jour son statut."""
    with store.connect() as conn:
        conn.execute(
            """INSERT INTO articles (id, titre, url, media, date, collecte_le, statut, retenue, visee, score,
                                     famille, data, filtre, source_api)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (id) DO UPDATE SET statut = excluded.statut, traite_le = excluded.collecte_le
               WHERE excluded.statut IN ('analysee', 'regroupee')""",
            (item.id, item.titre, item.url, item.media, iso(item.date), iso(when or now()), statut,
             int(filtre.retenue), int(filtre.visee), filtre.score, filtre.famille,
             item.model_dump_json(), filtre.model_dump_json(), item.source_api),
        )


def next_pending() -> tuple[Actualite, ResultatFiltre] | None:
    """Prochaine actualité à analyser : la mieux notée par le filtre."""
    with store.connect() as conn:
        row = conn.execute("SELECT data, filtre FROM articles WHERE statut = ? ORDER BY score DESC, collecte_le "
                           "LIMIT 1", (EN_ATTENTE,)).fetchone()
    if row is None:
        return None
    return Actualite.model_validate_json(row["data"]), ResultatFiltre.model_validate_json(row["filtre"])


def mark(article_id: str, statut: str, erreur: str | None = None, diag: Diagnostic | None = None) -> None:
    """Met à jour le statut ; `diag` conserve ce que le LLM a lu et quels fournisseurs ont servi (KPI)."""
    with store.connect() as conn:
        conn.execute("UPDATE articles SET statut = ?, traite_le = ?, erreur = ? WHERE id = ?",
                     (statut, iso(now()), erreur, article_id))
        if diag is not None:
            conn.execute("UPDATE articles SET texte_analyse = ?, llm_fournisseurs = ?, bascules_llm = ? WHERE id = ?",
                         (diag.texte_analyse, json.dumps(diag.llm_fournisseurs, ensure_ascii=False),
                          json.dumps(diag.bascules_llm, ensure_ascii=False), article_id))


def set_cluster(article_ids: list[str], cluster_id: str) -> None:
    """Rattache des articles à un groupe (sans embedding : traitements à la demande)."""
    with store.connect() as conn:
        conn.executemany("UPDATE articles SET cluster_id = ? WHERE id = ? AND cluster_id IS NULL",
                         [(cluster_id, a) for a in article_ids])


def pending_count() -> int:
    with store.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM articles WHERE statut = ?", (EN_ATTENTE,)).fetchone()[0]


# ----------------------------------------------------------------------------------------
# Fiches
# ----------------------------------------------------------------------------------------
def save_fiches(article_id: str, fiches: list[FicheOpportunite]) -> None:
    with store.connect() as conn:
        for fiche in fiches:
            conn.execute(
                """INSERT INTO fiches (id, article_id, cree_le, date_signal, data) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT (id) DO UPDATE SET data = excluded.data""",
                (fiche.id, article_id, iso(now()), iso(fiche.signal.date), fiche.model_dump_json()),
            )


def save_result(item: Actualite, filtre: ResultatFiltre, statut: str, fiches: list[FicheOpportunite],
                diag: Diagnostic | None = None) -> None:
    """Résultat d'un traitement à la demande (/analyze, /opportunities) : même stockage que la collecte continue."""
    save_article(item, filtre, statut)
    if statut in (ANALYSEE, ERREUR):
        mark(item.id, statut, diag=diag)
    save_fiches(item.id, fiches)


def list_fiches(debut: datetime | None = None, fin: datetime | None = None) -> list[FicheOpportunite]:
    """Fiches dont le signal (à défaut, la création) tombe dans [debut, fin], les plus récentes d'abord."""
    return [f for f, _, _ in list_fiches_with_groups(debut, fin)]


def list_fiches_with_groups(debut: datetime | None = None, fin: datetime | None = None,
                            ) -> list[tuple[FicheOpportunite, str, str | None]]:
    """(fiche, article_id, cluster_id), les plus récentes d'abord."""
    clauses, params = [], []
    if debut:
        clauses.append("COALESCE(f.date_signal, f.cree_le) >= ?")
        params.append(iso(debut))
    if fin:
        clauses.append("COALESCE(f.date_signal, f.cree_le) <= ?")
        params.append(iso(fin))
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with store.connect() as conn:
        rows = conn.execute(f"SELECT f.data, f.article_id, a.cluster_id FROM fiches f "
                            f"LEFT JOIN articles a ON a.id = f.article_id {where} "
                            "ORDER BY COALESCE(f.date_signal, f.cree_le) DESC, f.cree_le", params).fetchall()
    return [(FicheOpportunite.model_validate_json(r["data"]), r["article_id"], r["cluster_id"]) for r in rows]


# ----------------------------------------------------------------------------------------
# État et passages de collecte
# ----------------------------------------------------------------------------------------
def get_state(key: str) -> str | None:
    with store.connect() as conn:
        row = conn.execute("SELECT valeur FROM etat WHERE cle = ?", (key,)).fetchone()
    return row["valeur"] if row else None


def set_state(key: str, value: str) -> None:
    with store.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO etat (cle, valeur) VALUES (?, ?)", (key, value))


def record_passage(debut: datetime, depuis: datetime | None, nb_collectes: int, nb_nouveaux: int,
                   nb_retenus: int, nb_non_vises: int, issues: list[dict], erreurs: list[str],
                   type_: str = "continu") -> None:
    with store.connect() as conn:
        conn.execute(
            """INSERT INTO passages (debut, fin, depuis, nb_collectes, nb_nouveaux, nb_retenus, nb_non_vises,
                                     issues, erreurs, type) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (iso(debut), iso(now()), iso(depuis), nb_collectes, nb_nouveaux, nb_retenus, nb_non_vises,
             json.dumps(issues, ensure_ascii=False), json.dumps(erreurs, ensure_ascii=False), type_),
        )


# ----------------------------------------------------------------------------------------
# Retours des commerciaux
# ----------------------------------------------------------------------------------------
def fiche_exists(fiche_id: str) -> bool:
    with store.connect() as conn:
        return conn.execute("SELECT 1 FROM fiches WHERE id = ?", (fiche_id,)).fetchone() is not None


def save_feedback(fiche_id: str, utile: bool, commentaire: str | None, profil_id: str | None) -> RetourReponse:
    """Enregistre un avis. Plusieurs avis par fiche sont conservés ; les KPI retiennent le dernier."""
    created = now()
    with store.connect() as conn:
        cur = conn.execute(
            "INSERT INTO retours (fiche_id, profil_id, utile, commentaire, cree_le) VALUES (?, ?, ?, ?, ?)",
            (fiche_id, profil_id, int(utile), (commentaire or "").strip() or None, iso(created)))
        new_id = cur.lastrowid
    return RetourReponse(id=new_id, fiche_id=fiche_id, utile=utile, profil_id=profil_id, cree_le=created)


def article_of_fiche(fiche_id: str) -> dict | None:
    """Article d'une fiche : {id, titre, media, url, embedding (liste ou None)}."""
    with store.connect() as conn:
        row = conn.execute("SELECT a.id, a.titre, a.media, a.url, a.embedding FROM fiches f "
                           "JOIN articles a ON a.id = f.article_id WHERE f.id = ?", (fiche_id,)).fetchone()
    if row is None:
        return None
    out = dict(row)
    out["embedding"] = json.loads(row["embedding"]) if row["embedding"] else None
    return out


# ----------------------------------------------------------------------------------------
# Back-office (lecture seule)
# ----------------------------------------------------------------------------------------
def list_passages(debut: datetime | None = None, fin: datetime | None = None, limite: int = 100) -> list[dict]:
    """Passages de collecte (continus et à la demande), les plus récents d'abord."""
    clauses, params = [], []
    if debut:
        clauses.append("debut >= ?")
        params.append(iso(debut))
    if fin:
        clauses.append("debut <= ?")
        params.append(iso(fin))
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with store.connect() as conn:
        rows = conn.execute(f"SELECT * FROM passages {where} ORDER BY debut DESC LIMIT ?", (*params, limite)).fetchall()
    out = []
    for r in rows:
        row = dict(r)
        row["issues"] = json.loads(row["issues"] or "[]")
        row["erreurs"] = json.loads(row["erreurs"] or "[]")
        row["type"] = row.get("type") or "continu"
        out.append(row)
    return out


def list_feedback(debut: datetime | None = None, fin: datetime | None = None, limite: int = 200) -> list[dict]:
    """Retours des commerciaux avec la fiche concernée, les plus récents d'abord. `dernier` : avis
    retenu par le KPI « fiches utiles » (le plus récent de la fiche)."""
    clauses, params = [], []
    if debut:
        clauses.append("r.cree_le >= ?")
        params.append(iso(debut))
    if fin:
        clauses.append("r.cree_le <= ?")
        params.append(iso(fin))
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with store.connect() as conn:
        rows = conn.execute(
            f"""SELECT r.id, r.cree_le, r.utile, r.commentaire, r.profil_id, r.fiche_id, f.data,
                       r.id = (SELECT r2.id FROM retours r2 WHERE r2.fiche_id = r.fiche_id
                               ORDER BY r2.cree_le DESC, r2.id DESC LIMIT 1) AS dernier
                FROM retours r LEFT JOIN fiches f ON f.id = r.fiche_id {where}
                ORDER BY r.cree_le DESC, r.id DESC LIMIT ?""", (*params, limite)).fetchall()
    out = []
    for r in rows:
        fiche = FicheOpportunite.model_validate_json(r["data"]) if r["data"] else None
        out.append({
            "id": r["id"], "cree_le": r["cree_le"], "utile": bool(r["utile"]), "commentaire": r["commentaire"],
            "profil_id": r["profil_id"], "dernier": bool(r["dernier"]), "fiche_id": r["fiche_id"],
            "entreprise": fiche.entreprise.nom if fiche else None,
            "titre_signal": fiche.signal.titre if fiche else None,
            "url_signal": fiche.signal.url if fiche else None,
            "date_signal": fiche.signal.date.isoformat() if fiche and fiche.signal.date else None,
        })
    return out
