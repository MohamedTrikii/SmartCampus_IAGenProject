"""SA-83 : règles métier définies par les responsables (éligibilité, remises, informations à demander).

Les valeurs (section Mathématiques pour la Prépa, remise de 10 %, frais de 1000 TND) sont des données de test,
pas des données officielles.
"""
import pytest

from app.db.models_rules import BusinessRule, RuleKind
from app.domain.rules import condition_holds, normalize
from tests.conftest import ADMIN, login, user_with_role
from tests.test_chat import recording_llm  # noqa: F401  (fixture)

API = "/api/v1"

PREPA_MATH = {
    "kind": "eligibility", "name": "Prépa : bac Mathématiques", "program_level": "prepa",
    "field": "bac_section", "operator": "in", "value": ["Mathématiques"],
    "message": "La prépa est réservée aux bacheliers de la section Mathématiques.",
}
FULL_PAYMENT = {
    "kind": "discount", "name": "Paiement en une fois", "field": "payment_mode", "operator": "eq", "value": "full",
    "discount_percent": "10", "message": "Remise de 10 % si tu payes la totalité en une fois.",
}
ASK_AVERAGE = {"kind": "required_info", "name": "Moyenne du bac", "field": "bac_average", "priority": 10}


def create(client, body, headers):
    r = client.post(f"{API}/rules", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def evaluate(client, profile, **extra):
    r = client.post(f"{API}/orientation/evaluate", json={"profile": profile, **extra})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def admin(client):
    return login(client, *ADMIN)


@pytest.fixture()
def program_with_fee(client, admin):
    """Formation de test avec des frais (valeurs de test) pour vérifier le calcul des remises."""
    body = {
        "code": "ISB-TEST", "institution_code": "ISB", "level": "licence", "name": "Licence test", "duration_years": 3,
        "source_url": "https://isb.tn/test/",
        "fees": [
            {"academic_year": "2026-2027", "fee_type": "scolarite_annuelle", "amount": "1000.00", "is_official": True},
            {"academic_year": "2026-2027", "fee_type": "inscription", "amount": "150.00", "is_official": True},
        ],
    }
    assert client.post(f"{API}/programs", json=body, headers=admin).status_code == 201
    return "ISB-TEST"


# --- gestion des règles par les responsables -------------------------------------------------------
def test_rules_are_reserved_to_managers(client):
    assert client.get(f"{API}/rules").status_code == 401
    candidate = user_with_role(client, "cand@test.tn", "candidate")
    assert client.post(f"{API}/rules", json=PREPA_MATH, headers=candidate).status_code == 403
    assert client.get(f"{API}/rules", headers=candidate).status_code == 403


def test_admin_creates_lists_updates_and_deletes_a_rule(client, admin):
    rule = create(client, PREPA_MATH, admin)
    assert rule["program_level"] == "prepa" and rule["value"] == ["Mathématiques"] and rule["is_active"]
    assert [r["id"] for r in client.get(f"{API}/rules", headers=admin).json()] == [rule["id"]]

    r = client.put(f"{API}/rules/{rule['id']}", json={**PREPA_MATH, "is_active": False}, headers=admin)
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert client.get(f"{API}/rules", params={"active_only": True}, headers=admin).json() == []

    assert client.delete(f"{API}/rules/{rule['id']}", headers=admin).status_code == 204
    assert client.put(f"{API}/rules/{rule['id']}", json=PREPA_MATH, headers=admin).status_code == 404


def test_academic_manager_only_manages_own_institution(client, admin):
    resp_iit = user_with_role(client, "iit@test.tn", "academic_iit")
    resp_isb = user_with_role(client, "isb@test.tn", "academic_isb")
    # pas de règle générale pour un responsable d'établissement
    r = client.post(f"{API}/rules", json=PREPA_MATH, headers=resp_iit)
    assert r.status_code == 403 and r.json()["code"] == "OUT_OF_SCOPE"
    iit_rule = create(client, {**PREPA_MATH, "institution_code": "IIT"}, resp_iit)
    # la formation donne l'établissement : un responsable ISB ne peut pas viser une formation IIT
    assert client.post(f"{API}/rules", json={**PREPA_MATH, "program_code": "IIT-PREPA"},
                       headers=resp_isb).status_code == 403
    assert client.put(f"{API}/rules/{iit_rule['id']}", json={**PREPA_MATH, "institution_code": "ISB"},
                      headers=resp_isb).status_code == 403
    assert client.delete(f"{API}/rules/{iit_rule['id']}", headers=resp_isb).status_code == 403
    # la direction gère aussi les règles générales (remises)
    direction = user_with_role(client, "dir@test.tn", "direction")
    create(client, FULL_PAYMENT, direction)


@pytest.mark.parametrize("body, fragment", [
    ({**PREPA_MATH, "field": "couleur_preferee"}, "Champ inconnu"),
    ({**PREPA_MATH, "operator": "contient"}, "Opérateur inconnu"),
    ({**PREPA_MATH, "value": "Mathématiques"}, "attend une liste"),
    ({**PREPA_MATH, "operator": "gte", "field": "bac_average", "value": "douze"}, "attend un nombre"),
    ({**FULL_PAYMENT, "discount_percent": None}, "discount_percent est obligatoire"),
    ({**PREPA_MATH, "discount_percent": "5"}, "discount_percent est obligatoire"),
    ({**ASK_AVERAGE, "operator": "eq"}, "pas d'opérateur"),
    ({**PREPA_MATH, "program_code": "IIT-PREPA", "institution_code": "ISB"}, "n'appartient pas"),
])
def test_malformed_rules_are_rejected(client, admin, body, fragment):
    r = client.post(f"{API}/rules", json=body, headers=admin)
    assert r.status_code == 422 and fragment in r.json()["detail"], r.text


def test_discount_percent_bounds(client, admin):
    for bad in ("0", "150"):
        assert client.post(f"{API}/rules", json={**FULL_PAYMENT, "discount_percent": bad},
                           headers=admin).status_code == 422


# --- évaluation : éligibilité ------------------------------------------------------------------
def test_prepa_requires_math_section(client, admin):
    create(client, PREPA_MATH, admin)
    ok = evaluate(client, {"bac_section": "mathematiques"}, program_codes=["IIT-PREPA"])  # casse / accents ignorés
    assert ok["programs"][0]["status"] == "eligible"

    ko = evaluate(client, {"bac_section": "Lettres"}, program_codes=["IIT-PREPA", "IIT-LIC-INFO"])
    by_code = {p["code"]: p for p in ko["programs"]}
    assert by_code["IIT-PREPA"]["status"] == "non_eligible"
    assert by_code["IIT-PREPA"]["reasons"] == [PREPA_MATH["message"]]
    assert by_code["IIT-LIC-INFO"]["status"] == "eligible"  # la règle ne vise que les prépas
    # …donc rien ne permet de dire que la licence est accessible : l'interface doit le savoir
    assert by_code["IIT-PREPA"]["has_conditions"] is True and by_code["IIT-LIC-INFO"]["has_conditions"] is False
    assert "décision d'admission appartient à l'établissement" in ko["disclaimer"]


def test_missing_information_is_asked_instead_of_refusing(client, admin):
    create(client, PREPA_MATH, admin)
    create(client, ASK_AVERAGE, admin)
    result = evaluate(client, {}, program_codes=["IIT-PREPA"])
    assert result["programs"][0]["status"] == "a_completer"
    assert result["programs"][0]["missing_fields"] == ["bac_section"]
    # la moyenne (priorité 10) est demandée avant la section (priorité 100)
    assert [q["field"] for q in result["questions"]] == ["bac_average", "bac_section"]
    assert "moyenne" in result["questions"][0]["question"]

    done = evaluate(client, {"bac_section": "Mathématiques", "bac_average": 14.5}, program_codes=["IIT-PREPA"])
    assert done["questions"] == [] and done["programs"][0]["status"] == "eligible"


def test_custom_question_and_numeric_rule(client, admin):
    create(client, {**ASK_AVERAGE, "question": "Chnowa el moyenne mte3ek fil bac ?"}, admin)
    create(client, {"kind": "eligibility", "name": "Ingénieur : moyenne >= 12", "program_level": "ingenieur",
                    "field": "bac_average", "operator": "gte", "value": 12}, admin)
    assert evaluate(client, {})["questions"][0]["question"] == "Chnowa el moyenne mte3ek fil bac ?"
    by_code = {p["code"]: p for p in evaluate(client, {"bac_average": 11.5})["programs"]}
    assert by_code["IIT-ING-GI"]["status"] == "non_eligible"
    assert by_code["IIT-ING-GI"]["reasons"] == ["Ingénieur : moyenne >= 12"]  # sans message : le nom de la règle


def test_inactive_rules_are_ignored(client, admin):
    create(client, {**PREPA_MATH, "is_active": False}, admin)
    assert evaluate(client, {"bac_section": "Lettres"}, program_codes=["IIT-PREPA"])["programs"][0]["status"] == \
        "eligible"


def test_unknown_program_is_404(client):
    r = client.post(f"{API}/orientation/evaluate", json={"program_codes": ["NOPE"]})
    assert r.status_code == 404 and r.json()["code"] == "PROGRAM_NOT_FOUND"


def test_profile_is_validated(client):
    for profile in ({"bac_average": 25}, {"payment_mode": "cash"}):
        assert client.post(f"{API}/orientation/evaluate", json={"profile": profile}).status_code == 422


# --- évaluation : remises -------------------------------------------------------------------------
def test_full_payment_discount(client, admin, program_with_fee):
    create(client, FULL_PAYMENT, admin)
    full = evaluate(client, {"payment_mode": "full"}, program_codes=[program_with_fee])["programs"][0]
    fees = {f["fee_type"]: f for f in full["fees"]}
    assert fees["scolarite_annuelle"]["discount_percent"] == "10.00"
    assert fees["scolarite_annuelle"]["final_amount"] == "900.00"
    assert full["possible_discounts"] == []

    later = evaluate(client, {"payment_mode": "installments"}, program_codes=[program_with_fee])["programs"][0]
    assert {f["final_amount"] for f in later["fees"]} == {"1000.00", "150.00"}
    assert later["possible_discounts"] == [FULL_PAYMENT["message"]]
    unknown = evaluate(client, {}, program_codes=[program_with_fee])["programs"][0]
    assert unknown["possible_discounts"] == [FULL_PAYMENT["message"]]  # on informe sans appliquer


def test_discount_limited_to_a_fee_type_and_not_cumulative(client, admin, program_with_fee):
    create(client, {**FULL_PAYMENT, "fee_type": "scolarite_annuelle"}, admin)
    create(client, {**FULL_PAYMENT, "name": "Remise ISB", "discount_percent": "15", "institution_code": "ISB",
                    "fee_type": "scolarite_annuelle", "message": None}, admin)
    program = evaluate(client, {"payment_mode": "full"}, program_codes=[program_with_fee])["programs"][0]
    fees = {f["fee_type"]: f for f in program["fees"]}
    assert fees["scolarite_annuelle"]["discount_rule"] == "Remise ISB"  # la plus forte, pas 10 + 15
    assert fees["scolarite_annuelle"]["final_amount"] == "850.00"
    assert fees["inscription"]["discount_percent"] is None and fees["inscription"]["final_amount"] == "150.00"


# --- le chatbot reçoit les règles ------------------------------------------------------------------
def test_chat_prompt_contains_rules_and_missing_questions(client, admin, session_id, recording_llm):  # noqa: F811
    client.post(f"{API}/chat/messages", json={"message": "Bonjour"}, headers={"X-Session-Id": session_id})
    assert "RULES DEFINED" not in recording_llm.calls[-1][0]["content"]  # aucune règle : prompt inchangé

    create(client, PREPA_MATH, admin)
    create(client, FULL_PAYMENT, admin)
    create(client, ASK_AVERAGE, admin)
    client.post(f"{API}/chat/messages", json={"message": "nheb na9ra prepa"}, headers={"X-Session-Id": session_id})
    system = recording_llm.calls[-1][0]["content"]
    assert "RULES DEFINED BY THE STAFF" in system
    assert "bac_section in ['Mathématiques']" in system and "remise de 10 %" in system
    assert "make sure you know: bac_average, bac_section" in system
    assert "pre-orientation" in system


# --- moteur (sans base) -----------------------------------------------------------------------------
def test_normalize_and_list_fields():
    assert normalize("  Économie et Gestion ") == "economie et gestion"
    rule = BusinessRule(kind=RuleKind.eligibility, field="interests", operator="in", value=["Informatique"])
    assert condition_holds(rule, {"interests": ["gestion", "informatique"]}) is True
    assert condition_holds(rule, {"interests": ["gestion"]}) is False
    assert condition_holds(rule, {"interests": []}) is None


@pytest.mark.parametrize("said", ["Sciences techniques", "technique", "Bac Technique", "Bac technique "])
def test_technical_baccalaureate_has_several_names(said):
    """L'écran d'orientation propose « Sciences techniques », les pages officielles écrivent « Technique »."""
    rule = BusinessRule(kind=RuleKind.eligibility, field="bac_section", operator="in", value=["Mathématiques", "Technique"])
    assert condition_holds(rule, {"bac_section": said}) is True
    assert condition_holds(rule, {"bac_section": "Sciences expérimentales"}) is False
    assert condition_holds(rule, {"bac_section": "maths"}) is True
