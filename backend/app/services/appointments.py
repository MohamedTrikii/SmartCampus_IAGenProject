from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models_workflow import (
    Application,
    ApplicationStatus,
    Appointment,
    AppointmentStatus,
    AvailabilitySlot,
    Notification,
    NotificationType,
)
from app.db.models import User, UserRole
from app.domain.messages import appointment_moved, format_appointment, interviewer_notice
from app.domain.workflow import CANDIDAT, TransitionError, change_status, record_candidate_activity


SLOTS_MAX_LIMIT = 200
INTERVIEWER_ROLES = (UserRole.interviewer, UserRole.admin)  # qui peut tenir un entretien
SLOT_MAX_DURATION = timedelta(hours=8)  # garde-fou de saisie (une fin le mois suivant), pas une règle officielle


ACTIVE_STATUSES = (AppointmentStatus.en_attente, AppointmentStatus.confirme, AppointmentStatus.reporte)


class AppointmentRejected(ValueError):
    """Report ou annulation refusés : `code` et `status_code` sont repris tels quels par la route."""

    def __init__(self, message: str, code: str = "APPOINTMENT_CHANGE_REJECTED", status_code: int = 409):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class SlotRejected(ValueError):
    """Créneau refusé : `code` et `status_code` sont repris tels quels par la route."""

    def __init__(self, message: str, code: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def create_slot(
    db: Session,
    *,
    interviewer_id: UUID,
    starts_at: datetime,
    ends_at: datetime,
    location: str | None = None,
    now: datetime | None = None,
) -> AvailabilitySlot:
    """Ajoute un créneau libre pour un responsable d'entretien ; l'appelant valide la transaction.

    Les dates doivent porter un fuseau : elles sont ramenées en UTC avant d'être comparées et stockées.
    """
    if starts_at.tzinfo is None or ends_at.tzinfo is None:
        raise SlotRejected("Les dates doivent indiquer leur fuseau horaire.", "SLOT_INVALID")
    starts_at = starts_at.astimezone(timezone.utc)
    ends_at = ends_at.astimezone(timezone.utc)
    now = now or datetime.now(timezone.utc)

    if ends_at <= starts_at:
        raise SlotRejected("La fin du créneau doit être après son début.", "SLOT_INVALID")
    if ends_at - starts_at > SLOT_MAX_DURATION:
        raise SlotRejected("Un créneau ne peut pas dépasser 8 heures.", "SLOT_INVALID")
    if starts_at <= now:
        raise SlotRejected("Ce créneau est déjà passé.", "SLOT_IN_PAST")

    # verrou sur le responsable : deux créations simultanées ne peuvent pas se chevaucher
    interviewer = db.scalar(select(User).where(User.id == interviewer_id).with_for_update())
    if interviewer is None or interviewer.role not in INTERVIEWER_ROLES or not interviewer.is_active:
        raise SlotRejected("Responsable d'entretien introuvable.", "INTERVIEWER_NOT_FOUND", 404)

    overlapping = db.scalar(
        select(AvailabilitySlot.id)
        .where(
            AvailabilitySlot.interviewer_id == interviewer_id,
            AvailabilitySlot.starts_at < ends_at,
            AvailabilitySlot.ends_at > starts_at,
        )
        .limit(1)
    )
    if overlapping is not None:
        raise SlotRejected(
            f"Ce créneau chevauche le créneau n°{overlapping} du même responsable.",
            "SLOT_OVERLAP",
            409,
        )

    location = (location or "").strip() or None
    slot = AvailabilitySlot(
        interviewer_id=interviewer_id,
        starts_at=starts_at,
        ends_at=ends_at,
        location=location,
        is_booked=False,
    )
    db.add(slot)
    db.flush()
    return slot


def list_available_slots(
    db: Session,
    *,
    limit: int = 50,
    now: datetime | None = None,
) -> list[AvailabilitySlot]:
    """Créneaux encore libres et à venir, du plus proche au plus lointain."""
    now = now or datetime.now(timezone.utc)
    limit = max(1, min(limit, SLOTS_MAX_LIMIT))
    return list(
        db.scalars(
            select(AvailabilitySlot)
            .where(
                AvailabilitySlot.is_booked.is_(False),
                AvailabilitySlot.starts_at > now,
            )
            .order_by(AvailabilitySlot.starts_at, AvailabilitySlot.id)
            .limit(limit)
        )
    )


def list_candidate_appointments(db: Session, *, candidate_id: UUID) -> list[Appointment]:
    """Rendez-vous de tous les dossiers du candidat, dans l'ordre chronologique."""
    return list(
        db.scalars(
            select(Appointment)
            .join(Application, Appointment.application_id == Application.id)
            .where(Application.candidate_id == candidate_id)
            .order_by(Appointment.starts_at, Appointment.created_at)
        )
    )


def book_appointment(
    db: Session,
    *,
    candidate_id: UUID,
    application_id: UUID,
    slot_id: int,
) -> Appointment:
    """Réserve un créneau et laisse l'appelant valider la transaction."""
    application = db.scalar(
        select(Application)
        .where(
            Application.id == application_id,
            Application.candidate_id == candidate_id,
        )
        .with_for_update()
    )
    if application is None:
        raise ValueError("Dossier de candidature introuvable.")

    existing_appointment = db.scalar(
        select(Appointment.id)
        .where(
            Appointment.application_id == application.id,
            Appointment.status.in_(ACTIVE_STATUSES),
        )
        .limit(1)
    )
    if existing_appointment is not None:
        raise ValueError("Ce dossier a déjà un rendez-vous actif.")

    if application.status != ApplicationStatus.prete_entretien:
        raise ValueError("Le dossier doit être prêt pour un entretien.")

    slot = db.scalar(
        select(AvailabilitySlot)
        .where(AvailabilitySlot.id == slot_id)
        .with_for_update()
    )
    if slot is None:
        raise ValueError("Créneau introuvable.")

    if slot.is_booked:
        raise ValueError("Ce créneau est déjà réservé.")

    starts_at = slot.starts_at
    if starts_at.tzinfo is None:
        starts_at = starts_at.replace(tzinfo=timezone.utc)
    if starts_at <= datetime.now(timezone.utc):
        raise ValueError("Ce créneau est déjà passé.")

    appointment = Appointment(
        application_id=application.id,
        slot_id=slot.id,
        interviewer_id=slot.interviewer_id,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        location=slot.location,
        status=AppointmentStatus.en_attente,
    )
    slot.is_booked = True
    db.add(appointment)
    db.flush()  # la date du rendez-vous figure dans le message envoyé au candidat
    change_status(
        db,
        application,
        ApplicationStatus.entretien_planifie,
        CANDIDAT,
        user_id=candidate_id,
    )
    db.flush()
    return appointment


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _changeable(db: Session, candidate_id: UUID, appointment_id: UUID) -> tuple[Application, Appointment]:
    """Rendez-vous que ce candidat peut encore changer. Le dossier est verrouillé d'abord, comme à la réservation."""
    application = db.scalar(
        select(Application)
        .where(
            Application.id == select(Appointment.application_id).where(Appointment.id == appointment_id).scalar_subquery(),
            Application.candidate_id == candidate_id,
        )
        .with_for_update()
    )
    if application is None:
        raise AppointmentRejected("Rendez-vous introuvable.", "APPOINTMENT_NOT_FOUND", 404)
    # relu après le verrou : une autre demande a pu le changer entre-temps
    appointment = db.get(Appointment, appointment_id, populate_existing=True)
    if appointment.status not in ACTIVE_STATUSES or application.status != ApplicationStatus.entretien_planifie:
        raise AppointmentRejected("Ce rendez-vous ne peut plus être modifié.")
    if _aware(appointment.starts_at) <= datetime.now(timezone.utc):
        raise AppointmentRejected("Ce rendez-vous a déjà commencé ou est passé.")
    return application, appointment


def _tell_interviewers(db: Session, application: Application, people: set[UUID], before: str, after: str | None,
                       reason: str | None = None) -> None:
    for user in db.scalars(select(User).where(User.id.in_(people))):
        subject, body = interviewer_notice(reference=application.reference, name=user.full_name,
                                           candidate=application.candidate.full_name, before=before, after=after,
                                           reason=reason)
        db.add(Notification(user_id=user.id, application_id=application.id, type=NotificationType.confirmation,
                            subject=subject, body=body))


def reschedule_appointment(db: Session, *, candidate_id: UUID, appointment_id: UUID, slot_id: int) -> Appointment:
    """Déplace le rendez-vous sur un autre créneau libre (2 fois au maximum) ; l'appelant valide la transaction."""
    application, appointment = _changeable(db, candidate_id, appointment_id)
    if slot_id == appointment.slot_id:
        raise AppointmentRejected("Choisissez un autre créneau que le rendez-vous actuel.")
    # verrous toujours pris dans le même ordre : deux candidats qui échangent leurs créneaux ne se bloquent pas
    slots = {slot.id: slot for slot in db.scalars(
        select(AvailabilitySlot).where(AvailabilitySlot.id.in_((slot_id, appointment.slot_id)))
        .order_by(AvailabilitySlot.id).with_for_update().execution_options(populate_existing=True))}
    new = slots.get(slot_id)
    if new is None or new.is_booked or _aware(new.starts_at) <= datetime.now(timezone.utc):
        raise AppointmentRejected("Ce créneau n'est plus libre : choisissez-en un autre.", "SLOT_UNAVAILABLE")
    try:
        change_status(db, appointment, AppointmentStatus.reporte, CANDIDAT, user_id=candidate_id)
    except TransitionError as exc:
        raise AppointmentRejected(str(exc)) from exc

    before = format_appointment(appointment.starts_at, appointment.location)
    people = {appointment.interviewer_id, new.interviewer_id}
    if appointment.slot_id in slots:
        slots[appointment.slot_id].is_booked = False
    new.is_booked = True
    appointment.slot_id, appointment.interviewer_id = new.id, new.interviewer_id
    appointment.starts_at, appointment.ends_at, appointment.location = new.starts_at, new.ends_at, new.location
    record_candidate_activity(application)
    after = format_appointment(new.starts_at, new.location)
    subject, body = appointment_moved(reference=application.reference, name=application.candidate.full_name,
                                      appointment=after)
    db.add(Notification(user_id=candidate_id, application_id=application.id, type=NotificationType.confirmation,
                        subject=subject, body=body))
    _tell_interviewers(db, application, people, before, after)
    db.flush()
    return appointment


def cancel_appointment(db: Session, *, candidate_id: UUID, appointment_id: UUID, reason: str | None = None) -> Appointment:
    """Annule le rendez-vous, libère le créneau et remet le dossier à « Prête pour entretien »."""
    application, appointment = _changeable(db, candidate_id, appointment_id)
    reason = (reason or "").strip() or None
    change_status(db, appointment, AppointmentStatus.annule, CANDIDAT, user_id=candidate_id, comment=reason)
    appointment.cancel_reason = reason
    slot = db.get(AvailabilitySlot, appointment.slot_id, with_for_update=True) if appointment.slot_id else None
    if slot is not None:
        slot.is_booked = False
    change_status(db, application, ApplicationStatus.prete_entretien, CANDIDAT, user_id=candidate_id)
    _tell_interviewers(db, application, {appointment.interviewer_id},
                       format_appointment(appointment.starts_at, appointment.location), None, reason)
    db.flush()
    return appointment
