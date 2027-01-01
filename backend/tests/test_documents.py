"""Documents officiels : dépôt et consultation (SA-41, SA-42), détection des changements et téléchargement
des PDF (SA-48), extraction du texte et indexation dans rag_chunks (SA-49).

Aucun appel réseau ni modèle d'embeddings : les PDF sont générés ici, le téléchargement et l'embedding sont simulés.
"""
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.api import routes_documents
from app.core.config import settings
from app.db.models import OfficialDocument, RagChunk
from app.scraping.document_changes import detect_document_change
from app.scraping.sync import DocumentFetchError, sync_pdf_document
from app.services.document_indexing import index_pdf_document
from app.services.pdf_text import extract_pdf_pages, split_pdf_pages
from conftest import ADMIN, login, register

API = "/api/v1/rag/documents"
PDF_URL = "https://iit.tn/wp-content/uploads/reglement-des-etudes.pdf"


def make_pdf(pages: list[str]) -> bytes:
    """PDF minimal valide (une ligne de texte Helvetica par page), lisible par pypdf."""
    objects: list[bytes] = []
    page_ids = [4 + 2 * i for i in range(len(pages))]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, text in enumerate(pages):
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 10 Tf 40 800 Td ({escaped}) Tj ET".encode("latin-1")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {page_ids[i] + 1} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def words(count: int, prefix: str = "mot") -> str:
    return " ".join(f"{prefix}{i}" for i in range(count))


def fake_embed(texts: list[str]) -> list[list[float]]:
    return [[1.0] + [0.0] * 767 for _ in texts]


def index_synced_pdf(db, document) -> None:
    assert document.file_path is not None
    index_pdf_document(
        db,
        pdf_path=Path(document.file_path),
        corpus="pdf",
        document_id=str(document.id),
        embedding_model="fake-e5",
        embed_passages=fake_embed,
    )


class FakeSite:
    """Faux serveur : robots.txt + un PDF dont on change le contenu ou le code HTTP entre deux appels."""

    def __init__(self, pdf: bytes, robots: str = "User-agent: *\nAllow: /\n"):
        self.pdf, self.status, self.robots = pdf, 200, robots
        self.calls: list[str] = []

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.calls.append(url)
        if url.endswith("/robots.txt"):
            return 200, self.robots.encode()
        return self.status, self.pdf if self.status == 200 else b"Not found"


@pytest.fixture()
def storage(tmp_path, monkeypatch) -> Path:
    monkeypatch.setattr(settings, "documents_dir", str(tmp_path))
    return tmp_path


# ---------------------------------------------------------------------------- SA-41 / SA-42 : API


def test_admin_uploads_lists_and_reads_a_document(client, storage):
    admin = login(client, *ADMIN)

    created = client.post(
        API,
        files={"file": ("reglement.pdf", make_pdf(["Règlement des études"]), "application/pdf")},
        data={"title": "Règlement des études", "doc_type": "reglement"},
        headers=admin,
    )
    assert created.status_code == 201, created.text
    document_id = created.json()["id"]
    assert len(list(storage.glob("*.pdf"))) == 1  # fichier rangé dans DOCUMENTS_DIR

    listed = client.get(API, headers=admin)
    assert listed.status_code == 200
    assert [d["id"] for d in listed.json()] == [document_id]

    read = client.get(f"{API}/{document_id}", headers=admin)
    assert read.status_code == 200
    assert read.json()["title"] == "Règlement des études"
    assert read.json()["is_validated"] is False

    missing = client.get(f"{API}/999999", headers=admin)
    assert missing.status_code == 404
    assert missing.json()["code"] == "DOCUMENT_NOT_FOUND"


