"""SA-63 : sécurité des actions de l'agent (confirmation par le backend, nouveaux contrôles, journal, limites)."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import BaseModel
from sqlalchemy import select

from app.agent.graph import MAX_CALLS_PER_STEP, run_agent
from app.agent.registry import EVERYONE, SIGNED_IN, ToolContext, ToolKind
from app.agent.security import PENDING_KEY, classify_reply
from app.agent.tools import REGISTRY
from app.core.config import settings
from app.db.models import Conversation
from app.db.models_agent import AgentToolCall
from app.llm.client import LLMResult, ToolCall, get_llm
from app.main import app
from tests.conftest import ADMIN, login, register, user_with_role
from tests.test_agent_graph import ScriptedLLM

API = "/api/v1"


class SlotParams(BaseModel):
    slot: str


@pytest.fixture()
def booking():
    """Action de démonstration : compte ses exécutions réelles."""
    executed = []

    def handler(context, params):
        executed.append((context.role, params.slot))
        return {"reservation": "confirmée", "creneau": params.slot}

    REGISTRY.tool("demo_booking", "Réserve un créneau (test)", params=SlotParams, kind=ToolKind.action,
                  roles=EVERYONE, confirmation="Je réserve le {slot} : tu confirmes ?")(handler)
    yield executed
    del REGISTRY.tools["demo_booking"]
    app.dependency_overrides.pop(get_llm, None)


def chat(client, session_id, llm, message, conversation_id=None, headers=None):
    app.dependency_overrides[get_llm] = lambda: llm
    r = client.post(f"{API}/chat/messages", json={"message": message, "conversation_id": conversation_id},
                    headers={"X-Session-Id": session_id, **(headers or {})})
    assert r.status_code == 200, r.text
    return r.json()


def propose(client, session_id):
    llm = ScriptedLLM(LLMResult("", "qwen", 1, [ToolCall("c1", "demo_booking", {"slot": "lundi 10h"})]))
    return chat(client, session_id, llm, "réserve-moi lundi 10h")["conversation_id"]


def journal(db):
    db.expire_all()
    rows = [(j.tool, j.status) for j in db.scalars(select(AgentToolCall).order_by(AgentToolCall.id))]
    db.rollback()  # une seule connexion SQLite en test : ne pas laisser de transaction ouverte
    return rows


# --- détection de l'accord : stricte, dans les 4 langues ------------------------------------------------------
@pytest.mark.parametrize("message", ["oui", "Oui !", "ok merci", "d'accord", "je confirme", "vas-y", "ey", "eyh behi",
                                     "mrigel", "bien sûr", "c'est bon", "نعم", "باهي", "yes"])
def test_yes(message):
    assert classify_reply(message) == "yes"


@pytest.mark.parametrize("message", ["non", "Non merci", "la", "lé", "laa merci", "pas maintenant", "laisse tomber",
                                     "annule", "لا", "no"])
def test_no(message):
    assert classify_reply(message) == "no"


@pytest.mark.parametrize("message", ["la licence ?", "oui mais c'est combien ?", "oui non", "chnowa el frais ?",
                                     "", "merci", "oui " * 8, "ok pour la prépa mais pas pour le rendez-vous"])
def test_unclear_is_never_a_yes(message):
    assert classify_reply(message) is None


# --- parcours complet dans le chat ---------------------------------------------------------------------------
def test_confirmed_action_is_executed_once(client, session_id, db, booking):
    cid = propose(client, session_id)
    assert booking == []  # rien d'exécuté au moment de la proposition
    llm = ScriptedLLM(LLMResult("C'est réservé pour lundi 10h.", "qwen", 1))
    reply = chat(client, session_id, llm, "ey behi", cid)
    assert reply["reply"] == "C'est réservé pour lundi 10h."
    assert booking == [("visitor", "lundi 10h")]
    note = llm.calls[0][0][0]["content"]
    assert "Le candidat a confirmé" in note and '"reservation": "confirmée"' in note
    assert journal(db) == [("demo_booking", "pending_confirmation"), ("demo_booking", "confirmed")]
    assert PENDING_KEY not in db.get(Conversation, uuid.UUID(cid)).memory
    db.rollback()

    # un 2e « oui » ne rejoue pas l'action
    chat(client, session_id, ScriptedLLM(LLMResult("De rien !", "qwen", 1)), "oui", cid)
    assert len(booking) == 1


def test_refusal_cancels(client, session_id, db, booking):
    cid = propose(client, session_id)
    llm = ScriptedLLM(LLMResult("D'accord, je n'ai rien réservé.", "qwen", 1))
    chat(client, session_id, llm, "non merci", cid)
    assert booking == [] and "n'a PAS été exécutée" in llm.calls[0][0][0]["content"]
    assert journal(db)[-1] == ("demo_booking", "cancelled")


def test_other_topic_drops_the_action(client, session_id, db, booking):
    cid = propose(client, session_id)
    chat(client, session_id, ScriptedLLM(LLMResult("La prépa dure 2 ans.", "qwen", 1)), "w el prepa kaddech ?", cid)
    chat(client, session_id, ScriptedLLM(LLMResult("Oui à quoi ?", "qwen", 1)), "oui", cid)  # trop tard : plus d'action
    assert booking == [] and journal(db)[-1] == ("demo_booking", "cancelled")


def test_expired_confirmation_is_not_executed(client, session_id, db, booking):
    cid = propose(client, session_id)
    conversation = db.get(Conversation, uuid.UUID(cid))
    old = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    conversation.memory = {**conversation.memory, PENDING_KEY: {**conversation.memory[PENDING_KEY], "created_at": old}}
    db.commit()
    llm = ScriptedLLM(LLMResult("Elle a expiré, on recommence ?", "qwen", 1))
    chat(client, session_id, llm, "oui", cid)
    assert booking == [] and journal(db)[-1] == ("demo_booking", "expired")


def test_tampered_or_disabled_action_is_rechecked(client, session_id, db, booking, monkeypatch):
    cid = propose(client, session_id)
    conversation = db.get(Conversation, uuid.UUID(cid))
    conversation.memory = {**conversation.memory, PENDING_KEY: {**conversation.memory[PENDING_KEY],
                                                                "arguments": {"slot": 42}}}
    db.commit()
    chat(client, session_id, ScriptedLLM(LLMResult("Problème.", "qwen", 1)), "oui", cid)
    assert booking == [] and journal(db)[-1] == ("demo_booking", "invalid")

    cid = propose(client, session_id)
    monkeypatch.setattr(settings, "agent_disabled_tools", ["demo_booking"])  # coupé entre-temps
    chat(client, session_id, ScriptedLLM(LLMResult("Indisponible.", "qwen", 1)), "oui", cid)
    assert booking == [] and journal(db)[-1] == ("demo_booking", "refused")


def test_role_is_rechecked_at_confirmation(client, db, booking):
    """Proposée à un candidat connecté, l'action est confirmée sans son jeton : refusée."""
    REGISTRY.tools["demo_booking"] = REGISTRY.tools["demo_booking"].__class__(
        **{**REGISTRY.tools["demo_booking"].__dict__, "roles": SIGNED_IN})
    register(client, "cand@test.tn")
    token = login(client, "cand@test.tn", "motdepasse1")
    llm = ScriptedLLM(LLMResult("", "qwen", 1, [ToolCall("c1", "demo_booking", {"slot": "lundi"})]))
    app.dependency_overrides[get_llm] = lambda: llm
    cid = client.post(f"{API}/chat/messages", json={"message": "réserve"}, headers=token).json()["conversation_id"]
    conversation = db.get(Conversation, uuid.UUID(cid))
    pending = conversation.memory[PENDING_KEY]
    db.rollback()
    # même action rejouée par un visiteur anonyme sur une autre conversation
    sid = client.post(f"{API}/sessions").json()["session_id"]
    other = chat(client, sid, ScriptedLLM(LLMResult("Bonjour", "qwen", 1)), "bonjour")["conversation_id"]
    other_conv = db.get(Conversation, uuid.UUID(other))
    other_conv.memory = {PENDING_KEY: pending}
    db.commit()
    chat(client, sid, ScriptedLLM(LLMResult("Connecte-toi.", "qwen", 1)), "oui", other)
    assert booking == [] and journal(db)[-1] == ("demo_booking", "refused")


