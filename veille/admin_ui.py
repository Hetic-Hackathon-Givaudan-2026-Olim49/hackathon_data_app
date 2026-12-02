"""Back-office : habillage commun des pages (menu, styles) et protection par jeton.

Pages autonomes : aucune ressource externe. Le back-office est géré par le module Data et n'est
jamais intégré à la plateforme des commerciaux.

Accès (toutes les routes /admin…) : jeton ADMIN_TOKEN de .env (vide = back-office fermé, 403).
- navigateur : /admin?token=<jeton> une fois → cookie HttpOnly, puis redirection sans le jeton ;
- programme : en-tête X-Admin-Token.
"""

from __future__ import annotations

import html
import secrets
from urllib.parse import urlencode

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from veille import settings

COOKIE = "veille_admin"
HEADER = "X-Admin-Token"
COOKIE_MAX_AGE_S = 8 * 3600
LOGOUT_PATH = "/admin/deconnexion"

NAV = [
    ("/admin", "KPI"),
    ("/admin/sante", "Santé de la collecte"),
    ("/admin/clusters", "Regroupement"),
    ("/admin/retours", "Retours des commerciaux"),
]


# ----------------------------------------------------------------------------------------
# Jeton
# ----------------------------------------------------------------------------------------
def _valid(candidate: str | None) -> bool:
    expected = settings.ADMIN_TOKEN
    return bool(expected and candidate) and secrets.compare_digest(candidate.encode(), expected.encode())


def is_admin_path(path: str) -> bool:
    return path == "/admin" or path.startswith("/admin/")


async def guard(request: Request, call_next) -> Response:
    """Middleware : laisse passer tout ce qui n'est pas /admin ; sinon exige le jeton."""
    if not is_admin_path(request.url.path):
        return await call_next(request)
    if not settings.ADMIN_TOKEN:
        return JSONResponse({"detail": "Back-office désactivé : définissez ADMIN_TOKEN dans .env."}, status_code=403)
    if request.url.path == LOGOUT_PATH:
        response = HTMLResponse(page("Veille — déconnexion", None, "<p>Déconnecté du back-office.</p>", nav=False))
        response.delete_cookie(COOKIE, path="/admin")
        return response
    token = request.query_params.get("token")
    if token is not None:  # connexion depuis un navigateur : cookie, puis adresse sans le jeton
        if not _valid(token):
            return _denied()
        rest = [(k, v) for k, v in request.query_params.multi_items() if k != "token"]
        target = request.url.path + (f"?{urlencode(rest)}" if rest else "")
        response = RedirectResponse(target, status_code=303)
        response.set_cookie(COOKIE, settings.ADMIN_TOKEN, max_age=COOKIE_MAX_AGE_S, path="/admin", httponly=True,
                            samesite="strict", secure=request.url.scheme == "https")
        return response
    if not (_valid(request.headers.get(HEADER)) or _valid(request.cookies.get(COOKIE))):
        return _denied()
    return await call_next(request)


def _denied() -> JSONResponse:
    return JSONResponse({"detail": f"Back-office : jeton absent ou invalide (en-tête {HEADER}, ou /admin?token=…)."},
                        status_code=401)


# ----------------------------------------------------------------------------------------
# Habillage
# ----------------------------------------------------------------------------------------
CSS = """
:root { --bg:#fff; --fg:#1d1d1f; --mute:#6e6e73; --line:#e5e5ea; --card:#f5f5f7; --acc:#2563eb;
  --c1:#2563eb; --c2:#16a34a; --c3:#d97706; --c4:#dc2626; }
@media (prefers-color-scheme: dark) { :root { --bg:#111113; --fg:#f2f2f7; --mute:#a1a1aa; --line:#2c2c30;
  --card:#1c1c1f; --acc:#60a5fa; --c1:#60a5fa; --c2:#4ade80; --c3:#fbbf24; --c4:#f87171; } }
body { font: 14px/1.45 system-ui, sans-serif; background: var(--bg); color: var(--fg); margin: 0 auto;
  padding: 16px; max-width: 1100px; }
nav { display: flex; gap: 4px 16px; flex-wrap: wrap; align-items: baseline; border-bottom: 1px solid var(--line);
  padding-bottom: 8px; margin-bottom: 16px; }
nav b { margin-right: 8px; } nav a { color: var(--mute); text-decoration: none; padding: 2px 0; }
nav a.on { color: var(--fg); font-weight: 600; border-bottom: 2px solid var(--acc); }
nav a.out { margin-left: auto; font-size: 12px; }
h1 { font-size: 20px; margin: 0 0 4px; } h2 { font-size: 16px; margin-top: 24px; }
.sub, .m { color: var(--mute); } .m { font-size: 12px; } .sub { margin-bottom: 16px; }
a { color: var(--acc); }
form { display: flex; gap: 8px; flex-wrap: wrap; align-items: end; margin-bottom: 16px; }
input, button { font: inherit; padding: 4px 8px; } button { cursor: pointer; margin: 2px; }
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 8px; margin-bottom: 16px; }
.card { background: var(--card); border-radius: 8px; padding: 10px 12px; }
.cards .card b { display: block; font-size: 20px; } .cards .card span { color: var(--mute); font-size: 12px; }
.charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; }
svg { width: 100%; height: auto; } svg .t { font-weight: 600; fill: var(--fg); font-size: 15px; }
svg .g { stroke: var(--line); } svg .a { fill: var(--mute); font-size: 12px; } svg .l { font-size: 13px; }
.wrap { overflow-x: auto; } table { border-collapse: collapse; width: 100%; font-size: 13px; margin-top: 8px; }
th, td { border-bottom: 1px solid var(--line); padding: 6px; text-align: left; vertical-align: top; }
td.b { white-space: nowrap; } tr.done { opacity: .35; } .ok { color: var(--c2); } .ko { color: var(--c4); }
dt { font-weight: 600; margin-top: 8px; } dd { margin: 0; color: var(--mute); }
"""


def nav(active: str | None) -> str:
    links = "".join(f'<a href="{href}"{" class=on" if href == active else ""}>{html.escape(label)}</a>'
                    for href, label in NAV)
    return f'<nav><b>Back-office veille</b>{links}<a class=out href="{LOGOUT_PATH}">Déconnexion</a></nav>'


def page(title: str, active: str | None, body: str, script: str = "", nav: bool = True) -> str:
    menu = globals()["nav"](active) if nav else ""
    js = f"<script>{script}</script>" if script else ""
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>
<style>{CSS}</style></head><body>{menu}{body}{js}</body></html>"""


def fmt(v) -> str:
    """Affichage d'une valeur de KPI : – pour absent, pourcentage à la française, dictionnaires à plat."""
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:.1f}".replace(".", ",") + " %"
    if isinstance(v, dict):
        return ", ".join(f"{k} {n}" for k, n in v.items()) or "–"
    return str(v)


def link(text: str, url: str | None) -> str:
    label = html.escape(text or "")
    if url and url.startswith("http"):
        return f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{label}</a>'
    return label
