"""Suivi du candidat (P6) : messages à chaque étape, relances, conseiller, fermeture, emails, notifications."""
import smtplib
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.api.routes_applications import APPLICATION_CONSENT_VERSION
from app.core.config import settings
from app.db.models import User, UserRole
from app.db.models_workflow import (
    Application, ApplicationStatus as A, Appointment, AppointmentStatus, AvailabilitySlot, Notification,
    NotificationStatus, NotificationType as N,
)
from app.domain.workflow import CANDIDAT, RESP_ENTRETIEN, RESPONSABLE, change_status
from app.services import mailer
from app.services.appointments import book_appointment
from app.services.follow_up import run_follow_up
from conftest import ADMIN, login, register

API = "/api/v1"
NOW = datetime.now(timezone.utc)


def sent_to(db, user_id):
    return db.scalars(select(Notification).where(Notification.user_id == user_id).order_by(Notification.id)).all()


def submit(db, application):
    application.consent_given_at = NOW
    change_status(db, application, A.soumise, CANDIDAT)


# ---------------------------------------------------------------- messages à chaque étape
def test_each_step_tells_the_candidate_what_to_do(db, application, candidate):
    submit(db, application)
    change_status(db, application, A.en_traitement, RESPONSABLE)  # étape interne : aucun message
    change_status(db, application, A.complement_demande, RESPONSABLE, comment="Ajoutez votre relevé du bac.")
    db.flush()
    received, complement = sent_to(db, candidate.id)
    assert received.type == N.confirmation and "bien reçu" in received.subject
    assert application.reference in received.subject and candidate.full_name in received.body
    assert complement.type == N.complement and "Ajoutez votre relevé du bac." in complement.body
    assert f"{settings.frontend_url}/preinscription" in complement.body
    assert not any(n.generated_by_ai for n in (received, complement))


@pytest.mark.parametrize("decision", [A.acceptee, A.refusee])
def test_the_decision_itself_is_never_written_in_the_email(db, application, candidate, decision):
    application.status = A.entretien_planifie
    change_status(db, application, decision, RESP_ENTRETIEN, comment="Niveau insuffisant en maths")
    db.flush()
    (message,) = sent_to(db, candidate.id)
    text = (message.subject + message.body).lower()
    assert message.type == N.decision and "une décision a été prise" in text
    assert not any(word in text for word in ("accept", "refus", "insuffisant"))


def interviewer_slot(db, start):
    interviewer = User(email="entretien@test.tn", full_name="Responsable Test", role=UserRole.interviewer)
    db.add(interviewer)
    db.flush()
    slot = AvailabilitySlot(interviewer_id=interviewer.id, starts_at=start, ends_at=start + timedelta(minutes=30),
                            location="Salle B2", is_booked=False)
    db.add(slot)
    db.flush()
    return slot


def test_appointment_message_gives_the_date_in_tunis_time(db, application, candidate):
    start = (NOW + timedelta(days=5)).replace(hour=9, minute=30, second=0, microsecond=0)
    slot = interviewer_slot(db, start)
    application.status = A.prete_entretien
    db.flush()
    book_appointment(db, candidate_id=candidate.id, application_id=application.id, slot_id=slot.id)
    db.flush()
    body = sent_to(db, candidate.id)[-1].body
    assert f"{start:%d/%m/%Y} à 10:30 (heure de Tunis), Salle B2" in body


# ---------------------------------------------------------------- relances
def inactive(application, days):
    application.last_candidate_activity_at = NOW - timedelta(days=days)


