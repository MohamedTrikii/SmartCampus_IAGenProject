from io import BytesIO

import pytest
from pypdf import PdfWriter
from pypdf.errors import LimitReachedError
from sqlalchemy import select

from app.api import routes_applications
from app.api.routes_applications import APPLICATION_CONSENT_VERSION, MAX_APPLICATION_ATTACHMENTS
from app.core.config import settings
from app.core.errors import ApiError
from app.db.models_workflow import Application
from conftest import login, register, user_with_role


def _pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    content = BytesIO()
    writer.write(content)
    return content.getvalue()


def _candidate_draft(client, email):
    register(client, email)
    headers = login(client, email, "motdepasse1")
    response = client.post(
        "/api/v1/applications",
        json={"program_code": "IIT-LIC-INFO"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    draft = response.json()
    return headers, draft


def _grant_draft_consent(client, headers, reference):
    response = client.patch(
        f"/api/v1/applications/{reference}/draft",
        json={
            "consent_for_draft": True,
            "consent_text_version": APPLICATION_CONSENT_VERSION,
            "academic": {},
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text


def _upload_pdf(client, headers, reference, doc_type="diplome"):
    response = client.post(
        f"/api/v1/applications/{reference}/attachments",
        data={"doc_type": doc_type},
        files={"file": (f"{doc_type}.pdf", _pdf(), "application/pdf")},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["attachments"][0]


def _submit_draft(client, headers, reference):
    response = client.post(
        f"/api/v1/applications/{reference}/submit",
        json={"consent": True, "consent_text_version": APPLICATION_CONSENT_VERSION},
        headers=headers,
    )
    assert response.status_code == 200, response.text


def test_candidate_uploads_downloads_and_removes_application_attachment(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    headers, draft = _candidate_draft(client, "sa89-attachment-owner@test.tn")
    reference = draft["reference"]
    endpoint = f"/api/v1/applications/{reference}/attachments"
    content = _pdf()

    denied = client.post(
        endpoint,
        data={"doc_type": "diplome"},
        files={"file": ("diplome.pdf", content, "application/pdf")},
        headers=headers,
    )
    assert denied.status_code == 409
    assert denied.json()["code"] == "DRAFT_CONSENT_REQUIRED"

    _grant_draft_consent(client, headers, reference)
    uploaded = client.post(
        endpoint,
        data={"doc_type": "diplome"},
        files={"file": ("diplome.pdf", content, "application/pdf")},
        headers=headers,
    )
    assert uploaded.status_code == 201, uploaded.text
    attachment = uploaded.json()["attachments"][0]
    assert attachment["doc_type"] == "diplome"
    assert attachment["original_name"] == "diplome.pdf"
    assert attachment["mime_type"] == "application/pdf"
    assert attachment["size_bytes"] == len(content)

    listed = client.get(endpoint, headers=headers)
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == attachment["id"]

    downloaded = client.get(f"{endpoint}/{attachment['id']}", headers=headers)
    assert downloaded.status_code == 200
    assert downloaded.content == content

    removed = client.delete(f"{endpoint}/{attachment['id']}", headers=headers)
    assert removed.status_code == 204
    assert client.get(f"{endpoint}/{attachment['id']}", headers=headers).status_code == 404


def test_application_attachment_isolation_and_authentication(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    owner_headers, draft = _candidate_draft(client, "sa89-attachment-private@test.tn")
    other_headers, _ = _candidate_draft(client, "sa89-attachment-other@test.tn")
    _grant_draft_consent(client, owner_headers, draft["reference"])
    uploaded = client.post(
        f"/api/v1/applications/{draft['reference']}/attachments",
        data={"doc_type": "identite"},
        files={"file": ("identite.pdf", _pdf(), "application/pdf")},
        headers=owner_headers,
    )
    attachment_id = uploaded.json()["attachments"][0]["id"]
    path = f"/api/v1/applications/{draft['reference']}/attachments/{attachment_id}"
    list_path = f"/api/v1/applications/{draft['reference']}/attachments"

    assert client.get(path).status_code == 401
    assert client.get(path, headers=other_headers).status_code == 404
    assert client.get(list_path, headers=other_headers).status_code == 404
    assert client.delete(path, headers=other_headers).status_code == 404


def test_staff_cannot_list_or_download_draft_attachments(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    owner_headers, draft = _candidate_draft(client, "sa89-attachment-hidden-draft@test.tn")
    _grant_draft_consent(client, owner_headers, draft["reference"])
    attachment = _upload_pdf(client, owner_headers, draft["reference"])
    staff_headers = user_with_role(client, "sa89-attachment-draft-staff@test.tn", "academic_iit")
    endpoint = f"/api/v1/applications/{draft['reference']}/attachments"

    listed = client.get(endpoint, headers=staff_headers)
    downloaded = client.get(f"{endpoint}/{attachment['id']}", headers=staff_headers)
    assert listed.status_code == 404
    assert listed.json()["code"] == "APPLICATION_NOT_FOUND"
    assert downloaded.status_code == 404
    assert downloaded.json()["code"] == "APPLICATION_NOT_FOUND"


def test_in_scope_staff_can_list_and_download_submitted_attachments(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    owner_headers, draft = _candidate_draft(client, "sa89-attachment-submitted@test.tn")
    reference = draft["reference"]
    _grant_draft_consent(client, owner_headers, reference)
    attachment = _upload_pdf(client, owner_headers, reference)
    _submit_draft(client, owner_headers, reference)
    staff_headers = user_with_role(client, "sa89-attachment-submitted-staff@test.tn", "academic_iit")
    endpoint = f"/api/v1/applications/{reference}/attachments"

    listed = client.get(endpoint, headers=staff_headers)
    downloaded = client.get(f"{endpoint}/{attachment['id']}", headers=staff_headers)
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == attachment["id"]
    assert downloaded.status_code == 200
    assert downloaded.content.startswith(b"%PDF-")
    assert len(downloaded.content) == listed.json()[0]["size_bytes"]


def test_staff_outside_application_scope_cannot_read_attachments(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    owner_headers, draft = _candidate_draft(client, "sa89-attachment-scope@test.tn")
    reference = draft["reference"]
    _grant_draft_consent(client, owner_headers, reference)
    attachment = _upload_pdf(client, owner_headers, reference)
    _submit_draft(client, owner_headers, reference)
    staff_headers = user_with_role(client, "sa89-attachment-out-of-scope@test.tn", "academic_isb")
    endpoint = f"/api/v1/applications/{reference}/attachments"

    listed = client.get(endpoint, headers=staff_headers)
    downloaded = client.get(f"{endpoint}/{attachment['id']}", headers=staff_headers)
    assert listed.status_code == 403
    assert listed.json()["code"] == "OUT_OF_SCOPE"
    assert downloaded.status_code == 403
    assert downloaded.json()["code"] == "OUT_OF_SCOPE"


def test_application_attachment_rejects_invalid_and_oversized_files(client, monkeypatch):
    headers, draft = _candidate_draft(client, "sa89-attachment-validation@test.tn")
    _grant_draft_consent(client, headers, draft["reference"])
    endpoint = f"/api/v1/applications/{draft['reference']}/attachments"

    invalid = client.post(
        endpoint,
        data={"doc_type": "photo"},
        files={"file": ("photo.txt", b"not a supported document", "text/plain")},
        headers=headers,
    )
    assert invalid.status_code == 415

    import app.api.routes_applications as routes_applications

    monkeypatch.setattr(routes_applications, "MAX_APPLICATION_ATTACHMENT_BYTES", 8)
    oversized = client.post(
        endpoint,
        data={"doc_type": "diplome"},
        files={"file": ("diplome.pdf", _pdf(), "application/pdf")},
        headers=headers,
    )
    assert oversized.status_code == 413


def test_application_attachment_cannot_be_removed_after_submission(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    headers, draft = _candidate_draft(client, "sa89-attachment-locked@test.tn")
    reference = draft["reference"]
    _grant_draft_consent(client, headers, reference)
    uploaded = client.post(
        f"/api/v1/applications/{reference}/attachments",
        data={"doc_type": "releve_notes"},
        files={"file": ("releve.pdf", _pdf(), "application/pdf")},
        headers=headers,
    )
    attachment_id = uploaded.json()["attachments"][0]["id"]
    submitted = client.post(
        f"/api/v1/applications/{reference}/submit",
        json={"consent": True, "consent_text_version": APPLICATION_CONSENT_VERSION},
        headers=headers,
    )
    assert submitted.status_code == 200, submitted.text
    removed = client.delete(
        f"/api/v1/applications/{reference}/attachments/{attachment_id}",
        headers=headers,
    )
    assert removed.status_code == 409


def test_candidate_can_remove_an_attachment_whose_file_is_missing(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    headers, draft = _candidate_draft(client, "sa89-missing-file@test.tn")
    _grant_draft_consent(client, headers, draft["reference"])
    attachment = _upload_pdf(client, headers, draft["reference"])
    for stored in tmp_path.rglob("*.pdf"):
        stored.unlink()

    endpoint = f"/api/v1/applications/{draft['reference']}/attachments"
    assert client.get(f"{endpoint}/{attachment['id']}", headers=headers).status_code == 404
    assert client.delete(f"{endpoint}/{attachment['id']}", headers=headers).status_code == 204
    assert client.get(endpoint, headers=headers).json() == []


def test_number_of_attachments_is_limited(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    headers, draft = _candidate_draft(client, "sa89-attachment-limit@test.tn")
    _grant_draft_consent(client, headers, draft["reference"])
    for _ in range(MAX_APPLICATION_ATTACHMENTS):
        _upload_pdf(client, headers, draft["reference"])

    refused = client.post(
        f"/api/v1/applications/{draft['reference']}/attachments",
        data={"doc_type": "diplome"},
        files={"file": ("diplome.pdf", _pdf(), "application/pdf")},
        headers=headers,
    )
    assert refused.status_code == 409
    assert refused.json()["code"] == "ATTACHMENT_LIMIT_REACHED"
    assert len(list(tmp_path.rglob("*.pdf"))) == MAX_APPLICATION_ATTACHMENTS


def test_consent_to_an_older_text_does_not_cover_attachments(client, db):
    headers, draft = _candidate_draft(client, "sa89-old-consent@test.tn")
    _grant_draft_consent(client, headers, draft["reference"])
    application = db.scalar(select(Application).where(Application.reference == draft["reference"]))
    application.draft_consent_text_version = "projet-2027-01"  # texte qui ne citait pas les pièces
    db.commit()

    refused = client.post(
        f"/api/v1/applications/{draft['reference']}/attachments",
        data={"doc_type": "identite"},
        files={"file": ("identite.pdf", _pdf(), "application/pdf")},
        headers=headers,
    )
    assert refused.status_code == 409
    assert refused.json()["code"] == "DRAFT_CONSENT_REQUIRED"


@pytest.mark.parametrize("error", [AttributeError("items"), LimitReachedError("trop grand"), RecursionError()])
def test_damaged_pdf_is_refused_whatever_the_parser_raises(monkeypatch, error):
    def broken_reader(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(routes_applications, "PdfReader", broken_reader)
    with pytest.raises(ApiError) as refused:
        routes_applications._detect_application_attachment(_pdf())
    assert refused.value.status_code == 422
    assert refused.value.code == "INVALID_DOCUMENT"
