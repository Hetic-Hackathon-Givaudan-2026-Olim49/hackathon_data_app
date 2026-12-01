"""Stockage persistant SQLite (bibliothèque standard, aucune dépendance).

Une connexion par opération (sûr entre les threads de l'API et la collecte continue),
journal WAL pour lire pendant qu'on écrit. Le schéma est créé au premier accès.
Chemin : settings.DB_PATH (VEILLE_DB), par défaut data/veille.db (non versionné).
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from veille import settings

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS profils (
        id TEXT PRIMARY KEY,
        data TEXT NOT NULL
    )""",
    # Une ligne par actualité vue. statut : en_attente | analysee | ecartee | non_visee | non_analysee | erreur
    """CREATE TABLE IF NOT EXISTS articles (
        id TEXT PRIMARY KEY,
        titre TEXT NOT NULL,
        url TEXT NOT NULL,
        media TEXT,
        date TEXT,
        collecte_le TEXT NOT NULL,
        statut TEXT NOT NULL,
        retenue INTEGER NOT NULL,
        visee INTEGER NOT NULL,
        score REAL,
        famille TEXT,
        data TEXT NOT NULL,
        filtre TEXT NOT NULL,
        traite_le TEXT,
        erreur TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS articles_statut ON articles (statut, score)",
    "CREATE INDEX IF NOT EXISTS articles_collecte ON articles (collecte_le)",
    """CREATE TABLE IF NOT EXISTS fiches (
        id TEXT PRIMARY KEY,
        article_id TEXT NOT NULL REFERENCES articles (id),
        cree_le TEXT NOT NULL,
        date_signal TEXT,
        data TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS fiches_article ON fiches (article_id)",
    """CREATE TABLE IF NOT EXISTS passages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        debut TEXT NOT NULL,
        fin TEXT,
        depuis TEXT,
        nb_collectes INTEGER DEFAULT 0,
        nb_nouveaux INTEGER DEFAULT 0,
        nb_retenus INTEGER DEFAULT 0,
        nb_non_vises INTEGER DEFAULT 0,
        issues TEXT,
        erreurs TEXT
    )""",
    # Retours des commerciaux (étape 5) : aucune donnée personnelle, seulement un identifiant de profil.
    """CREATE TABLE IF NOT EXISTS retours (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fiche_id TEXT NOT NULL REFERENCES fiches (id),
        profil_id TEXT,
        utile INTEGER NOT NULL,
        commentaire TEXT,
        cree_le TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS retours_fiche ON retours (fiche_id)",
    # Paires d'articles proches (candidates au regroupement), titres recopiés : utilisables même si
    # les articles ne sont pas en base (pré-annotation sur la démo figée).
    """CREATE TABLE IF NOT EXISTS paires (
        cle TEXT PRIMARY KEY,
        id_a TEXT NOT NULL, id_b TEXT NOT NULL,
        titre_a TEXT NOT NULL, titre_b TEXT NOT NULL,
        media_a TEXT, media_b TEXT, url_a TEXT, url_b TEXT,
        similarite REAL NOT NULL,
        origine TEXT NOT NULL,
        cree_le TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS paires_sim ON paires (similarite)",
    # Avis « même événement / différent » : source = llm (pré-annotation) ou humain (back-office, doublon)
    """CREATE TABLE IF NOT EXISTS avis_paires (
        cle TEXT NOT NULL REFERENCES paires (cle),
        source TEXT NOT NULL,
        meme INTEGER NOT NULL,
        justification TEXT,
        cree_le TEXT NOT NULL,
        PRIMARY KEY (cle, source)
    )""",
    """CREATE TABLE IF NOT EXISTS etat (
        cle TEXT PRIMARY KEY,
        valeur TEXT
    )""",
]

# (table, colonne, déclaration) : ajoutées si absentes, pour les bases créées par une version antérieure.
MIGRATIONS = [
    ("articles", "source_api", "TEXT"),
    ("articles", "texte_analyse", "TEXT"),          # article | titre | fourni : ce que le LLM a lu
    ("articles", "llm_fournisseurs", "TEXT"),       # JSON {"groq:openai/gpt-oss-120b": 3}
    ("articles", "bascules_llm", "TEXT"),           # JSON ["3a-faits : bascule mistral → groq (…)"]
    ("passages", "type", "TEXT DEFAULT 'continu'"),  # continu | demande (/opportunities)
    ("articles", "embedding", "TEXT"),              # JSON : vecteur bge-m3 du titre (regroupement)
    ("articles", "cluster_id", "TEXT"),             # id de l'article meneur du groupe (événement)
]

_lock = threading.Lock()
_ready: set[Path] = set()


def _init(path: Path) -> None:
    with _lock:
        if path in _ready:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=30)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            for statement in SCHEMA:
                conn.execute(statement)
            for table, column, decl in MIGRATIONS:  # colonnes ajoutées après la création de la base
                existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                if column not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
            conn.commit()
        finally:
            conn.close()
        _ready.add(path)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Connexion transactionnelle : commit à la sortie, rollback en cas d'erreur."""
    path = Path(settings.DB_PATH)
    _init(path)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
