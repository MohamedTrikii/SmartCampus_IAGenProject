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
)
from app.db.models import User, UserRole
from app.domain.workflow import CANDIDAT, change_status


SLOTS_MAX_LIMIT = 200
INTERVIEWER_ROLES = (UserRole.interviewer, UserRole.admin)  # qui peut tenir un entretien
SLOT_MAX_DURATION = timedelta(hours=8)  # garde-fou de saisie (une fin le mois suivant), pas une règle officielle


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
            Appointment.status.in_(
                (
                    AppointmentStatus.en_attente,
                    AppointmentStatus.confirme,
                    AppointmentStatus.reporte,
                )
            ),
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
