"""SA-82 : connexion avec Google / Microsoft / Facebook / LinkedIn (fournisseurs simulés, aucun appel réseau)."""
import uuid
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import select

from app.api import routes_oauth
from app.core import oauth
from app.core.config import settings
from app.core.oauth import PROVIDERS, OAuthError, OAuthIdentity
from app.db.models import Conversation, User, UserIdentity, VisitorSession
from tests.conftest import login, register

API = "/api/v1"


@pytest.fixture()
def providers(monkeypatch):
    """Google et Facebook configurés, Microsoft et LinkedIn non."""
    for name in ("google", "facebook"):
        monkeypatch.setattr(settings, f"oauth_{name}_client_id", f"{name}-id")
        monkeypatch.setattr(settings, f"oauth_{name}_client_secret", f"{name}-secret")
    for name in ("microsoft", "linkedin"):
        monkeypatch.setattr(settings, f"oauth_{name}_client_id", "")
        monkeypatch.setattr(settings, f"oauth_{name}_client_secret", "")


@pytest.fixture()
def identity(monkeypatch):
    """Identité renvoyée par le faux fournisseur ; modifiable par chaque test."""
    current = {"value": OAuthIdentity("google", "g-123", "amira@gmail.com", True, "Amira Ben Salah")}
    monkeypatch.setattr(routes_oauth, "fetch_identity", lambda provider, code: current["value"])
    return current


def start(client, provider="google", session_id=None):
    params = {"session_id": session_id} if session_id else {}
    r = client.get(f"{API}/auth/oauth/{provider}/start", params=params, follow_redirects=False)
    assert r.status_code == 302, r.text
    return r


