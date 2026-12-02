"""Enregistre automatiquement la démonstration du Swagger (/docs) et du back-office, avec de vrais appels.

À quoi il sert
    Filme, dans Chromium piloté par Playwright, le scénario de soutenance décrit dans
    scripts/DEMO_SWAGGER.md : /health, création d'un profil, /report, analyse en direct d'un article
    (n17, allergènes parfumés) par Groq, avis et doublon sur des fiches réelles, puis les quatre pages du
    back-office. Des sous-titres en français sont incrustés en bas de page. La vidéo est ensuite
    convertie en MP4 ; seule l'attente de l'analyse est accélérée (sous-titre « accéléré » à l'écran).

Ce que fait le script, dans l'ordre
    1. (option --reinitialiser) remet la base du passage dans son état d'origine ;
    2. démarre l'API en mode normal sur data/veille_passage_2026-12-01.db, avec LLM_PROVIDER=groq,
       Ollama en secours et un cache LLM vide (les analyses filmées sont de vrais appels, pas des
       réponses en cache) ;
    3. vérifie les prérequis et s'arrête SANS FILMER s'il en manque un : API en mode normal, base du
       passage chargée, Groq configuré avec Ollama en secours, quota Groq disponible, ADMIN_TOKEN,
       Ollama et bge-m3 ;
    4. lance un passage de COLLECTE (Worker.collect_once : collecte, filtre, file d'attente, sans
       analyse LLM, pour préserver le quota Groq) afin que la page « santé » montre un passage récent ;
    5. filme le scénario, puis monte la vidéo (ffmpeg).

Aucun secret à l'écran : le jeton du back-office est échangé contre un cookie par une requête hors
écran (comme /admin?token=… le fait dans un navigateur) ; aucune adresse filmée ne le contient, et
la vidéo headless ne montre de toute façon pas de barre d'adresse.

Installation (outil de démo seulement : NON listé dans requirements.txt)
    pip install playwright imageio-ffmpeg     # imageio-ffmpeg fournit un ffmpeg si aucun n'est installé
    python -m playwright install chromium

Prérequis : Ollama lancé avec bge-m3 (et qwen3:8b pour le secours), .env avec GROQ_API_KEY et
ADMIN_TOKEN, accès internet (Groq, page de l'article, collecte, ressources du Swagger), port libre.

Lancement (depuis la racine du dépôt)
    python scripts/demo_swagger_video.py --reinitialiser
    python scripts/demo_swagger_video.py --sans-collecte --port 8003      # autre port, sans passage
Sorties dans demo_video/ (ignoré par git) : la vidéo brute (.webm), le MP4 monté, le journal de l'API
et etapes.json (étapes réussies ou en échec).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DB = ROOT / "data" / "veille_passage_2026-12-01.db"
DB_ORIGINAL = ROOT / "data" / "veille_passage_2026-12-01.original.db"
N17 = {  # eval/reference_set.json, n17
    "titre": "Allergènes parfumés : ce que l'échéance européenne du 31 juillet 2026 change pour les marques",
    "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/",
    "langue": "fr",
    "date": "2026-07-13T00:00:00",
}
PROFIL = {
    "nom": "Réglementation · Fragrance & Beauty · reformulation",
    "familles": ["reglementation_sensorielle"],
    "types_opportunite": ["reformulation"],
    "divisions": ["Fragrance & Beauty"],
    "actif": True,
}
# Deux articles du passage du 01/12 sur le même décret espagnol (arômes des cigarettes électroniques) :
# un vrai doublon que le regroupement, postérieur à ce passage, n'a pas fusionné.
DOUBLON = ("e4248df12489cf60--coty", "77bf5df158468e97--coty")
RETOUR = {"utile": True, "commentaire": "Piste à proposer : échéance claire et reformulation des parfums."}

SUBTITLE_JS = """
window.__sub = (text) => {
  let el = document.getElementById('__sub');
  if (!el) { el = document.createElement('div'); el.id = '__sub'; document.documentElement.appendChild(el); }
  el.style.cssText = 'position:fixed;left:50%;bottom:26px;transform:translateX(-50%);width:max-content;'
    + 'max-width:1240px;background:rgba(15,15,18,.90);color:#fff;font:600 25px/1.4 system-ui,-apple-system,'
    + '"Segoe UI",sans-serif;padding:14px 28px;border-radius:12px;z-index:2147483647;text-align:center;'
    + 'white-space:pre-line;box-shadow:0 8px 28px rgba(0,0,0,.35);pointer-events:none';
  // Marge basse : le bas de chaque page peut remonter au-dessus du sous-titre.
  if (document.body) document.body.style.paddingBottom = '170px';
  el.textContent = text || '';
  el.style.display = text ? 'block' : 'none';
};
window.__scrollPre = (pre, needle) => {
  // Défile jusqu'au texte visé, d'après sa position réelle (les lignes longues sont repliées).
  let scroller = pre;
  while (scroller && scroller.scrollHeight <= scroller.clientHeight + 1) scroller = scroller.parentElement;
  if (!scroller) return false;
  const walker = document.createTreeWalker(pre, NodeFilter.SHOW_TEXT);
  const nodes = []; let full = '', node;
  while ((node = walker.nextNode())) { nodes.push([node, full.length]); full += node.textContent; }
  const i = full.indexOf(needle);
  if (i < 0) return false;
  let k = nodes.length - 1;
  while (k > 0 && nodes[k][1] > i) k--;
  const [target, start] = nodes[k];
  const range = document.createRange();
  range.setStart(target, Math.min(i - start, target.textContent.length));
  const top = range.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
  scroller.scrollBy({top: top - 24, behavior: 'smooth'});
  return true;
};
"""


# ---------------------------------------------------------------------------------------------
# Préparation : base, API, prérequis, passage de collecte
# ---------------------------------------------------------------------------------------------
class Stop(SystemExit):
    pass


def fail(msg: str) -> None:
    raise Stop(f"\nPRÉREQUIS MANQUANT — rien n'a été filmé.\n  {msg}\n")


def sqlite_copy(src: Path, dst: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        Path(str(dst) + suffix).unlink(missing_ok=True)
    with sqlite3.connect(src) as s, sqlite3.connect(dst) as d:
        s.backup(d)


def prepare_db(reset: bool) -> None:
    if not DB.exists():
        fail(f"Base du passage introuvable : {DB.relative_to(ROOT)}")
    if not DB_ORIGINAL.exists():  # premier lancement : on garde l'état d'origine
        sqlite_copy(DB, DB_ORIGINAL)
        print(f"Copie d'origine de la base : {DB_ORIGINAL.relative_to(ROOT)}")
    if reset:
        sqlite_copy(DB_ORIGINAL, DB)
        print("Base du passage remise dans son état d'origine.")


def api_env(cache_dir: Path, port: int) -> dict:
    env = dict(os.environ)
    env.update({"VEILLE_DB": str(DB), "LLM_PROVIDER": "groq", "LLM_FALLBACK": "ollama", "DEMO_MODE": "false",
                "DUMMY_MODE": "false", "CONTINUOUS_MODE": "false", "CACHE_DIR": str(cache_dir),
                "API_PORT": str(port), "LLM_MODEL": ""})
    return env


def start_api(env: dict, port: int, log_path: Path) -> subprocess.Popen:
    try:
        httpx.get(f"http://localhost:{port}/health", timeout=2)
        fail(f"Le port {port} est déjà occupé : arrêtez ce processus ou utilisez --port.")
    except httpx.HTTPError:
        pass
    proc = subprocess.Popen([sys.executable, "-m", "veille.api"], cwd=ROOT, env=env,
                            stdout=log_path.open("w"), stderr=subprocess.STDOUT)
    for _ in range(90):
        if proc.poll() is not None:
            fail(f"L'API s'est arrêtée au démarrage (journal : {log_path}).")
        try:
            if httpx.get(f"http://localhost:{port}/health", timeout=2).status_code == 200:
                return proc
        except httpx.HTTPError:
            time.sleep(1)
    proc.terminate()
    fail("L'API ne répond pas après 90 s.")


def check_prerequisites(api: str) -> dict:
    from veille import settings  # .env lu ici : clés et jeton ne sont jamais affichés

    h = httpx.get(f"{api}/health", timeout=10).json()
    r = h["reglages"]
    if h["mode"] != "live" or r["demo_mode"] or r["dummy_mode"]:
        fail(f"L'API n'est pas en mode normal (mode={h['mode']}).")
    if r["llm_provider"] != "groq" or not r["llm_keys"]["groq"]:
        fail("LLM_PROVIDER doit valoir groq, avec GROQ_API_KEY renseignée dans .env.")
    if not r["llm_chain"] or not r["llm_chain"][0].startswith("groq:") or not any(
            c.startswith("ollama:") for c in r["llm_chain"]):
        fail(f"Chaîne LLM inattendue : {r['llm_chain']} (attendu : groq puis ollama).")
    if not h["ollama"]["ollama_joignable"] or h["ollama"]["modeles_manquants"]:
        fail(f"Ollama injoignable ou modèle manquant : {h['ollama']['modeles_manquants']}.")
    if not settings.ADMIN_TOKEN:
        fail("ADMIN_TOKEN absent de .env : le back-office ne peut pas être filmé.")
    sante = httpx.get(f"{api}/admin/sante/data", params={"debut": "2026-12-01", "fin": "2026-12-01"},
                      headers={"X-Admin-Token": settings.ADMIN_TOKEN}, timeout=10).json()
    if not sante.get("passages"):
        fail("Aucun passage du 01/12 dans la base chargée : ce n'est pas data/veille_passage_2026-12-01.db.")
    # Quota Groq : un appel minimal (1 jeton) ; 429 = quota épuisé.
    try:
        q = httpx.post("https://api.groq.com/openai/v1/chat/completions", timeout=30,
                       headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                       json={"model": settings.PROVIDER_MODELS["groq"], "max_tokens": 1,
                             "messages": [{"role": "user", "content": "ok"}]})
    except httpx.HTTPError as exc:
        fail(f"Groq injoignable : {exc.__class__.__name__}.")
    if q.status_code == 429:
        fail(f"Quota Groq épuisé (réessayer après {q.headers.get('retry-after', '?')} s).")
    if q.status_code != 200:
        fail(f"Groq refuse l'appel de contrôle (HTTP {q.status_code}).")
    quota = {"requetes_restantes_jour": q.headers.get("x-ratelimit-remaining-requests"),
             "jetons_restants_minute": q.headers.get("x-ratelimit-remaining-tokens")}
    if quota["requetes_restantes_jour"] and int(quota["requetes_restantes_jour"]) < 20:
        fail(f"Quota Groq presque épuisé : {quota['requetes_restantes_jour']} requêtes restantes aujourd'hui.")
    print(f"Prérequis OK : mode normal, base du passage ({len(sante['passages'])} passages le 01/12), "
          f"chaîne {r['llm_chain']}, quota Groq {quota}, ADMIN_TOKEN présent.")
    return quota


def collect_pass(env: dict) -> str:
    code = ("import logging; logging.basicConfig(level='INFO', format='%(levelname)s %(name)s — %(message)s');"
            "logging.getLogger('httpx').setLevel('WARNING');"
            "from veille.worker import Worker; print('RETENUS', Worker().collect_once())")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=900)
    lines = [l for l in (out.stdout + out.stderr).splitlines() if "Passage :" in l or "RETENUS" in l or "ERROR" in l]
    return " | ".join(lines)[-400:] or f"code {out.returncode}"


# ---------------------------------------------------------------------------------------------
# Tournage
# ---------------------------------------------------------------------------------------------
class Film:
    def __init__(self, page, api: str):
        self.page, self.api = page, api
        self.steps: list[dict] = []
        self.t0 = time.monotonic()
        self.wait_segment: tuple[float, float] | None = None

    def now(self) -> float:
        return time.monotonic() - self.t0

    def sub(self, text: str, seconds: float | None = None) -> None:
        self.page.evaluate("t => window.__sub(t)", text)
        if seconds is None:
            seconds = min(9.0, max(3.5, len(text) / 14))
        self.page.wait_for_timeout(int(seconds * 1000))

    def pause(self, s: float) -> None:
        self.page.wait_for_timeout(int(s * 1000))

    def step(self, name: str, fn) -> None:
        start = self.now()
        try:
            detail = fn()
            self.steps.append({"etape": name, "ok": True, "debut_s": round(start, 1), "detail": detail})
            print(f"  ✓ {name}" + (f" — {detail}" if detail else ""))
        except Exception as exc:  # une étape ratée ne doit pas arrêter le tournage
            self.steps.append({"etape": name, "ok": False, "debut_s": round(start, 1), "erreur": str(exc)[:300]})
            print(f"  ✗ {name} — {exc}")

    # ---- Swagger -----------------------------------------------------------------------
    def op(self, method: str, path: str):
        return self.page.locator(f".opblock.opblock-{method}",
                                 has=self.page.locator(f'.opblock-summary-path[data-path="{path}"]')).first

    def open_op(self, method: str, path: str):
        block = self.op(method, path)
        block.scroll_into_view_if_needed()
        if not block.locator(".opblock-body").count():
            block.locator(".opblock-summary").click()
        block.locator(".opblock-body").wait_for()
        self.page.evaluate("el => el.scrollIntoView({behavior: 'smooth', block: 'start'})", block.element_handle())
        self.pause(0.8)
        btn = block.locator(".try-out__btn")
        if btn.count() and "Cancel" not in (btn.inner_text() or ""):
            btn.click()
        return block

    def set_param(self, block, name: str, value: str) -> None:
        field = block.locator(f'tr[data-param-name="{name}"] input')
        field.scroll_into_view_if_needed()
        field.fill(value)

    def set_body(self, block, body: dict) -> None:
        area = block.locator("textarea.body-param__text")
        area.scroll_into_view_if_needed()
        area.fill(json.dumps(body, ensure_ascii=False, indent=2))
        self.pause(1.2)

    def execute(self, block, timeout_s: float = 60) -> int:
        block.locator(".btn.execute").click()
        status = block.locator(".live-responses-table .response .response-col_status").first
        status.wait_for(timeout=timeout_s * 1000)
        return int(status.inner_text().strip().split()[0])

    def show_response(self, block, needles: list[tuple] = ()) -> None:
        """needles : (texte visé, secondes[, sous-titre])."""
        pre = block.locator(".live-responses-table .response-col_description pre").first
        self.page.evaluate("el => el.scrollIntoView({behavior: 'smooth', block: 'center'})", pre.element_handle())
        self.pause(1.5)
        for needle, seconds, *text in needles:
            self.page.evaluate("([el, n]) => window.__scrollPre(el, n)", [pre.element_handle(), needle])
            if text:
                self.page.evaluate("t => window.__sub(t)", text[0])
            self.pause(seconds)

    def collapse(self, block) -> None:
        block.locator(".opblock-summary").click()
        self.pause(0.5)


def providers_subtitle(diag: dict) -> str:
    """Sous-titre fidèle à la réponse filmée : fournisseurs réellement utilisés, et bascules éventuelles."""
    names = {"groq": "Groq", "ollama": "Ollama (local)", "mistral": "Mistral"}
    used = ", ".join(f"{names.get(k.split(':')[0], k)} × {n}" for k, n in diag["llm_fournisseurs"].items())
    if not diag["bascules_llm"]:
        return f"Appels à l'IA réellement servis par : {used}. Aucune bascule."
    steps = ", ".join(sorted({b.split(" :")[0] for b in diag["bascules_llm"]}))
    return (f"Appels à l'IA : {used}. Bascule automatique sur l'étape {steps} :\n"
            "Groq a refusé une sortie, le fournisseur suivant a pris le relais, et c'est tracé.")


def run_scenario(film: Film, api: str, context) -> None:
    from veille import settings
    from veille.collect.base import news_id

    page = film.page
    ids: dict = {}

    def intro():
        page.goto(f"{api}/docs")
        page.locator(".opblock").first.wait_for(timeout=30000)
        film.pause(1)
        film.sub("API de veille par impact : de l'actualité aux opportunités commerciales\n"
                 "Mode normal · données d'un passage réel de collecte (01/12) · modèle Groq gpt-oss-120b", 8)

    def health():
        film.sub("1. GET /health : état de l'API, d'Ollama et des fournisseurs d'IA", 4)
        b = film.open_op("get", "/health")
        code = film.execute(b)
        film.show_response(b, [('"mode"', 3.5, "Mode normal (live) : vrais appels, résultats stockés en base"),
                               ('"llm_chain"', 5, "Chaîne d'IA : Groq en premier, Ollama (local) en secours"),
                               ('"llm_keys"', 4.5, "Présence des clés seulement : leur valeur n'est jamais affichée")])
        film.collapse(b)
        return f"HTTP {code}"

    def profiles_post():
        film.sub("2. Un commercial crée son profil de ciblage : famille, division, type d'opportunité", 5)
        b = film.open_op("post", "/profiles")
        film.set_body(b, PROFIL)
        code = film.execute(b)
        film.show_response(b, [('"id"', 3)])
        prof = [p for p in httpx.get(f"{api}/profiles").json() if p["nom"] == PROFIL["nom"]]
        ids["profil"] = prof[-1]["id"]
        film.collapse(b)
        return f"HTTP {code}, profil {ids['profil']}"

    def profiles_get():
        b = film.open_op("get", "/profiles")
        code = film.execute(b)
        film.show_response(b, [(PROFIL["nom"], 4)])
        film.sub("Le profil « tout » existe toujours ; chaque commercial peut avoir le sien.", 4)
        film.collapse(b)
        return f"HTTP {code}"

    def report_all():
        film.sub("3. GET /report : les fiches déjà calculées par la collecte continue, sans relancer l'IA", 5)
        b = film.open_op("get", "/report")
        film.set_param(b, "limite", "2")
        code = film.execute(b)
        film.show_response(b, [('"nb_fiches"', 4, "Fiches stockées, et articles encore en attente d'analyse"),
                               ('"signal"', 5, "Une fiche : le signal (titre, média, date, lien)"),
                               ('"faits"', 5.5, "Les faits extraits, chacun avec sa citation de l'article"),
                               ('"chaine_impact"', 5.5, "La chaîne d'impact : fait → conséquence → effet sur le goût ou l'odeur"),
                               ('"entreprise"', 6, "L'entreprise rattachée, avec sa justification et une source vérifiable"),
                               ('"opportunite"', 6.5, "L'hypothèse d'opportunité, la fenêtre d'action, la question à poser"),
                               ('"confiance"', 4.5, "Chaque fiche porte un niveau de confiance et ses sources")])
        return f"HTTP {code}"

    def report_profile():
        film.sub("Même rapport, filtré par le profil du commercial", 3.5)
        b = film.op("get", "/report")
        film.set_param(b, "profil_id", ids["profil"])
        film.set_param(b, "limite", "100")
        code = film.execute(b)
        n = httpx.get(f"{api}/report", params={"profil_id": ids["profil"]}).json()["nb_fiches"]
        film.show_response(b, [('"nb_fiches"', 4), ('"famille"', 3.5)])
        film.sub(f"{n} fiches correspondent à ce profil : réglementation, Fragrance & Beauty, reformulation.", 5)
        film.collapse(b)
        return f"HTTP {code}, {n} fiches"

    def analyze():
        film.sub("4. POST /analyze : analyse en direct d'un article réel (allergènes parfumés, UE)", 5)
        b = film.open_op("post", "/analyze")
        film.set_body(b, {"actualite": N17})
        film.page.evaluate("t => window.__sub(t)", "Analyse en cours : lecture de l'article, IA, contrôles\n"
                                                   "(attente accélérée au montage)")
        start = film.now()
        code = film.execute(b, timeout_s=900)
        film.wait_segment = (start + 1.0, film.now() - 0.3)
        data = httpx.get(f"{api}/report", params={"limite": 1000}).json()["fiches"]
        aid = news_id(N17["url"])
        mine = [f["id"] for f in data if f["id"].startswith(aid + "--")]
        ids["fiche_n17"] = next((i for i in mine if i.endswith("--coty")), mine[0] if mine else None)
        diag = json.loads(b.locator(".live-responses-table .response-col_description pre").first.inner_text())["diagnostic"]
        ids["diagnostic"] = {"llm_fournisseurs": diag["llm_fournisseurs"], "bascules_llm": diag["bascules_llm"],
                             "rejets_validation": diag["rejets_validation"]}
        film.show_response(b, [('"filtre"', 5, "Réponse reçue. Étape 2 : le filtre retient l'article (famille, score, seuil)"),
                               ('"faits"', 6, "Étape 3 : faits extraits de l'article, chacun avec sa citation"),
                               ('"entreprises"', 6, "Étape 4 : entreprises rattachées par la base, sans IA, avec leur raison"),
                               ('"hypothese"', 6.5, "Étape 5 : une fiche par entreprise, avec hypothèse et question client"),
                               ('"diagnostic"', 6, "Diagnostic : JSON validés, contrôles appliqués, texte lu (article ou titre)"),
                               ('"llm_fournisseurs"', 7, providers_subtitle(diag))])
        film.collapse(b)
        return (f"HTTP {code}, {len(mine)} fiches, {round(film.wait_segment[1] - film.wait_segment[0])} s d'attente, "
                f"fournisseurs {diag['llm_fournisseurs']}, {len(diag['bascules_llm'])} bascule(s), "
                f"{len(diag['rejets_validation'])} rejet(s)")

    def feedback():
        if not ids.get("fiche_n17"):
            raise RuntimeError("aucune fiche n17 produite : pas d'avis possible")
        film.sub("5. Le commercial donne son avis sur une fiche : utile ou non, avec un commentaire facultatif", 5)
        b = film.open_op("post", "/opportunities/{fiche_id}/feedback")
        film.set_param(b, "fiche_id", ids["fiche_n17"])
        film.set_body(b, {**RETOUR, "profil_id": ids["profil"]})
        code = film.execute(b)
        film.show_response(b, [('"utile"', 3)])
        film.sub("Les avis alimentent le KPI « fiches utiles ». Le commentaire n'est jamais envoyé à l'IA.", 5)
        film.collapse(b)
        return f"HTTP {code}, fiche {ids['fiche_n17']}"

    def doublon():
        film.sub("Il signale aussi deux fiches qui décrivent le même événement (deux articles, même décret)", 5)
        b = film.open_op("post", "/opportunities/{fiche_id}/doublon")
        film.set_param(b, "fiche_id", DOUBLON[0])
        film.set_body(b, {"fiche_id": DOUBLON[1]})
        code = film.execute(b)
        film.show_response(b, [('"cle"', 3)])
        film.sub("La paire est enregistrée « même événement » : elle sert à calibrer le regroupement.", 5)
        film.collapse(b)
        return f"HTTP {code}"

    def back_office():
        # Jeton échangé contre le cookie HORS ÉCRAN : aucune adresse filmée ne le contient.
        r = context.request.get(f"{api}/admin?token={settings.ADMIN_TOKEN}", max_redirects=0)
        if r.status != 303 or not any(c["name"] == "veille_admin" for c in context.cookies()):
            raise RuntimeError(f"connexion au back-office impossible (HTTP {r.status})")
        film.sub("6. Le back-office de l'équipe Data, protégé par un jeton (jamais affiché)", 4)
        page.goto(f"{api}/admin")
        page.locator("nav").wait_for()
        film.sub("KPI : articles collectés et pertinents, correspondance, fiches utiles, santé, par jour", 6)
        page.mouse.wheel(0, 700); film.pause(3.5)
        page.mouse.wheel(0, 900); film.pause(3.5)

        page.locator('nav a[href="/admin/sante"]').click()
        page.locator("h1").wait_for()
        film.sub("Santé de la collecte : chaque passage, réponses des sources (GDELT, Google News), erreurs", 6)
        page.mouse.wheel(0, 600); film.pause(4)

        page.locator('nav a[href="/admin/clusters"]').click()
        page.locator("h1").wait_for()
        film.sub("Regroupement : seuil, paires à annoter, et le doublon signalé à l'instant", 5)
        page.evaluate("() => [...document.querySelectorAll('h2')].find(h => h.textContent.includes('Doublons'))"
                      "?.scrollIntoView({behavior: 'smooth', block: 'center'})")
        film.pause(5)

        page.locator('nav a[href="/admin/retours"]').click()
        page.locator("h1").wait_for()
        film.sub("Retours des commerciaux : l'avis donné à l'instant apparaît, avec son commentaire", 6)
        seen = page.locator(f"text={RETOUR['commentaire'][:40]}").count() > 0
        film.pause(2)
        if not seen:
            raise RuntimeError("l'avis de l'étape 5 n'apparaît pas dans /admin/retours")
        return "4 pages, avis visible"

    def outro():
        film.sub("Limites connues : Mistral inactif (offre non activée), GDELT refusé depuis certains réseaux\n"
                 "(Google News prend le relais), et des erreurs restent dans les hypothèses (≈ 60 % plausibles).", 9)
        film.sub("Chaque fiche porte sa confiance et ses sources : elle se relit avant d'appeler le client.", 5)
        film.page.evaluate("() => window.__sub('')")
        film.pause(1)

    for name, fn in [("a. Introduction", intro), ("b. GET /health", health), ("c. POST /profiles", profiles_post),
                     ("c. GET /profiles", profiles_get), ("d. GET /report sans profil", report_all),
                     ("d. GET /report avec profil_id", report_profile), ("e. POST /analyze (n17)", analyze),
                     ("f. POST feedback", feedback), ("f. POST doublon", doublon),
                     ("g. Back-office (KPI, santé, regroupement, retours)", back_office), ("h. Conclusion", outro)]:
        film.step(name, fn)


# ---------------------------------------------------------------------------------------------
# Montage
# ---------------------------------------------------------------------------------------------
def ffmpeg_exe() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return None


def montage(raw: Path, out: Path, segment: tuple[float, float] | None, target_s: float = 6.0) -> dict:
    exe = ffmpeg_exe()
    if not exe:
        return {"mp4": None, "note": "ffmpeg introuvable : vidéo brute seulement (pip install imageio-ffmpeg)."}
    if segment and segment[1] - segment[0] > target_s + 2:
        a, b = segment
        factor = round((b - a) / target_s, 2)
        graph = (f"[0:v]trim=0:{a},setpts=PTS-STARTPTS[v0];[0:v]trim={a}:{b},setpts=(PTS-STARTPTS)/{factor}[v1];"
                 f"[0:v]trim=start={b},setpts=PTS-STARTPTS[v2];[v0][v1][v2]concat=n=3:v=1:a=0[out]")
        args = ["-filter_complex", graph, "-map", "[out]"]
    else:
        factor, args = 1, []
    subprocess.run([exe, "-y", "-loglevel", "error", "-i", str(raw), *args, "-r", "25", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart", str(out)], check=True)
    return {"mp4": str(out), "acceleration_attente": factor}


def duration_s(path: Path) -> float | None:
    try:
        import imageio_ffmpeg

        return round(imageio_ffmpeg.count_frames_and_secs(str(path))[1], 1)
    except Exception:
        return None


# ---------------------------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Enregistre la démonstration du Swagger et du back-office.")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--sortie", default=str(ROOT / "demo_video"))
    parser.add_argument("--reinitialiser", action="store_true", help="remet la base du passage dans son état d'origine")
    parser.add_argument("--sans-collecte", action="store_true", help="ne lance pas de passage de collecte avant de filmer")
    parser.add_argument("--ralenti-ms", type=int, default=250, help="slow_mo de Playwright")
    args = parser.parse_args()

    out_dir = Path(args.sortie)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    api = f"http://localhost:{args.port}"
    cache_dir = out_dir / f"cache_{stamp}"  # cache LLM vide : les analyses filmées sont de vrais appels
    env = api_env(cache_dir, args.port)

    prepare_db(args.reinitialiser)
    proc = start_api(env, args.port, out_dir / f"api_{stamp}.log")
    film = None
    try:
        quota = check_prerequisites(api)
        passage = "non lancé (--sans-collecte)"
        if not args.sans_collecte:
            print("Passage de collecte (collecte, filtre, file ; sans analyse LLM)…")
            passage = collect_pass(env)
            print(f"  {passage}")

        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(slow_mo=args.ralenti_ms)
            context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="fr-FR",
                                          record_video_dir=str(out_dir / "brut"),
                                          record_video_size={"width": 1440, "height": 900})
            context.add_init_script(SUBTITLE_JS)
            page = context.new_page()
            film = Film(page, api)
            print("Tournage…")
            run_scenario(film, api, context)
            video = page.video
            context.close()
            browser.close()
            raw = out_dir / f"demo_swagger_{stamp}.webm"
            shutil.move(video.path(), raw)
    finally:
        proc.terminate()
        proc.wait(timeout=20)

    result = montage(raw, out_dir / f"demo_swagger_{stamp}.mp4", film.wait_segment)
    report = {"date": datetime.now(timezone.utc).isoformat(timespec="seconds"), "quota_groq_avant": quota,
              "passage_de_collecte": passage, "video_brute": str(raw), "duree_brute_s": duration_s(raw),
              **result, "duree_mp4_s": duration_s(Path(result["mp4"])) if result.get("mp4") else None,
              "segment_attente_s": film.wait_segment, "etapes": film.steps}
    (out_dir / f"etapes_{stamp}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = sum(s["ok"] for s in film.steps)
    print(f"\nÉtapes réussies : {ok}/{len(film.steps)}")
    print(f"MP4 : {result.get('mp4')} ({report['duree_mp4_s']} s) ; brut : {raw} ({report['duree_brute_s']} s)")


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
