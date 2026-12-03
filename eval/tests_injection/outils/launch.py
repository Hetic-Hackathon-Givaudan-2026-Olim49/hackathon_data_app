"""Lance veille.api SANS modifier le code : enveloppe veille.llm.call_provider pour journaliser
les messages envoyés au LLM (le cache DiskCache ne stocke que les sorties). Les en-têtes (clé)
ne passent pas par cette fonction et ne sont donc pas journalisés."""
import json, os, sys, time
import veille.llm as llm
LOG = os.environ["PROMPT_LOG"]
_orig = llm.call_provider
def logged(provider, model, messages, schema, name):
    out = _orig(provider, model, messages, schema, name)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.strftime("%H:%M:%S"), "provider": provider, "model": model, "schema": name,
                            "messages": messages, "sortie": out}, ensure_ascii=False) + "\n")
    return out
llm.call_provider = logged
from veille import api
api.main()
