import json

import pytest
from sqlalchemy import select

from app.agent.registry import VISITOR, ToolContext, ToolKind
from app.agent.tools import REGISTRY
from app.db.models import Conversation, Program
from app.db.models_workflow import Application, ApplicationStatus, CompetencyReport, InterviewSession
from app.domain.workflow import make_reference
from app.llm.client import LLMClient, LLMResult, LLMUnavailable, ToolCall, get_llm
from app.main import app
from tests.conftest import ADMIN, login, register, user_with_role
from tests.test_agent_graph import ScriptedLLM

API = "/api/v1"

BANK_QUESTIONS = [
    {
        "dimension": "connaissances",
        "question_type": "choix_unique",
        "difficulty": "facile",
        "prompt": "Quel outil permet de versionner le code source ?",
        "options": ["Git", "HTTP", "DNS"],
        "max_score": "4",
        "reference_answers": [
            {"answer_text": "Git", "is_correct": True},
            {"answer_text": "HTTP", "is_correct": False},
        ],
        "criteria": [],
    },
    {
        "dimension": "connaissances",
        "question_type": "choix_multiple",
        "difficulty": "moyenne",
        "prompt": "Quels protocoles appartiennent à la couche application ?",
        "options": ["HTTP", "DNS", "TCP"],
        "max_score": "6",
        "reference_answers": [
            {"answer_text": "HTTP", "is_correct": True},
            {"answer_text": "DNS", "is_correct": True},
            {"answer_text": "TCP", "is_correct": False},
        ],
        "criteria": [],
    },
    {
        "dimension": "motivation",
        "question_type": "ouverte",
        "difficulty": "moyenne",
        "prompt": "Expliquez votre projet professionnel et pourquoi vous visez cette filière.",
        "options": [],
        "max_score": "10",
        "reference_answers": [{"answer_text": "Projet cohérent lié à l'ingénierie logicielle et aux systèmes."}],
        "criteria": [
            {"name": "Cohérence", "description": "Lien entre parcours et objectifs", "max_points": "5", "position": 0},
            {"name": "Clarté", "description": "Exemples concrets et précision", "max_points": "5", "position": 1},
        ],
    },
]


def _seed_question_bank(client, headers):
    for q in BANK_QUESTIONS:
        res = client.post(f"{API}/programs/IIT-ING-GI/question-bank", json=q, headers=headers)
        assert res.status_code == 201, res.text


def test_interview_requires_candidate_and_keeps_reference_answers_hidden(client):
    assert client.post(f"{API}/interviews/sessions", json={"program_code": "IIT-ING-GI"}).status_code == 401
    admin = login(client, *ADMIN)
    assert client.post(
        f"{API}/interviews/sessions", json={"program_code": "IIT-ING-GI"}, headers=admin
    ).status_code == 403

    _seed_question_bank(client, admin)
    cand = register(client, "cand-interview@test.tn")
    headers = login(client, cand["email"], "motdepasse1")

    started = client.post(
        f"{API}/interviews/sessions",
        json={"program_code": "IIT-ING-GI", "num_questions": 4},
        headers=headers,
    )
    assert started.status_code == 201, started.text
    session = started.json()
    assert session["status"] == "en_cours"
    assert session["total_questions"] == 4  # 3 de la banque + 1 générée en complément
    assert session["current_index"] == 0
    assert "reference_answers" not in json.dumps(session)

    # Un second appel reprend la session en cours sans la dupliquer
    resumed = client.post(
        f"{API}/interviews/sessions",
        json={"program_code": "IIT-ING-GI", "num_questions": 4},
        headers=headers,
    )
    assert resumed.status_code == 201
    assert resumed.json()["id"] == session["id"]


