"""Suivi et relances (P6, docs/acteurs-processus.md), lancés par le planificateur.

Un dossier bloqué sur une étape du candidat reçoit : relance n°1 après REMINDER_AFTER_DAYS sans activité, relance n°2
après NEXT_STEP_DAYS, puis il est attribué à un conseiller humain après NEXT_STEP_DAYS, puis fermé après
CLOSE_AFTER_DAYS. Toute action du candidat remet le compteur à zéro. Relancer la tâche n'envoie rien en double.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import User, UserRole
from app.db.models_workflow import (
    Application, ApplicationStatus as A, Appointment, AppointmentStatus, Notification, NotificationType, StatusHistory,
)
from app.domain.messages import (
    WAITING_FOR_CANDIDATE, appointment_reminder, escalation_message, format_appointment, reminder_message,
)
from app.domain.workflow import FINAL_APPLICATION_STATUSES, SYSTEME, change_status

REMINDER_AFTER_DAYS = 3
NEXT_STEP_DAYS = 4
CLOSE_AFTER_DAYS = 30
APPOINTMENT_REMINDER_HOURS = 24
ESCALATED = 3  # valeur de reminder_count après les deux relances et l'attribution à un conseiller
ADVISOR_BY_INSTITUTION = {"IIT": UserRole.academic_iit, "ISB": UserRole.academic_isb}


@dataclass
class FollowUpReport:
    reminders: int = 0
    escalated: int = 0
    closed: int = 0
    appointment_reminders: int = 0

    def __str__(self) -> str:
        return (f"Suivi : {self.reminders} relance(s), {self.escalated} dossier(s) confié(s) à un conseiller, "
                f"{self.closed} fermé(s), {self.appointment_reminders} rappel(s) de rendez-vous")


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _waiting_since(db: Session, application: Application) -> datetime:
    """Dernière activité du candidat, ou entrée dans l'étape si elle est plus récente : un complément demandé
    aujourd'hui n'est pas relancé aujourd'hui, même si le candidat n'a rien fait depuis un mois."""
    entered = db.scalar(select(func.max(StatusHistory.changed_at)).where(
        StatusHistory.entity_type == "application", StatusHistory.entity_id == str(application.id)))
    dates = [_aware(application.last_candidate_activity_at)] + ([_aware(entered)] if entered else [])
    return max(dates)


def _last_step(db: Session, application: Application) -> datetime:
    """Date de la dernière relance ou de l'attribution à un conseiller."""
    last = db.scalar(select(func.max(Notification.scheduled_for)).where(
        Notification.application_id == application.id,
        Notification.type.in_((NotificationType.relance, NotificationType.escalade))))
    return _aware(last) if last else _aware(application.last_candidate_activity_at)


def _advisor(db: Session, application: Application) -> User | None:
    """Responsable de l'établissement qui suit le moins de dossiers ; à défaut, un administrateur."""
    code = application.program.institution.code if application.program else None
    for role in (ADVISOR_BY_INSTITUTION.get(code), UserRole.admin):
        if role is None:
            continue
        load = (select(func.count()).select_from(Application)
                .where(Application.assigned_advisor_id == User.id, Application.status.not_in(FINAL_APPLICATION_STATUSES))
                .correlate(User).scalar_subquery())
        user = db.scalar(select(User).where(User.role == role, User.is_active.is_(True))
                         .order_by(load, User.created_at).limit(1))
        if user:
            return user
    return None


def _has_newer_application(db: Session, application: Application) -> bool:
    """Un vieux brouillon n'est pas relancé si le candidat a un autre dossier déjà envoyé."""
    return db.scalar(select(Application.id).where(
        Application.candidate_id == application.candidate_id, Application.id != application.id,
        Application.status.not_in({A.brouillon, *FINAL_APPLICATION_STATUSES})).limit(1)) is not None


