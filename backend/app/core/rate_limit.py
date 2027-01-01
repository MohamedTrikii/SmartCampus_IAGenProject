"""Limitation de débit : protège le LLM et la connexion (essais de mots de passe).

Fenêtre glissante de 60 s, en mémoire. Limite connue : chaque processus a son propre compteur ; avec plusieurs workers
uvicorn, il faudra un stockage partagé (Redis ou PostgreSQL). Réglages : RATE_LIMIT_*_PER_MINUTE (0 = désactivé).

Clés : compte connecté, sinon session visiteur, sinon adresse IP. Un visiteur peut créer des sessions à volonté :
un plafond par IP (ANONYMOUS_IP_FACTOR × la limite) s'ajoute donc pour les requêtes sans compte. Il reste large car
une salle de lycée ou de laboratoire partage souvent une seule adresse.
L'adresse est celle de la connexion TCP : X-Forwarded-For n'est pas lu (falsifiable sans proxy de confiance).
"""
import math
import threading
import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import Depends, Header, Request, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import OptionalUser
from app.core.config import settings
from app.core.errors import ApiError

WINDOW_S = 60.0
ANONYMOUS_IP_FACTOR = 3


class SlidingWindowLimiter:
    def __init__(self):
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, now: float | None = None) -> float | None:
        """Enregistre une requête ; renvoie le délai d'attente (s) si la limite est dépassée, sinon None."""
        if limit <= 0:
            return None
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - WINDOW_S:
                hits.popleft()
            if len(hits) >= limit:
                return max(0.0, hits[0] + WINDOW_S - now)
            hits.append(now)
            if len(self._hits) > 50_000:  # borne mémoire : on oublie les clés inactives
                for stale in [k for k, v in self._hits.items() if not v or v[-1] <= now - WINDOW_S]:
                    del self._hits[stale]
            return None

    def forget(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


LIMITER = SlidingWindowLimiter()


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "inconnu"


def _refuse(retry_after: float) -> ApiError:
    seconds = max(1, math.ceil(retry_after))
    return ApiError(status.HTTP_429_TOO_MANY_REQUESTS,
                    f"Trop de requêtes : réessayez dans {seconds} s.", "RATE_LIMITED",
                    headers={"Retry-After": str(seconds)})


def chat_rate_limit(request: Request, user: OptionalUser,
                    x_session_id: Annotated[str | None, Header()] = None) -> None:
    """Dépendance des routes qui appellent le LLM ou la transcription."""
    limit = settings.rate_limit_chat_per_minute
    ip = _client_ip(request)
    if user is not None:
        key = f"chat:user:{user.id}"
    else:
        key = f"chat:session:{x_session_id[:64]}" if x_session_id else f"chat:ip:{ip}"
        retry = LIMITER.hit(f"chat:anon-ip:{ip}", limit * ANONYMOUS_IP_FACTOR)
        if retry is not None:
            raise _refuse(retry)
    retry = LIMITER.hit(key, limit)
    if retry is not None:
        raise _refuse(retry)


def _login_key(request: Request, email: str) -> str:
    return f"login:{_client_ip(request)}:{email.strip().lower()[:254]}"


def login_succeeded(request: Request, email: str) -> None:
    """Seuls les échecs comptent : une connexion réussie remet le compteur de ce compte à zéro."""
    LIMITER.forget(_login_key(request, email))


def login_rate_limit(request: Request, form: Annotated[OAuth2PasswordRequestForm, Depends()]) -> None:
    """Essais de connexion par IP et par email (un attaquant ne bloque pas le compte depuis une autre adresse)."""
    retry = LIMITER.hit(_login_key(request, form.username), settings.rate_limit_login_per_minute)
    if retry is not None:
        raise _refuse(retry)