def test_upload_rejects_non_pdf_and_too_large_files(client, storage, monkeypatch):
    admin = login(client, *ADMIN)

    not_pdf = client.post(
        API, files={"file": ("x.pdf", b"<html>pas un pdf</html>", "application/pdf")},
        data={"title": "Faux", "doc_type": "brochure"}, headers=admin,
    )
    assert not_pdf.status_code == 400
    assert not_pdf.json()["code"] == "INVALID_DOCUMENT"

    monkeypatch.setattr(routes_documents, "MAX_PDF_SIZE", 50)
    too_large = client.post(
        API, files={"file": ("x.pdf", make_pdf(["texte"]), "application/pdf")},
        data={"title": "Trop gros", "doc_type": "brochure"}, headers=admin,
    )
    assert too_large.status_code == 413
    assert list(storage.glob("*.pdf")) == []  # rien n'est écrit pour un dépôt refusé


def test_document_routes_are_reserved_to_admin(client, storage):
    assert client.get(API).status_code == 401
    register(client, "doc-candidat@test.tn")
    candidate = login(client, "doc-candidat@test.tn", "motdepasse1")
    assert client.get(API, headers=candidate).status_code == 403
    refused = client.post(
        API, files={"file": ("x.pdf", make_pdf(["texte"]), "application/pdf")},
        data={"title": "Essai", "doc_type": "brochure"}, headers=candidate,
    )
    assert refused.status_code == 403


# ---------------------------------------------------------------------------- SA-93 : publication


