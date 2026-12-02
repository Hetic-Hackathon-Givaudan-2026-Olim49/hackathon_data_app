"""Limiteur de débit partagé (GDELT, fournisseurs LLM hébergés)."""

from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger(__name__)


class RateLimiter:
    """Garantit un intervalle minimal entre deux appels, partagé par tous les threads."""

    def __init__(self, min_interval_s: float, name: str = ""):
        self.min_interval_s = min_interval_s
        self.name = name
        self._lock = threading.Lock()
        self._last = 0.0

    def wait(self) -> None:
        with self._lock:
            delay = self._last + self.min_interval_s - time.monotonic()
            if delay > 0:
                log.debug("%s : attente %.1f s (limite de débit).", self.name or "limiteur", delay)
                time.sleep(delay)
            self._last = time.monotonic()
