"""Étape 3 bis — regroupement des articles par événement (similarité bge-m3 des titres).

Objectifs : une seule fiche par événement dans les rapports, et une seule analyse LLM (étapes 3
et 5) par groupe. Le nombre de médias du groupe est affiché à titre informatif et n'intervient
JAMAIS dans la priorité : un signal faible (un seul média spécialisé) à fort impact est le cœur de
la solution, l'écho médiatique le défavoriserait.

Règle : un nouvel article rejoint le groupe dont le MENEUR (premier article du groupe, publié
dans la fenêtre CLUSTER_WINDOW_HOURS) a une similarité cosinus ≥ seuil avec lui ; sinon il fonde
un groupe. La comparaison au seul meneur évite l'effet de chaîne (A proche de B, B proche de C,
mais A et C distincts). Un seul article par groupe est analysé (le mieux noté en file), les
autres passent au statut « regroupee ».

Calibrage du seuil (jamais automatique) :
    python -m veille.cluster preannoter --demo     # paires proches de la démo figée, avis du LLM
    puis GET /admin/clusters : annotation humaine des paires incertaines, seuil proposé, bouton
    « appliquer ce seuil ».
"""

from __future__ import annotations

import argparse
import json
import logging
from collections import defaultdict
from datetime import datetime, timedelta

import numpy as np
from pydantic import BaseModel, Field

from veille import repository, settings, store
from veille.models import Actualite, FicheOpportunite, GroupeEvenement, Source

log = logging.getLogger(__name__)

STATE_THRESHOLD = "seuil_regroupement"


# ----------------------------------------------------------------------------------------
# Seuil effectif
# ----------------------------------------------------------------------------------------
def threshold() -> float:
    """Seuil appliqué depuis le back-office s'il existe, sinon CLUSTER_THRESHOLD."""
    stored = repository.get_state(STATE_THRESHOLD)
    return float(stored) if stored else settings.CLUSTER_THRESHOLD


def apply_threshold(value: float) -> None:
    repository.set_state(STATE_THRESHOLD, f"{value:.4f}")


def cosine(a, b) -> float:
    a, b = np.asarray(a, dtype=np.float32), np.asarray(b, dtype=np.float32)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def pair_key(id_a: str, id_b: str) -> str:
    return "|".join(sorted((id_a, id_b)))


def _when(item: Actualite) -> datetime:
    return item.date or repository.now()


# ----------------------------------------------------------------------------------------
# Paires (candidates au regroupement, pour le calibrage)
# ----------------------------------------------------------------------------------------
def record_pair(a: dict, b: dict, similarity: float, origine: str) -> str:
    """a, b : {id, titre, media, url}. Idempotent."""
    key = pair_key(a["id"], b["id"])
    first, second = (a, b) if a["id"] <= b["id"] else (b, a)
    with store.connect() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO paires (cle, id_a, id_b, titre_a, titre_b, media_a, media_b, url_a, url_b,
                                            similarite, origine, cree_le) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (key, first["id"], second["id"], first["titre"], second["titre"], first.get("media"), second.get("media"),
             first.get("url"), second.get("url"), round(similarity, 4), origine, repository.iso(repository.now())))
    return key


def pair_exists(key: str) -> bool:
    with store.connect() as conn:
        return conn.execute("SELECT 1 FROM paires WHERE cle = ?", (key,)).fetchone() is not None


def annotate(key: str, meme: bool, source: str, justification: str | None = None) -> None:
    """Avis sur une paire ; source = "llm" ou "humain". Un nouvel avis de la même source remplace l'ancien."""
    with store.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO avis_paires (cle, source, meme, justification, cree_le) "
                     "VALUES (?, ?, ?, ?, ?)", (key, source, int(meme), justification, repository.iso(repository.now())))


def _row(item: Actualite) -> dict:
    return {"id": item.id, "titre": item.titre, "media": item.media, "url": item.url}


