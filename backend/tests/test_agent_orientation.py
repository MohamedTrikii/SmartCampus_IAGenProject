"""SA-66 : parcours d'orientation personnalisée (outil evaluate_orientation + profil retenu en mémoire).

Les règles et frais sont des données de test, pas des données officielles.
"""
import json

import pytest
from sqlalchemy import select

from app.agent.graph import run_agent
from app.agent.prompts import agent_instructions
from app.agent.registry import ToolContext
from app.agent.tools import REGISTRY
from app.db.models import Conversation
from app.llm.client import LLMResult, ToolCall
from tests.conftest import ADMIN, login
from tests.test_agent_graph import ScriptedLLM

API = "/api/v1"
PREPA_MATH = {"kind": "eligibility", "name": "Prépa : bac Mathématiques", "program_level": "prepa",
              "field": "bac_section", "operator": "in", "value": ["Mathématiques"],
              "message": "La prépa est réservée aux bacheliers Mathématiques."}
ASK_SECTION = {"kind": "required_info", "name": "Section", "field": "bac_section", "priority": 10,
               "question": "Chnowa section mte3ek fil bac ?"}
ASK_AVERAGE = {"kind": "required_info", "name": "Moyenne", "field": "bac_average", "priority": 20}
FULL_PAYMENT = {"kind": "discount", "name": "Paiement en une fois", "field": "payment_mode", "operator": "eq",
                "value": "full", "discount_percent": "10"}


@pytest.fixture()
def rules(client):
    admin = login(client, *ADMIN)
    for body in (PREPA_MATH, ASK_SECTION, ASK_AVERAGE):
        assert client.post(f"{API}/rules", json=body, headers=admin).status_code == 201
    return admin


@pytest.fixture()
def conversation(client, session_id, db):
    client.post(f"{API}/chat/messages", json={"message": "Bonjour"}, headers={"X-Session-Id": session_id})
    return db.scalar(select(Conversation))


def evaluate(db, conversation=None, **arguments):
    executor = REGISTRY.executor(ToolContext(db=db, conversation=conversation))
    return json.loads(executor.execute(ToolCall("1", "evaluate_orientation", arguments)).content)


def test_missing_information_gives_questions_in_priority_order(db, rules):
    result = evaluate(db, program_codes=["IIT-PREPA"])
    assert result["questions_a_poser"][0] == "Chnowa section mte3ek fil bac ?"
    assert len(result["questions_a_poser"]) == 2 and "première question" in result["consigne"]
    assert result["formations"][0]["statut"] == "a_completer"
    assert "décision d'admission" in result["avertissement"]


def test_profile_is_remembered_between_messages(db, rules, conversation):
    first = evaluate(db, conversation, bac_section="Mathématiques", program_codes=["IIT-PREPA"])
    assert first["questions_a_poser"] == [first["questions_a_poser"][0]] and "moyenne" in first["questions_a_poser"][0]
    db.commit()

    # message suivant : le candidat ne donne que sa moyenne, la section est retrouvée en mémoire
    second = evaluate(db, conversation, bac_average=14.5, program_codes=["iit-prepa"])
    assert second["profil_connu"] == {"bac_section": "Mathématiques", "bac_average": 14.5}
    assert second["questions_a_poser"] == [] and "consigne" not in second
    assert second["formations"][0]["statut"] == "eligible"
    db.commit()
    db.expire_all()
    assert db.get(Conversation, conversation.id).memory["profile"]["bac_average"] == 14.5


def test_new_answer_replaces_old_one(db, rules, conversation):
    evaluate(db, conversation, bac_section="Lettres", bac_average=12)
    result = evaluate(db, conversation, bac_section="Mathématiques", program_codes=["IIT-PREPA"])
    assert result["profil_connu"]["bac_section"] == "Mathématiques"
    assert result["formations"][0]["statut"] == "eligible"


def test_program_without_rules_is_never_presented_as_eligible(db, client):
    result = evaluate(db, bac_section="Lettres", program_codes=["IIT-PREPA"])
    assert result["formations"][0]["statut"] == "conditions_non_renseignees"
    assert "jamais" in result["consigne"]


def test_non_eligible_program_keeps_the_official_reason(db, rules):
    result = evaluate(db, bac_section="Lettres", bac_average=13, level="prepa")
    assert result["formations"] == [{"code": "IIT-PREPA", "nom": result["formations"][0]["nom"],
                                     "etablissement": "IIT", "statut": "non_eligible",
                                     "raisons": [PREPA_MATH["message"]]}]


def test_fees_and_discounts_from_rules(client, db):
    admin = login(client, *ADMIN)
    client.post(f"{API}/programs", headers=admin, json={
        "code": "ISB-TEST", "institution_code": "ISB", "level": "licence", "name": "Licence test",
        "fees": [{"academic_year": "2026-2027", "fee_type": "scolarite_annuelle", "amount": "1000.00",
                  "is_official": True}]})
    client.post(f"{API}/rules", json=FULL_PAYMENT, headers=admin)
    later = evaluate(db, program_codes=["ISB-TEST"])["formations"][0]
    assert later["frais_officiels_indicatifs"] == [{"type": "scolarite_annuelle", "montant": "1000", "devise": "TND"}]
    assert later["remises_possibles"]
    full = evaluate(db, payment_mode="full", program_codes=["ISB-TEST"])["formations"][0]
    assert full["frais_officiels_indicatifs"][0]["montant_apres_remise"] == "900"


def test_unknown_codes_and_invalid_profile(db):
    assert evaluate(db, program_codes=["NOPE"])["codes_introuvables"] == ["NOPE"]
    outcome = REGISTRY.executor(ToolContext(db=db)).execute(ToolCall("1", "evaluate_orientation", {"bac_average": 25}))
    assert "Erreur de paramètres" in outcome.content


def test_api_route_still_works_after_refactor(client):
    r = client.post(f"{API}/orientation/evaluate", json={"program_codes": ["iit-prepa"]})
    assert r.status_code == 200 and r.json()["programs"][0]["code"] == "IIT-PREPA"
    assert client.post(f"{API}/orientation/evaluate", json={"program_codes": ["NOPE"]}).status_code == 404


def test_agent_asks_the_missing_question(db, rules, conversation):
    llm = ScriptedLLM(
        LLMResult("", "scripted", 5, [ToolCall("c1", "evaluate_orientation", {"interests": ["informatique"]})]),
        LLMResult("Chnowa section mte3ek fil bac ?", "scripted", 5),
    )
    messages = [{"role": "system", "content": agent_instructions()},
                {"role": "user", "content": "nheb na9ra informatique, chnowa tnasa7ni ?"}]
    result = run_agent(llm, messages, REGISTRY.executor(ToolContext(db=db, conversation=conversation)))
    assert result.reply == "Chnowa section mte3ek fil bac ?"
    tool_result = json.loads(llm.calls[1][0][-1]["content"])
    assert tool_result["questions_a_poser"][0] == "Chnowa section mte3ek fil bac ?"
    assert conversation.memory["profile"] == {"interests": ["informatique"]}


def test_agent_instructions_describe_the_path():
    text = agent_instructions()
    assert "evaluate_orientation" in text and "ONLY the first" in text and "pre-orientation" in text