# --- limites et journal --------------------------------------------------------------------------------------
def test_too_many_calls_in_one_step_are_ignored(db):
    calls = [ToolCall(f"c{i}", "list_institutions", {}) for i in range(MAX_CALLS_PER_STEP + 2)]
    llm = ScriptedLLM(LLMResult("", "qwen", 1, calls), LLMResult("ok", "qwen", 1))
    result = run_agent(llm, [{"role": "user", "content": "?"}], REGISTRY.executor(ToolContext(db=db)))
    assert len(result.tool_calls) == MAX_CALLS_PER_STEP
    tool_messages = [m for m in llm.calls[1][0] if m["role"] == "tool"]
    assert len(tool_messages) == MAX_CALLS_PER_STEP + 2 and "appel ignoré" in tool_messages[-1]["content"]


def test_oversized_arguments_are_refused(db):
    outcome = REGISTRY.executor(ToolContext(db=db)).execute(
        ToolCall("1", "search_programs", {"keyword": "x" * 50, "extra": "y" * 3000}))
    assert "trop longs" in outcome.content


def test_read_tools_are_journaled(client, session_id, db):
    llm = ScriptedLLM(LLMResult("", "qwen", 1, [ToolCall("c1", "list_institutions", {}),
                                                 ToolCall("c2", "inconnu", {})]), LLMResult("IIT, ISB", "qwen", 1))
    chat(client, session_id, llm, "quelles écoles ?")
    assert journal(db) == [("list_institutions", "executed"), ("inconnu", "refused")]
    app.dependency_overrides.pop(get_llm, None)


