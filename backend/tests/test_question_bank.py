import pytest

from tests.conftest import ADMIN, login, register, user_with_role

API = "/api/v1"

SINGLE_CHOICE = {
    "dimension": "connaissances",
    "question_type": "choix_unique",
    "difficulty": "moyenne",
    "prompt": "Quel outil permet de versionner le code source ?",
    "options": ["Git", "HTTP", "DNS"],
    "max_score": "2",
    "reference_answers": [
        {"answer_text": "Git", "is_correct": True},
        {"answer_text": "HTTP", "is_correct": False},
    ],
    "criteria": [],
}

OPEN_QUESTION = {
    "dimension": "connaissances",
    "question_type": "ouverte",
    "difficulty": "difficile",
    "prompt": "Expliquez comment protéger une API.",
    "options": [],
    "max_score": "10",
    "reference_answers": [{"answer_text": "Authentification, autorisation et validation des entrées."}],
    "criteria": [
        {"name": "Authentification", "description": "Identifie l'appelant.", "max_points": "4", "position": 0},
        {"name": "Autorisation", "description": "Contrôle les permissions.", "max_points": "3", "position": 1},
        {"name": "Validation", "description": "Valide les données entrantes.", "max_points": "3", "position": 2},
    ],
}


def _create(client, body, headers):
    response = client.post(f"{API}/programs/IIT-ING-GI/question-bank", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_question_bank_requires_manager_role(client):
    assert client.get(f"{API}/question-bank").status_code == 401
    candidate = register(client, "question-candidate@test.tn")
    headers = login(client, candidate["email"], "motdepasse1")
    response = client.post(f"{API}/programs/IIT-ING-GI/question-bank", json=SINGLE_CHOICE, headers=headers)
    assert response.status_code == 403


def test_manager_creates_lists_updates_and_deletes_program_question_bank(client):
    admin = login(client, *ADMIN)
    created = _create(client, SINGLE_CHOICE, admin)
    assert created["program_code"] == "IIT-ING-GI"
    assert created["difficulty"] == "moyenne"
    assert len(created["reference_answers"]) == 2
    assert created["criteria"] == []

    listed = client.get(
        f"{API}/question-bank",
        params={"program_code": "IIT-ING-GI", "difficulty": "moyenne"},
        headers=admin,
    )
    assert listed.status_code == 200
    assert [question["id"] for question in listed.json()] == [created["id"]]

    updated = client.put(
        f"{API}/question-bank/{created['id']}",
        json={**OPEN_QUESTION, "difficulty": "facile"},
        headers=admin,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["question_type"] == "ouverte"
    assert updated.json()["difficulty"] == "facile"
    assert sum(float(criterion["max_points"]) for criterion in updated.json()["criteria"]) == 10

    deleted = client.delete(f"{API}/question-bank/{created['id']}", headers=admin)
    assert deleted.status_code == 204
    missing = client.get(f"{API}/question-bank/{created['id']}", headers=admin)
    assert missing.status_code == 404


@pytest.mark.parametrize(
    "body, fragment",
    [
        ({**SINGLE_CHOICE, "reference_answers": []}, "réponse de référence"),
        (
            {
                **SINGLE_CHOICE,
                "reference_answers": [
                    {"answer_text": "Git", "is_correct": True},
                    {"answer_text": "DNS", "is_correct": True},
                ],
            },
            "exactement une",
        ),
        ({**SINGLE_CHOICE, "options": ["Git"]}, "au moins deux"),
        ({**OPEN_QUESTION, "criteria": OPEN_QUESTION["criteria"][:1]}, "égale au barème maximal"),
        (
            {
                **SINGLE_CHOICE,
                "reference_answers": [{"answer_text": "Autre", "is_correct": True}],
            },
            "doit correspondre",
        ),
    ],
)
def test_invalid_question_scoring_configuration_is_rejected(client, body, fragment):
    admin = login(client, *ADMIN)
    response = client.post(f"{API}/programs/IIT-ING-GI/question-bank", json=body, headers=admin)
    assert response.status_code == 422
    messages = " ".join(error["message"] for error in response.json()["errors"])
    assert fragment in messages


def test_academic_managers_are_limited_to_their_program_scope(client):
    iit_manager = user_with_role(client, "academic-iit-questions@test.tn", "academic_iit")
    isb_manager = user_with_role(client, "academic-isb-questions@test.tn", "academic_isb")
    created = _create(client, SINGLE_CHOICE, iit_manager)

    assert client.get(f"{API}/question-bank/{created['id']}", headers=isb_manager).status_code == 404
    response = client.post(
        f"{API}/programs/IIT-ING-GI/question-bank", json=SINGLE_CHOICE, headers=isb_manager
    )
    assert response.status_code == 403
    assert response.json()["code"] == "OUT_OF_SCOPE"


def test_question_bank_accepts_program_specific_questions_and_rejects_unknown_program(client):
    admin = login(client, *ADMIN)
    non_engineering = client.post(
        f"{API}/programs/IIT-LIC-INFO/question-bank", json=SINGLE_CHOICE, headers=admin
    )
    assert non_engineering.status_code == 201
    assert non_engineering.json()["program_code"] == "IIT-LIC-INFO"
    missing = client.post(f"{API}/programs/UNKNOWN/question-bank", json=SINGLE_CHOICE, headers=admin)
    assert missing.status_code == 404