# ----------------------------------------------------------------------------------------
# Rattachement en base (collecte continue)
# ----------------------------------------------------------------------------------------
def assign(item: Actualite, vector: list[float]) -> str:
    """Rattache un article retenu au groupe dont le meneur est le plus proche (≥ seuil), ou en crée un.
    Retourne l'id du groupe (= id du meneur). Les paires proches (≥ CLUSTER_REVIEW_MIN), avec tout
    article récent du groupe ou non, sont enregistrées pour le calibrage."""
    since = _when(item) - timedelta(hours=settings.CLUSTER_WINDOW_HOURS)
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT id, titre, media, url, cluster_id, embedding FROM articles WHERE cluster_id IS NOT NULL "
            "AND embedding IS NOT NULL AND id != ? AND COALESCE(date, collecte_le) >= ?",
            (item.id, repository.iso(since))).fetchall()
    seuil, best, best_sim = threshold(), None, -1.0
    for row in rows:
        sim = cosine(vector, json.loads(row["embedding"]))
        if sim >= settings.CLUSTER_REVIEW_MIN:
            record_pair(_row(item), dict(row), sim, "collecte")
        is_leader = row["id"] == row["cluster_id"]
        if is_leader and sim >= seuil and sim > best_sim:
            best, best_sim = row["cluster_id"], sim
    cluster_id = best or item.id
    with store.connect() as conn:
        conn.execute("UPDATE articles SET embedding = ?, cluster_id = ? WHERE id = ?",
                     (json.dumps([round(float(x), 6) for x in vector]), cluster_id, item.id))
    if best:
        log.info("Regroupement : « %s » rejoint le groupe %s (similarité %.3f).", item.titre[:60], best, best_sim)
    return cluster_id


def analysed_in_group(cluster_id: str, article_id: str) -> bool:
    """Un autre article du groupe a-t-il déjà été analysé ?"""
    with store.connect() as conn:
        return conn.execute("SELECT 1 FROM articles WHERE cluster_id = ? AND id != ? AND statut = ?",
                            (cluster_id, article_id, repository.ANALYSEE)).fetchone() is not None


def cluster_of(article_id: str) -> str | None:
    with store.connect() as conn:
        row = conn.execute("SELECT cluster_id FROM articles WHERE id = ?", (article_id,)).fetchone()
    return row["cluster_id"] if row else None


# ----------------------------------------------------------------------------------------
# Regroupement en mémoire (/opportunities à la demande)
# ----------------------------------------------------------------------------------------
def group_in_memory(items: list[Actualite], vectors: list[list[float]], seuil: float | None = None) -> list[list[int]]:
    """Groupes (indices), dans l'ordre d'entrée : le premier indice de chaque groupe est son meneur,
    et un article rejoint le groupe du meneur le plus proche (≥ seuil). Même règle que `assign`."""
    seuil = threshold() if seuil is None else seuil
    window = timedelta(hours=settings.CLUSTER_WINDOW_HOURS)
    groups: list[list[int]] = []
    for i, item in enumerate(items):
        target, best = None, -1.0
        for g in groups:
            lead = g[0]
            sim = cosine(vectors[i], vectors[lead])
            if abs(_when(items[lead]) - _when(item)) <= window and sim >= seuil and sim > best:
                target, best = g, sim
        if target is None:
            groups.append([i])
        else:
            target.append(i)
    return groups


def groupe_of(items: list[Actualite]) -> GroupeEvenement:
    return GroupeEvenement(
        id=items[0].id, nb_articles=len(items), nb_medias=len({i.media for i in items}),
        sources=[Source(type="article", libelle=f"{i.media} — {i.titre}", url=i.url) for i in items])


# ----------------------------------------------------------------------------------------
# Restitution : une fiche par événement et par entreprise, avec le groupe
# ----------------------------------------------------------------------------------------
def members(cluster_ids: set[str]) -> dict[str, list[Actualite]]:
    if not cluster_ids:
        return {}
    ids = sorted(cluster_ids)
    with store.connect() as conn:
        rows = conn.execute(f"SELECT cluster_id, data FROM articles WHERE cluster_id IN ({','.join('?' * len(ids))}) "
                            "ORDER BY collecte_le", ids).fetchall()
    out: dict[str, list[Actualite]] = defaultdict(list)
    for r in rows:
        out[r["cluster_id"]].append(Actualite.model_validate_json(r["data"]))
    return out


