"""Mot de passe oublié et adresse email confirmée (SA-84)."""
import re
import smtplib

import pytest
from jose import jwt
from sqlalchemy import select

from app.core.config import settings
from app.db.models import User
from app.db.models_workflow import Notification, NotificationStatus, NotificationType
from app.services import account_emails, mailer
from conftest import login, register

API = "/api/v1"
EMAIL = "candidat@exemple.tn"


@pytest.fixture()
def outbox(monkeypatch):
    messages = []

    class Server:
        def send_message(self, message):
            messages.append(message)

        def quit(self):
            pass

    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(settings, "smtp_from", "no-reply@exemple.tn")
    monkeypatch.setattr(mailer, "_connect", Server)
    return messages


def token_of(message):
    return re.search(r"#token=(\S+)", message.get_content()).group(1)


def forgot(client, email=EMAIL):
    return client.post(f"{API}/auth/password/forgot", json={"email": email})


def reset(client, token, password="nouveau-mot-2"):
    return client.post(f"{API}/auth/password/reset", json={"token": token, "password": password})


def try_login(client, password):
    return client.post(f"{API}/auth/login", data={"username": EMAIL, "password": password}).status_code


def test_reset_changes_the_password_once_and_logs_everyone_out(client, outbox):
    register(client, EMAIL)
    old_session = login(client, EMAIL, "motdepasse1")
    assert forgot(client, EMAIL.upper()).status_code == 202
    message = outbox[-1]
    assert message["To"] == EMAIL and f"{settings.frontend_url}/mot-de-passe/nouveau#token=" in message.get_content()
    token = token_of(message)
    assert reset(client, token).status_code == 204
    assert client.get(f"{API}/auth/me", headers=old_session).status_code == 401
    assert try_login(client, "motdepasse1") == 401 and try_login(client, "nouveau-mot-2") == 200
    again = reset(client, token, "encore-un-autre-3")
    assert again.status_code == 400 and again.json()["code"] == "LINK_INVALID"
    # le lien vient de la boîte du candidat : son adresse est confirmée
    assert client.get(f"{API}/auth/me", headers=login(client, EMAIL, "nouveau-mot-2")).json()["email_to_confirm"] is False


def test_forgot_does_not_reveal_who_has_an_account(client, outbox, db):
    register(client, EMAIL)
    outbox.clear()
    unknown, known = forgot(client, "inconnu@exemple.tn"), forgot(client)
    assert (unknown.status_code, unknown.json()) == (known.status_code, known.json())
    assert [m["To"] for m in outbox] == [EMAIL]
    db.scalar(select(User).where(User.email == EMAIL)).is_active = False
    db.commit()
    assert forgot(client).status_code == 202 and len(outbox) == 1


def test_mailbox_cannot_be_flooded(client, outbox):
    assert [forgot(client, "inconnu@exemple.tn").status_code for _ in range(4)] == [202, 202, 202, 429]
    assert "min" in forgot(client, "inconnu@exemple.tn").json()["detail"]
    assert forgot(client).status_code == 202


def test_a_link_only_serves_its_purpose(client, outbox):
    register(client, EMAIL)
    verify_token = token_of(outbox[-1])
    forgot(client)
    reset_token = token_of(outbox[-1])
    access = login(client, EMAIL, "motdepasse1")["Authorization"].split()[1]
    for wrong in (verify_token, access, "n-importe-quoi", reset_token[:-3] + "abc"):
        assert reset(client, wrong).status_code == 400
    assert client.post(f"{API}/auth/email/verify", json={"token": reset_token}).status_code == 400
    for not_a_session in (verify_token, reset_token):
        assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {not_a_session}"}).status_code == 401
    claims = jwt.get_unverified_claims(reset_token)
    expired = jwt.encode({**claims, "exp": 1}, settings.jwt_secret, settings.jwt_algorithm)
    assert reset(client, expired).status_code == 400
    assert reset(client, reset_token, "court").status_code == 422


def test_follow_up_emails_wait_for_a_confirmed_address(client, outbox, db):
    user_id = register(client, EMAIL)["id"]
    headers = login(client, EMAIL, "motdepasse1")
    user = db.scalar(select(User).where(User.email == EMAIL))
    assert str(user.id) == user_id
    row = Notification(user_id=user.id, type=NotificationType.confirmation, subject="Dossier reçu", body="Bonjour")
    db.add(row)
    db.commit()
    assert client.get(f"{API}/auth/me", headers=headers).json()["email_to_confirm"] is True
    assert mailer.send_pending(db) == (0, 0) and row.status == NotificationStatus.a_envoyer
    db.commit()  # la base de test n'a qu'une connexion : on rend la main à l'API
    # le lien de confirmation n'est visible que dans la boîte email, jamais dans « Mon espace »
    assert "token=" not in client.get(f"{API}/notifications", headers=headers).text
    token = token_of(outbox[-1])
    assert client.post(f"{API}/auth/email/verify", json={"token": token}).status_code == 204
    assert client.post(f"{API}/auth/email/verify", json={"token": token}).status_code == 204  # deuxième clic
    db.expire_all()
    assert mailer.send_pending(db) == (1, 0)
    db.commit()
    sent = len(outbox)
    assert client.post(f"{API}/auth/email/send-link", headers=headers).status_code == 202 and len(outbox) == sent


def test_without_smtp_the_user_is_told_and_nothing_is_asked(client, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    register(client, EMAIL)
    headers = login(client, EMAIL, "motdepasse1")
    assert client.get(f"{API}/auth/me", headers=headers).json()["email_to_confirm"] is False
    for response in (forgot(client), client.post(f"{API}/auth/email/send-link", headers=headers)):
        assert response.status_code == 503 and response.json()["code"] == "EMAIL_DISABLED"


def test_mail_outage_does_not_block_the_registration_nor_leak_the_link(client, outbox, monkeypatch, caplog):
    def down():
        raise smtplib.SMTPConnectError(421, "panne")

    monkeypatch.setattr(mailer, "_connect", down)
    register(client, EMAIL)
    assert "SMTPConnectError" in caplog.text and EMAIL not in caplog.text and "token=" not in caplog.text


def test_asking_for_a_confirmation_link_needs_login(client, outbox):
    assert client.post(f"{API}/auth/email/send-link").status_code == 401
    assert account_emails.LIFETIME[account_emails.RESET].total_seconds() == 1800
