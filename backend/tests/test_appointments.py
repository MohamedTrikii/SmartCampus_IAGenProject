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


# --- consultation des créneaux et des rendez-vous (SA-100, pour l'écran SA-90) ---


def _slot(db, *, hours, booked=False, location="Salle de test"):
    interviewer_id = db.scalar(select(User.id).where(User.email == ADMIN[0]))
    starts_at = datetime.now(timezone.utc) + timedelta(hours=hours)
    slot = AvailabilitySlot(
        interviewer_id=interviewer_id,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=30),
        location=location,
        is_booked=booked,
    )
    db.add(slot)
    db.flush()
    return slot


def test_list_available_slots_keeps_only_free_future_slots_in_order(db):
    from app.services.appointments import list_available_slots

    later = _slot(db, hours=48)
    sooner = _slot(db, hours=2)
    _slot(db, hours=5, booked=True)
    _slot(db, hours=-3)

    slots = list_available_slots(db)

    assert [slot.id for slot in slots] == [sooner.id, later.id]
    assert [slot.id for slot in list_available_slots(db, limit=1)] == [sooner.id]


def test_candidate_lists_free_slots_via_api_without_interviewer(client, db):
    free = _slot(db, hours=24, location="Salle B12")
    booked = _slot(db, hours=25, booked=True)
    past = _slot(db, hours=-1)
    db.commit()
    headers, _ = _create_candidate_application(client, db, "sa100-slots@test.tn")

    response = client.get("/api/v1/availability-slots", headers=headers)

    assert response.status_code == 200, response.text
    ids = [slot["id"] for slot in response.json()]
    assert free.id in ids
    assert booked.id not in ids and past.id not in ids
    listed = next(slot for slot in response.json() if slot["id"] == free.id)
    assert set(listed) == {"id", "starts_at", "ends_at", "location"}
    assert listed["location"] == "Salle B12"


def test_slots_require_an_account_and_a_valid_limit(client):
    from conftest import ADMIN, login

    assert client.get("/api/v1/availability-slots").status_code == 401
    headers = login(client, *ADMIN)
    assert client.get("/api/v1/availability-slots?limit=0", headers=headers).status_code == 422
    assert client.get("/api/v1/availability-slots?limit=500", headers=headers).status_code == 422


def test_candidate_lists_only_own_appointments(client, db):
    first = _slot(db, hours=30)
    second = _slot(db, hours=31)
    db.commit()
    headers, app_data = _create_candidate_application(
        client, db, "sa100-mine@test.tn", ApplicationStatus.prete_entretien
    )
    other_headers, other_app = _create_candidate_application(
        client, db, "sa100-other@test.tn", ApplicationStatus.prete_entretien
    )
    assert client.get("/api/v1/appointments", headers=headers).json() == []

    booked = client.post(
        "/api/v1/appointments",
        json={"application_id": app_data["id"], "slot_id": first.id},
        headers=headers,
    )
    assert booked.status_code == 201, booked.text
    client.post(
        "/api/v1/appointments",
        json={"application_id": other_app["id"], "slot_id": second.id},
        headers=other_headers,
    )

    response = client.get("/api/v1/appointments", headers=headers)

    assert response.status_code == 200, response.text
    assert [item["id"] for item in response.json()] == [booked.json()["id"]]
    assert response.json()[0]["slot_id"] == first.id
    assert response.json()[0]["status"] == AppointmentStatus.en_attente.value
    # le créneau réservé n'est plus proposé
    slots = client.get("/api/v1/availability-slots", headers=headers).json()
    assert first.id not in [slot["id"] for slot in slots]


def test_appointments_list_is_for_candidates_only(client):
    from conftest import ADMIN, login

    assert client.get("/api/v1/appointments").status_code == 401
    assert client.get("/api/v1/appointments", headers=login(client, *ADMIN)).status_code == 403


# --- création des créneaux par les responsables d'entretien (SA-100) ---

TUNIS = timezone(timedelta(hours=1))
INTERVIEWER = ("sa100-interviewer@test.tn", "motdepasse1")


