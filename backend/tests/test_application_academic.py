"""Informations académiques envoyées à la soumission d'une préinscription (SA-89)."""
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.api.routes_applications import APPLICATION_CONSENT_VERSION
from app.db.models import User
from app.db.models_workflow import CandidateProfile
from conftest import login, register

ACADEMIC = {"current_level": "Bac obtenu", "bac_section": "Mathématiques", "bac_year": 2026, "bac_average": "14.50"}


def _draft(client, email):
    register(client, email)
    headers = login(client, email, "motdepasse1")
    created = client.post("/api/v1/applications", json={"program_code": "IIT-LIC-INFO"}, headers=headers)
    assert created.status_code == 201, created.text
    return headers, created.json()["reference"]


def _submit(client, headers, reference, **extra):
    body = {"consent": True, "consent_text_version": APPLICATION_CONSENT_VERSION, **extra}
    return client.post(f"/api/v1/applications/{reference}/submit", json=body, headers=headers)


def _profile(db, email):
    db.rollback()
    return db.scalar(select(CandidateProfile).join(User, CandidateProfile.user_id == User.id).where(User.email == email))


def test_academic_info_is_saved_with_the_consent(client, db):
    headers, reference = _draft(client, "sa89-ok@test.tn")
    assert _profile(db, "sa89-ok@test.tn") is None  # rien avant le consentement
    db.rollback()

    response = _submit(client, headers, reference, academic=ACADEMIC)
    assert response.status_code == 200, response.text

    profile = _profile(db, "sa89-ok@test.tn")
    assert (profile.current_level, profile.bac_section, profile.bac_year) == ("Bac obtenu", "Mathématiques", 2026)
    assert profile.bac_average == Decimal("14.50")


def test_academic_info_is_optional(client, db):
    headers, reference = _draft(client, "sa89-sans@test.tn")
    assert _submit(client, headers, reference).status_code == 200
    assert _profile(db, "sa89-sans@test.tn") is None


def test_second_submission_keeps_fields_not_sent(client, db):
    headers, first = _draft(client, "sa89-deux@test.tn")
    assert _submit(client, headers, first, academic=ACADEMIC).status_code == 200
    second = client.post("/api/v1/applications", json={"program_code": "IIT-PREPA"}, headers=headers).json()["reference"]
    assert _submit(client, headers, second, academic={"bac_average": "15"}).status_code == 200

    profile = _profile(db, "sa89-deux@test.tn")
    assert profile.bac_average == Decimal("15")
    assert profile.bac_section == "Mathématiques"


def test_nothing_is_saved_without_consent_or_when_rejected(client, db):
    headers, reference = _draft(client, "sa89-refus@test.tn")
    refused = client.post(
        f"/api/v1/applications/{reference}/submit",
        json={"consent": False, "consent_text_version": APPLICATION_CONSENT_VERSION, "academic": ACADEMIC},
        headers=headers,
    )
    assert refused.status_code == 422

    empty = client.post("/api/v1/applications", json={}, headers=headers).json()["reference"]
    assert _submit(client, headers, empty, academic=ACADEMIC).status_code == 409  # pas de formation choisie
    assert _profile(db, "sa89-refus@test.tn") is None


def test_submitted_academic_info_is_kept_in_the_application(client):
    headers, reference = _draft(client, "sa89-academic-copy@test.tn")
    assert _submit(client, headers, reference, academic=ACADEMIC).status_code == 200
    kept = client.get(f"/api/v1/applications/{reference}/draft", headers=headers).json()["academic"]
    assert kept["current_level"] == ACADEMIC["current_level"]


def test_submission_rejects_an_unrecognized_consent_version(client):
    headers, reference = _draft(client, "sa89-consent-version@test.tn")
    response = client.post(
        f"/api/v1/applications/{reference}/submit",
        json={"consent": True, "consent_text_version": "unknown-version", "academic": ACADEMIC},
        headers=headers,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "CONSENT_VERSION_INVALID"


@pytest.mark.parametrize("bad", [{"bac_average": "20.5"}, {"bac_average": "-1"}, {"bac_year": 1800}, {"current_level": "  "}])
def test_invalid_academic_info_is_rejected(client, bad):
    headers, reference = _draft(client, "sa89-invalide@test.tn")
    assert _submit(client, headers, reference, academic=bad).status_code == 422
