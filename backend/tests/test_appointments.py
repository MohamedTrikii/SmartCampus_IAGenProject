from datetime import datetime, timedelta, timezone
from uuid import UUID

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
    StatusHistory,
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
    assert application.status == ApplicationStatus.entretien_planifie

    history = db.scalar(
        select(StatusHistory).where(
            StatusHistory.entity_type == "application",
            StatusHistory.entity_id == str(application.id),
        )
    )
    assert history is not None
    assert history.old_status == ApplicationStatus.prete_entretien.value
    assert history.new_status == ApplicationStatus.entretien_planifie.value
    assert history.changed_by_id == application.candidate_id
    assert history.actor_label == "candidat"

    db.refresh(available_slot)
    assert available_slot.is_booked is True


def test_active_appointment_is_rejected_before_application_status(db, application, available_slot):
    application.status = ApplicationStatus.prete_entretien
    book_appointment(
        db,
        candidate_id=application.candidate_id,
        application_id=application.id,
        slot_id=available_slot.id,
    )

    another_slot = AvailabilitySlot(
        interviewer_id=available_slot.interviewer_id,
        starts_at=available_slot.starts_at + timedelta(hours=1),
        ends_at=available_slot.ends_at + timedelta(hours=1),
        location="Salle de test",
        is_booked=False,
    )
    db.add(another_slot)
    db.flush()

    with pytest.raises(ValueError, match="Ce dossier a déjà un rendez-vous actif\\."):
        book_appointment(
            db,
            candidate_id=application.candidate_id,
            application_id=application.id,
            slot_id=another_slot.id,
        )


def test_past_slot_is_rejected(db, application, available_slot):
    application.status = ApplicationStatus.prete_entretien
    available_slot.starts_at = datetime.now(timezone.utc) - timedelta(days=1)
    available_slot.ends_at = available_slot.starts_at + timedelta(minutes=30)
    db.flush()

    with pytest.raises(ValueError, match="Ce créneau est déjà passé\\."):
        book_appointment(
            db,
            candidate_id=application.candidate_id,
            application_id=application.id,
            slot_id=available_slot.id,
        )

    assert application.status == ApplicationStatus.prete_entretien
    assert available_slot.is_booked is False


def test_application_must_be_ready_for_interview(db, application, available_slot):
    with pytest.raises(ValueError, match="Le dossier doit être prêt pour un entretien\\."):
        book_appointment(
            db,
            candidate_id=application.candidate_id,
            application_id=application.id,
            slot_id=available_slot.id,
        )

    assert application.status == ApplicationStatus.brouillon
    assert available_slot.is_booked is False


def test_candidate_cannot_book_another_candidates_application(db, application, available_slot):
    application.status = ApplicationStatus.prete_entretien

    other_candidate = User(
        email="sa75-autre-proprietaire@test.tn",
        password_hash=hash_password("motdepasse1"),
        full_name="Autre propriétaire",
        role=UserRole.candidate,
    )
    db.add(other_candidate)
    db.flush()

    with pytest.raises(ValueError, match="Dossier de candidature introuvable\\."):
        book_appointment(
            db,
            candidate_id=other_candidate.id,
            application_id=application.id,
            slot_id=available_slot.id,
        )

    assert application.status == ApplicationStatus.prete_entretien
    assert available_slot.is_booked is False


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


def _create_candidate_application(client, db, email, status=None):
    from conftest import login, register

    password = "motdepasse1"
    register(client, email, password)
    headers = login(client, email, password)
    created = client.post("/api/v1/applications", json={}, headers=headers)
    assert created.status_code == 201, created.text

    if status is not None:
        application = db.get(Application, UUID(created.json()["id"]))
        assert application is not None
        application.status = status
        db.commit()

    return headers, created.json()


def test_candidate_books_appointment_via_api(client, db, available_slot):
    db.commit()
    headers, app_data = _create_candidate_application(
        client,
        db,
        "sa75-appointment-api@test.tn",
        ApplicationStatus.prete_entretien,
    )

    response = client.post(
        "/api/v1/appointments",
        json={"application_id": app_data["id"], "slot_id": available_slot.id},
        headers=headers,
    )

    assert response.status_code == 201, response.text
    assert response.json()["status"] == AppointmentStatus.en_attente.value


def test_appointment_rejection_has_existing_http_contract(client, db, available_slot):
    db.commit()
    headers, app_data = _create_candidate_application(
        client,
        db,
        "sa75-appointment-rejected@test.tn",
    )

    response = client.post(
        "/api/v1/appointments",
        json={"application_id": app_data["id"], "slot_id": available_slot.id},
        headers=headers,
    )

    assert response.status_code == 400
    assert response.json()["code"] == "APPOINTMENT_BOOKING_REJECTED"


def test_non_candidate_cannot_book_appointment_via_api(client):
    from conftest import ADMIN, login

    response = client.post(
        "/api/v1/appointments",
        json={
            "application_id": "00000000-0000-0000-0000-000000000001",
            "slot_id": 1,
        },
        headers=login(client, *ADMIN),
    )

    assert response.status_code == 403
