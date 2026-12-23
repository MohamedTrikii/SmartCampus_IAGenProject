from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.agent.registry import ToolCall, ToolContext
from app.agent.tools import REGISTRY
from app.db.models import User
from app.db.models_workflow import (
    ApplicationStatus,
    Appointment,
    AppointmentStatus,
    AvailabilitySlot,
)
from conftest import ADMIN


def test_appointment_is_booked_only_after_confirmation(db, candidate, application):
    interviewer_id = db.scalar(select(User.id).where(User.email == ADMIN[0]))
    assert interviewer_id is not None

    application.status = ApplicationStatus.prete_entretien
    starts_at = datetime.now(timezone.utc) + timedelta(days=1)
    slot = AvailabilitySlot(
        interviewer_id=interviewer_id,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=30),
        is_booked=False,
    )
    db.add(slot)
    db.flush()

    executor = REGISTRY.executor(ToolContext(db=db, user=candidate))
    call = ToolCall(
        id="sa76-book-appointment",
        name="book_appointment",
        arguments={
            "application_reference": application.reference,
            "slot_id": slot.id,
        },
    )
    appointments = select(Appointment).where(
        Appointment.application_id == application.id
    )

    pending = executor.execute(call)
    assert pending.needs_confirmation is True
    assert db.scalars(appointments).all() == []
    db.refresh(slot)
    assert slot.is_booked is False

    confirmed = executor.execute_confirmed(call)
    assert confirmed.needs_confirmation is False
    appointment = db.scalars(appointments).one()
    assert appointment.slot_id == slot.id
    assert appointment.status == AppointmentStatus.en_attente
    db.refresh(slot)
    assert slot.is_booked is True
    assert application.status == ApplicationStatus.entretien_planifie
