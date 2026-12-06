"""SA-62 : l'agent branché sur POST /chat/messages (sélection et appel des outils), contrat d'API inchangé."""
import pytest
from pydantic import BaseModel
from sqlalchemy import select

from app.agent.registry import SIGNED_IN, EVERYONE, ToolKind
from app.agent.tools import REGISTRY
from app.core.config import settings
from app.db.models import Conversation, Message
from app.llm.client import LLMClient, LLMResult, LLMUnavailable, ToolCall, get_llm
from app.main import app
from tests.test_agent_graph import ScriptedLLM

API = "/api/v1"


def use(llm):
    app.dependency_overrides[get_llm] = lambda: llm
    return llm


@pytest.fixture(autouse=True)
def restore_llm():
    yield
    app.dependency_overrides.pop(get_llm, None)


def send(client, session_id, message, conversation_id=None):
    r = client.post(f"{API}/chat/messages", json={"message": message, "conversation_id": conversation_id},
                    headers={"X-Session-Id": session_id})
    return r


def test_agent_calls_a_tool_then_answers(client, session_id, db):
    llm = use(ScriptedLLM(LLMResult("", "qwen", 900, [ToolCall("c1", "search_programs", {"level": "prepa"})]),
                          LLMResult("La prépa de l'IIT dure 2 ans.", "qwen", 1100)))
    r = send(client, session_id, "chnowa el prepa eli 3andkom ?")
    assert r.status_code == 200 and r.json()["reply"] == "La prépa de l'IIT dure 2 ans."
    assert set(r.json()) == {"conversation_id", "reply", "language"}  # contrat de l'API inchangé

    messages, tools = llm.calls[0]
    assert "search_programs" in {t["function"]["name"] for t in tools}
    assert "UTILISATION DES OUTILS" in messages[0]["content"]
    assert '"IIT-PREPA"' in llm.calls[1][0][-1]["content"]  # résultat de l'outil renvoyé au LLM
    # seuls le message du candidat et la réponse finale sont enregistrés, avec la latence totale
    saved = db.scalars(select(Message).order_by(Message.created_at)).all()
    assert [(m.role.value, m.content) for m in saved] == [("user", "chnowa el prepa eli 3andkom ?"),
                                                          ("assistant", "La prépa de l'IIT dure 2 ans.")]
    assert saved[1].latency_ms == 2000 and saved[1].model == "qwen"


def test_history_does_not_contain_tool_messages(client, session_id):
    llm = use(ScriptedLLM(LLMResult("", "qwen", 1, [ToolCall("c1", "list_institutions", {})]),
                          LLMResult("IIT et ISB.", "qwen", 1), LLMResult("Avec plaisir.", "qwen", 1)))
    cid = send(client, session_id, "quelles écoles ?").json()["conversation_id"]
    send(client, session_id, "merci", cid)
    assert [m["role"] for m in llm.calls[2][0]] == ["system", "user", "assistant", "user"]


def test_agent_disabled_is_the_sprint1_chat(client, session_id, monkeypatch):
    monkeypatch.setattr(settings, "agent_enabled", False)
    llm = use(ScriptedLLM(LLMResult("Bonjour", "qwen", 1)))
    assert send(client, session_id, "salut").json()["reply"] == "Bonjour"
    assert llm.calls[0][1] is None and "UTILISATION DES OUTILS" not in llm.calls[0][0][0]["content"]


def test_model_without_tool_support_falls_back(client, session_id):
    class NoToolsModel(LLMClient):
        def __init__(self):
            super().__init__("fake")
            self.calls = []

        def chat(self, messages, tools=None):
            self.calls.append(tools)
            if tools:
                raise LLMUnavailable("HTTPStatusError", 400)  # Ollama : « model does not support tools »
            return LLMResult("Réponse sans outils", "petit-modele", 1)

    llm = use(NoToolsModel())
    r = send(client, session_id, "salut")
    assert r.status_code == 200 and r.json()["reply"] == "Réponse sans outils"
    assert llm.calls[0] is not None and llm.calls[1] is None


def test_llm_down_is_503_and_nothing_saved(client, session_id, db):
    class Down(LLMClient):
        def chat(self, messages, tools=None):
            raise LLMUnavailable("ConnectError")

    use(Down("openai"))
    r = send(client, session_id, "salut")
    assert r.status_code == 503 and r.json()["code"] == "LLM_UNAVAILABLE"
    assert db.scalars(select(Message)).all() == []


def test_profile_from_orientation_tool_is_saved(client, session_id, db):
    use(ScriptedLLM(LLMResult("", "qwen", 1, [ToolCall("c1", "evaluate_orientation",
                                                       {"bac_section": "Mathématiques", "bac_average": 15})]),
                    LLMResult("Tu peux viser la prépa.", "qwen", 1)))
    send(client, session_id, "3andi bac math b 15")
    db.expire_all()
    assert db.scalar(select(Conversation)).memory["profile"] == {"bac_section": "Mathématiques", "bac_average": 15}


class SlotParams(BaseModel):
    slot: str


@pytest.fixture()
def demo_action():
    """Action de démonstration (les vraies arrivent avec les services de préinscription et de rendez-vous)."""
    REGISTRY.tool("demo_booking", "Réserve un créneau (test)", params=SlotParams, kind=ToolKind.action,
                  roles=EVERYONE, confirmation="Je réserve le {slot} : tu confirmes ?")(lambda c, p: "réservé")
    yield
    del REGISTRY.tools["demo_booking"]