def _staff(db, email, role, password="motdepasse1"):
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name="Responsable Test",
        role=role,
    )
    db.add(user)
    db.flush()
    return user


def _tomorrow(hour, minute=0):
    day = (datetime.now(TUNIS) + timedelta(days=1)).date()
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=TUNIS)


def test_create_slot_stores_utc_and_trims_location(db):
    from app.services.appointments import create_slot

    interviewer = _staff(db, "sa100-slot-utc@test.tn", UserRole.interviewer)
    slot = create_slot(
        db,
        interviewer_id=interviewer.id,
        starts_at=_tomorrow(9),
        ends_at=_tomorrow(9, 30),
        location="  Salle B12  ",
    )

    assert slot.id is not None and slot.is_booked is False
    assert slot.starts_at == _tomorrow(9) and slot.starts_at.utcoffset() == timedelta(0)
    assert slot.starts_at.hour == 8  # 9 h à Tunis = 8 h UTC
    assert slot.location == "Salle B12"
    assert create_slot(
        db, interviewer_id=interviewer.id, starts_at=_tomorrow(10), ends_at=_tomorrow(10, 30), location="   "
    ).location is None


@pytest.mark.parametrize(
    ("starts", "ends", "code"),
    [
        (lambda: _tomorrow(9).replace(tzinfo=None), lambda: _tomorrow(10).replace(tzinfo=None), "SLOT_INVALID"),
        (lambda: _tomorrow(10), lambda: _tomorrow(10), "SLOT_INVALID"),
        (lambda: _tomorrow(10), lambda: _tomorrow(9), "SLOT_INVALID"),
        (lambda: _tomorrow(8), lambda: _tomorrow(8) + timedelta(hours=8, minutes=1), "SLOT_INVALID"),
        (lambda: datetime.now(TUNIS) - timedelta(hours=1), lambda: datetime.now(TUNIS), "SLOT_IN_PAST"),
    ],
)
def test_create_slot_rejects_invalid_times(db, starts, ends, code):
    from app.services.appointments import SlotRejected, create_slot

    interviewer = _staff(db, f"sa100-invalid-{code.lower()}@test.tn", UserRole.interviewer)
    with pytest.raises(SlotRejected) as rejected:
        create_slot(db, interviewer_id=interviewer.id, starts_at=starts(), ends_at=ends())
    assert rejected.value.code == code
    assert rejected.value.status_code == 400


def test_create_slot_rejects_overlap_of_same_interviewer_only(db):
    from app.services.appointments import SlotRejected, create_slot

    first = _staff(db, "sa100-overlap-a@test.tn", UserRole.interviewer)
    second = _staff(db, "sa100-overlap-b@test.tn", UserRole.interviewer)
    existing = create_slot(db, interviewer_id=first.id, starts_at=_tomorrow(9), ends_at=_tomorrow(10))

    with pytest.raises(SlotRejected) as rejected:
        create_slot(db, interviewer_id=first.id, starts_at=_tomorrow(9, 30), ends_at=_tomorrow(10, 30))
    assert (rejected.value.code, rejected.value.status_code) == ("SLOT_OVERLAP", 409)
    assert f"n°{existing.id}" in str(rejected.value)

    # bout à bout : accepté ; même heure pour un autre responsable : accepté
    create_slot(db, interviewer_id=first.id, starts_at=_tomorrow(10), ends_at=_tomorrow(10, 30))
    create_slot(db, interviewer_id=second.id, starts_at=_tomorrow(9), ends_at=_tomorrow(10))


def test_create_slot_requires_an_active_interviewer(db, candidate):
    from uuid import uuid4

    from app.services.appointments import SlotRejected, create_slot

    inactive = _staff(db, "sa100-inactive@test.tn", UserRole.interviewer)
    inactive.is_active = False
    db.flush()
    for interviewer_id in (uuid4(), candidate.id, inactive.id):
        with pytest.raises(SlotRejected) as rejected:
            create_slot(db, interviewer_id=interviewer_id, starts_at=_tomorrow(9), ends_at=_tomorrow(10))
        assert (rejected.value.code, rejected.value.status_code) == ("INTERVIEWER_NOT_FOUND", 404)