def one_per_event(rows: list[tuple[FicheOpportunite, str, str | None]]) -> list[FicheOpportunite]:
    """rows : (fiche, article_id, cluster_id), déjà triées par priorité. Garde la première fiche de
    chaque (événement, entreprise) et y joint le groupe. L'ordre d'entrée est conservé : la taille
    du groupe ne change jamais la priorité."""
    groups = members({c for _, _, c in rows if c})
    seen, out = set(), []
    for fiche, article_id, cluster_id in rows:
        key = (cluster_id or article_id, fiche.entreprise.nom)
        if key in seen:
            continue
        seen.add(key)
        group = groups.get(cluster_id or "", [])
        if len(group) > 1:
            fiche = fiche.model_copy(update={"groupe": groupe_of(group)})
        out.append(fiche)
    return out


# ----------------------------------------------------------------------------------------
# Calibrage
# ----------------------------------------------------------------------------------------
DOUBLON_NOTE = "Signalé comme doublon par un commercial."


def duplicate_pairs(limit: int = 200) -> list[dict]:
    """Paires signalées comme doublons par les commerciaux (POST /opportunities/{id}/doublon),
    les plus récentes d'abord. Déjà comptées (avis humain) dans la proposition de seuil."""
    with store.connect() as conn:
        rows = conn.execute(
            """SELECT p.*, h.cree_le AS signale_le, l.meme AS avis_llm, l.justification AS justification_llm
               FROM paires p JOIN avis_paires h ON h.cle = p.cle AND h.source = 'humain' AND h.justification = ?
               LEFT JOIN avis_paires l ON l.cle = p.cle AND l.source = 'llm'
               ORDER BY h.cree_le DESC LIMIT ?""", (DOUBLON_NOTE, limit)).fetchall()
    return [dict(r) for r in rows]


def labelled_pairs() -> list[dict]:
    """Paires annotées, avis humain prioritaire sur l'avis du LLM."""
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT p.cle, p.similarite, a.source, a.meme FROM paires p JOIN avis_paires a ON a.cle = p.cle").fetchall()
    best: dict[str, dict] = {}
    for r in rows:
        if r["cle"] not in best or r["source"] == "humain":
            best[r["cle"]] = {"cle": r["cle"], "similarite": r["similarite"], "meme": bool(r["meme"]), "source": r["source"]}
    return list(best.values())


def best_threshold(pairs: list[dict]) -> dict | None:
    """Seuil qui minimise les erreurs (paire « même » sous le seuil, ou « différent » au-dessus).
    En cas d'égalité, le milieu de l'intervalle optimal. None sans paire annotée."""
    if not pairs:
        return None
    sims = sorted({p["similarite"] for p in pairs})
    candidates = [sims[0] - 0.01] + [(a + b) / 2 for a, b in zip(sims, sims[1:])] + [sims[-1] + 0.01]

    def errors(t):
        return sum((p["similarite"] >= t) != p["meme"] for p in pairs)

    scored = [(errors(t), t) for t in candidates]
    lowest = min(e for e, _ in scored)
    optimal = [t for e, t in scored if e == lowest]
    return {"seuil": round((optimal[0] + optimal[-1]) / 2, 3), "erreurs": lowest, "paires": len(pairs),
            "humaines": sum(p["source"] == "humain" for p in pairs)}


def review_queue(limit: int = 50) -> list[dict]:
    """Paires incertaines sans avis humain, les plus proches du seuil en premier."""
    t = threshold()
    with store.connect() as conn:
        rows = conn.execute(
            """SELECT p.*, l.meme AS avis_llm, l.justification AS justification_llm FROM paires p
               LEFT JOIN avis_paires l ON l.cle = p.cle AND l.source = 'llm'
               WHERE p.similarite BETWEEN ? AND ?
                 AND NOT EXISTS (SELECT 1 FROM avis_paires h WHERE h.cle = p.cle AND h.source = 'humain')""",
            (settings.CLUSTER_REVIEW_MIN, settings.CLUSTER_REVIEW_MAX)).fetchall()
    return sorted((dict(r) for r in rows), key=lambda r: abs(r["similarite"] - t))[:limit]


