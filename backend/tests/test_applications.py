from sqlalchemy import select

from app.api.routes_applications import (
    APPLICATION_CONSENT_VERSION,
    ApplicationSubmit,
    submit_application,
)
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
        reference=draft_reference,
        payload=ApplicationSubmit(
            consent=True,
            consent_text_version=APPLICATION_CONSENT_VERSION,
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
        f"/api/v1/applications/{draft['reference']}/submit",
        json={
            "program_code": "iit-lic-info",  # code du catalogue public, casse indifférente
            "consent": True,
            "consent_text_version": APPLICATION_CONSENT_VERSION,
        },
        headers=headers,
    )
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()
    assert result["id"] == draft["id"]
    assert result["reference"] == draft["reference"]
    assert result["program_id"] == program_id
    assert result["program_code"] == "IIT-LIC-INFO"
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
        f"/api/v1/applications/{draft['reference']}/submit",
        json={
            "consent": True,
            "consent_text_version": APPLICATION_CONSENT_VERSION,
        },
        headers=other_headers,
    )

    assert attempted.status_code == 404, attempted.text
    assert attempted.json()["code"] == "APPLICATION_NOT_FOUND"

    saved_status = db.scalar(
        select(Application.status).where(Application.reference == draft["reference"])
    )
    assert saved_status == ApplicationStatus.brouillon


def _candidate_with_draft(client, email):
    register(client, email)
    headers = login(client, email, "motdepasse1")
    created = client.post("/api/v1/applications", json={}, headers=headers)
    assert created.status_code == 201, created.text
    return headers, created.json()


def test_candidate_lists_and_reads_own_applications(client):
    headers, draft = _candidate_with_draft(client, "sa74-list@test.tn")
    other_headers, _ = _candidate_with_draft(client, "sa74-list-other@test.tn")

    listed = client.get("/api/v1/applications", headers=headers)
    assert listed.status_code == 200, listed.text
    assert [a["reference"] for a in listed.json()] == [draft["reference"]]

    read = client.get(f"/api/v1/applications/{draft['reference']}", headers=headers)
    assert read.status_code == 200 and read.json()["status"] == "brouillon"

    hidden = client.get(f"/api/v1/applications/{draft['reference']}", headers=other_headers)
    assert hidden.status_code == 404
    assert hidden.json()["code"] == "APPLICATION_NOT_FOUND"


def test_candidate_saves_and_restores_academic_draft_after_explicit_consent(client):
    headers, draft = _candidate_with_draft(client, "sa89-draft-persist@test.tn")
    endpoint = f"/api/v1/applications/{draft['reference']}/draft"
    payload = {
        "consent_for_draft": True,
        "consent_text_version": APPLICATION_CONSENT_VERSION,
        "academic": {"current_level": "Bac obtenu", "bac_average": "14.50"},
    }

    saved = client.patch(endpoint, json=payload, headers=headers)
    assert saved.status_code == 200, saved.text
    assert saved.json()["academic"]["current_level"] == "Bac obtenu"
    assert saved.json()["academic"]["bac_average"] == "14.50"
    assert saved.json()["draft_consent_given_at"] is not None
    assert saved.json()["draft_consent_text_version"] == APPLICATION_CONSENT_VERSION

    restored = client.get(endpoint, headers=headers)
    assert restored.status_code == 200
    assert restored.json()["academic"] == saved.json()["academic"]

    payload["academic"]["bac_average"] = "15"
    updated = client.patch(endpoint, json=payload, headers=headers)
    assert updated.status_code == 200
    assert updated.json()["academic"]["bac_average"] == "15"


def test_draft_persistence_requires_authorized_version_and_owner(client):
    headers, draft = _candidate_with_draft(client, "sa89-draft-owner@test.tn")
    other_headers, _ = _candidate_with_draft(client, "sa89-draft-other@test.tn")
    endpoint = f"/api/v1/applications/{draft['reference']}/draft"
    body = {
        "consent_for_draft": True,
        "consent_text_version": "unknown-version",
        "academic": {"current_level": "Bac obtenu"},
    }
    assert client.patch(endpoint, json=body, headers=headers).status_code == 422

    body["consent_text_version"] = APPLICATION_CONSENT_VERSION
    assert client.patch(endpoint, json=body, headers=other_headers).status_code == 404
    assert client.get(endpoint, headers=other_headers).status_code == 404
    assert client.get(endpoint).status_code == 401


