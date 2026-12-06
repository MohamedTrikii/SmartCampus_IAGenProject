from datetime import datetime, timezone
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
from app.domain.workflow import CANDIDAT, change_status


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
    change_status(
        db,
        application,
        ApplicationStatus.entretien_planifie,
        CANDIDAT,
        user_id=candidate_id,
    )
    db.flush()
    return appointment