def test_full_cycle_reminders_then_advisor_then_closed(db, application, candidate):
    advisor = User(email="iit@test.tn", full_name="Conseiller IIT", role=UserRole.academic_iit)
    db.add(advisor)
    inactive(application, 0)
    db.commit()

    def day(n):
        report = run_follow_up(db, now=NOW + timedelta(days=n))
        return report.reminders, report.escalated, report.closed

    assert day(2) == (0, 0, 0)
    assert day(3) == (1, 0, 0) and day(3) == (0, 0, 0)  # relancer la tâche n'envoie rien en double
    assert day(6) == (0, 0, 0)
    assert day(7) == (1, 0, 0)
    assert day(11) == (0, 1, 0) and application.assigned_advisor_id == advisor.id
    assert day(40) == (0, 0, 0)
    assert day(41) == (0, 0, 1) and application.status == A.abandonnee
    assert day(90) == (0, 0, 0)

    first, second, closed = sent_to(db, candidate.id)
    assert first.type == second.type == N.relance and first.body != second.body
    assert "dossier fermé" in closed.subject
    (escalation,) = sent_to(db, advisor.id)
    assert escalation.type == N.escalade and candidate.full_name in escalation.body


def test_candidate_activity_restarts_the_count(client, db):
    register(client, "actif@test.tn")
    headers = login(client, "actif@test.tn", "motdepasse1")
    reference = client.post(f"{API}/applications", json={"program_code": "IIT-LIC-INFO"}, headers=headers).json()["reference"]
    application = db.scalar(select(Application).where(Application.reference == reference))
    inactive(application, 10)
    db.commit()
    assert run_follow_up(db).reminders == 1 and application.reminder_count == 1
    r = client.patch(f"{API}/applications/{reference}/draft", headers=headers, json={
        "consent_for_draft": True, "consent_text_version": APPLICATION_CONSENT_VERSION, "academic": {}})
    assert r.status_code == 200, r.text
    db.expire_all()
    assert application.reminder_count == 0
    assert run_follow_up(db, now=NOW + timedelta(days=2)).reminders == 0


def test_a_step_opened_today_is_not_reminded_today(db, application):
    submit(db, application)
    change_status(db, application, A.en_traitement, RESPONSABLE)
    change_status(db, application, A.complement_demande, RESPONSABLE, comment="Pièce illisible")
    inactive(application, 30)  # le candidat attendait la réponse du responsable
    db.commit()
    assert run_follow_up(db).reminders == 0
    assert run_follow_up(db, now=NOW + timedelta(days=4)).reminders == 1


@pytest.mark.parametrize("status", [A.soumise, A.en_traitement, A.entretien_planifie, A.acceptee, A.refusee])
def test_no_reminder_when_the_candidate_has_nothing_to_do(db, application, status):
    application.status = status
    inactive(application, 60)
    db.commit()
    assert run_follow_up(db).reminders == 0


def test_old_draft_is_ignored_when_another_application_is_in_progress(db, application, candidate):
    db.add(Application(reference="PRE-2026-000002", candidate_id=candidate.id, program_id=application.program_id,
                       status=A.soumise))
    inactive(application, 30)
    db.commit()
    assert run_follow_up(db).reminders == 0


def test_without_academic_advisor_an_admin_is_chosen(db, application):
    inactive(application, 30)
    application.reminder_count = 2
    db.commit()
    assert run_follow_up(db).escalated == 1
    assert db.get(User, application.assigned_advisor_id).role == UserRole.admin


def test_dry_run_changes_nothing(db, application, candidate):
    inactive(application, 30)
    db.commit()
    assert run_follow_up(db, dry_run=True).reminders == 1
    assert application.reminder_count == 0 and sent_to(db, candidate.id) == []


def test_appointment_is_reminded_once_the_day_before(db, application, candidate):
    start = NOW + timedelta(hours=20)
    slot = interviewer_slot(db, start)
    application.status = A.entretien_planifie
    appointment = Appointment(application_id=application.id, slot_id=slot.id, interviewer_id=slot.interviewer_id,
                              starts_at=start, ends_at=slot.ends_at, location=slot.location,
                              status=AppointmentStatus.confirme, created_at=NOW - timedelta(hours=2))
    db.add(appointment)
    db.commit()
    assert run_follow_up(db).appointment_reminders == 0  # réservé il y a deux heures : déjà prévenu
    appointment.created_at = NOW - timedelta(days=5)
    db.commit()
    assert run_follow_up(db).appointment_reminders == 1
    assert run_follow_up(db).appointment_reminders == 0
    assert "Salle B2" in sent_to(db, candidate.id)[0].body


