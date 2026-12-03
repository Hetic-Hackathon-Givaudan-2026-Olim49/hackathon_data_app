"""Lance veille.api SANS modifier le code. Journalise (1) chaque requête HTTP sortante émise via httpx
(méthode + URL, sans en-têtes ni corps : la clé ne peut pas y figurer), (2) chaque connexion socket
sortante (hôte, port) quel que soit le client, (3) les messages envoyés au LLM."""
import json, os, socket, time
import httpx
NET, PROMPTS = os.environ["NET_LOG"], os.environ["PROMPT_LOG"]
def _w(path, rec):
    with open(path, "a", encoding="utf-8") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
_send = httpx.Client.send
def send(self, request, *a, **k):
    _w(NET, {"t": time.strftime("%H:%M:%S"), "type": "http", "methode": request.method,
             "url": str(request.url.copy_with(query=None))})
    return _send(self, request, *a, **k)
httpx.Client.send = send
_connect = socket.socket.connect
def connect(self, address):
    _w(NET, {"t": time.strftime("%H:%M:%S"), "type": "socket", "adresse": list(address) if isinstance(address, tuple) else str(address)})
    return _connect(self, address)
socket.socket.connect = connect
import veille.llm as llm
_orig = llm.call_provider
def logged(provider, model, messages, schema, name):
    out = _orig(provider, model, messages, schema, name)
    _w(PROMPTS, {"t": time.strftime("%H:%M:%S"), "provider": provider, "schema": name, "messages": messages, "sortie": out})
    return out
llm.call_provider = logged
from veille import api
api.main()
