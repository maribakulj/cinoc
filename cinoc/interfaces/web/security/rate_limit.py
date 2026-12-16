"""Limiteur de débit HTTP **en mémoire** (couche 8).

Fenêtre fixe par IP cliente : au-delà de ``max_requests`` requêtes sur
``window_seconds``, renvoie ``429``. Suffisant pour borner une vitrine mono-worker
(le Space). **Limites assumées** (documentées, pas masquées) : non distribué
(état par process) → en multi-worker chaque worker compte séparément ; pour un
vrai cluster il faudrait un store partagé.

Ce qu'une page charge d'elle-même — fichiers statiques, images de page et de ligne — a
son propre compteur, plus large : la page Erreurs montre cent images, et épuisait à
elle seule la limite qu'elle subit (D-420).

Dette corrigée au portage (cf. analyse couche 8, constat H) : les compteurs
d'IP inactives sont **purgés** (fenêtre expirée) → pas de fuite mémoire lente.
Thread-safe (``Lock``) car uvicorn peut servir plusieurs requêtes en parallèle.
"""

from __future__ import annotations

import re
import threading
import time

from starlette.types import ASGIApp, Receive, Scope, Send

#: Réponse 429 minimale (ASGI brut), sans corps sensible.
_TOO_MANY = {
    "type": "http.response.start",
    "status": 429,
    "headers": [(b"content-type", b"text/plain; charset=utf-8")],
}


#: Ce qu'une page charge d'elle-même, et de combien sa limite est plus large.
_EMBEDDED = re.compile(
    r"/static/|/(?:api/)?reports/[^/]+/(?:line|facsimile|image|layers)/"
)
_EMBEDDED_FACTOR = 10


class RateLimitMiddleware:
    """Fenêtre fixe par IP ; ``429`` au dépassement. Purge les IP expirées."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        max_requests: int = 60,
        window_seconds: float = 60.0,
    ) -> None:
        if max_requests < 1 or window_seconds <= 0:
            raise ValueError("rate limit : max_requests>=1 et window_seconds>0.")
        self._app = app
        self._max = max_requests
        self._window = window_seconds
        self._lock = threading.Lock()
        #: (ip, chargé par une page) -> (début de fenêtre, compteur).
        self._hits: dict[tuple[str, bool], tuple[float, int]] = {}

    def _client_ip(self, scope: Scope) -> str:
        client = scope.get("client")
        if isinstance(client, (tuple, list)) and client:
            return str(client[0])
        return "unknown"

    def _allow(self, ip: str, now: float, *, embedded: bool = False) -> bool:
        key = (ip, embedded)
        limit = self._max * (_EMBEDDED_FACTOR if embedded else 1)
        with self._lock:
            self._prune(now)
            start, count = self._hits.get(key, (now, 0))
            if now - start >= self._window:
                start, count = now, 0  # fenêtre expirée → réinitialisation
            if count >= limit:
                return False
            self._hits[key] = (start, count + 1)
            return True

    def _prune(self, now: float) -> None:
        """Retire les IP dont la fenêtre est expirée (anti-fuite mémoire)."""
        expired = [
            key
            for key, (start, _) in self._hits.items()
            if now - start >= self._window
        ]
        for key in expired:
            del self._hits[key]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        embedded = _EMBEDDED.match(scope.get("path", "")) is not None
        if self._allow(self._client_ip(scope), time.monotonic(), embedded=embedded):
            await self._app(scope, receive, send)
            return
        await send(_TOO_MANY)
        await send(
            {"type": "http.response.body", "body": b"rate limit exceeded"}
        )


__all__ = ["RateLimitMiddleware"]
