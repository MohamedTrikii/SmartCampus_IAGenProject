"""Sessions visiteurs (SA-24) et authentification / rôles (SA-27)."""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select

from app.api.deps import CurrentUser, DbDep, OptionalVisitor, require_roles
from app.api.schemas import (
    EmailTokenIn, ForgotPasswordIn, RegisterIn, ResetPasswordIn, RoleUpdateIn, SessionOut, TokenOut, UserOut,
)
from app.core.config import settings
from app.core.errors import ApiError
from app.core.rate_limit import account_email_limit, login_rate_limit, login_succeeded
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import User, UserRole, VisitorSession
from app.services import account_emails
from app.services.mailer import email_enabled

router = APIRouter()


def new_visitor_session(db, user_agent: str | None = None, user_id: uuid.UUID | None = None) -> VisitorSession:
    session = VisitorSession(
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.visitor_session_days),
        user_agent=(user_agent or "")[:300],
        user_id=user_id,
    )
    db.add(session)
    db.flush()
    return session


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED, tags=["sessions"])
def create_session(db: DbDep, request: Request):
    """Crée une session pour un visiteur sans compte (aucune donnée personnelle collectée)."""
    session = new_visitor_session(db, request.headers.get("user-agent"))
    db.commit()
    return session


@router.get("/sessions/me", response_model=SessionOut, tags=["sessions"])
def read_session(db: DbDep, session: OptionalVisitor):
    if session is None:
        raise ApiError(status.HTTP_400_BAD_REQUEST, "En-tête X-Session-Id manquant", "SESSION_ID_MISSING")
    db.commit()  # enregistre last_seen_at
    return session


@router.post("/auth/register", response_model=UserOut, status_code=status.HTTP_201_CREATED, tags=["auth"])
def register(payload: RegisterIn, db: DbDep, session: OptionalVisitor, tasks: BackgroundTasks):
    """Crée un compte candidat. Si X-Session-Id est fourni, la session anonyme (et son historique) est rattachée."""
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise ApiError(status.HTTP_409_CONFLICT, "Un compte existe déjà avec cet email", "EMAIL_ALREADY_USED")
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role=UserRole.candidate,
    )
    db.add(user)
    db.flush()
    if session is not None and session.user_id is None:
        session.user_id = user.id
    db.commit()
    if email_enabled():
        tasks.add_task(account_emails.deliver, *account_emails.verify_email(user))
    return user


@router.post("/auth/login", response_model=TokenOut, tags=["auth"], dependencies=[Depends(login_rate_limit)])
def login(db: DbDep, request: Request, form: Annotated[OAuth2PasswordRequestForm, Depends()]):
    """Formulaire OAuth2 : `username` = email. Compatible avec le bouton Authorize de Swagger."""
    user = db.scalar(select(User).where(User.email == form.username.lower()))
    if user is None or not verify_password(form.password, user.password_hash) or not user.is_active:
        raise ApiError(status.HTTP_401_UNAUTHORIZED, "Email ou mot de passe incorrect", "INVALID_CREDENTIALS")
    login_succeeded(request, form.username)
    return TokenOut(access_token=create_access_token(str(user.id), user.role.value, user.token_version))


def _require_email() -> None:
    if not email_enabled():
        raise ApiError(status.HTTP_503_SERVICE_UNAVAILABLE,
                       "L'envoi d'emails n'est pas activé : contactez l'administration.", "EMAIL_DISABLED")


def _invalid_link() -> ApiError:
    return ApiError(status.HTTP_400_BAD_REQUEST, "Ce lien a expiré ou a déjà servi : demandez-en un nouveau.",
                    "LINK_INVALID")


@router.post("/auth/password/forgot", status_code=status.HTTP_202_ACCEPTED, tags=["auth"])
def forgot_password(payload: ForgotPasswordIn, request: Request, db: DbDep, tasks: BackgroundTasks):
    """Envoie un lien valable 30 minutes. Même réponse si le compte n'existe pas : on ne révèle pas qui est inscrit."""
    _require_email()
    account_email_limit(request, payload.email)
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is not None and user.is_active:
        tasks.add_task(account_emails.deliver, *account_emails.reset_email(user))
    return {"detail": "Si un compte existe avec cet email, un lien vient d'être envoyé."}


@router.post("/auth/password/reset", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
def reset_password(payload: ResetPasswordIn, request: Request, db: DbDep) -> None:
    """Nouveau mot de passe avec le lien reçu ; toutes les sessions ouvertes sont déconnectées."""
    user = account_emails.reset_password(db, payload.token, payload.password)
    if user is None:
        raise _invalid_link()
    login_succeeded(request, user.email)


@router.post("/auth/email/send-link", status_code=status.HTTP_202_ACCEPTED, tags=["auth"])
def send_verification(request: Request, user: CurrentUser, tasks: BackgroundTasks):
    _require_email()
    if user.email_verified_at is None:
        account_email_limit(request, user.email)
        tasks.add_task(account_emails.deliver, *account_emails.verify_email(user))
    return {"detail": "Un lien vient d'être envoyé à votre adresse."}


@router.post("/auth/email/verify", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
def verify_email(payload: EmailTokenIn, db: DbDep) -> None:
    if not account_emails.confirm_email(db, payload.token):
        raise _invalid_link()


@router.get("/auth/me", response_model=UserOut, tags=["auth"])
def me(user: CurrentUser):
    return user


@router.patch(
    "/users/{user_id}/role",
    response_model=UserOut,
    tags=["auth"],
    dependencies=[Depends(require_roles(UserRole.admin))],
)
def update_role(user_id: uuid.UUID, payload: RoleUpdateIn, db: DbDep):
    user = db.get(User, user_id)
    if user is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Utilisateur introuvable", "USER_NOT_FOUND")
    user.role = payload.role
    db.commit()
    return user
