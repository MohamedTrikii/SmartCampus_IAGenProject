import json

from app.core.config import settings
from app.llm.client import LLMClient, LLMResult, LLMUnavailable, get_llm
from app.main import app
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


OFFICIAL_ING_COURSES = [
    {
        "code": "GI-S1-ALGO",
        "name": "Algorithmique et structures de données",
        "semester": "S1",
        "description": "Complexité, arbres, graphes et algorithmes de tri",
        "competencies": ["Concevoir des algorithmes efficaces", "Analyser la complexité"],
        "credits": "6",
        "hours": "48",
        "is_required": True,
    },
    {
        "code": "GI-S1-BDD",
        "name": "Bases de données relationnelles",
        "semester": "S1",
        "description": "Modèle relationnel, SQL, normalisation et indexation",
        "competencies": ["Modéliser une base relationnelle", "Écrire des requêtes SQL"],
        "credits": "5",
        "hours": "42",
        "is_required": True,
    },
    {
        "code": "GI-S2-ARCH",
        "name": "Architecture des systèmes distribués",
        "semester": "S2",
        "description": "Tolérance aux pannes, consensus et réplication",
        "competencies": ["Déployer des systèmes distribués"],
        "credits": "4",
        "hours": "36",
        "is_required": True,
    },
]


def test_program_courses_management_and_scope(client):
    admin = login(client, *ADMIN)
    resp_iit = user_with_role(client, "iit-courses@test.tn", "academic_iit")
    resp_isb = user_with_role(client, "isb-courses@test.tn", "academic_isb")
    candidate = user_with_role(client, "cand-courses@test.tn", "candidate")

    assert client.put(f"{API}/programs/IIT-ING-GI/courses", json=OFFICIAL_ING_COURSES, headers=candidate).status_code == 403
    assert client.put(f"{API}/programs/IIT-ING-GI/courses", json=OFFICIAL_ING_COURSES, headers=resp_isb).status_code == 403

    replaced = client.put(f"{API}/programs/IIT-ING-GI/courses", json=OFFICIAL_ING_COURSES, headers=resp_iit)
    assert replaced.status_code == 200, replaced.text
    assert len(replaced.json()) == 3

    added = client.post(
        f"{API}/programs/IIT-ING-GI/courses",
        json={"code": "GI-S2-OPT", "name": "Anglais technique", "credits": "2", "hours": "21", "is_required": False},
        headers=admin,
    )
    assert added.status_code == 201
    listed = client.get(f"{API}/programs/IIT-ING-GI/courses")
    assert listed.status_code == 200 and len(listed.json()) == 4

    deleted = client.delete(f"{API}/programs/IIT-ING-GI/courses/{added.json()['id']}", headers=resp_iit)
    assert deleted.status_code == 204
    assert len(client.get(f"{API}/programs/IIT-ING-GI/courses").json()) == 3


