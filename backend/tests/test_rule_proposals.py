"""SA-87 : règles d'éligibilité proposées d'après les sites, publiées seulement par un responsable.

Les sections et moyennes sont des données de test, pas des données officielles.
"""
import pytest

from tests.conftest import ADMIN, login, user_with_role
from tests.test_rules import API, create, evaluate

CODE = "ISB-TEST"
SECTIONS = ["Mathématiques", "Technique"]


def save_program(client, headers, requirements, code=CODE, institution="ISB", **extra):
    body = {"code": code, "institution_code": institution, "level": "licence", "name": f"Licence {code}",
            "source_url": "https://isb.tn/test/", "requirements": requirements, **extra}
    exists = client.get(f"{API}/programs/{code}").status_code == 200
    r = client.put(f"{API}/programs/{code}", json=body, headers=headers) if exists else client.post(
        f"{API}/programs", json=body, headers=headers)
    assert r.status_code in (200, 201), r.text


def proposals(client, headers):
    r = client.get(f"{API}/rules/proposals", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def rule_body(proposal, is_active=True):
    fields = ("name", "program_code", "field", "operator", "value", "message")
    return {"kind": "eligibility", "is_active": is_active, **{k: proposal[k] for k in fields}}


@pytest.fixture()
def admin(client):
    return login(client, *ADMIN)


@pytest.fixture()
def program(client, admin):
    save_program(client, admin, [{"bac_sections": SECTIONS, "notes": "BAC (Math – Technique)"}])


def test_proposal_has_no_effect_until_a_manager_publishes_it(client, admin, program):
    [p] = proposals(client, admin)["proposals"]
    assert (p["program_code"], p["field"], p["operator"], p["value"]) == (CODE, "bac_section", "in", SECTIONS)
    assert p["source_text"] == "BAC (Math – Technique)" and p["source_url"]
    before = evaluate(client, {"bac_section": "Mathématiques"}, program_codes=[CODE])["programs"][0]
    assert before["has_conditions"] is False

    create(client, rule_body(p), admin)
    assert proposals(client, admin)["proposals"] == []
    ok = evaluate(client, {"bac_section": "mathematiques"}, program_codes=[CODE])["programs"][0]
    assert ok["has_conditions"] is True and ok["status"] == "eligible"
    ko = evaluate(client, {"bac_section": "Lettres"}, program_codes=[CODE])["programs"][0]
    assert ko["status"] == "non_eligible" and "Mathématiques, Technique" in ko["reasons"][0]


def test_dismissed_proposal_does_not_come_back_until_the_page_changes(client, admin, program):
    [p] = proposals(client, admin)["proposals"]
    rule = create(client, rule_body(p, is_active=False), admin)
    assert proposals(client, admin)["proposals"] == []
    assert evaluate(client, {}, program_codes=[CODE])["programs"][0]["has_conditions"] is False

    save_program(client, admin, [{"bac_sections": ["Mathématiques"]}])
    [changed] = proposals(client, admin)["proposals"]
    assert changed["replaces_rule_id"] == rule["id"] and changed["current_value"] == SECTIONS
    assert changed["value"] == ["Mathématiques"]


def test_wider_rule_written_by_a_manager_wins(client, admin, program):
    create(client, {"kind": "eligibility", "name": "Licences ISB", "institution_code": "ISB", "program_level": "licence",
                    "field": "bac_section", "operator": "in", "value": ["Lettres"]}, admin)
    assert proposals(client, admin)["proposals"] == []


def test_unstructured_or_unsourced_conditions_are_left_to_the_manager(client, admin):
    save_program(client, admin, [{"bac_sections": [], "notes": "Avoir un diplôme de préparatoire"}], code="ISB-DIPLOME")
    save_program(client, admin, [{"bac_sections": SECTIONS}], code="ISB-SANS-SOURCE", source_url=None)
    result = proposals(client, admin)
    assert result["proposals"] == []
    assert {"ISB-DIPLOME", "ISB-SANS-SOURCE"} <= {m["program_code"] for m in result["manual"]}


def test_minimum_average_is_proposed(client, admin):
    save_program(client, admin, [{"bac_sections": [], "min_average": "12.50"}])
    [p] = proposals(client, admin)["proposals"]
    assert (p["field"], p["operator"], p["value"]) == ("bac_average", "gte", 12.5)
    create(client, rule_body(p), admin)
    assert proposals(client, admin)["proposals"] == []


def test_proposals_are_reserved_to_managers_and_their_institution(client, admin, program):
    assert client.get(f"{API}/rules/proposals").status_code == 401
    candidate = user_with_role(client, "cand.prop@test.tn", "candidate")
    assert client.get(f"{API}/rules/proposals", headers=candidate).status_code == 403
    iit = proposals(client, user_with_role(client, "iit.prop@test.tn", "academic_iit"))
    assert iit["proposals"] == [] and {m["institution_code"] for m in iit["manual"]} <= {"IIT"}
    isb = proposals(client, user_with_role(client, "isb.prop@test.tn", "academic_isb"))
    assert [p["program_code"] for p in isb["proposals"]] == [CODE]


def test_published_reserve_is_shown_even_when_the_profile_fits(client, admin):
    notes = "Baccalauréats éligibles : Bac Mathématiques Bac Lettres (sous réserve d'une option en sciences)"
    save_program(client, admin, [{"bac_sections": ["Mathématiques", "Lettres"], "notes": notes}])
    [p] = proposals(client, admin)["proposals"]
    assert p["message"].endswith("Attention : Lettres (sous réserve d'une option en sciences).")
    create(client, rule_body(p), admin)
    result = evaluate(client, {"bac_section": "Lettres"}, program_codes=[CODE])["programs"][0]
    assert result["status"] == "eligible" and result["reasons"] == []
    assert "sous réserve" in result["conditions"][0]