def test_interviewer_creates_own_slot_via_api_and_candidates_see_it(client, db):
    from conftest import login

    interviewer = _staff(db, INTERVIEWER[0], UserRole.interviewer)
    db.commit()
    headers = login(client, *INTERVIEWER)

    response = client.post(
        "/api/v1/availability-slots",
        json={
            "starts_at": _tomorrow(9).isoformat(),
            "ends_at": _tomorrow(9, 30).isoformat(),
            "location": "Salle B12",
        },
        headers=headers,
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["interviewer_id"] == str(interviewer.id)
    assert body["is_booked"] is False and body["location"] == "Salle B12"

    candidate_headers, _ = _create_candidate_application(client, db, "sa100-sees-slot@test.tn")
    listed = client.get("/api/v1/availability-slots", headers=candidate_headers).json()
    mine = next(slot for slot in listed if slot["id"] == body["id"])
    assert "interviewer_id" not in mine


def test_slot_creation_permissions_via_api(client, db):
    from conftest import ADMIN, login

    other = _staff(db, "sa100-other-interviewer@test.tn", UserRole.interviewer)
    _staff(db, INTERVIEWER[0], UserRole.interviewer)
    db.commit()
    slot = {"starts_at": _tomorrow(14).isoformat(), "ends_at": _tomorrow(14, 30).isoformat()}

    assert client.post("/api/v1/availability-slots", json=slot).status_code == 401
    candidate_headers, _ = _create_candidate_application(client, db, "sa100-cannot-create@test.tn")
    assert client.post("/api/v1/availability-slots", json=slot, headers=candidate_headers).status_code == 403

    # un responsable ne crée pas de créneau pour un collègue
    interviewer_headers = login(client, *INTERVIEWER)
    for_other = {**slot, "interviewer_id": str(other.id)}
    refused = client.post("/api/v1/availability-slots", json=for_other, headers=interviewer_headers)
    assert refused.status_code == 403

    # l'admin, oui
    created = client.post("/api/v1/availability-slots", json=for_other, headers=login(client, *ADMIN))
    assert created.status_code == 201, created.text
    assert created.json()["interviewer_id"] == str(other.id)


def test_slot_creation_errors_via_api(client, db):
    from conftest import login

    _staff(db, INTERVIEWER[0], UserRole.interviewer)
    db.commit()
    headers = login(client, *INTERVIEWER)
    slot = {"starts_at": _tomorrow(11).isoformat(), "ends_at": _tomorrow(11, 30).isoformat()}
    assert client.post("/api/v1/availability-slots", json=slot, headers=headers).status_code == 201

    overlap = client.post("/api/v1/availability-slots", json=slot, headers=headers)
    assert overlap.status_code == 409 and overlap.json()["code"] == "SLOT_OVERLAP"

    naive = {"starts_at": "2030-01-05T09:00:00", "ends_at": "2030-01-05T09:30:00"}
    assert client.post("/api/v1/availability-slots", json=naive, headers=headers).status_code == 422

    backwards = {"starts_at": _tomorrow(16).isoformat(), "ends_at": _tomorrow(15).isoformat()}
    rejected = client.post("/api/v1/availability-slots", json=backwards, headers=headers)
    assert rejected.status_code == 400 and rejected.json()["code"] == "SLOT_INVALID"


# ---------------------------------------------------------------- report et annulation par le candidat (P4)
API = "/api/v1"


@pytest.fixture
def booked(client, db, available_slot):
    """Rendez-vous réservé par l'API, et deux autres créneaux libres."""
    others = [AvailabilitySlot(interviewer_id=available_slot.interviewer_id, location=f"Salle {n}",
                               starts_at=available_slot.starts_at + timedelta(days=n),
                               ends_at=available_slot.ends_at + timedelta(days=n)) for n in (1, 2)]
    db.add_all(others)
    db.commit()
    headers, app_data = _create_candidate_application(client, db, "report@test.tn", ApplicationStatus.prete_entretien)
    r = client.post(f"{API}/appointments", json={"application_id": app_data["id"], "slot_id": available_slot.id},
                    headers=headers)
    assert r.status_code == 201 and r.json()["reschedules_left"] == 2
    return headers, r.json(), app_data, others


def _free_slots(client, headers):
    return {s["id"] for s in client.get(f"{API}/availability-slots", headers=headers).json()}


def test_candidate_moves_the_appointment_twice_at_most(client, db, booked, available_slot):
    headers, appointment, _, (second, third) = booked
    url = f"{API}/appointments/{appointment['id']}"
    moved = client.patch(url, json={"slot_id": second.id}, headers=headers)
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "reporte" and moved.json()["reschedules_left"] == 1
    assert moved.json()["location"] == "Salle 1" and moved.json()["slot_id"] == second.id
    assert _free_slots(client, headers) == {available_slot.id, third.id}
    assert client.patch(url, json={"slot_id": third.id}, headers=headers).json()["reschedules_left"] == 0
    refused = client.patch(url, json={"slot_id": second.id}, headers=headers)
    assert refused.status_code == 409 and refused.json()["code"] == "APPOINTMENT_CHANGE_REJECTED"
    assert _free_slots(client, headers) == {available_slot.id, second.id}  # refus : rien n'a bougé
    subjects = [n["subject"] for n in client.get(f"{API}/notifications", headers=headers).json()]
    assert sum("déplacé" in s for s in subjects) == 2


def test_cancel_frees_the_slot_and_lets_the_candidate_book_again(client, db, booked, available_slot):
    from conftest import login

    headers, appointment, app_data, (second, _) = booked
    url = f"{API}/appointments/{appointment['id']}/cancel"
    r = client.post(url, json={"reason": " Examen le même jour "}, headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "annule"
    assert available_slot.id in _free_slots(client, headers)
    dossier = next(a for a in client.get(f"{API}/applications", headers=headers).json() if a["id"] == app_data["id"])
    assert dossier["status"] == "prete_entretien"
    notice = client.get(f"{API}/notifications", headers=login(client, *ADMIN)).json()[0]
    assert "annulé" in notice["subject"] and "Examen le même jour" in notice["body"]
    assert client.post(url, json={}, headers=headers).status_code == 409  # déjà annulé
    again = client.post(f"{API}/appointments", json={"application_id": app_data["id"], "slot_id": second.id},
                        headers=headers)
    assert again.status_code == 201


def test_changes_are_refused_for_others_taken_slots_and_past_appointments(client, db, booked):
    headers, appointment, app_data, (second, third) = booked
    url = f"{API}/appointments/{appointment['id']}"
    other, _ = _create_candidate_application(client, db, "intrus@test.tn")
    assert client.patch(url, json={"slot_id": second.id}, headers=other).status_code == 404
    assert client.post(f"{url}/cancel", json={}, headers=other).status_code == 404
    assert client.patch(url, json={"slot_id": appointment["slot_id"]}, headers=headers).status_code == 409
    db.get(AvailabilitySlot, second.id).is_booked = True
    db.commit()
    for slot_id in (second.id, 99999):
        taken = client.patch(url, json={"slot_id": slot_id}, headers=headers)
        assert taken.status_code == 409 and taken.json()["code"] == "SLOT_UNAVAILABLE"
    application = db.get(Application, UUID(app_data["id"]), populate_existing=True)
    application.status = ApplicationStatus.acceptee  # décision déjà prise
    db.commit()
    assert client.post(f"{url}/cancel", json={}, headers=headers).status_code == 409
    application.status = ApplicationStatus.entretien_planifie
    db.get(Appointment, UUID(appointment["id"])).starts_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    assert client.post(f"{url}/cancel", json={}, headers=headers).status_code == 409
    assert client.patch(url, json={"slot_id": third.id}, headers=headers).status_code == 409
