"""Un passage de collecte continue + 2 analyses de file sur la base de TEST, avec instantané des tables
avant/après (ajouts, modifications, suppressions) et journal réseau. N'exécute que le code existant."""
import hashlib, json, os, socket, sqlite3, sys, time
import httpx
NET = os.environ["NET_LOG"]
def _w(rec):
    with open(NET, "a", encoding="utf-8") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
_send = httpx.Client.send
def send(self, request, *a, **k):
    _w({"t": time.strftime("%H:%M:%S"), "type": "http", "methode": request.method, "url": str(request.url.copy_with(query=None))})
    return _send(self, request, *a, **k)
httpx.Client.send = send
_connect = socket.socket.connect
def connect(self, address):
    _w({"t": time.strftime("%H:%M:%S"), "type": "socket", "adresse": list(address) if isinstance(address, tuple) else str(address)})
    return _connect(self, address)
socket.socket.connect = connect
DB = os.environ["VEILLE_DB"]
TABLES = {"articles": "id", "fiches": "id", "profils": "id", "retours": "id", "paires": "cle",
          "avis_paires": "cle || '|' || source", "passages": "rowid", "etat": "cle"}
def snap():
    c = sqlite3.connect(DB); out = {}
    for t, pk in TABLES.items():
        cols = [r[1] for r in c.execute(f"pragma table_info({t})")]
        out[t] = {str(r[0]): hashlib.sha1(json.dumps(r[1:], default=str).encode()).hexdigest()
                  for r in c.execute(f"select {pk}, * from {t}")}
    c.close(); return out
before = snap()
from veille.worker import Worker
w = Worker()
retenus = w.collect_once()
done = [w.process_next() for _ in range(2)]
after = snap()
report = {"retenus_collecte": retenus, "process_next": done, "tables": {}}
for t in TABLES:
    b, a = before[t], after[t]
    report["tables"][t] = {"avant": len(b), "apres": len(a), "ajoutees": len(a.keys() - b.keys()),
                           "supprimees": len(b.keys() - a.keys()),
                           "modifiees": sorted(k for k in a.keys() & b.keys() if a[k] != b[k])}
json.dump(report, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)
print(json.dumps({t: {k: (v if k != "modifiees" else len(v)) for k, v in r.items()} for t, r in report["tables"].items()}, ensure_ascii=False, indent=0))
print("retenus", retenus, "process_next", done)