def full_login(client, provider="google", session_id=None, code="code-ok"):
    """Démarre la connexion puis simule le retour du fournisseur ; renvoie le fragment # du frontend."""
    redirect = urlparse(start(client, provider, session_id).headers["location"])
    state = parse_qs(redirect.query)["state"][0]
    r = client.get(f"{API}/auth/oauth/{provider}/callback", params={"code": code, "state": state},
                   follow_redirects=False)
    assert r.status_code == 302
    location = urlparse(r.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == f"{settings.frontend_url}/connexion/oauth"
    return {k: v[0] for k, v in parse_qs(location.fragment).items()}


def test_only_configured_providers_are_listed(client, providers):
    assert client.get(f"{API}/auth/oauth/providers").json() == [
        {"name": "google", "label": "Google"}, {"name": "facebook", "label": "Facebook"}]
    r = client.get(f"{API}/auth/oauth/linkedin/start", follow_redirects=False)
    assert r.status_code == 404 and r.json()["code"] == "PROVIDER_NOT_CONFIGURED"
    assert client.get(f"{API}/auth/oauth/twitter/start", follow_redirects=False).status_code == 404


def test_start_redirects_to_provider_with_signed_state(client, providers):
    r = start(client)
    url = urlparse(r.headers["location"])
    params = parse_qs(url.query)
    assert url.netloc == "accounts.google.com"
    assert params["client_id"] == ["google-id"] and params["response_type"] == ["code"]
    assert params["redirect_uri"] == [f"{settings.public_api_url}/api/v1/auth/oauth/google/callback"]
    assert "google-secret" not in r.headers["location"]  # le secret ne quitte jamais le backend
    assert "httponly" in r.headers["set-cookie"].lower()


def test_new_account_is_created_and_token_works(client, providers, identity):
    fragment = full_login(client)
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {fragment['token']}"}).json()
    assert me["email"] == "amira@gmail.com" and me["full_name"] == "Amira Ben Salah" and me["role"] == "candidate"
    # sans mot de passe : la connexion par mot de passe échoue proprement
    r = client.post(f"{API}/auth/login", data={"username": "amira@gmail.com", "password": "nimportequoi"})
    assert r.status_code == 401 and r.json()["code"] == "INVALID_CREDENTIALS"


def test_second_login_reuses_the_same_account(client, providers, identity, db):
    full_login(client)
    identity["value"] = OAuthIdentity("google", "g-123", "nouvel-email@gmail.com", True, "Amira")
    full_login(client)
    db.expire_all()
    assert db.scalar(select(User).where(User.email == "amira@gmail.com")) is not None
    assert len(db.scalars(select(UserIdentity)).all()) == 1
    assert db.scalar(select(User).where(User.email == "nouvel-email@gmail.com")) is None


def test_verified_email_links_existing_password_account(client, providers, identity):
    user = register(client, "amira@gmail.com")
    fragment = full_login(client)
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {fragment['token']}"}).json()
    assert me["id"] == user["id"]
    # le mot de passe fonctionne toujours
    assert client.post(f"{API}/auth/login", data={"username": "amira@gmail.com", "password": "motdepasse1"}) \
        .status_code == 200


def test_password_set_before_the_address_was_proven_is_removed(client, providers, identity, monkeypatch):
    """Un tiers inscrit d'avance avec l'adresse d'une autre personne ne garde pas l'accès à son compte (SA-84)."""
    from app.services import account_emails

    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(account_emails, "send_now", lambda *_: None)
    email = identity["value"].email
    register(client, email)
    intruder = login(client, email, "motdepasse1")
    assert "token" in full_login(client)
    assert client.get("/api/v1/auth/me", headers=intruder).status_code == 401
    assert client.post("/api/v1/auth/login", data={"username": email, "password": "motdepasse1"}).status_code == 401


def test_unverified_email_never_takes_over_an_account(client, providers, identity, db):
    register(client, "amira@gmail.com")
    identity["value"] = OAuthIdentity("facebook", "fb-9", "amira@gmail.com", False, "Fausse Amira")
    assert full_login(client, "facebook") == {"error": "EMAIL_ALREADY_USED"}
    db.expire_all()
    assert db.scalars(select(UserIdentity)).all() == []


def test_email_is_required(client, providers, identity):
    identity["value"] = OAuthIdentity("facebook", "fb-1", None, False, "Sans Email")
    assert full_login(client, "facebook") == {"error": "EMAIL_REQUIRED"}


def test_disabled_account_is_refused(client, providers, identity, db):
    full_login(client)
    db.expire_all()
    db.scalar(select(User).where(User.email == "amira@gmail.com")).is_active = False
    db.commit()
    assert full_login(client) == {"error": "ACCOUNT_DISABLED"}


def test_visitor_history_follows_the_account(client, providers, identity, session_id, db):
    client.post(f"{API}/chat/messages", json={"message": "Bonjour"}, headers={"X-Session-Id": session_id})
    fragment = full_login(client, session_id=session_id)
    conversations = client.get(f"{API}/chat/conversations",
                               headers={"Authorization": f"Bearer {fragment['token']}"}).json()
    assert [c["title"] for c in conversations] == ["Bonjour"]
    db.expire_all()
    assert db.get(VisitorSession, uuid.UUID(session_id)).user_id is not None
    assert len(db.scalars(select(Conversation)).all()) == 1


def test_cancel_and_forged_or_foreign_state_are_refused(client, providers, identity):
    r = client.get(f"{API}/auth/oauth/google/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert r.headers["location"].endswith("#error=OAUTH_DENIED")

    r = client.get(f"{API}/auth/oauth/google/callback", params={"code": "x", "state": "faux"}, follow_redirects=False)
    assert r.headers["location"].endswith("#error=OAUTH_STATE_INVALID")

    # state valide mais démarré dans un autre navigateur (pas de cookie de nonce) : CSRF refusé
    state = parse_qs(urlparse(start(client).headers["location"]).query)["state"][0]
    client.cookies.clear()
    r = client.get(f"{API}/auth/oauth/google/callback", params={"code": "x", "state": state}, follow_redirects=False)
    assert r.headers["location"].endswith("#error=OAUTH_STATE_INVALID")

    # state de Google rejoué sur Facebook
    state = parse_qs(urlparse(start(client).headers["location"]).query)["state"][0]
    r = client.get(f"{API}/auth/oauth/facebook/callback", params={"code": "x", "state": state},
                   follow_redirects=False)
    assert r.headers["location"].endswith("#error=OAUTH_STATE_INVALID")


def test_provider_failure_redirects_with_error(client, providers, monkeypatch):
    def boom(provider, code):
        raise OAuthError("réseau")
    monkeypatch.setattr(routes_oauth, "fetch_identity", boom)
    assert full_login(client) == {"error": "OAUTH_FAILED"}


# --- lecture des réponses des fournisseurs (format réel de leur userinfo) -----------------------------------
@pytest.mark.parametrize("provider, info, expected", [
    ("google", {"sub": "1", "email": "A@Gmail.com", "email_verified": True, "name": "A B"},
     ("1", "a@gmail.com", True, "A B")),
    ("linkedin", {"sub": "2", "email": "l@x.tn", "email_verified": "true", "given_name": "L", "family_name": "K"},
     ("2", "l@x.tn", True, "L K")),
    ("microsoft", {"sub": "3", "email": "m@outlook.com", "name": "M"}, ("3", "m@outlook.com", False, "M")),
    ("facebook", {"id": "4", "name": "F"}, ("4", None, False, "F")),
])
def test_identity_parsing(provider, info, expected):
    identity = oauth._identity_from(PROVIDERS[provider], info)
    assert (identity.subject, identity.email, identity.email_verified, identity.full_name) == expected


def test_fetch_identity_exchanges_code(monkeypatch, providers):
    def handler(request: httpx.Request):
        if request.url.host == "oauth2.googleapis.com":
            assert b"client_secret=google-secret" in request.content and b"code=abc" in request.content
            return httpx.Response(200, json={"access_token": "tok"})
        assert request.headers["authorization"] == "Bearer tok"
        return httpx.Response(200, json={"sub": "9", "email": "x@gmail.com", "email_verified": True})

    real_client = httpx.Client
    monkeypatch.setattr(oauth.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    assert oauth.fetch_identity(PROVIDERS["google"], "abc").subject == "9"

    monkeypatch.setattr(oauth.httpx, "Client", lambda **kw: real_client(
        transport=httpx.MockTransport(lambda r: httpx.Response(400, json={"error": "invalid_grant"})), **kw))
    with pytest.raises(OAuthError):
        oauth.fetch_identity(PROVIDERS["google"], "abc")
