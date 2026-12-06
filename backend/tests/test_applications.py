from sqlalchemy import select

from app.api.routes_applications import ApplicationSubmit, submit_application
from app.db.models import Program
from app.db.models_workflow import Application, ApplicationStatus
from app.services.applications import create_application
from conftest import login, register


def test_create_application_draft(db, application):
    candidate_id = application.candidate_id
    program_id = application.program_id
    assert program_id is not None

    draft = create_application(
        db,
        candidate_id=candidate_id,
        program_id=program_id,
    )

    assert draft.id is not None
    assert draft.id != application.id
    assert draft.reference.startswith("PRE-")
    assert draft.reference != application.reference

    draft_id = draft.id
    db.expire_all()
    saved = db.get(Application, draft_id)

    assert saved is not None
    assert saved.candidate_id == candidate_id
    assert saved.program_id == program_id
    assert saved.status == ApplicationStatus.brouillon


def test_submit_application_draft(db, application, candidate):
    assert application.program_id is not None
    draft_id = application.id
    draft_reference = application.reference

    result = submit_application(
        application_id=draft_id,
        payload=ApplicationSubmit(
            consent=True,
            consent_text_version="test-v1",
        ),
        db=db,
        candidate=candidate,
    )

    assert result.id == draft_id
    assert result.reference == draft_reference
    assert result.status == ApplicationStatus.soumise
    assert application.submitted_at is not None


def test_candidate_submits_application_via_api(client, db):
    program_id = db.scalar(
        select(Program.id).where(Program.code == "IIT-LIC-INFO")
    )
    assert program_id is not None
    db.rollback()

    email = "sa74-api@test.tn"
    password = "motdepasse1"
    register(client, email, password)
    headers = login(client, email, password)

    created = client.post("/api/v1/applications", json={}, headers=headers)
    assert created.status_code == 201, created.text
    draft = created.json()
    assert draft["status"] == "brouillon"
    assert draft["program_id"] is None
    assert draft["reference"].startswith("PRE-")

    submitted = client.post(
        f"/api/v1/applications/{draft['id']}/submit",
        json={
            "program_id": program_id,
            "consent": True,
            "consent_text_version": "test-v1",
        },
        headers=headers,
    )
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()
    assert result["id"] == draft["id"]
    assert result["reference"] == draft["reference"]
    assert result["program_id"] == program_id
    assert result["status"] == "soumise"


def test_candidate_cannot_submit_another_candidates_application(client, db):
    owner_email = "sa74-owner@test.tn"
    other_email = "sa74-other@test.tn"
    password = "motdepasse1"

    register(client, owner_email, password)
    register(client, other_email, password)
    owner_headers = login(client, owner_email, password)
    other_headers = login(client, other_email, password)

    created = client.post("/api/v1/applications", json={}, headers=owner_headers)
    assert created.status_code == 201, created.text
    draft = created.json()

    attempted = client.post(
        f"/api/v1/applications/{draft['id']}/submit",
        json={
            "consent": True,
            "consent_text_version": "test-v1",
        },
        headers=other_headers,
    )

    assert attempted.status_code == 404, attempted.text
    assert attempted.json()["code"] == "APPLICATION_NOT_FOUND"

    saved_status = db.scalar(
        select(Application.status).where(Application.reference == draft["reference"])
    )
    assert saved_status == ApplicationStatus.brouillon