def upload(client, headers, title: str) -> int:
    created = client.post(
        API, files={"file": (f"{title}.pdf", make_pdf([title]), "application/pdf")},
        data={"title": title, "doc_type": "reglement"}, headers=headers,
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def test_admin_publishes_and_unpublishes_a_document(client, storage):
    admin = login(client, *ADMIN)
    document_id = upload(client, admin, "Calendrier des inscriptions")

    published = client.post(f"{API}/{document_id}/publish", headers=admin)
    assert published.status_code == 200, published.text
    assert published.json()["is_validated"] is True
    # relu par une nouvelle requête (nouvelle session) : la publication est bien enregistrée
    assert client.get(f"{API}/{document_id}", headers=admin).json()["is_validated"] is True

    again = client.post(f"{API}/{document_id}/publish", headers=admin)  # deux fois : aucun effet
    assert again.status_code == 200
    assert again.json()["is_validated"] is True

    withdrawn = client.post(f"{API}/{document_id}/unpublish", headers=admin)
    assert withdrawn.status_code == 200
    assert withdrawn.json()["is_validated"] is False
    assert client.get(f"{API}/{document_id}", headers=admin).json()["is_validated"] is False

    for action in ("publish", "unpublish"):
        missing = client.post(f"{API}/999999/{action}", headers=admin)
        assert missing.status_code == 404
        assert missing.json()["code"] == "DOCUMENT_NOT_FOUND"


def test_admin_reads_the_file_and_the_indexing_state_before_publishing(client, db, storage):
    admin = login(client, *ADMIN)
    pdf = make_pdf(["Règlement des études"])
    document_id = client.post(
        API, files={"file": ("r.pdf", pdf, "application/pdf")},
        data={"title": "Règlement", "doc_type": "reglement"}, headers=admin,
    ).json()["id"]

    fiche = client.get(f"{API}/{document_id}", headers=admin).json()
    assert fiche["has_file"] is True
    assert fiche["created_at"]
    assert fiche["indexing"] == {"state": "jamais_indexe", "chunks": 0, "searchable": 0, "indexed_at": None,
                                 "error": None}

    file = client.get(f"{API}/{document_id}/file", headers=admin)
    assert file.status_code == 200
    assert file.headers["content-type"] == "application/pdf"
    assert file.content == pdf

    register(client, "sa93-candidat@test.tn")
    candidate = login(client, "sa93-candidat@test.tn", "motdepasse1")
    assert client.get(f"{API}/{document_id}/file", headers=candidate).status_code == 403
    assert client.get(f"{API}/{document_id}/file").status_code == 401
    assert client.get(f"{API}/999999/file", headers=admin).status_code == 404


def test_file_outside_the_documents_folder_is_never_served(client, db, storage, tmp_path_factory):
    outside = tmp_path_factory.mktemp("ailleurs") / "secret.pdf"
    outside.write_bytes(make_pdf(["secret"]))
    document = OfficialDocument(title="Ailleurs", doc_type="brochure", file_path=str(outside))
    db.add(document)
    db.commit()
    document_id = document.id

    admin = login(client, *ADMIN)
    assert client.get(f"{API}/{document_id}/file", headers=admin).status_code == 404
    assert client.get(f"{API}/{document_id}", headers=admin).json()["has_file"] is False


def test_list_filters_documents_waiting_for_publication(client, storage):
    admin = login(client, *ADMIN)
    waiting = upload(client, admin, "Guide du candidat")
    published = upload(client, admin, "Règlement des examens")
    client.post(f"{API}/{published}/publish", headers=admin)

    assert [d["id"] for d in client.get(API, params={"is_validated": False}, headers=admin).json()] == [waiting]
    assert [d["id"] for d in client.get(API, params={"is_validated": True}, headers=admin).json()] == [published]
    assert {d["id"] for d in client.get(API, headers=admin).json()} == {waiting, published}


def test_publication_is_reserved_to_admin(client, storage):
    admin = login(client, *ADMIN)
    document_id = upload(client, admin, "Procédure de préinscription")
    assert client.post(f"{API}/{document_id}/publish").status_code == 401
    register(client, "pub-candidat@test.tn")
    candidate = login(client, "pub-candidat@test.tn", "motdepasse1")
    for action in ("publish", "unpublish"):
        assert client.post(f"{API}/{document_id}/{action}", headers=candidate).status_code == 403
    assert client.get(f"{API}/{document_id}", headers=admin).json()["is_validated"] is False


# ---------------------------------------------------------------------------- SA-48 : changements


def test_detect_document_change():
    first, second = make_pdf(["version 1"]), make_pdf(["version 2"])
    state, digest = detect_document_change(first, None)
    assert state == "new" and len(digest) == 64

    known = OfficialDocument(title="t", doc_type="brochure", content_hash=digest)
    assert detect_document_change(first, known) == ("unchanged", digest)
    assert detect_document_change(second, known)[0] == "changed"


def test_sync_pdf_new_unchanged_then_changed(db, storage):
    site = FakeSite(make_pdf(["Calendrier universitaire 2026"]))

    state, document_id = sync_pdf_document(db, PDF_URL, "Calendrier", storage, http_get=site)
    assert state == "new"
    doc = db.get(OfficialDocument, document_id)
    assert doc.doc_type == "brochure" and doc.http_status == 200 and Path(doc.file_path).exists()
    first_hash, first_path = doc.content_hash, doc.file_path

    assert sync_pdf_document(db, PDF_URL, "Calendrier", storage, http_get=site) == ("unchanged", document_id)
    db.refresh(doc)
    assert doc.file_path == first_path and len(list(storage.glob("*.pdf"))) == 1

    site.pdf = make_pdf(["Calendrier universitaire 2026, version corrigée"])
    assert sync_pdf_document(db, PDF_URL, "Calendrier", storage, http_get=site) == ("changed", document_id)
    db.refresh(doc)
    assert doc.content_hash != first_hash and doc.file_path != first_path
    assert db.scalar(select(func.count()).select_from(OfficialDocument)) == 1  # même fiche, pas de doublon


def test_sync_pdf_refuses_errors_and_keeps_nothing(db, storage):
    site = FakeSite(make_pdf(["texte"]))

    site.status = 404
    with pytest.raises(DocumentFetchError) as missing:
        sync_pdf_document(db, PDF_URL, "Absent", storage, http_get=site)
    assert missing.value.status == 404

    site.status, site.pdf = 200, b"<html>page d'erreur</html>"
    with pytest.raises(DocumentFetchError, match="PDF"):
        sync_pdf_document(db, PDF_URL, "Pas un PDF", storage, http_get=site)

    blocked = FakeSite(make_pdf(["texte"]), robots="User-agent: *\nDisallow: /wp-content/\n")
    with pytest.raises(DocumentFetchError) as forbidden:
        sync_pdf_document(db, PDF_URL, "Interdit", storage, http_get=blocked)
    assert forbidden.value.status == 403
    assert blocked.calls == ["https://iit.tn/robots.txt"]  # le PDF lui-même n'est jamais demandé

    assert db.scalar(select(func.count()).select_from(OfficialDocument)) == 0
    assert list(storage.glob("*.pdf")) == []


def test_sync_pdf_rolls_back_when_indexing_fails(db, storage):
    site = FakeSite(make_pdf(["texte"]))

    def broken_index(_db, _doc):
        raise RuntimeError("service d'embeddings indisponible")

    with pytest.raises(RuntimeError):
        sync_pdf_document(db, PDF_URL, "Calendrier", storage, http_get=site, index_pdf=broken_index)
    assert db.scalar(select(func.count()).select_from(OfficialDocument)) == 0
    assert list(storage.glob("*.pdf")) == []


def test_sync_pdf_change_replaces_chunks_and_removes_old_file(db, storage):
    site = FakeSite(make_pdf([words(300, "ancienne")]))

    state, document_id = sync_pdf_document(
        db, PDF_URL, "Calendrier", storage, http_get=site, index_pdf=index_synced_pdf
    )
    assert state == "new"
    document = db.get(OfficialDocument, document_id)
    assert document is not None
    old_path = Path(document.file_path)
    old_hash = document.content_hash
    old_chunks = db.scalars(
        select(RagChunk)
        .where(
            RagChunk.corpus == "pdf",
            RagChunk.document_id == str(document_id),
        )
        .order_by(RagChunk.chunk_index)
    ).all()
    assert old_chunks
    old_contents = [chunk.content_text for chunk in old_chunks]

    site.pdf = make_pdf([words(20, "nouvelle")])
    state, changed_id = sync_pdf_document(
        db, PDF_URL, "Calendrier", storage, http_get=site, index_pdf=index_synced_pdf
    )

    assert (state, changed_id) == ("changed", document_id)
    db.refresh(document)
    new_chunks = db.scalars(
        select(RagChunk)
        .where(
            RagChunk.corpus == "pdf",
            RagChunk.document_id == str(document_id),
        )
        .order_by(RagChunk.chunk_index)
    ).all()
    assert document.content_hash != old_hash
    assert [chunk.content_text for chunk in new_chunks] != old_contents
    assert "ancienne0" not in " ".join(chunk.content_text for chunk in new_chunks)
    assert "nouvelle0" in " ".join(chunk.content_text for chunk in new_chunks)
    assert not old_path.exists()
    assert Path(document.file_path).exists()
    assert len(list(storage.glob("*.pdf"))) == 1
    assert db.scalar(select(func.count()).select_from(OfficialDocument)) == 1


def test_sync_pdf_indexing_failure_keeps_last_valid_file_and_chunks(db, storage):
    valid_pdf = make_pdf([words(300, "valide")])
    site = FakeSite(valid_pdf)
    _, document_id = sync_pdf_document(
        db, PDF_URL, "Calendrier", storage, http_get=site, index_pdf=index_synced_pdf
    )
    document = db.get(OfficialDocument, document_id)
    assert document is not None
    valid_path = Path(document.file_path)
    valid_hash = document.content_hash
    valid_chunks = db.scalars(
        select(RagChunk)
        .where(
            RagChunk.corpus == "pdf",
            RagChunk.document_id == str(document_id),
        )
        .order_by(RagChunk.chunk_index)
    ).all()
    valid_chunk_data = [
        (chunk.chunk_id, chunk.content_text, list(chunk.embedding))
        for chunk in valid_chunks
    ]

    site.pdf = make_pdf([words(20, "tentative")])

    def fail_after_indexing(db, doc):
        index_synced_pdf(db, doc)
        raise RuntimeError("échec après le remplacement des passages")

    with pytest.raises(RuntimeError, match="échec après"):
        sync_pdf_document(
            db, PDF_URL, "Calendrier", storage, http_get=site, index_pdf=fail_after_indexing
        )

    db.refresh(document)
    chunks_after_failure = db.scalars(
        select(RagChunk)
        .where(
            RagChunk.corpus == "pdf",
            RagChunk.document_id == str(document_id),
        )
        .order_by(RagChunk.chunk_index)
    ).all()
    assert document.file_path == str(valid_path)
    assert document.content_hash == valid_hash
    assert valid_path.read_bytes() == valid_pdf
    assert [
        (chunk.chunk_id, chunk.content_text, list(chunk.embedding))
        for chunk in chunks_after_failure
    ] == valid_chunk_data
    assert list(storage.glob("*.pdf")) == [valid_path]


def test_sync_pdf_removal_and_recovery_reindexes_same_content(db, storage, tmp_path):
    pdf = make_pdf([words(120, "contenu")])
    site = FakeSite(pdf)
    _, document_id = sync_pdf_document(
        db, PDF_URL, "Calendrier", storage, http_get=site, index_pdf=index_synced_pdf
    )
    document = db.get(OfficialDocument, document_id)
    assert document is not None
    valid_path = Path(document.file_path)
    valid_hash = document.content_hash

    other_pdf = tmp_path / "autres-documents" / "autre.pdf"
    other_pdf.parent.mkdir()
    other_pdf.write_bytes(make_pdf(["document sans rapport"]))
    index_pdf_document(
        db,
        pdf_path=other_pdf,
        corpus="pdf",
        document_id="autre-document",
        embedding_model="fake-e5",
        embed_passages=fake_embed,
    )
    db.commit()
    other_chunks = db.scalars(
        select(RagChunk)
        .where(
            RagChunk.corpus == "pdf",
            RagChunk.document_id == "autre-document",
        )
        .order_by(RagChunk.chunk_index)
    ).all()
    other_chunk_data = [(chunk.chunk_id, chunk.content_text) for chunk in other_chunks]
    original_chunks = db.scalars(
        select(RagChunk)
        .where(
            RagChunk.corpus == "pdf",
            RagChunk.document_id == str(document_id),
        )
        .order_by(RagChunk.chunk_index)
    ).all()
    original_chunk_data = [(chunk.chunk_id, chunk.content_text) for chunk in original_chunks]
    assert original_chunks

    site.status = 500
    with pytest.raises(DocumentFetchError) as temporary_error:
        sync_pdf_document(
            db, PDF_URL, "Calendrier", storage, http_get=site, index_pdf=index_synced_pdf
        )
    assert temporary_error.value.status == 500
    assert [
        (chunk.chunk_id, chunk.content_text)
        for chunk in db.scalars(
            select(RagChunk)
            .where(
                RagChunk.corpus == "pdf",
                RagChunk.document_id == str(document_id),
            )
            .order_by(RagChunk.chunk_index)
        ).all()
    ] == original_chunk_data

    site.status = 410
    assert sync_pdf_document(
        db, PDF_URL, "Calendrier", storage, http_get=site, index_pdf=index_synced_pdf
    ) == ("removed", document_id)
    db.refresh(document)
    assert document.http_status == 410
    assert document.file_path == str(valid_path)
    assert document.content_hash == valid_hash
    assert valid_path.exists()
    assert db.scalars(
        select(RagChunk).where(
            RagChunk.corpus == "pdf",
            RagChunk.document_id == str(document_id),
        )
    ).all() == []
    assert [
        (chunk.chunk_id, chunk.content_text)
        for chunk in db.scalars(
            select(RagChunk).where(
                RagChunk.corpus == "pdf",
                RagChunk.document_id == "autre-document",
            )
        ).all()
    ] == other_chunk_data
    assert [path for path in storage.glob("*.pdf")] == [valid_path]

    site.status = 200
    assert sync_pdf_document(
        db, PDF_URL, "Calendrier", storage, http_get=site, index_pdf=index_synced_pdf
    ) == ("unchanged", document_id)
    db.refresh(document)
    restored_chunks = db.scalars(
        select(RagChunk)
        .where(
            RagChunk.corpus == "pdf",
            RagChunk.document_id == str(document_id),
        )
        .order_by(RagChunk.chunk_index)
    ).all()
    assert [(chunk.chunk_id, chunk.content_text) for chunk in restored_chunks] == original_chunk_data
    assert [(chunk.chunk_id, chunk.content_text) for chunk in other_chunks] == other_chunk_data
    assert document.http_status == 200
    assert document.file_path == str(valid_path)
    assert document.content_hash == valid_hash
    assert valid_path.exists()
    assert len(list(storage.glob("*.pdf"))) == 1


# ---------------------------------------------------------------------------- SA-49 : texte et index


def test_extract_and_split_pdf_pages(tmp_path):
    path = tmp_path / "doc.pdf"
    path.write_bytes(make_pdf(["Frais inscription 2026", ""]))
    assert extract_pdf_pages(path) == [(1, "Frais inscription 2026"), (2, "")]

    passages = split_pdf_pages([(1, words(450)), (2, ""), (3, words(10, "p"))])
    assert [page for page, _ in passages] == [1, 1, 1, 3]
    assert passages[0][1].split()[-30:] == passages[1][1].split()[:30]  # chevauchement de 30 mots
    assert len(passages[0][1].split()) == 200


def test_index_pdf_document_writes_and_replaces_chunks(db, tmp_path):
    path = tmp_path / "doc.pdf"
    path.write_bytes(make_pdf([words(300), words(20, "suite")]))

    count = index_pdf_document(db, pdf_path=path, corpus="pdf", document_id="7", embedding_model="fake-e5",
                               embed_passages=fake_embed)
    db.commit()
    chunks = db.scalars(select(RagChunk).where(RagChunk.corpus == "pdf").order_by(RagChunk.chunk_index)).all()
    assert count == len(chunks) == 3
    assert [c.chunk_id for c in chunks] == ["7:0", "7:1", "7:2"]
    assert [c.chunk_metadata["page_number"] for c in chunks] == [1, 1, 2]
    assert chunks[0].embedding_model == "fake-e5"

    path.write_bytes(make_pdf(["texte court"]))
    assert index_pdf_document(db, pdf_path=path, corpus="pdf", document_id="7", embedding_model="fake-e5",
                              embed_passages=fake_embed) == 1
    db.commit()
    assert db.scalar(select(func.count()).select_from(RagChunk)) == 1  # anciens passages remplacés


def test_index_pdf_document_refuses_empty_pdf_and_bad_vectors(db, tmp_path):
    path = tmp_path / "scan.pdf"
    path.write_bytes(make_pdf([""]))
    with pytest.raises(ValueError, match="Aucun texte"):
        index_pdf_document(db, pdf_path=path, corpus="pdf", document_id="8", embedding_model="fake",
                           embed_passages=fake_embed)

    path.write_bytes(make_pdf(["texte"]))
    with pytest.raises(ValueError, match="768"):
        index_pdf_document(db, pdf_path=path, corpus="pdf", document_id="8", embedding_model="fake",
                           embed_passages=lambda texts: [[0.5] * 384 for _ in texts])
    assert db.scalar(select(func.count()).select_from(RagChunk)) == 0