def test_preanalysis_validation_and_deterministic_comparison(client, db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    admin = login(client, *ADMIN)
    applicant = register(client, "analyse-cand@test.tn")
    headers = login(client, applicant["email"], "motdepasse1")

    # 1. Dossier sans formation cible ni matières
    req = _create_request(client, headers)
    ref = req["reference"]
    assert client.post(f"{API}/equivalences/{ref}/reports", headers=headers).json()["code"] == "TARGET_PROGRAM_REQUIRED"

    from sqlalchemy import select
    from app.db.models import Program

    ing_program_id = db.scalar(select(Program.id).where(Program.code == "IIT-ING-GI"))
    db.close()
    client.patch(f"{API}/equivalences/{ref}", json={"target_program_id": ing_program_id}, headers=headers)
    assert client.post(f"{API}/equivalences/{ref}/reports", headers=headers).json()["code"] == "EQUIVALENCE_COURSES_REQUIRED"

    # Ajout des matières suivies par le candidat
    c1 = client.post(
        f"{API}/equivalences/{ref}/courses",
        json={
            "name": "Algorithmique et structures de données",
            "grade": "15",
            "max_grade": "20",
            "credits": "6",
            "hours": "48",
            "competencies": ["Concevoir des algorithmes efficaces", "Analyser la complexité"],
            "description": "Complexité, arbres, graphes et algorithmes de tri",
        },
        headers=headers,
    )
    assert c1.status_code == 201, c1.text
    c2 = client.post(
        f"{API}/equivalences/{ref}/courses",
        json={
            "name": "Bases de données",
            "grade": "13",
            "max_grade": "20",
            "credits": "2.5",
            "hours": "21",
            "description": "Modèle relationnel et requêtes SQL",
        },
        headers=headers,
    )
    assert c2.status_code == 201, c2.text

    # Sans programme officiel renseigné -> 422 PROGRAM_CURRICULUM_MISSING
    missing_curr = client.post(f"{API}/equivalences/{ref}/reports", headers=headers)
    assert missing_curr.status_code == 422
    assert missing_curr.json()["code"] == "PROGRAM_CURRICULUM_MISSING"

    # Ajout du programme officiel cycle ingénieur
    assert client.put(f"{API}/programs/IIT-ING-GI/courses", json=OFFICIAL_ING_COURSES, headers=admin).status_code == 200

    # Lancement de la pré-analyse (en mode fake -> repli déterministe)
    created = client.post(f"{API}/equivalences/{ref}/reports", headers=headers)
    assert created.status_code == 201, created.text
    report = created.json()
    assert report["status"] == "a_examiner"
    assert report["analysis_source"] == "regles"
    assert 0 < float(report["indicative_rate"]) < 100
    assert len(report["course_matches"]) == 3
    by_code = {m["target_course_code"]: m for m in report["course_matches"]}
    assert by_code["GI-S1-ALGO"]["status"] == "equivalente"
    assert by_code["GI-S1-ALGO"]["score"] >= 90
    assert by_code["GI-S1-BDD"]["credits_ratio"] == 0.5
    assert by_code["GI-S1-BDD"]["hours_ratio"] == 0.5
    assert by_code["GI-S2-ARCH"]["status"] == "manquante"
    assert [m["target_course_code"] for m in report["missing_courses"]] == ["GI-S2-ARCH"]
    assert "responsable académique" in report["disclaimer"]


def test_llm_assisted_preanalysis_sanitizes_and_falls_back(client, db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    admin = login(client, *ADMIN)
    assert client.put(f"{API}/programs/IIT-ING-GI/courses", json=OFFICIAL_ING_COURSES, headers=admin).status_code == 200

    from sqlalchemy import select
    from app.db.models import Program

    ing_program_id = db.scalar(select(Program.id).where(Program.code == "IIT-ING-GI"))
    db.close()
    applicant = register(client, "llm-analyse@test.tn")
    headers = login(client, applicant["email"], "motdepasse1")
    req = client.post(
        f"{API}/equivalences",
        json={
            "previous_institution": "FST",
            "previous_diploma": "Licence Info",
            "target_program_id": ing_program_id,
        },
        headers=headers,
    ).json()
    ref = req["reference"]
    client.post(
        f"{API}/equivalences/{ref}/attachments",
        data={"doc_type": "descriptif_matiere"},
        files={"file": ("syllabus.pdf", _text_pdf("Syllabus Algorithmique graphes"), "application/pdf")},
        headers=headers,
    )
    algo = client.post(
        f"{API}/equivalences/{ref}/courses",
        json={"name": "Algo", "credits": "6", "hours": "48", "description": "Arbres et graphes"},
        headers=headers,
    ).json()

    class MockAnalysisLLM(LLMClient):
        def __init__(self):
            super().__init__("openai")
            self.seen_messages = None

        def chat(self, messages, tools=None):
            self.seen_messages = messages
            payload = {
                "matches": [
                    {
                        "target_index": 0,
                        "candidate_course_id": algo["id"],
                        "score": 140,  # doit être borné à 100
                        "content_score": 92,
                        "justification": "Contenu et volume horaire équivalents.",
                        "missing_topics": [],
                    },
                    {
                        "target_index": 1,
                        "candidate_course_id": 999999,  # ID inventé : rejeté -> 0 / manquante
                        "score": 80,
                        "justification": "ID halluciné",
                    },
                ],
                "summary": "Bonne couverture en algorithmique ; bases de données et systèmes distribués manquants.",
            }
            return LLMResult(json.dumps(payload), "qwen2.5:7b-instruct", 120)

    mock_llm = MockAnalysisLLM()
    app.dependency_overrides[get_llm] = lambda: mock_llm
    try:
        res = client.post(f"{API}/equivalences/{ref}/reports", headers=headers)
    finally:
        app.dependency_overrides.pop(get_llm, None)

    assert res.status_code == 201, res.text
    report = res.json()
    assert report["analysis_source"] == "llm"
    assert report["generated_by_model"] == "qwen2.5:7b-instruct"
    assert "Syllabus Algorithmique graphes" in mock_llm.seen_messages[1]["content"]
    matches = {m["target_course_code"]: m for m in report["course_matches"]}
    assert matches["GI-S1-ALGO"]["score"] == 100
    assert matches["GI-S1-ALGO"]["status"] == "equivalente"
    assert matches["GI-S1-BDD"]["candidate_course_id"] is None
    assert matches["GI-S1-BDD"]["score"] == 0
    assert matches["GI-S1-BDD"]["status"] == "manquante"
    # Taux indicatif pondéré par crédits (6*100 + 5*0 + 4*0) / 15 = 40.00
    assert report["indicative_rate"] == "40.00"

    # Si le LLM est indisponible, repli propre vers les règles sans erreur 503
    class DownLLM(LLMClient):
        def chat(self, messages, tools=None):
            raise LLMUnavailable("ConnectError")

    app.dependency_overrides[get_llm] = lambda: DownLLM("openai")
    try:
        fallback_res = client.post(f"{API}/equivalences/{ref}/reports", headers=headers)
    finally:
        app.dependency_overrides.pop(get_llm, None)
    assert fallback_res.status_code == 201
    assert fallback_res.json()["analysis_source"] == "regles"


def test_human_decision_on_equivalence_report_and_isolation(client, db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    admin = login(client, *ADMIN)
    assert client.put(f"{API}/programs/IIT-ING-GI/courses", json=OFFICIAL_ING_COURSES, headers=admin).status_code == 200

    from sqlalchemy import select
    from app.db.models import Program

    ing_program_id = db.scalar(select(Program.id).where(Program.code == "IIT-ING-GI"))
    db.close()
    applicant = register(client, "decision-rep@test.tn")
    headers = login(client, applicant["email"], "motdepasse1")
    other = register(client, "other-rep@test.tn")
    other_headers = login(client, other["email"], "motdepasse1")
    resp_iit = user_with_role(client, "rep-iit@test.tn", "academic_iit")
    resp_isb = user_with_role(client, "rep-isb@test.tn", "academic_isb")

    req = client.post(
        f"{API}/equivalences",
        json={
            "previous_institution": "ISET",
            "previous_diploma": "Licence",
            "target_program_id": ing_program_id,
        },
        headers=headers,
    ).json()
    ref = req["reference"]
    client.post(
        f"{API}/equivalences/{ref}/attachments",
        data={"doc_type": "releve_notes"},
        files={"file": ("releve.pdf", _text_pdf("Bases de donnees 14/20"), "application/pdf")},
        headers=headers,
    )
    assert client.post(f"{API}/equivalences/{ref}/status", json={"status": "soumise"}, headers=headers).status_code == 200

    report = client.post(f"{API}/equivalences/{ref}/reports", headers=resp_iit).json()
    report_id = report["id"]
    assert report["status"] == "a_examiner"

    # Isolation : un autre candidat ne voit pas les rapports ; un responsable ISB est hors périmètre
    assert client.get(f"{API}/equivalences/{ref}/reports", headers=other_headers).status_code == 404
    assert client.get(f"{API}/equivalences/{ref}/reports/{report_id}", headers=resp_isb).status_code == 403

    # Le candidat ne peut JAMAIS décider sur le rapport
    assert (
        client.post(
            f"{API}/equivalences/{ref}/reports/{report_id}/decision",
            json={"status": "valide"},
            headers=headers,
        ).status_code
        == 403
    )

    # Le refus exige un commentaire
    assert (
        client.post(
            f"{API}/equivalences/{ref}/reports/{report_id}/decision",
            json={"status": "refuse"},
            headers=resp_iit,
        ).status_code
        == 409
    )

    # Le responsable IIT valide le rapport et finalise le dossier
    decided = client.post(
        f"{API}/equivalences/{ref}/reports/{report_id}/decision",
        json={"status": "valide", "comment": "Pré-analyse validée après vérification", "finalize_request": True},
        headers=resp_iit,
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "valide"
    assert decided.json()["decision_comment"] == "Pré-analyse validée après vérification"
    assert decided.json()["reviewed_at"] is not None

    # Une nouvelle décision sur un rapport déjà tranché est refusée
    assert (
        client.post(
            f"{API}/equivalences/{ref}/reports/{report_id}/decision",
            json={"status": "refuse", "comment": "Trop tard"},
            headers=resp_iit,
        ).status_code
        == 409
    )

    dossier = client.get(f"{API}/equivalences/{ref}", headers=resp_iit).json()
    assert dossier["status"] == "acceptee"
    assert len(dossier["reports"]) == 1

    history = client.get(f"{API}/equivalences/{ref}/history", headers=resp_iit)
    assert history.status_code == 200
    assert [(h["entity_type"], h["new_status"]) for h in history.json()] == [
        ("equivalence", "soumise"),
        ("equivalence_report", "valide"),
        ("equivalence", "en_traitement"),
        ("equivalence", "acceptee"),
    ]


def test_pdf_credits_hours_extraction_and_description_modules_fallback(client, db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    admin = login(client, *ADMIN)
    # Programme d'ingénierie sans program_courses, mais avec « Modules principaux : ... » dans la description
    created_prog = client.post(
        f"{API}/programs",
        json={
            "code": "IIT-ING-DESC",
            "institution_code": "IIT",
            "level": "ingenieur",
            "name": "Cycle ingénieur test",
            "description": "Formation d'ingénieur.\n\nModules principaux : Algorithmique avancée ; Réseaux informatiques",
            "source_url": "https://iit.tn/test-ing/",
        },
        headers=admin,
    )
    assert created_prog.status_code == 201, created_prog.text

    from sqlalchemy import select
    from app.db.models import Program

    prog_id = db.scalar(select(Program.id).where(Program.code == "IIT-ING-DESC"))
    db.close()

    applicant = register(client, "fallback-modules@test.tn")
    headers = login(client, applicant["email"], "motdepasse1")
    req = client.post(
        f"{API}/equivalences",
        json={
            "previous_institution": "INSAT",
            "previous_diploma": "Licence",
            "target_program_id": prog_id,
        },
        headers=headers,
    ).json()
    ref = req["reference"]

    upload = client.post(
        f"{API}/equivalences/{ref}/attachments",
        data={"doc_type": "releve_notes"},
        files={"file": ("releve.pdf", _text_pdf("Algorithmique avancee 16/20 6 ECTS 48h"), "application/pdf")},
        headers=headers,
    )
    assert upload.status_code == 201, upload.text
    course = upload.json()["courses"][0]
    assert (course["name"], course["grade"], course["credits"], course["hours"]) == (
        "Algorithmique avancee", "16.00", "6.00", "48.00"
    )

    rep = client.post(f"{API}/equivalences/{ref}/reports", headers=headers)
    assert rep.status_code == 201, rep.text
    report = rep.json()
    assert len(report["course_matches"]) == 2
    assert report["indicative_rate"] == "50.00"
    assert [m["target_course_name"] for m in report["missing_courses"]] == ["Réseaux informatiques"]
