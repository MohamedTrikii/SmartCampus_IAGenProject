"""SA-67 : registre des outils de l'agent (déclaration, rôles, configuration, exécution contrôlée)."""
import json

import pytest
from pydantic import BaseModel, Field

from app.agent.graph import run_agent
from app.agent.registry import SIGNED_IN, VISITOR, ToolContext, ToolKind, ToolRegistry
from app.agent.tools import REGISTRY
from app.core.config import settings
from app.db.models import User, UserRole
from app.llm.client import LLMResult, ToolCall
from tests.conftest import ADMIN, login, user_with_role
from tests.test_agent_graph import ScriptedLLM

API = "/api/v1"


class SlotParams(BaseModel):
    slot: str = Field(min_length=3, description="Créneau choisi, ex. 2026-12-10 10:00")


@pytest.fixture()
def registry():
    reg = ToolRegistry()
    calls = []

    @reg.tool("public_info", "Information publique")
    def public_info(context, params):
        calls.append("public_info")
        return {"role": context.role, "ok": True}

    @reg.tool("book_appointment", "Réserve un rendez-vous", params=SlotParams, kind=ToolKind.action,
              roles=SIGNED_IN, confirmation="Je réserve le créneau du {slot} : tu confirmes ?")
    def book(context, params):
        calls.append("book_appointment")  # ne doit jamais être appelé par l'exécuteur

    @reg.tool("broken", "Outil en panne")
    def broken(context, params):
        raise RuntimeError("base indisponible")

    reg.calls = calls
    return reg


def candidate():
    return User(email="c@test.tn", full_name="C", role=UserRole.candidate)


def test_declaration_is_checked(registry):
    with pytest.raises(ValueError, match="confirmation"):
        registry.tool("act", "Action sans question", kind=ToolKind.action)
    with pytest.raises(ValueError, match="Rôles inconnus"):
        registry.tool("x", "x", roles=frozenset({"pirate"}))
    with pytest.raises(ValueError, match="déjà déclaré"):
        registry.tool("public_info", "doublon")(lambda c, p: None)


def test_tools_are_filtered_by_role(registry):
    visitor = ToolContext(db=None)
    assert visitor.role == VISITOR
    assert [t.name for t in registry.available(visitor)] == ["public_info", "broken"]
    assert "book_appointment" in [t.name for t in registry.available(ToolContext(db=None, user=candidate()))]


def test_disabled_tools_are_hidden_and_refused(registry, monkeypatch):
    monkeypatch.setattr(settings, "agent_disabled_tools", ["public_info"])
    executor = registry.executor(ToolContext(db=None))
    assert "public_info" not in [s["function"]["name"] for s in executor.schemas()]
    assert "n'existe pas" in executor.execute(ToolCall("1", "public_info", {})).content


def test_openai_schema_without_titles(registry):
    schema = registry.tools["book_appointment"].openai_schema()
    assert schema["type"] == "function" and schema["function"]["name"] == "book_appointment"
    assert "title" not in json.dumps(schema)
    assert schema["function"]["parameters"]["properties"]["slot"]["description"].startswith("Créneau")
    assert schema["function"]["parameters"]["required"] == ["slot"]


def test_read_tool_result_is_sent_to_llm_as_json(registry):
    outcome = registry.executor(ToolContext(db=None)).execute(ToolCall("1", "public_info", {}))
    assert json.loads(outcome.content) == {"role": "visitor", "ok": True} and not outcome.needs_confirmation


def test_executor_refusals_are_explained_to_the_llm(registry):
    executor = registry.executor(ToolContext(db=None))  # visiteur
    assert "n'existe pas" in executor.execute(ToolCall("1", "drop_database", {})).content
    assert "n'est pas autorisé" in executor.execute(ToolCall("2", "book_appointment", {"slot": "lundi 10h"})).content
    signed_in = registry.executor(ToolContext(db=None, user=candidate()))
    assert "Erreur de paramètres" in signed_in.execute(ToolCall("3", "book_appointment", {"slot": "x"})).content
    assert "indisponible" in executor.execute(ToolCall("4", "broken", {})).content


def test_action_is_never_executed_without_confirmation(registry):
    outcome = registry.executor(ToolContext(db=None, user=candidate())).execute(
        ToolCall("1", "book_appointment", {"slot": "10/12 à 10h"}))
    assert outcome.needs_confirmation and outcome.content == "Je réserve le créneau du 10/12 à 10h : tu confirmes ?"
    assert registry.calls == []


