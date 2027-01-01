"""Envoi des notifications par email (SMTP). Sans SMTP_HOST, rien ne part : elles restent lisibles dans « Mon espace ».

Le backend écrit seulement la notification en base ; c'est le planificateur qui envoie, pour qu'une panne du serveur
d'email ne bloque jamais une préinscription.
"""
import logging
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import User
from app.db.models_workflow import Notification, NotificationStatus

log = logging.getLogger("smartcampus.mail")
MAX_AGE = timedelta(days=2)  # email activé plus tard ou longue panne : on n'envoie pas de vieilles nouvelles


def email_enabled() -> bool:
    return bool(settings.smtp_host)


def _connect() -> smtplib.SMTP:
    context = ssl.create_default_context()
    if settings.smtp_security == "ssl":
        server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=30, context=context)
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30)
        if settings.smtp_security == "starttls":
            server.starttls(context=context)
    if settings.smtp_user:
        server.login(settings.smtp_user, settings.smtp_password)
    return server


def _message(notification: Notification, email: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = settings.smtp_from or settings.smtp_user
    message["To"] = email
    message["Subject"] = notification.subject
    message["Auto-Submitted"] = "auto-generated"  # évite les réponses automatiques d'absence
    message.set_content(notification.body)
    return message


def send_pending(db: Session, *, now: datetime | None = None, limit: int = 50) -> tuple[int, int]:
    """Envoie les notifications en attente ; renvoie (envoyées, en échec)."""
    if not email_enabled():
        return 0, 0
    now = now or datetime.now(timezone.utc)
    query = (select(Notification).where(Notification.status == NotificationStatus.a_envoyer,
                                        Notification.channel == "email", Notification.scheduled_for <= now)
             .order_by(Notification.id).limit(1).with_for_update(skip_locked=True))
    sent = failed = 0
    server = None
    try:
        while sent + failed < limit and (notification := db.scalar(query)) is not None:
            scheduled = notification.scheduled_for
            scheduled = scheduled if scheduled.tzinfo else scheduled.replace(tzinfo=timezone.utc)
            user = db.get(User, notification.user_id)
            if now - scheduled > MAX_AGE or not user.is_active:
                notification.status = NotificationStatus.echec
                failed += 1
            else:
                server = server or _connect()
                try:
                    server.send_message(_message(notification, user.email))
                    notification.status, notification.sent_at = NotificationStatus.envoyee, now
                    sent += 1
                except (smtplib.SMTPRecipientsRefused, smtplib.SMTPDataError, ValueError) as exc:
                    # adresse ou message refusé : inutile de réessayer
                    log.warning("notification %s refusée (%s)", notification.id, type(exc).__name__)
                    notification.status = NotificationStatus.echec
                    failed += 1
            db.commit()  # après chaque email : un arrêt en cours de route n'envoie rien deux fois
    except (OSError, smtplib.SMTPException) as exc:
        db.rollback()  # serveur injoignable : la notification reste « à envoyer », nouvel essai au prochain passage
        log.error("serveur d'email indisponible (%s)", type(exc).__name__)
    finally:
        if server is not None:
            try:
                server.quit()
            except (OSError, smtplib.SMTPException):
                pass
    return sent, failed