def test_interactive_interview_follow_up_scoring_and_unreliable_detection(client):
    admin = login(client, *ADMIN)
    _seed_question_bank(client, admin)
    cand = register(client, "cand-flow@test.tn")
    headers = login(client, cand["email"], "motdepasse1")

    session = client.post(
        f"{API}/interviews/sessions",
        json={"program_code": "IIT-ING-GI", "num_questions": 3},
        headers=headers,
    ).json()
    sid = session["id"]
    order = []

    # Parcourt les 3 questions dans l'ordre sélectionné
    while True:
        cur = client.get(f"{API}/interviews/sessions/{sid}", headers=headers).json()["current_question"]
        order.append(cur["question_type"])
        if cur["question_type"] == "choix_unique":
            step = client.post(
                f"{API}/interviews/sessions/{sid}/answers", json={"answer_text": "Git"}, headers=headers
            ).json()
        elif cur["question_type"] == "choix_multiple":
            # Réponse volontairement ambiguë/non reconnue -> doit être signalée non fiable
            step = client.post(
                f"{API}/interviews/sessions/{sid}/answers", json={"answer_text": "peut-etre quelque chose"}, headers=headers
            ).json()
        else:
            # Réponse trop courte -> déclenche une relance (SA-79), puis développement
            first = client.post(
                f"{API}/interviews/sessions/{sid}/answers", json={"answer_text": "Ingénieur"}, headers=headers
            ).json()
            assert first["action"] == "follow_up"
            assert first["follow_up_prompt"]
            step = client.post(
                f"{API}/interviews/sessions/{sid}/answers",
                json={"answer_text": "Je souhaite devenir ingénieur logiciel grâce à des projets concrets et une solide formation."},
                headers=headers,
            ).json()

        if step["action"] == "completed":
            report = step["report"]
            break

    assert set(order) == {"choix_unique", "choix_multiple", "ouverte"}
    assert step["session"]["status"] == "termine"
    assert report is not None
    assert report["unreliable_count"] == 1
    assert report["evaluation_source"] == "grille"
    assert "aucune décision" in report["disclaimer"].lower()
    assert "relecture manuelle" in report["summary_for_teacher"]

    evals = {e["question_type"]: e for e in report["question_evaluations"]}
    assert evals["choix_unique"]["score"] == "4.00"
    assert evals["choix_multiple"]["unreliable"] is True
    assert evals["choix_multiple"]["score"] is None
    assert evals["ouverte"]["score"] is not None
    assert len(evals["ouverte"]["criteria_scores"]) == 2


