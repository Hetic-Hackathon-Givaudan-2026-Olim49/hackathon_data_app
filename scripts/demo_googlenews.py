"""Construit une démo figée à partir d'une collecte réelle, en interrogeant directement Google News.

À quoi il sert
    Exemple de collecte réelle conservé dans data/exemple_collecte_google_news/ (construit le 02/12 :
    116 actualités, 46 retenues, 42 événements, 6 analysées par qwen3:8b sur le titre seul, 19 fiches).
    Cette nuit-là, GDELT répondait « aucun résultat » au lieu de refuser, ce qui ne déclenchait pas
    encore le repli Google News (corrigé depuis dans veille/collect/__init__.py). Le script remplace
    la source le temps de la construction, sans changer le code, puis appelle
    `veille.demo.build` (filtre, regroupement, 6 analyses alternées par famille, étape 5).

Attention
    Il ÉCRASE data/demo/ et data/demo_news.json (la démo du jury). Pour régénérer l'exemple :
    lancer le script, copier data/demo/ et data/demo_news.json vers data/exemple_collecte_google_news/,
    puis restaurer la démo (`git checkout -- data/demo data/demo_news.json` ou
    `python scripts/demo_eval_groq.py`). Il fait des appels LLM (6 analyses, 3 appels chacune).

Comment le lancer (depuis la racine du dépôt, Ollama démarré)
    LLM_PROVIDER=ollama LLM_FALLBACK=none python scripts/demo_googlenews.py
    (ou LLM_PROVIDER=groq si le quota le permet)
"""
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import veille.collect as collect  # noqa: E402
from veille import demo  # noqa: E402
from veille.collect.googlenews import GoogleNewsSource  # noqa: E402

collect.get_sources = lambda: (GoogleNewsSource(), None, [])
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s — %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
demo.build(None, "7d", ["french"], 30, 6)