# ----------------------------------------------------------------------------------------
# Avis du LLM (pré-annotation)
# ----------------------------------------------------------------------------------------
class JugementPaire(BaseModel):
    meme_evenement: bool = Field(description="True si les deux titres rapportent le même événement.")
    justification: str = Field(description="Une phrase.")


SYSTEM_PAIRE = """Tu compares deux titres d'actualité. Réponds `meme_evenement` = true seulement s'ils
rapportent le MÊME événement précis (même acteur, même fait, même moment), même formulé autrement ou
dans une autre langue. Deux articles sur le même thème mais des faits distincts (deux entreprises,
deux pays, deux annonces) sont DIFFÉRENTS. Réponds uniquement en JSON, en français.
"""


def judge(titre_a: str, titre_b: str, stats=None) -> JugementPaire:
    from veille import llm
    from veille.prompting import DATA_RULE, as_data

    user = as_data(f"Titre A : {titre_a}\nTitre B : {titre_b}")
    return llm.generate(JugementPaire, [{"role": "system", "content": SYSTEM_PAIRE + DATA_RULE},
                                        {"role": "user", "content": user}], stats, label="regroupement")


def _llm_opinion(key: str) -> tuple[bool, str | None] | None:
    with store.connect() as conn:
        row = conn.execute("SELECT meme, justification FROM avis_paires WHERE cle = ? AND source = 'llm'",
                           (key,)).fetchone()
    return (bool(row["meme"]), row["justification"]) if row else None


def preannotate_demo(min_similarity: float) -> list[dict]:
    """Paires proches de la démo figée (≥ min_similarity), avis du LLM enregistré (source = llm)."""
    from veille import demo, rag_bridge
    from veille.filter import FamilyFilter

    items = demo.load_news()
    vectors = rag_bridge.embed([FamilyFilter.text_of(i) for i in items])
    pairs = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            sim = cosine(vectors[i], vectors[j])
            if sim >= min_similarity:
                pairs.append((sim, items[i], items[j]))
    pairs.sort(key=lambda p: -p[0])
    log.info("Démo : %d articles, %d paires ≥ %.2f.", len(items), len(pairs), min_similarity)
    out = []
    for sim, a, b in pairs:
        key = record_pair(_row(a), _row(b), sim, "demo")
        previous = _llm_opinion(key)
        if previous is not None:  # reprise : une paire déjà jugée n'est pas rejugée
            meme, why = previous
        else:
            verdict = judge(a.titre, b.titre)
            meme, why = verdict.meme_evenement, verdict.justification
            annotate(key, meme, "llm", why)
        out.append({"cle": key, "similarite": round(sim, 4), "meme": meme,
                    "titre_a": a.titre, "titre_b": b.titre, "justification": why})
    return out


def demo_groups(seuil: float) -> list[list[str]]:
    """Groupes (titres) obtenus sur la démo figée avec ce seuil (groupes de 2 articles ou plus)."""
    from veille import demo, rag_bridge
    from veille.filter import FamilyFilter

    items = demo.load_news()
    vectors = rag_bridge.embed([FamilyFilter.text_of(i) for i in items])
    return [[items[k].titre for k in g] for g in group_in_memory(items, vectors, seuil) if len(g) > 1]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description="Calibrage du regroupement par événement.")
    sub = parser.add_subparsers(dest="action", required=True)
    pre = sub.add_parser("preannoter", help="paires proches de la démo figée + avis du LLM")
    pre.add_argument("--demo", action="store_true", required=True)
    pre.add_argument("--min", type=float, default=0.60, help="similarité minimale des paires (défaut 0,60)")
    grp = sub.add_parser("groupes", help="groupes obtenus sur la démo pour un seuil")
    grp.add_argument("--seuil", type=float, required=True)
    args = parser.parse_args()
    if args.action == "preannoter":
        for p in preannotate_demo(args.min):
            print(f"{p['similarite']:.3f}  {'MÊME ' if p['meme'] else 'diff.'}  {p['titre_a'][:60]}  ||  {p['titre_b'][:60]}")
        print("Seuil proposé (avis LLM) :", best_threshold(labelled_pairs()))
    else:
        for g in demo_groups(args.seuil):
            print("- " + "\n  ".join(g))


if __name__ == "__main__":
    main()