def _follow(db: Session, application: Application, now: datetime, report: FollowUpReport) -> None:
    candidate = application.candidate
    if not candidate.is_active or (application.status == A.brouillon and _has_newer_application(db, application)):
        return
    about = {"reference": application.reference,
             "program": application.program.name if application.program else None}
    count = application.reminder_count
    since = _waiting_since(db, application) if count == 0 else _last_step(db, application)
    wait = {0: REMINDER_AFTER_DAYS, 1: NEXT_STEP_DAYS, 2: NEXT_STEP_DAYS}.get(count, CLOSE_AFTER_DAYS)
    if now - since < timedelta(days=wait):
        return
    if count < 2:
        subject, body = reminder_message(application.status, count + 1, name=candidate.full_name, **about)
        db.add(Notification(user_id=candidate.id, application_id=application.id, type=NotificationType.relance,
                            subject=subject, body=body, scheduled_for=now))
        application.reminder_count = count + 1
        report.reminders += 1
    elif count < ESCALATED:
        advisor = _advisor(db, application)
        if advisor is None:
            return
        subject, body = escalation_message(application.status, reference=application.reference, name=advisor.full_name,
                                           candidate=candidate.full_name)
        db.add(Notification(user_id=advisor.id, application_id=application.id, type=NotificationType.escalade,
                            subject=subject, body=body, scheduled_for=now))
        application.assigned_advisor_id = advisor.id
        application.reminder_count = ESCALATED
        report.escalated += 1
    else:
        change_status(db, application, A.abandonnee, SYSTEME,
                      comment=f"Aucune activité du candidat {CLOSE_AFTER_DAYS} jours après l'attribution à un conseiller")
        report.closed += 1


def _remind_appointments(db: Session, now: datetime, report: FollowUpReport) -> None:
    upcoming = db.scalars(select(Appointment).where(
        Appointment.status.in_((AppointmentStatus.en_attente, AppointmentStatus.confirme, AppointmentStatus.reporte)),
        Appointment.starts_at > now,
        Appointment.starts_at <= now + timedelta(hours=APPOINTMENT_REMINDER_HOURS))).all()
    for appointment in upcoming:
        # déjà rappelé, ou réservé il y a moins d'un jour : la confirmation vient de donner la date
        reminded = db.scalar(select(Notification.id).where(
            Notification.application_id == appointment.application_id,
            Notification.type == NotificationType.rappel_rdv,
            Notification.scheduled_for >= appointment.starts_at - timedelta(hours=APPOINTMENT_REMINDER_HOURS)).limit(1))
        if reminded or now - _aware(appointment.created_at) < timedelta(hours=APPOINTMENT_REMINDER_HOURS):
            continue
        application = appointment.application
        subject, body = appointment_reminder(reference=application.reference, name=application.candidate.full_name,
                                             appointment=format_appointment(appointment.starts_at, appointment.location))
        db.add(Notification(user_id=application.candidate_id, application_id=application.id,
                            type=NotificationType.rappel_rdv, subject=subject, body=body, scheduled_for=now))
        report.appointment_reminders += 1


def run_follow_up(db: Session, *, now: datetime | None = None, dry_run: bool = False) -> FollowUpReport:
    now = now or datetime.now(timezone.utc)
    report = FollowUpReport()
    ids = db.scalars(select(Application.id).where(Application.status.in_(WAITING_FOR_CANDIDATE))
                     .order_by(Application.created_at)).all()
    for application_id in ids:
        # verrou : une action du candidat au même moment n'est pas écrasée ; un dossier occupé attend le tour suivant
        application = db.scalar(select(Application).where(
            Application.id == application_id, Application.status.in_(WAITING_FOR_CANDIDATE),
        ).with_for_update(skip_locked=True))
        if application is not None:
            _follow(db, application, now, report)
        if not dry_run:
            db.commit()
    _remind_appointments(db, now, report)
    if dry_run:
        db.rollback()
    else:
        db.commit()
    return report