def test_llm_evaluation_clamps_criteria_and_teacher_scope(client, db):
    admin = login(client, *ADMIN)
    _seed_question_bank(client, admin)
    # un QCM lié à un dossier compte au moins 5 questions, même si le candidat en demande 3
    for n in (1, 2):
        extra = {**BANK_QUESTIONS[0], "prompt": f"{BANK_QUESTIONS[0]['prompt']} (variante {n})"}
        assert client.post(f"{API}/programs/IIT-ING-GI/question-bank", json=extra, headers=admin).status_code == 201

    cand = register(client, "cand-llm-eval@test.tn")
    headers = login(client, cand["email"], "motdepasse1")
    other = register(client, "cand-other@test.tn")
    other_headers = login(client, other["email"], "motdepasse1")
    teacher_iit = user_with_role(client, "teacher-iit@test.tn", "academic_iit")
    teacher_isb = user_with_role(client, "teacher-isb@test.tn", "academic_isb")
    interviewer = user_with_role(client, "interviewer@test.tn", "interviewer")

    # Dossier lié en attente de QCM -> passera à prete_entretien via workflow.py
    from app.db.models import User

    cand_user = db.scalar(select(User).where(User.email == "cand-llm-eval@test.tn"))
    program = db.scalar(select(Program).where(Program.code == "IIT-ING-GI"))
    app_ = Application(
        reference=make_reference("PRE", 99, 2026),
        candidate_id=cand_user.id,
        program_id=program.id,
        status=ApplicationStatus.en_attente_qcm,
    )
    db.add(app_)
    db.commit()
    app_ref = app_.reference
    db.close()

    session = client.post(
        f"{API}/interviews/sessions",
        json={"program_code": "IIT-ING-GI", "application_reference": app_ref, "num_questions": 3},
        headers=headers,
    ).json()
    sid = session["id"]

    class MockEvalLLM(LLMClient):
        def __init__(self):
            super().__init__("openai")

        def chat(self, messages, tools=None):
            return LLMResult(
                json.dumps(
                    {
                        "unreliable": False,
                        "unreliable_reason": None,
                        "criteria_scores": [
                            {"name": "Cohérence", "awarded_points": 99, "comment": "Très cohérent"},
                            {"name": "Clarté", "awarded_points": 4.5, "comment": "Clair et structuré"},
                        ],
                        "feedback": "Très bonne présentation du projet.",
                    }
                ),
                "qwen2.5:7b-instruct",
                90,
            )

    app.dependency_overrides[get_llm] = lambda: MockEvalLLM()
    try:
        while True:
            cur = client.get(f"{API}/interviews/sessions/{sid}", headers=headers).json()["current_question"]
            if cur is None:
                break
            ans = (
                "Git"
                if cur["question_type"] == "choix_unique"
                else ("HTTP, DNS" if cur["question_type"] == "choix_multiple" else "Mon objectif est l'architecture logicielle et les systèmes distribués.")
            )
            step = client.post(
                f"{API}/interviews/sessions/{sid}/answers",
                json={"answer_text": ans, "allow_follow_up": False},
                headers=headers,
            ).json()
            if step["action"] == "completed":
                report = step["report"]
                break
    finally:
        app.dependency_overrides.pop(get_llm, None)

    assert report["evaluation_source"] == "llm_et_grille"
    open_eval = next(e for e in report["question_evaluations"] if e["question_type"] == "ouverte")
    # 99 borné au max_points (5.00) + 4.50 = 9.50 / 10.00
    assert open_eval["score"] == "9.50"
    assert report["total_score"] == "27.50"
    assert report["max_score"] == "28.00"
    assert report["level_assessment"] == "avance"

    # Le dossier lié passe à prete_entretien (jamais acceptee/refusee)
    db.expire_all()
    updated_app = db.scalar(select(Application).where(Application.reference == app_ref))
    assert updated_app.status == ApplicationStatus.prete_entretien
    db.close()

    # Contrôles d'accès enseignant / candidat
    rid = report["id"]
    assert client.get(f"{API}/interviews/reports", headers=headers).status_code == 403
    assert client.get(f"{API}/interviews/sessions/{sid}/report", headers=other_headers).status_code == 404
    assert client.get(f"{API}/interviews/reports/{rid}", headers=teacher_isb).status_code == 403
    assert client.get(f"{API}/interviews/reports/{rid}", headers=teacher_iit).status_code == 200
    assert len(client.get(f"{API}/interviews/reports", headers=interviewer).json()) == 1


def test_all_unreliable_answers_and_abandon(client):
    cand = register(client, "cand-unreliable@test.tn")
    headers = login(client, cand["email"], "motdepasse1")

    # Aucune question en banque -> génère des questions de repli (ouverte)
    s1 = client.post(
        f"{API}/interviews/sessions",
        json={"program_code": "IIT-PREPA", "num_questions": 2},
        headers=headers,
    ).json()
    for bad in ("???", "ok"):
        step = client.post(
            f"{API}/interviews/sessions/{s1['id']}/answers",
            json={"answer_text": bad, "allow_follow_up": False},
            headers=headers,
        ).json()
    assert step["action"] == "completed"
    assert step["report"]["unreliable_count"] == 2
    assert step["report"]["level_assessment"] == "non_evaluable"

    # Abandon d'une nouvelle session
    s2 = client.post(
        f"{API}/interviews/sessions",
        json={"program_code": "IIT-PREPA", "num_questions": 2},
        headers=headers,
    ).json()
    abandoned = client.post(f"{API}/interviews/sessions/{s2['id']}/abandon", headers=headers)
    assert abandoned.status_code == 200 and abandoned.json()["status"] == "abandonne"
    assert (
        client.post(
            f"{API}/interviews/sessions/{s2['id']}/answers", json={"answer_text": "test"}, headers=headers
        ).status_code
        == 409
    )


