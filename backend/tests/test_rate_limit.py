"""Limitation de débit du chat (appel LLM) et de la connexion (essais de mots de passe)."""
from app.core.config import settings
from app.core.rate_limit import SlidingWindowLimiter

API = "/api/v1"


def test_sliding_window_counts_only_the_last_minute():
    limiter = SlidingWindowLimiter()
    assert limiter.hit("k", 2, now=0.0) is None
    assert limiter.hit("k", 2, now=10.0) is None
    assert limiter.hit("k", 2, now=20.0) == 40.0  # la 1re requête sort de la fenêtre à t = 60
    assert limiter.hit("k", 2, now=60.5) is None
    assert limiter.hit("autre", 2, now=20.0) is None  # clés indépendantes
    assert limiter.hit("k", 0, now=61.0) is None  # 0 = désactivé


def test_chat_returns_429_with_retry_after(client, session_id, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_chat_per_minute", 2)
    headers = {"X-Session-Id": session_id}
    for _ in range(2):
        assert client.post(f"{API}/chat/messages", json={"message": "salut"}, headers=headers).status_code == 200
    r = client.post(f"{API}/chat/messages", json={"message": "salut"}, headers=headers)
    assert r.status_code == 429
    assert r.json()["code"] == "RATE_LIMITED" and int(r.headers["Retry-After"]) >= 1


def test_new_visitor_sessions_do_not_bypass_the_ip_ceiling(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_chat_per_minute", 1)  # plafond IP anonyme = 3
    codes = []
    for _ in range(4):
        sid = client.post(f"{API}/sessions").json()["session_id"]
        codes.append(client.post(f"{API}/chat/messages", json={"message": "salut"},
                                 headers={"X-Session-Id": sid}).status_code)
    assert codes == [200, 200, 200, 429]


def test_login_attempts_are_limited_per_email(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_login_per_minute", 3)
    form = {"username": "admin@smartcampus.local", "password": "mauvais"}
    assert [client.post(f"{API}/auth/login", data=form).status_code for _ in range(4)] == [401, 401, 401, 429]
    # un autre compte depuis la même adresse n'est pas bloqué
    other = {"username": "autre@smartcampus.local", "password": "mauvais"}
    assert client.post(f"{API}/auth/login", data=other).status_code == 401


def test_a_successful_login_resets_the_counter(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_login_per_minute", 2)
    good = {"username": "admin@smartcampus.local", "password": "Admin123!"}
    bad = {**good, "password": "mauvais"}
    for _ in range(3):  # une faute de frappe puis la bonne saisie : jamais bloqué
        assert client.post(f"{API}/auth/login", data=bad).status_code == 401
        assert client.post(f"{API}/auth/login", data=good).status_code == 200
    assert [client.post(f"{API}/auth/login", data=bad).status_code for _ in range(2)] == [401, 401]
    # bloqué même avec le bon mot de passe, et quelle que soit la casse de l'email
    assert client.post(f"{API}/auth/login", data={**good, "username": "ADMIN@smartcampus.local"}).status_code == 429