# --- registre de l'application ---------------------------------------------------------------------------------
def test_list_institutions_tool(db):
    outcome = REGISTRY.executor(ToolContext(db=db)).execute(ToolCall("1", "list_institutions", {}))
    assert [i["code"] for i in json.loads(outcome.content)] == ["IIT", "ISB"]


def test_agent_uses_registry_tools(db):
    llm = ScriptedLLM(LLMResult("", "scripted", 5, [ToolCall("c1", "list_institutions", {})]),
                      LLMResult("Il y a l'IIT et l'ISB.", "scripted", 5))
    result = run_agent(llm, [{"role": "system", "content": "s"}, {"role": "user", "content": "chnowa les écoles ?"}],
                       REGISTRY.executor(ToolContext(db=db)))
    assert result.reply == "Il y a l'IIT et l'ISB."
    assert "list_institutions" in [s["function"]["name"] for s in llm.calls[0][1]]
    assert '"code": "IIT"' in llm.calls[1][0][-1]["content"]


def test_tools_endpoint(client, monkeypatch):
    assert client.get(f"{API}/agent/tools").status_code == 401
    assert client.get(f"{API}/agent/tools", headers=user_with_role(client, "c@t.tn", "candidate")).status_code == 403
    admin = login(client, *ADMIN)
    tools = {t["name"]: t for t in client.get(f"{API}/agent/tools", headers=admin).json()}
    assert tools["list_institutions"]["kind"] == "read" and tools["list_institutions"]["enabled"] is True
    assert VISITOR in tools["list_institutions"]["roles"]
    monkeypatch.setattr(settings, "agent_disabled_tools", ["list_institutions"])
    tools = {t["name"]: t for t in client.get(f"{API}/agent/tools", headers=admin).json()}
    assert tools["list_institutions"]["enabled"] is False


def test_pre_registration_creates_draft_only_after_confirmation(
    db, candidate, application
):
    import json

    from sqlalchemy import select

    from app.agent.registry import ToolCall, ToolContext
    from app.agent.tools import REGISTRY
    from app.db.models import Program
    from app.db.models_workflow import Application, ApplicationStatus

    program = db.get(Program, application.program_id)
    assert program is not None

    executor = REGISTRY.executor(ToolContext(db=db, user=candidate))
    call = ToolCall(
        id="sa76-pre-registration",
        name="create_pre_registration",
        arguments={"program_code": program.code},
    )

    candidate_drafts = select(Application).where(
        Application.candidate_id == candidate.id,
        Application.status == ApplicationStatus.brouillon,
    )
    before_ids = {draft.id for draft in db.scalars(candidate_drafts)}

    pending = executor.execute(call)

    assert pending.needs_confirmation is True
    assert program.code in pending.content
    assert {draft.id for draft in db.scalars(candidate_drafts)} == before_ids

    confirmed = executor.execute_confirmed(call)

    result = json.loads(confirmed.content)
    new_drafts = [
        draft for draft in db.scalars(candidate_drafts)
        if draft.id not in before_ids
    ]
    assert len(new_drafts) == 1
    assert new_drafts[0].program_id == program.id
    assert new_drafts[0].reference == result["reference"]
    assert result["reference"].startswith("PRE-")
    assert result["statut"] == "brouillon"


def test_pre_registration_reports_create_application_value_error(
    db, candidate, application, monkeypatch
):
    from app.agent.registry import ToolCall, ToolContext
    from app.agent.tools import demarches
    from app.db.models import Program

    program = db.get(Program, application.program_id)
    assert program is not None

    def reject_application(*args, **kwargs):
        raise ValueError("Formation introuvable.")

    monkeypatch.setattr(demarches, "create_application", reject_application)
    executor = REGISTRY.executor(ToolContext(db=db, user=candidate))
    call = ToolCall(
        id="sa76-pre-registration-error",
        name="create_pre_registration",
        arguments={"program_code": program.code},
    )

    pending = executor.execute(call)
    assert pending.needs_confirmation is True

    result = executor.execute_confirmed(call)

    assert json.loads(result.content) == {
        "erreur": "Impossible de créer la préinscription : Formation introuvable."
    }
