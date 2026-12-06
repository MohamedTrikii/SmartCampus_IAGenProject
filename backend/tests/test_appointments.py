from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.security import hash_password
from app.db.models import User, UserRole
from app.db.models_workflow import (
    Application,
    ApplicationStatus,
    Appointment,
    AppointmentStatus,
    AvailabilitySlot,
)
from app.domain.workflow import make_reference
from app.services.appointments import book_appointment
from conftest import ADMIN


@pytest.fixture
def available_slot(db):
    interviewer_id = db.scalar(select(User.id).where(User.email == ADMIN[0]))
    assert interviewer_id is not None

    starts_at = datetime.now(timezone.utc) + timedelta(days=1)
    slot = AvailabilitySlot(
        interviewer_id=interviewer_id,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=30),
        location="Salle de test",
        is_booked=False,
    )
    db.add(slot)
    db.flush()
    return slot


def test_book_appointment(db, application, available_slot):
    application.status = ApplicationStatus.prete_entretien
    db.flush()

    appointment = book_appointment(
        db,
        candidate_id=application.candidate_id,
        application_id=application.id,
        slot_id=available_slot.id,
    )

    assert appointment.id is not None
    assert appointment.application_id == application.id
    assert appointment.slot_id == available_slot.id
    assert appointment.interviewer_id == available_slot.interviewer_id
    assert appointment.status == AppointmentStatus.en_attente

    db.refresh(available_slot)
    assert available_slot.is_booked is True


def test_other_candidate_cannot_book_same_slot(db, application, available_slot):
    application.status = ApplicationStatus.prete_entretien

    other_candidate = User(
        email="sa75-autre-candidat@test.tn",
        password_hash=hash_password("motdepasse1"),
        full_name="Autre candidat",
        role=UserRole.candidate,
    )
    db.add(other_candidate)
    db.flush()

    other_application = Application(
        reference=make_reference("PRE", 2, 2026),
        candidate_id=other_candidate.id,
        program_id=application.program_id,
        status=ApplicationStatus.prete_entretien,
    )
    db.add(other_application)
    db.flush()

    first_appointment = book_appointment(
        db,
        candidate_id=application.candidate_id,
        application_id=application.id,
        slot_id=available_slot.id,
    )

    with pytest.raises(ValueError) as error:
        book_appointment(
            db,
            candidate_id=other_candidate.id,
            application_id=other_application.id,
            slot_id=available_slot.id,
        )

    assert str(error.value) == "Ce créneau est déjà réservé."

    appointment_ids = db.scalars(
        select(Appointment.id).where(Appointment.slot_id == available_slot.id)
    ).all()
    assert appointment_ids == [first_appointment.id]