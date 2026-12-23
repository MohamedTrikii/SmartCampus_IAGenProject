"""SA-65 : outils de consultation des formations (search_programs, get_program)."""
import json

import pytest

from app.agent.registry import ToolContext
from app.agent.tools import REGISTRY
from app.llm.client import ToolCall
from tests.conftest import ADMIN, login

API = "/api/v1"


def run(db, name, **arguments):
    return json.loads(REGISTRY.executor(ToolContext(db=db)).execute(ToolCall("1", name, arguments)).content)


@pytest.fixture()
def isb_program(client):
    """Formation de test avec un frais officiel et un frais de test (valeurs de test, pas officielles)."""
    body = {
        "code": "ISB-LIC-GEST", "institution_code": "ISB", "level": "licence", "name": "Licence en gestion",
        "specialization": "Comptabilité", "duration_years": 3, "language": "Français",
        "description": "Formation en gestion et comptabilité. " * 40, "career_outcomes": ["Comptable", "Auditeur"],
        "source_url": "https://isb.tn/gestion/",
        "requirements": [{"bac_sections": ["Économie et gestion"], "min_average": "10.50"}],
        "fees": [
            {"academic_year": "2026-2027", "fee_type": "scolarite_annuelle", "amount": "1000.00", "is_official": True},
            {"academic_year": "2026-2027", "fee_type": "inscription", "amount": "99.00", "is_official": False},
        ],
    }
    assert client.post(f"{API}/programs", json=body, headers=login(client, *ADMIN)).status_code == 201
    return "ISB-LIC-GEST"


def test_search_by_institution_and_level(db):
    result = run(db, "search_programs", institution="iit", level="prepa")
    assert result["nombre"] == 1 and result["formations"][0]["code"] == "IIT-PREPA"
    assert result["formations"][0]["etablissement"] == "IIT"


def test_search_by_keyword_ignores_case_and_accents(db, isb_program):
    assert [f["code"] for f in run(db, "search_programs", keyword="COMPTABLE")["formations"]] == [isb_program]
    assert [f["code"] for f in run(db, "search_programs", keyword="gestion comptabilite")["formations"]] == \
        [isb_program]


def test_search_without_result_and_invalid_level(db):
    result = run(db, "search_programs", keyword="médecine")
    assert result["nombre"] == 0 and "élargir" in result["remarque"]
    outcome = REGISTRY.executor(ToolContext(db=db)).execute(ToolCall("1", "search_programs", {"level": "doctorat"}))
    assert "Erreur de paramètres" in outcome.content


def test_search_is_limited(db, monkeypatch):
    from app.agent.tools import catalogue

    monkeypatch.setattr(catalogue, "MAX_RESULTS", 2)
    result = run(db, "search_programs")
    assert result["nombre"] == 3 and len(result["formations"]) == 2 and "précise" in result["remarque"]


def test_get_program_details_only_official_fees(db, isb_program):
    detail = run(db, "get_program", code="isb-lic-gest")
    assert detail["nom"] == "Licence en gestion" and detail["etablissement"]["code"] == "ISB"
    assert detail["frais"] == [{"type": "scolarite_annuelle", "annee": "2026-2027", "montant": "1000",
                                "devise": "TND"}]  # le frais de test n'apparaît pas
    assert "à confirmer" in detail["frais_remarque"]
    assert detail["conditions_acces"] == [{"sections_bac": ["Économie et gestion"], "moyenne_min": "10.5"}]
    assert detail["source"] == "https://isb.tn/gestion/" and detail["debouches"] == ["Comptable", "Auditeur"]
    assert len(detail["description"]) <= 601 and detail["description"].endswith("…")


def test_get_program_without_official_fees_says_so(db):
    detail = run(db, "get_program", code="IIT-PREPA")
    assert "frais" not in detail and "ne donne aucun montant" in detail["frais_remarque"]
    assert "source" not in detail  # pas de source enregistrée : rien d'inventé


def test_get_unknown_program_suggests_codes(db):
    result = run(db, "get_program", code="IIT-PREP")
    assert result["erreur"] == "Formation IIT-PREP introuvable" and "IIT-PREPA" in result["codes_proches"]


def test_catalogue_tools_are_available_to_visitors(db):
    names = {s["function"]["name"] for s in REGISTRY.executor(ToolContext(db=db)).schemas()}
    assert {"list_institutions", "search_programs", "get_program"} <= names