def test_chat_agent_conducts_interactive_interview(client, session_id, db):
    # Un visiteur anonyme n'a pas accès aux outils d'entretien
    visitor_tools = {t.name for t in REGISTRY.available(ToolContext(db=db))}
    assert "start_interview" not in visitor_tools
    assert VISITOR not in REGISTRY.tools["start_interview"].roles
    assert REGISTRY.tools["start_interview"].kind == ToolKind.action
    db.close()

    cand = register(client, "chat-interview@test.tn")
    headers = login(client, cand["email"], "motdepasse1")

    agent_turns = [
        LLMResult("", "qwen", 10, [ToolCall("c1", "start_interview", {"program_code": "IIT-ING-GI", "num_questions": 1})]),
        LLMResult("Question 1 : quels concepts associez-vous à cette filière ?", "qwen", 10),
        LLMResult("", "qwen", 10, [ToolCall("c2", "submit_interview_answer", {"answer_text": "Architecture"})]),
        LLMResult("Peux-tu préciser ta réponse avec un exemple ?", "qwen", 10),
        LLMResult(
            "",
            "qwen",
            10,
            [
                ToolCall(
                    "c3",
                    "submit_interview_answer",
                    {"answer_text": "L'architecture logicielle, les bases de données et les systèmes distribués."},
                )
            ],
        ),
        LLMResult("Merci, ton entretien est terminé et le bilan indicatif est prêt.", "qwen", 10),
    ]

    class ChatInterviewLLM(LLMClient):
        def __init__(self):
            super().__init__("openai")

        def chat(self, messages, tools=None):
            if tools is not None:
                return agent_turns.pop(0)
            sys_prompt = messages[0]["content"]
            if "interview designer" in sys_prompt:
                return LLMResult(
                    json.dumps(
                        {
                            "questions": [
                                {
                                    "dimension": "connaissances",
                                    "difficulty": "moyenne",
                                    "prompt": "Quels concepts associez-vous à cette filière ?",
                                    "reference_answer": "Architecture logicielle, bases de données, systèmes distribués.",
                                    "criteria": [
                                        {
                                            "name": "Concepts clés",
                                            "description": "Cite des concepts pertinents de la filière.",
                                            "max_points": 10.0,
                                        }
                                    ],
                                }
                            ]
                        }
                    ),
                    "qwen",
                    10,
                )
            if "follow-up question" in sys_prompt:
                return LLMResult("Peux-tu préciser ta réponse avec un exemple concret ?", "qwen", 10)
            if "grading" in sys_prompt:
                return LLMResult(
                    json.dumps(
                        {
                            "unreliable": False,
                            "unreliable_reason": None,
                            "criteria_scores": [
                                {"name": "Concepts clés", "awarded_points": 8.5, "comment": "Bonne réponse développée."}
                            ],
                            "feedback": "Réponse claire et pertinente.",
                        }
                    ),
                    "qwen",
                    10,
                )
            return agent_turns.pop(0)

    app.dependency_overrides[get_llm] = lambda: ChatInterviewLLM()
    try:
        r1 = client.post(
            f"{API}/chat/messages",
            json={"message": "Je veux passer mon entretien pour IIT-ING-GI"},
            headers={"X-Session-Id": session_id, **headers},
        )
        assert r1.status_code == 200, r1.text
        cid = r1.json()["conversation_id"]
        # start_interview est une action (SA-63) : le backend demande d'abord l'accord du candidat
        assert "confirmez-vous" in r1.json()["reply"].lower()
        assert db.scalar(select(InterviewSession.id)) is None
        db.rollback()

        confirmed = client.post(
            f"{API}/chat/messages",
            json={"message": "oui", "conversation_id": cid},
            headers={"X-Session-Id": session_id, **headers},
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["reply"].startswith("Question 1")

        r2 = client.post(
            f"{API}/chat/messages",
            json={"message": "Architecture", "conversation_id": cid},
            headers={"X-Session-Id": session_id, **headers},
        )
        assert r2.status_code == 200, r2.text

        r3 = client.post(
            f"{API}/chat/messages",
            json={
                "message": "L'architecture logicielle, les bases de données et les systèmes distribués.",
                "conversation_id": cid,
            },
            headers={"X-Session-Id": session_id, **headers},
        )
        assert r3.status_code == 200, r3.text
    finally:
        app.dependency_overrides.pop(get_llm, None)

    reports = db.scalars(select(CompetencyReport)).all()
    assert len(reports) == 1
    assert reports[0].unreliable_count == 0
    assert "aucune décision" in reports[0].disclaimer.lower()
    conv = db.get(Conversation, reports[0].interview_session.conversation_id)
    assert "interview_session_id" not in (conv.memory or {})
