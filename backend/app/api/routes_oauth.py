"""Connexion avec Google, Microsoft, Facebook ou LinkedIn (SA-82), en plus de l'email + mot de passe.

Parcours (le navigateur passe d'une page à l'autre, aucun appel fetch) :
  1. GET /auth/oauth/{fournisseur}/start?session_id=…  → redirection vers le fournisseur (+ cookie de nonce)
  2. le fournisseur renvoie vers GET /auth/oauth/{fournisseur}/callback?code=…&state=…
  3. le backend crée ou retrouve le compte, rattache la session visiteur (historique conservé), puis redirige vers
     {FRONTEND_URL}/connexion/oauth#token=<JWT> (ou #error=<CODE>). Le fragment # n'est jamais envoyé aux serveurs.
"""
import logging
import uuid
from datetime import datetime, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app.api.deps import DbDep, as_aware
from app.core.config import settings
from app.core.errors import ApiError
from app.core.oauth import PROVIDERS, OAuthError, OAuthIdentity, Provider, authorize_url, fetch_identity, new_state, \
    read_state
from app.core.security import create_access_token
from app.db.models import User, UserIdentity, UserRole, VisitorSession
from app.services.mailer import email_enabled

router = APIRouter(prefix="/auth/oauth", tags=["auth"])
log = logging.getLogger("smartcampus.oauth")
NONCE_COOKIE = "smartcampus_oauth_nonce"
COOKIE_PATH = "/api/v1/auth/oauth"


class LoginRefused(Exception):
    def __init__(self, code: str):
        self.code = code


def _provider(name: str) -> Provider:
    provider = PROVIDERS.get(name)
    if provider is None or not provider.configured:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Fournisseur de connexion inconnu ou non configuré",
                       "PROVIDER_NOT_CONFIGURED")
    return provider


def _to_frontend(**fragment: str) -> RedirectResponse:
    response = RedirectResponse(f"{settings.frontend_url.rstrip('/')}/connexion/oauth#{urlencode(fragment)}",
                                status_code=status.HTTP_302_FOUND)
    response.delete_cookie(NONCE_COOKIE, path=COOKIE_PATH)
    return response


@router.get("/providers")
def list_providers():
    """Fournisseurs configurés dans .env : le frontend n'affiche que ces boutons."""
    return [{"name": p.name, "label": p.label} for p in PROVIDERS.values() if p.configured]


@router.get("/{provider_name}/start")
def start(provider_name: str, session_id: str | None = None):
    provider = _provider(provider_name)
    try:
        sid = str(uuid.UUID(session_id)) if session_id else None
    except ValueError:
        sid = None  # session illisible : on se connecte quand même, sans rattacher d'historique
    state, nonce = new_state(provider.name, sid)
    response = RedirectResponse(authorize_url(provider, state), status_code=status.HTTP_302_FOUND)
    response.set_cookie(NONCE_COOKIE, nonce, max_age=600, path=COOKIE_PATH, httponly=True, samesite="lax",
                        secure=settings.public_api_url.startswith("https://"))
    return response


def resolve_user(db, identity: OAuthIdentity) -> User:
    """Retrouve le compte lié, sinon rattache par email vérifié, sinon crée un compte candidat."""
    now = datetime.now(timezone.utc)
    link = db.scalar(select(UserIdentity).where(UserIdentity.provider == identity.provider,
                                                UserIdentity.subject == identity.subject))
    if link is not None:
        link.last_login_at = now
        user = link.user
    else:
        if not identity.email:
            raise LoginRefused("EMAIL_REQUIRED")
        user = db.scalar(select(User).where(User.email == identity.email))
        if user is not None and not identity.email_verified:
            # email non certifié par le fournisseur : rattacher permettrait de prendre le compte de quelqu'un
            raise LoginRefused("EMAIL_ALREADY_USED")
        if user is not None and user.email_verified_at is None and user.password_hash and email_enabled():
            # personne n'a prouvé que ce mot de passe vient du propriétaire de l'adresse : il pourrait avoir été posé
            # d'avance par un tiers. Le propriétaire entre avec ce fournisseur, ou choisit un nouveau mot de passe.
            user.password_hash = None
            user.token_version += 1
        if user is None:
            user = User(email=identity.email, password_hash=None, role=UserRole.candidate,
                        full_name=(identity.full_name or identity.email.split("@")[0])[:150])
            db.add(user)
            db.flush()
        db.add(UserIdentity(user_id=user.id, provider=identity.provider, subject=identity.subject,
                            email=identity.email, last_login_at=now))
    if identity.email_verified and identity.email == user.email and user.email_verified_at is None:
        user.email_verified_at = now
    if not user.is_active:
        raise LoginRefused("ACCOUNT_DISABLED")
    return user


def _attach_session(db, session_id: str | None, user: User) -> None:
    """Même règle qu'à l'inscription : l'historique anonyme de ce navigateur rejoint le compte."""
    if not session_id:
        return
    session = db.get(VisitorSession, uuid.UUID(session_id))
    if session is not None and session.user_id is None and as_aware(session.expires_at) > datetime.now(timezone.utc):
        session.user_id = user.id


@router.get("/{provider_name}/callback")
def callback(provider_name: str, request: Request, db: DbDep, code: str | None = None, state: str | None = None,
             error: str | None = None):
    provider = _provider(provider_name)
    if error or not code or not state:
        return _to_frontend(error="OAUTH_DENIED")  # la personne a annulé chez le fournisseur
    try:
        claims = read_state(state, provider.name, request.cookies.get(NONCE_COOKIE))
    except OAuthError as exc:
        log.warning("connexion %s refusée : %s", provider.name, exc)
        return _to_frontend(error="OAUTH_STATE_INVALID")
    try:
        identity = fetch_identity(provider, code)
    except OAuthError as exc:
        log.warning("connexion %s impossible : %s", provider.name, exc)
        return _to_frontend(error="OAUTH_FAILED")
    try:
        user = resolve_user(db, identity)
    except LoginRefused as refused:
        db.rollback()
        return _to_frontend(error=refused.code)
    _attach_session(db, claims.get("sid"), user)
    db.commit()
    return _to_frontend(token=create_access_token(str(user.id), user.role.value, user.token_version))