def test_candidate_can_change_program_only_while_application_is_a_draft(client):
    headers, draft = _candidate_with_draft(client, "sa89-program-edit@test.tn")
    endpoint = f"/api/v1/applications/{draft['reference']}/program"
    changed = client.patch(endpoint, json={"program_code": "IIT-LIC-INFO"}, headers=headers)
    assert changed.status_code == 200, changed.text
    assert changed.json()["program_code"] == "IIT-LIC-INFO"

    submitted = client.post(
        f"/api/v1/applications/{draft['reference']}/submit",
        json={"consent": True, "consent_text_version": APPLICATION_CONSENT_VERSION},
        headers=headers,
    )
    assert submitted.status_code == 200, submitted.text
    locked = client.patch(endpoint, json={"program_code": "IIT-PREPA"}, headers=headers)
    assert locked.status_code == 409
    assert locked.json()["code"] == "APPLICATION_PROGRAM_LOCKED"


def test_submission_without_program_is_rejected(client):
    headers, draft = _candidate_with_draft(client, "sa74-noprog@test.tn")

    attempted = client.post(
        f"/api/v1/applications/{draft['reference']}/submit",
        json={"consent": True, "consent_text_version": APPLICATION_CONSENT_VERSION},
        headers=headers,
    )

    assert attempted.status_code == 409, attempted.text
    assert attempted.json()["code"] == "APPLICATION_SUBMISSION_REJECTED"
    still = client.get(f"/api/v1/applications/{draft['reference']}", headers=headers)
    assert still.json()["status"] == "brouillon"


def test_submission_requires_explicit_consent(client):
    headers, draft = _candidate_with_draft(client, "sa74-consent@test.tn")

    attempted = client.post(
        f"/api/v1/applications/{draft['reference']}/submit",
        json={"consent": False, "consent_text_version": APPLICATION_CONSENT_VERSION},
        headers=headers,
    )

    assert attempted.status_code == 422, attempted.text


def test_program_cannot_change_after_submission(client, db):
    program_ids = db.scalars(select(Program.id).order_by(Program.id).limit(2)).all()
    db.rollback()
    headers, draft = _candidate_with_draft(client, "sa74-lock@test.tn")
    url = f"/api/v1/applications/{draft['reference']}/submit"
    body = {"consent": True, "consent_text_version": APPLICATION_CONSENT_VERSION}

    first = client.post(url, json={**body, "program_id": program_ids[0]}, headers=headers)
    assert first.status_code == 200, first.text

    again = client.post(url, json={**body, "program_id": program_ids[1]}, headers=headers)
    assert again.status_code == 409, again.text
    assert again.json()["code"] == "APPLICATION_PROGRAM_LOCKED"


def test_duplicate_submission_is_rejected(client):
    headers, draft = _candidate_with_draft(client, "sa89-double-submit@test.tn")
    endpoint = f"/api/v1/applications/{draft['reference']}/submit"
    payload = {
        "program_code": "IIT-LIC-INFO",
        "consent": True,
        "consent_text_version": APPLICATION_CONSENT_VERSION,
    }
    first = client.post(endpoint, json=payload, headers=headers)
    assert first.status_code == 200, first.text

    second = client.post(endpoint, json=payload, headers=headers)
    assert second.status_code == 409
    assert second.json()["code"] == "APPLICATION_SUBMISSION_REJECTED"


def test_visitor_and_staff_cannot_create_application(client):
    assert client.post("/api/v1/applications", json={}).status_code == 401
    from conftest import ADMIN

    admin_headers = login(client, *ADMIN)
    assert client.post("/api/v1/applications", json={}, headers=admin_headers).status_code == 403


