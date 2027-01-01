"""Mot de passe oublié et vérification de l'adresse email (SA-84).

Le lien envoyé est un jeton signé, à durée limitée. Il n'est jamais écrit en base ni dans les notifications de « Mon
espace » : une personne déjà connectée avec l'adresse d'une autre pourrait sinon la confirmer sans lire ses emails.
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.db.models import User
from app.domain.messages import password_reset_email, verification_email
from app.services.mailer import send_now

log = logging.getLogger("smartcampus.compte")
RESET = "password_reset"
VERIFY = "email_verification"
LIFETIME = {RESET: timedelta(minutes=30), VERIFY: timedelta(days=3)}


def _link(user: User, purpose: str, path: str) -> str:
    claims = {"typ": purpose, "sub": str(user.id), "email": user.email, "ver": user.token_version,
              "exp": datetime.now(timezone.utc) + LIFETIME[purpose]}
    token = jwt.encode(claims, settings.jwt_secret, settings.jwt_algorithm)
    # après le # : le navigateur n'envoie pas cette partie aux serveurs, elle n'apparaît dans aucun journal
    return f"{settings.frontend_url.rstrip('/')}{path}#token={token}"


def reset_email(user: User) -> tuple[str, str, str]:
    """(destinataire, objet, texte), préparé avant la fin de la requête."""
    return user.email, *password_reset_email(user.full_name, _link(user, RESET, "/mot-de-passe/nouveau"))


def verify_email(user: User) -> tuple[str, str, str]:
    return user.email, *verification_email(user.full_name, _link(user, VERIFY, "/confirmer-email"))


def deliver(to: str, subject: str, body: str) -> None:
    """Envoi après la réponse de l'API. En cas de panne, la personne redemande un lien."""
    try:
        send_now(to, subject, body)
    except Exception as exc:  # jamais l'adresse ni le lien dans le journal
        log.error("email de compte non envoyé (%s)", type(exc).__name__)


def _user_from(db: Session, token: str, purpose: str) -> User | None:
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        if claims.get("typ") != purpose:
            return None
        # verrou : deux utilisations simultanées du même lien ne passent pas toutes les deux
        user = db.get(User, uuid.UUID(claims["sub"]), with_for_update=True)
    except (JWTError, KeyError, ValueError):
        return None
    if user is None or not user.is_active or user.email != claims.get("email"):
        return None
    if user.token_version != claims.get("ver"):  # lien déjà utilisé, ou mot de passe changé depuis
        return None
    return user


def reset_password(db: Session, token: str, password: str) -> User | None:
    """Change le mot de passe et déconnecte toutes les sessions ouvertes ; None si le lien n'est plus valable."""
    user = _user_from(db, token, RESET)
    if user is None:
        return None
    user.password_hash = hash_password(password)
    user.token_version += 1
    user.email_verified_at = user.email_verified_at or datetime.now(timezone.utc)  # le lien vient de cette adresse
    db.commit()
    return user


def confirm_email(db: Session, token: str) -> bool:
    user = _user_from(db, token, VERIFY)
    if user is None:
        return False
    user.email_verified_at = user.email_verified_at or datetime.now(timezone.utc)
    db.commit()
    return True
