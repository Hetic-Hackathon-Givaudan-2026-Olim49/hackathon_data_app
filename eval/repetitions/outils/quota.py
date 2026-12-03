"""Quota Groq restant (appel minimal de 1 jeton, comme scripts/demo_swagger_video.py). N'affiche jamais la clé."""
import json, sys, httpx
from veille import settings
q = httpx.post("https://api.groq.com/openai/v1/chat/completions", timeout=30,
               headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
               json={"model": settings.PROVIDER_MODELS["groq"], "max_tokens": 1, "messages": [{"role": "user", "content": "ok"}]})
print(json.dumps({"http": q.status_code, "requetes_restantes_jour": q.headers.get("x-ratelimit-remaining-requests"),
                  "jetons_restants_minute": q.headers.get("x-ratelimit-remaining-tokens"), "retry_after": q.headers.get("retry-after")}))