# ---------------------------------------------------------------- emails
class FakeServer:
    def __init__(self, error=None):
        self.error, self.messages = error, []

    def send_message(self, message):
        if self.error:
            raise self.error
        self.messages.append(message)

    def quit(self):
        pass


def add_notification(db, user, **values):
    row = Notification(user_id=user.id, type=N.confirmation, subject="Dossier reçu", body="Bonjour à vous", **values)
    db.add(row)
    db.commit()
    return row


@pytest.fixture()
def smtp(monkeypatch, db, candidate):
    candidate.email_verified_at = NOW  # seules les adresses confirmées reçoivent des emails (SA-84)
    db.commit()
    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(settings, "smtp_from", "SmartCampus <no-reply@test.tn>")
    server = FakeServer()
    monkeypatch.setattr(mailer, "_connect", lambda: server)
    return server


def test_nothing_is_sent_without_smtp(db, candidate, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(mailer, "_connect", lambda: pytest.fail("aucune connexion attendue"))
    row = add_notification(db, candidate)
    assert mailer.send_pending(db) == (0, 0) and row.status == NotificationStatus.a_envoyer


def test_each_email_is_sent_once(db, candidate, smtp):
    row = add_notification(db, candidate)
    add_notification(db, candidate, scheduled_for=NOW + timedelta(days=1))  # pas encore
    assert mailer.send_pending(db) == (1, 0) and mailer.send_pending(db) == (0, 0)
    assert row.status == NotificationStatus.envoyee and row.sent_at is not None
    (message,) = smtp.messages
    assert message["To"] == candidate.email and message["From"] == "SmartCampus <no-reply@test.tn>"
    assert "Bonjour à vous" in message.get_content()


def test_refused_address_is_marked_failed_and_outage_is_retried(db, candidate, smtp, monkeypatch):
    row = add_notification(db, candidate)
    smtp.error = smtplib.SMTPServerDisconnected()
    assert mailer.send_pending(db) == (0, 0)
    assert row.status == NotificationStatus.a_envoyer  # panne : nouvel essai plus tard
    smtp.error = smtplib.SMTPRecipientsRefused({})
    assert mailer.send_pending(db) == (0, 1) and row.status == NotificationStatus.echec


def test_old_news_and_disabled_accounts_are_not_emailed(db, candidate, smtp):
    old = add_notification(db, candidate, scheduled_for=NOW - timedelta(days=10))
    assert mailer.send_pending(db) == (0, 1) and old.status == NotificationStatus.echec
    candidate.is_active = False
    add_notification(db, candidate)
    assert mailer.send_pending(db) == (0, 1) and smtp.messages == []


# ---------------------------------------------------------------- « Mon espace »
def test_everyone_reads_only_their_own_notifications(client, db):
    for name in ("un", "deux"):
        register(client, f"{name}@test.tn")
    users = {u.email: u for u in db.scalars(select(User))}
    add_notification(db, users["un@test.tn"])
    add_notification(db, users["un@test.tn"], scheduled_for=datetime.now(timezone.utc) + timedelta(days=1))
    one, two = (login(client, f"{n}@test.tn", "motdepasse1") for n in ("un", "deux"))
    (item,) = client.get(f"{API}/notifications", headers=one).json()
    assert item["subject"] == "Dossier reçu" and item["read_at"] is None
    assert client.get(f"{API}/notifications", headers=two).json() == []
    client.post(f"{API}/notifications/read", headers=two)
    assert client.get(f"{API}/notifications", headers=one).json()[0]["read_at"] is None
    assert client.post(f"{API}/notifications/read", headers=one).status_code == 204
    assert client.get(f"{API}/notifications", headers=one).json()[0]["read_at"] is not None
    assert client.get(f"{API}/notifications").status_code == 401
    assert client.get(f"{API}/notifications", headers=login(client, *ADMIN)).json() == []
