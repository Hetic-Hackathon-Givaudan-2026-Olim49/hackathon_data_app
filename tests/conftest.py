"""Réglages communs aux tests."""

import pytest

from veille import settings

ADMIN_TOKEN = "jeton-de-test"
ADMIN_HEADERS = {"X-Admin-Token": ADMIN_TOKEN}


@pytest.fixture(autouse=True)
def admin_token(monkeypatch):
    """Back-office ouvert avec un jeton connu (le .env local n'est jamais utilisé par les tests)."""
    monkeypatch.setattr(settings, "ADMIN_TOKEN", ADMIN_TOKEN)
