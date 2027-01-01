"""Lien entre la session de QCM / entretien et le dossier de préinscription (SA-79)."""
from sqlalchemy import select

from app.agent.registry import ToolContext
from app.agent.tools.interview import StartInterviewParams, start_interview
from app.db.models import Program, User
from app.db.models_workflow import Application, ApplicationStatus
from conftest import login, register

API = "/api/v1/interviews/sessions"
REF = "PRE-2027-000101"
ANSWER = {"answer_text": "Une réponse assez longue pour ne pas être relancée."}


def _candidate(client, email):
    register(client, email)
    return login(client, email, "motdepasse1")


def _program_id(db, code):
    return db.scalar(select(Program.id).where(Program.code == code))


def _dossier(db, email, reference=REF, status=ApplicationStatus.en_attente_qcm):
    user_id = db.scalar(select(User.id).where(User.email == email))
    db.add(Application(reference=reference, candidate_id=user_id, program_id=_program_id(db, "IIT-PREPA"),
                       status=status))
    db.commit()


def _post(client, headers, reference=None, program="IIT-PREPA", num_questions=5):
    body = {"program_code": program, "num_questions": num_questions}
    if reference:
        body["application_reference"] = reference
    return client.post(API, json=body, headers=headers)


def _start(client, headers, *args, **kwargs):
    response = _post(client, headers, *args, **kwargs)
    assert response.status_code == 201, response.text
    return response.json()


def _finish(client, headers, session):
    for _ in range(session["total_questions"]):
        step = client.post(f"{API}/{session['id']}/answers", json=ANSWER, headers=headers).json()
    assert step["action"] == "completed"


def _status(client, headers, reference=REF):
    return client.get(f"/api/v1/applications/{reference}", headers=headers).json()["status"]


def test_session_started_without_dossier_is_attached_and_moves_it(client, db):
    headers = _candidate(client, "qcm-lien@test.tn")
    _dossier(db, "qcm-lien@test.tn")

    orphan = _start(client, headers)
    assert orphan["application_id"] is None
    resumed = _start(client, headers, REF)
    assert resumed["id"] == orphan["id"]
    assert resumed["application_id"] is not None

    _finish(client, headers, resumed)
    assert _status(client, headers) == "prete_entretien"


def test_session_of_another_dossier_is_never_resumed(client, db):
    headers = _candidate(client, "qcm-deux@test.tn")
    _dossier(db, "qcm-deux@test.tn", "PRE-2027-000201")
    _dossier(db, "qcm-deux@test.tn", "PRE-2027-000202")

    first = _start(client, headers, "PRE-2027-000201")
    second = _start(client, headers, "PRE-2027-000202")
    assert first["id"] != second["id"]
    assert _start(client, headers, "PRE-2027-000201")["id"] == first["id"]


def test_candidate_cannot_shorten_the_quiz_of_a_dossier(client, db):
    headers = _candidate(client, "qcm-court@test.tn")
    _dossier(db, "qcm-court@test.tn")

    short = _start(client, headers, num_questions=1)
    assert short["total_questions"] == 1  # entraînement sans dossier : inchangé
    linked = _start(client, headers, REF, num_questions=1)
    assert linked["id"] != short["id"]
    assert linked["total_questions"] == 5

    _finish(client, headers, short)
    assert _status(client, headers) == "en_attente_qcm"


def test_quiz_must_be_about_the_program_of_the_dossier(client, db):
    headers = _candidate(client, "qcm-autre@test.tn")
    _dossier(db, "qcm-autre@test.tn")

    response = _post(client, headers, REF, program="IIT-LIC-INFO")
    assert response.status_code == 409
    assert response.json()["code"] == "APPLICATION_PROGRAM_MISMATCH"

    user = db.scalar(select(User).where(User.email == "qcm-autre@test.tn"))
    result = start_interview(ToolContext(db=db, user=user),
                             StartInterviewParams(program_code="IIT-LIC-INFO", application_reference=REF))
    assert "formation choisie" in result["erreur"]


def test_changing_program_during_the_quiz_does_not_move_the_dossier(client, db):
    headers = _candidate(client, "qcm-change@test.tn")
    _dossier(db, "qcm-change@test.tn", status=ApplicationStatus.brouillon)
    session = _start(client, headers, REF)

    dossier = db.scalar(select(Application).where(Application.reference == REF))
    dossier.program_id = _program_id(db, "IIT-LIC-INFO")
    dossier.status = ApplicationStatus.en_attente_qcm
    db.commit()

    _finish(client, headers, session)
    assert _status(client, headers) == "en_attente_qcm"