def test_tool_calls_endpoint(client, session_id, db):
    llm = ScriptedLLM(LLMResult("", "qwen", 1, [ToolCall("c1", "list_institutions", {})]), LLMResult("ok", "qwen", 1))
    chat(client, session_id, llm, "écoles ?")
    app.dependency_overrides.pop(get_llm, None)
    assert client.get(f"{API}/agent/tool-calls").status_code == 401
    assert client.get(f"{API}/agent/tool-calls", headers=user_with_role(client, "c@t.tn", "candidate")).status_code \
        == 403
    rows = client.get(f"{API}/agent/tool-calls", params={"status": "executed"}, headers=login(client, *ADMIN)).json()
    assert rows[0]["tool"] == "list_institutions" and rows[0]["role"] == "visitor" and rows[0]["kind"] == "read"


# --- boutons Confirmer / Annuler de l'interface (SA-83) ------------------------------------------------------
def test_proposed_action_is_announced_to_the_interface(client, session_id, booking):
    llm = ScriptedLLM(LLMResult("", "qwen", 1, [ToolCall("c1", "demo_booking", {"slot": "lundi 10h"})]))
    before = datetime.now(timezone.utc)
    reply = chat(client, session_id, llm, "réserve-moi lundi 10h")
    assert reply["reply"] == "Je réserve le lundi 10h : tu confirmes ?"
    assert reply["pending_action"]["name"] == "demo_booking"
    expires = datetime.fromisoformat(reply["pending_action"]["expires_at"])
    expires = expires if expires.tzinfo else expires.replace(tzinfo=timezone.utc)
    assert timedelta(minutes=9) < expires - before <= timedelta(minutes=11)

    # réponse ordinaire : pas de champ (contrat inchangé)
    other = chat(client, session_id, ScriptedLLM(LLMResult("La prépa dure 2 ans.", "qwen", 1)), "et la prépa ?",
                 reply["conversation_id"])
    assert "pending_action" not in other


@pytest.mark.parametrize("label, expected", [("Confirmer", "yes"), ("Annuler", "no")])
def test_button_labels_are_understood_by_the_backend(label, expected):
    # les boutons envoient ces mots : la décision passe par le même contrôle qu'un « oui » / « non » tapé
    assert classify_reply(label) == expected


def test_confirm_button_executes_and_cancel_button_does_not(client, session_id, db, booking):
    cid = propose(client, session_id)
    chat(client, session_id, ScriptedLLM(LLMResult("Rien de réservé.", "qwen", 1)), "Annuler", cid)
    assert booking == [] and journal(db)[-1] == ("demo_booking", "cancelled")

    cid = propose(client, session_id)
    chat(client, session_id, ScriptedLLM(LLMResult("C'est réservé.", "qwen", 1)), "Confirmer", cid)
    assert booking == [("visitor", "lundi 10h")]
    assert journal(db)[-1] == ("demo_booking", "confirmed")