def test_program_choice_by_code_is_validated(client):
    headers, _ = _candidate_with_draft(client, "sa74-code@test.tn")

    unknown = client.post("/api/v1/applications", json={"program_code": "IIT-INCONNU"}, headers=headers)
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "PROGRAM_NOT_FOUND"

    both = client.post("/api/v1/applications", json={"program_code": "IIT-LIC-INFO", "program_id": 1},
                       headers=headers)
    assert both.status_code == 422

    created = client.post("/api/v1/applications", json={"program_code": "IIT-ING-GI"}, headers=headers)
    assert created.status_code == 201, created.text
    assert created.json()["program_code"] == "IIT-ING-GI"


def test_staff_lists_filters_and_updates_application_status_via_workflow(client):
    from conftest import ADMIN, user_with_role

    headers, draft = _candidate_with_draft(client, "sa97-staff@test.tn")
    ref = draft["reference"]
    submitted = client.post(
        f"/api/v1/applications/{ref}/submit",
        json={"program_code": "IIT-ING-GI", "consent": True, "consent_text_version": APPLICATION_CONSENT_VERSION},
        headers=headers,
    )
    assert submitted.status_code == 200, submitted.text

    other_headers, other_draft = _candidate_with_draft(client, "sa97-other@test.tn")
    assert client.get(f"/api/v1/applications/{ref}", headers=other_headers).status_code == 404
    assert other_draft["reference"] != ref

    iit_mgr = user_with_role(client, "sa97-iit@test.tn", "academic_iit")
    isb_mgr = user_with_role(client, "sa97-isb@test.tn", "academic_isb")
    direction = user_with_role(client, "sa97-dir@test.tn", "direction")
    admin = login(client, *ADMIN)

    # Périmètre : ISB ne voit pas les dossiers IIT
    assert [a["reference"] for a in client.get("/api/v1/applications", headers=isb_mgr).json()] == []
    assert client.get(f"/api/v1/applications/{ref}", headers=isb_mgr).status_code == 403

    # Filtres statut + formation
    listed = client.get(
        "/api/v1/applications",
        params={"status": "soumise", "program_code": "IIT-ING-GI"},
        headers=iit_mgr,
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["reference"] == ref
    assert listed.json()[0]["candidate_email"] == "sa97-staff@test.tn"

    # Direction : lecture seule (403 sur décision)
    assert client.get("/api/v1/applications", headers=direction).status_code == 200
    assert client.post(
        f"/api/v1/applications/{ref}/status",
        json={"status": "en_traitement"},
        headers=direction,
    ).status_code == 403

    # Transition invalide (saut soumise -> acceptee) refusée par workflow.change_status
    assert client.post(
        f"/api/v1/applications/{ref}/status",
        json={"status": "acceptee"},
        headers=admin,
    ).status_code == 409

    # Transitions valides par responsable académique IIT
    in_review = client.post(
        f"/api/v1/applications/{ref}/status",
        json={"status": "en_traitement", "comment": "Dossier pris en charge"},
        headers=iit_mgr,
    )
    assert in_review.status_code == 200
    assert in_review.json()["status"] == "en_traitement"
    assert in_review.json()["reviewer_comment"] == "Dossier pris en charge"

    to_qcm = client.post(
        f"/api/v1/applications/{ref}/status",
        json={"status": "en_attente_qcm", "comment": "Dossier conforme"},
        headers=iit_mgr,
    )
    assert to_qcm.status_code == 200 and to_qcm.json()["status"] == "en_attente_qcm"

    history = client.get(f"/api/v1/applications/{ref}/history", headers=iit_mgr)
    assert history.status_code == 200
    assert [h["new_status"] for h in history.json()] == ["soumise", "en_traitement", "en_attente_qcm"]


def test_candidate_cannot_use_status_route(client, db):
    headers, draft = _candidate_with_draft(client, "sa97-cand-block@test.tn")
    ref = draft["reference"]
    submitted = client.post(
        f"/api/v1/applications/{ref}/submit",
        json={"program_code": "IIT-ING-GI", "consent": True, "consent_text_version": APPLICATION_CONSENT_VERSION},
        headers=headers,
    )
    assert submitted.status_code == 200

    for target_status, attempt in (
        (ApplicationStatus.en_attente_qcm, "qcm_termine"),
        (ApplicationStatus.prete_entretien, "entretien_planifie"),
    ):
        app_row = db.scalar(select(Application).where(Application.reference == ref))
        app_row.status = target_status
        db.commit()

        res = client.post(
            f"/api/v1/applications/{ref}/status",
            json={"status": attempt},
            headers=headers,
        )
        assert res.status_code == 403, res.text
        assert res.json()["code"] == "FORBIDDEN"


def test_interviewer_cannot_mark_entretien_planifie_without_appointment(client, db):
    from conftest import user_with_role

    headers, draft = _candidate_with_draft(client, "sa97-no-appt@test.tn")
    ref = draft["reference"]
    assert (
        client.post(
            f"/api/v1/applications/{ref}/submit",
            json={"program_code": "IIT-ING-GI", "consent": True, "consent_text_version": APPLICATION_CONSENT_VERSION},
            headers=headers,
        ).status_code
        == 200
    )

    app_row = db.scalar(select(Application).where(Application.reference == ref))
    app_row.status = ApplicationStatus.prete_entretien
    db.commit()

    interviewer = user_with_role(client, "sa97-interviewer@test.tn", "interviewer")
    res = client.post(
        f"/api/v1/applications/{ref}/status",
        json={"status": "entretien_planifie"},
        headers=interviewer,
    )
    assert res.status_code == 409, res.text
    assert res.json()["code"] == "INVALID_TRANSITION"

    db.expire_all()
    saved = db.scalar(select(Application).where(Application.reference == ref))
    assert saved.status == ApplicationStatus.prete_entretien


def test_application_refusal_requires_comment_via_api(client):
    from conftest import user_with_role

    headers, draft = _candidate_with_draft(client, "sa97-refuse@test.tn")
    ref = draft["reference"]
    assert (
        client.post(
            f"/api/v1/applications/{ref}/submit",
            json={"program_code": "IIT-ING-GI", "consent": True, "consent_text_version": APPLICATION_CONSENT_VERSION},
            headers=headers,
        ).status_code
        == 200
    )

    iit_mgr = user_with_role(client, "sa97-iit-refuse@test.tn", "academic_iit")
    assert (
        client.post(
            f"/api/v1/applications/{ref}/status",
            json={"status": "en_traitement"},
            headers=iit_mgr,
        ).status_code
        == 200
    )

    for bad_payload in ({"status": "refusee"}, {"status": "refusee", "comment": "   "}):
        res = client.post(f"/api/v1/applications/{ref}/status", json=bad_payload, headers=iit_mgr)
        assert res.status_code == 409, res.text
        assert res.json()["code"] == "INVALID_TRANSITION"

    ok = client.post(
        f"/api/v1/applications/{ref}/status",
        json={"status": "refusee", "comment": "Dossier incomplet"},
        headers=iit_mgr,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "refusee"
    assert ok.json()["reviewer_comment"] == "Dossier incomplet"


def test_staff_list_excludes_drafts(client):
    from conftest import ADMIN, user_with_role

    register(client, "sa97-draft-cand@test.tn")
    cand_headers = login(client, "sa97-draft-cand@test.tn", "motdepasse1")
    created = client.post("/api/v1/applications", json={"program_code": "IIT-ING-GI"}, headers=cand_headers)
    assert created.status_code == 201
    ref = created.json()["reference"]

    iit_mgr = user_with_role(client, "sa97-iit-draft@test.tn", "academic_iit")
    direction = user_with_role(client, "sa97-dir-draft@test.tn", "direction")
    interviewer = user_with_role(client, "sa97-int-draft@test.tn", "interviewer")
    admin = login(client, *ADMIN)

    for staff_headers in (iit_mgr, direction, interviewer, admin):
        refs = [a["reference"] for a in client.get("/api/v1/applications", headers=staff_headers).json()]
        assert ref not in refs

    assert (
        client.post(
            f"/api/v1/applications/{ref}/submit",
            json={"consent": True, "consent_text_version": APPLICATION_CONSENT_VERSION},
            headers=cand_headers,
        ).status_code
        == 200
    )
    refs_after = [a["reference"] for a in client.get("/api/v1/applications", headers=iit_mgr).json()]
    assert ref in refs_after
