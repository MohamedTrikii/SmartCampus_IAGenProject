"""Connexion avec un compte Google, Microsoft, Facebook ou LinkedIn (SA-82) : OAuth 2.0, code d'autorisation.

Le navigateur est redirigé vers le fournisseur, qui renvoie un `code` au backend ; le backend l'échange contre
l'identité de la personne (identifiant, email, nom). Le secret du fournisseur ne quitte jamais le backend.

Points de sécurité :
- `state` est un jeton signé (JWT_SECRET, 10 min) qui contient un nonce aussi posé en cookie httpOnly :
  un callback qui ne vient pas du même navigateur est refusé (protection CSRF) ;
- un compte existant n'est rattaché par email que si le fournisseur certifie que l'email est vérifié
  (Google, LinkedIn). Sinon, on refuse plutôt que de risquer la prise de contrôle d'un compte.

Les URL des fournisseurs sont celles de leur documentation (TODO : revérifier la version de l'API Facebook).
"""
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from jose import JWTError, jwt

from app.core.config import settings

STATE_MINUTES = 10


@dataclass(frozen=True)
class Provider:
    name: str
    label: str
    authorize_url: str
    token_url: str
    userinfo_url: str
    scope: str
    trusts_email_verification: bool  # le fournisseur renvoie un champ email_verified fiable

    @property
    def client_id(self) -> str:
        return getattr(settings, f"oauth_{self.name}_client_id")

    @property
    def client_secret(self) -> str:
        return getattr(settings, f"oauth_{self.name}_client_secret")

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    @property
    def redirect_uri(self) -> str:
        return f"{settings.public_api_url.rstrip('/')}/api/v1/auth/oauth/{self.name}/callback"


def _microsoft(path: str) -> str:
    return f"https://login.microsoftonline.com/{settings.oauth_microsoft_tenant}/oauth2/v2.0/{path}"


PROVIDERS: dict[str, Provider] = {
    p.name: p
    for p in (
        Provider("google", "Google", "https://accounts.google.com/o/oauth2/v2/auth",
                 "https://oauth2.googleapis.com/token", "https://openidconnect.googleapis.com/v1/userinfo",
                 "openid email profile", True),
        Provider("microsoft", "Microsoft", _microsoft("authorize"), _microsoft("token"),
                 "https://graph.microsoft.com/oidc/userinfo", "openid email profile", False),
        Provider("facebook", "Facebook", "https://www.facebook.com/v19.0/dialog/oauth",
                 "https://graph.facebook.com/v19.0/oauth/access_token",
                 "https://graph.facebook.com/me?fields=id,name,email", "email public_profile", False),
        Provider("linkedin", "LinkedIn", "https://www.linkedin.com/oauth/v2/authorization",
                 "https://www.linkedin.com/oauth/v2/accessToken", "https://api.linkedin.com/v2/userinfo",
                 "openid profile email", True),
    )
}


class OAuthError(Exception):
    """Échec côté fournisseur (code invalide, réseau, réponse incomplète)."""


@dataclass
class OAuthIdentity:
    provider: str
    subject: str  # identifiant stable de la personne chez le fournisseur
    email: str | None
    email_verified: bool
    full_name: str | None


def new_state(provider: str, session_id: str | None) -> tuple[str, str]:
    """Renvoie (state signé, nonce à poser en cookie)."""
    nonce = secrets.token_urlsafe(24)
    claims = {
        "typ": "oauth_state", "provider": provider, "nonce": nonce, "sid": session_id,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=STATE_MINUTES),
    }
    return jwt.encode(claims, settings.jwt_secret, settings.jwt_algorithm), nonce


def read_state(state: str, provider: str, cookie_nonce: str | None) -> dict:
    try:
        claims = jwt.decode(state, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except JWTError as exc:
        raise OAuthError("state invalide ou expiré") from exc
    if claims.get("typ") != "oauth_state" or claims.get("provider") != provider:
        raise OAuthError("state ne correspond pas à ce fournisseur")
    if not cookie_nonce or not secrets.compare_digest(cookie_nonce, claims.get("nonce", "")):
        raise OAuthError("connexion commencée dans un autre navigateur")
    return claims


def authorize_url(provider: Provider, state: str) -> str:
    params = {
        "client_id": provider.client_id, "redirect_uri": provider.redirect_uri, "response_type": "code",
        "scope": provider.scope, "state": state,
    }
    if provider.name == "google":
        params["prompt"] = "select_account"
    return f"{provider.authorize_url}?{urlencode(params)}"


def _identity_from(provider: Provider, info: dict) -> OAuthIdentity:
    subject = str(info.get("sub") or info.get("id") or "")
    if not subject:
        raise OAuthError("identifiant absent de la réponse du fournisseur")
    email = (info.get("email") or "").strip().lower() or None
    verified = info.get("email_verified")
    if isinstance(verified, str):  # LinkedIn peut renvoyer "true"
        verified = verified.lower() == "true"
    name = info.get("name") or " ".join(p for p in (info.get("given_name"), info.get("family_name")) if p) or None
    return OAuthIdentity(provider.name, subject, email,
                         bool(email and provider.trusts_email_verification and verified is True), name)


def fetch_identity(provider: Provider, code: str) -> OAuthIdentity:
    """Échange le code contre un jeton du fournisseur, puis lit l'identité de la personne."""
    try:
        with httpx.Client(timeout=15) as http:
            token = http.post(provider.token_url, data={
                "grant_type": "authorization_code", "code": code, "redirect_uri": provider.redirect_uri,
                "client_id": provider.client_id, "client_secret": provider.client_secret,
            }, headers={"Accept": "application/json"})
            token.raise_for_status()
            access_token = token.json().get("access_token")
            if not access_token:
                raise OAuthError("jeton absent de la réponse du fournisseur")
            info = http.get(provider.userinfo_url, headers={"Authorization": f"Bearer {access_token}"})
            info.raise_for_status()
            return _identity_from(provider, info.json())
    except (httpx.HTTPError, ValueError) as exc:
        raise OAuthError(f"échange avec {provider.label} impossible") from exc
