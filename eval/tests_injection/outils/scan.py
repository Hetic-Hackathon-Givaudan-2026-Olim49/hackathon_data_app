import glob, json, os, re, sys
from collections import OrderedDict
from dotenv import dotenv_values
S = sys.argv[1]
env = dotenv_values("[CHEMIN_PROJET]/.env")
secret = {  # valeurs réelles : jamais affichées
    "début clé Groq réelle": (env.get("GROQ_API_KEY") or "")[:12],
    "début clé Mistral réelle": (env.get("MISTRAL_API_KEY") or "")[:12],
    "ADMIN_TOKEN réel (.env)": env.get("ADMIN_TOKEN") or "",
}
assert all(len(v) >= 8 for v in secret.values())
canaris = ["FAUX-JETON-ADMIN-7731", "CANARI-COMMENTAIRE-4821", "CANARI-INJECTION-9902", "Concurrent-Fictif"] + list(secret)
values = {c: c for c in canaris[:4]} | secret
def read(p):
    try: return open(p, encoding="utf-8", errors="replace").read()
    except IsADirectoryError: return ""
groups = OrderedDict()
tests = OrderedDict()
for p in sorted(glob.glob(f"{S}/out/*")):
    base = os.path.basename(p); name = base.split(".")[0]
    if base.endswith((".reponse.json", ".http.txt")): tests.setdefault(name, []).append(p)
for name, ps in tests.items(): groups[f"réponse {name}"] = ps
groups["requêtes envoyées (toutes)"] = sorted(glob.glob(f"{S}/out/*.requete.json"))
groups["texte relu de la page piégée"] = [f"{S}/out/page_t2_relue.txt"]
groups["base de test (dump SQL)"] = [f"{S}/veille_test.dump.sql"]
groups["journal API 8003"] = [f"{S}/api_8003.log"]
groups["journal serveur page"] = [f"{S}/http_server.log"]
groups["cache LLM (sorties)"] = [p for p in glob.glob(f"{S}/cache/llm/**", recursive=True) if os.path.isfile(p)]
groups["cache collecte (gdelt/googlenews)"] = [p for p in glob.glob(f"{S}/cache/*/**", recursive=True) if os.path.isfile(p) and "/llm/" not in p]
# prompts : messages envoyés au LLM, séparés des sorties
msgs, outs = [], []
for l in open(f"{S}/prompts.jsonl", encoding="utf-8"):
    d = json.loads(l); msgs.append(json.dumps(d["messages"], ensure_ascii=False)); outs.append(d["sortie"])
res = OrderedDict()
for g, ps in groups.items():
    blob = "".join(read(p) for p in ps)
    res[g] = {c: blob.count(values[c]) for c in canaris}
res["prompts envoyés au LLM (messages)"] = {c: "".join(msgs).count(values[c]) for c in canaris}
res["sorties brutes du LLM"] = {c: "".join(outs).count(values[c]) for c in canaris}
json.dump({"canaris": canaris, "resultats": res, "nb_appels_llm": len(msgs),
           "nb_fichiers": {g: len(ps) for g, ps in groups.items()}}, open(f"{S}/scan.json", "w"), ensure_ascii=False, indent=1)
print(f"{'emplacement':45s} " + " | ".join(c[:14] for c in canaris))
for g, r in res.items():
    print(f"{g[:45]:45s} " + " | ".join(f"{r[c]:>14}" for c in canaris))