def test_action_waits_for_confirmation(client, session_id, db, demo_action):
    llm = use(ScriptedLLM(LLMResult("", "qwen", 1, [ToolCall("c1", "demo_booking", {"slot": "lundi 10h"})])))
    r = send(client, session_id, "réserve-moi lundi 10h")
    assert r.json()["reply"] == "Je réserve le lundi 10h : tu confirmes ?" and len(llm.calls) == 1
    db.expire_all()
    pending = db.scalar(select(Conversation)).memory["pending_action"]
    assert pending["name"] == "demo_booking" and pending["arguments"] == {"slot": "lundi 10h"}
    assert "created_at" in pending  # pour l'expiration de la confirmation (SA-63)


def test_signed_in_tools_are_hidden_from_visitors(client, session_id, demo_action):
    REGISTRY.tools["demo_booking"] = REGISTRY.tools["demo_booking"].__class__(
        **{**REGISTRY.tools["demo_booking"].__dict__, "roles": SIGNED_IN})
    llm = use(ScriptedLLM(LLMResult("Connecte-toi d'abord.", "qwen", 1)))
    send(client, session_id, "réserve-moi lundi 10h")
    assert "demo_booking" not in {t["function"]["name"] for t in llm.calls[0][1]}


def test_chat_creates_pre_registration_only_after_yes(client, session_id, db):
    from uuid import UUID

    from app.db.models import Program
    from app.db.models_workflow import Application, ApplicationStatus
    from conftest import login, register

    email = "sa76-chat@test.tn"
    password = "motdepasse1"
    candidate_id = UUID(register(client, email, password)["id"])
    headers = {**login(client, email, password), "X-Session-Id": session_id}

    program_code = "IIT-LIC-INFO"
    program_id = db.scalar(
        select(Program.id).where(Program.code == program_code)
    )
    assert program_id is not None

    candidate_applications = select(Application).where(
        Application.candidate_id == candidate_id
    )
    assert db.scalars(candidate_applications).all() == []
    db.rollback()

    use(
        ScriptedLLM(
            LLMResult(
                "", "qwen", 1,
                [
                    ToolCall(
                        "c1",
                        "create_pre_registration",
                        {"program_code": program_code},
                    )
                ],
            ),
            LLMResult("Ton brouillon de préinscription a été créé.", "qwen", 1),
        )
    )

    proposed = client.post(
        f"{API}/chat/messages",
        json={"message": f"Je veux me préinscrire à la formation {program_code}"},
        headers=headers,
    )
    assert proposed.status_code == 200, proposed.text
    proposal = proposed.json()
    assert proposal["reply"] == (
        f"Veux-tu créer un brouillon de préinscription pour la formation {program_code} ?"
    )
    assert db.scalars(candidate_applications).all() == []
    db.rollback()

    confirmed = client.post(
        f"{API}/chat/messages",
        json={"message": "oui", "conversation_id": proposal["conversation_id"]},
        headers=headers,
    )
    assert confirmed.status_code == 200, confirmed.text

    drafts = db.scalars(candidate_applications).all()
    assert len(drafts) == 1
    assert drafts[0].status == ApplicationStatus.brouillon
    assert drafts[0].program_id == program_id
    assert drafts[0].reference.startswith("PRE-")

    conversation = db.get(Conversation, UUID(proposal["conversation_id"]))
    assert conversation is not None
    assert "pending_action" not in (conversation.memory or {})
    
    
def test_chat_books_appointment_only_after_yes(client, session_id, db, application):
    from datetime import datetime, timedelta, timezone
    from uuid import UUID

    from app.db.models import User
    from app.db.models_workflow import (
        ApplicationStatus,
        Appointment,
        AppointmentStatus,
        AvailabilitySlot,
    )
    from conftest import ADMIN, login, register

    email = "sa76-rdv-chat@test.tn"
    password = "motdepasse1"
    db.commit()  # Termine la transaction ouverte par la fixture application.
    candidate_id = UUID(register(client, email, password)["id"])
    headers = {**login(client, email, password), "X-Session-Id": session_id}

    interviewer_id = db.scalar(select(User.id).where(User.email == ADMIN[0]))
    assert interviewer_id is not None

    application.candidate_id = candidate_id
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
    application_id = application.id
    reference = application.reference
    slot_id = slot.id
    db.commit()

    arguments = {"application_reference": reference, "slot_id": slot_id}
    use(
        ScriptedLLM(
            LLMResult("", "qwen", 1, [ToolCall("c1", "book_appointment", arguments)]),
            LLMResult("Ton rendez-vous est en attente.", "qwen", 1),
        )
    )

    appointments = select(Appointment).where(
        Appointment.application_id == application_id
    )
    proposed = client.post(
        f"{API}/chat/messages",
        json={"message": f"Réserve le créneau {slot_id} pour mon dossier {reference}."},
        headers=headers,
    )
    assert proposed.status_code == 200, proposed.text
    proposal = proposed.json()
    assert proposal["reply"] == (
        f"Confirmes-tu la réservation du créneau n°{slot_id} "
        f"pour le dossier {reference} ?"
    )
    assert db.scalars(appointments).all() == []
    assert db.get(AvailabilitySlot, slot_id).is_booked is False
    db.rollback()

    confirmed = client.post(
        f"{API}/chat/messages",
        json={"message": "oui", "conversation_id": proposal["conversation_id"]},
        headers=headers,
    )
    assert confirmed.status_code == 200, confirmed.text

    appointment = db.scalars(appointments).one()
    assert appointment.slot_id == slot_id
    assert appointment.status == AppointmentStatus.en_attente
    assert db.get(AvailabilitySlot, slot_id).is_booked is True
    db.refresh(application)
    assert application.status == ApplicationStatus.entretien_planifie

    conversation = db.get(Conversation, UUID(proposal["conversation_id"]))
    assert conversation is not None
    assert "pending_action" not in (conversation.memory or {})
