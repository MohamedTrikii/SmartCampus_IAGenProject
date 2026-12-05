from app.core.config import settings
from tests.conftest import ADMIN, login, register, user_with_role

API = "/api/v1"


def _text_pdf(text):
    content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode())
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode()
    )
    return bytes(pdf)


def _create_request(client, headers):
    response = client.post(
        f"{API}/equivalences",
        json={
            "previous_institution": "Université de test",
            "previous_diploma": "Licence",
            "academic_path": "Parcours à vérifier",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_equivalence_requires_candidate_authentication(client):
    assert client.post(f"{API}/equivalences", json={}).status_code == 401
    applicant = register(client, "equivalence@test.tn")
    headers = login(client, applicant["email"], "motdepasse1")
    request = _create_request(client, headers)
    assert request["status"] == "brouillon"
    assert request["attachments"] == []
    assert request["courses"] == []


def test_candidate_uploads_extracts_and_corrects_equivalence_data(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    applicant = register(client, "equivalence-owner@test.tn")
    headers = login(client, applicant["email"], "motdepasse1")
    request = _create_request(client, headers)
    reference = request["reference"]

    upload = client.post(
        f"{API}/equivalences/{reference}/attachments",
        data={"doc_type": "releve_notes"},
        files={"file": ("releve.pdf", _text_pdf("Mathematiques 14/20"), "application/pdf")},
        headers=headers,
    )
    assert upload.status_code == 201, upload.text
    dossier = upload.json()
    assert dossier["attachments"][0]["extracted_text"]
    attachment_id = dossier["attachments"][0]["id"]
    downloaded = client.get(
        f"{API}/equivalences/{reference}/attachments/{attachment_id}", headers=headers
    )
    assert downloaded.status_code == 200
    assert downloaded.content == _text_pdf("Mathematiques 14/20")
    course = dossier["courses"][0]
    assert (course["name"], course["grade"], course["max_grade"], course["extracted"]) == (
        "Mathematiques", "14.00", "20.00", True
    )

    corrected = client.patch(
        f"{API}/equivalences/{reference}/courses/{course['id']}",
        json={"name": "Mathématiques", "grade": "15", "description": "Algèbre et analyse"},
        headers=headers,
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["name"] == "Mathématiques"
    assert corrected.json()["grade"] == "15.00"
    assert corrected.json()["description"] == "Algèbre et analyse"
    assert corrected.json()["extracted"] is False

    submitted = client.post(
        f"{API}/equivalences/{reference}/status", json={"status": "soumise"}, headers=headers
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["submitted_at"] is not None
    assert client.patch(
        f"{API}/equivalences/{reference}/courses/{course['id']}", json={"grade": "16"}, headers=headers
    ).status_code == 409


def test_equivalence_isolation_and_review_workflow(client):
    first = register(client, "first-equivalence@test.tn")
    first_headers = login(client, first["email"], "motdepasse1")
    request = _create_request(client, first_headers)
    second = register(client, "second-equivalence@test.tn")
    second_headers = login(client, second["email"], "motdepasse1")

    hidden = client.get(f"{API}/equivalences/{request['reference']}", headers=second_headers)
    assert hidden.status_code == 404
    assert client.post(
        f"{API}/equivalences/{request['reference']}/status",
        json={"status": "en_traitement"},
        headers=first_headers,
    ).status_code == 409

    admin = login(client, *ADMIN)
    submitted = client.post(
        f"{API}/equivalences/{request['reference']}/status",
        json={"status": "en_traitement"},
        headers=admin,
    )
    # Le workflow refuse le saut brouillon → en_traitement.
    assert submitted.status_code == 409


def test_reviewer_decision_and_refusal_comment(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    applicant = register(client, "decision-equivalence@test.tn")
    headers = login(client, applicant["email"], "motdepasse1")
    request = _create_request(client, headers)
    reference = request["reference"]
    client.post(
        f"{API}/equivalences/{reference}/attachments",
        data={"doc_type": "releve_notes"},
        files={"file": ("releve.pdf", _text_pdf("Physique 12/20"), "application/pdf")},
        headers=headers,
    )

    reviewer = user_with_role(client, "academic-reviewer@test.tn", "academic_iit")
    # Une demande sans formation cible n'est pas dans le périmètre d'un responsable d'établissement.
    assert client.post(
        f"{API}/equivalences/{reference}/status",
        json={"status": "en_traitement"},
        headers=reviewer,
    ).status_code == 403

    assert client.post(
        f"{API}/equivalences/{reference}/status",
        json={"status": "soumise"},
        headers=headers,
    ).status_code == 200
    result = client.post(
        f"{API}/equivalences/{reference}/status",
        json={"status": "en_traitement"},
        headers=login(client, *ADMIN),
    )
    assert result.status_code == 200
    refused = client.post(
        f"{API}/equivalences/{reference}/status",
        json={"status": "refusee"},
        headers=login(client, *ADMIN),
    )
    assert refused.status_code == 409
    refused = client.post(
        f"{API}/equivalences/{reference}/status",
        json={"status": "refusee", "comment": "Pièces non conformes"},
        headers=login(client, *ADMIN),
    )
    assert refused.status_code == 200
    assert refused.json()["decision_comment"] == "Pièces non conformes"


def test_non_pdf_upload_is_rejected(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    applicant = register(client, "pdf-check@test.tn")
    headers = login(client, applicant["email"], "motdepasse1")
    request = _create_request(client, headers)
    response = client.post(
        f"{API}/equivalences/{request['reference']}/attachments",
        data={"doc_type": "releve_notes"},
        files={"file": ("notes.txt", b"pas un PDF", "text/plain")},
        headers=headers,
    )
    assert response.status_code == 415
