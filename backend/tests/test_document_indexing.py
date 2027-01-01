"""Indexation en arrière-plan des PDF officiels (SA-94). Le modèle E5 est toujours simulé."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.db.models import OfficialDocument, RagChunk
from app.services import document_indexing
from app.services.rag_status import document_indexes
from app.services.semantic_search import SemanticSearchUnavailable
from conftest import ADMIN, TestingSession, login, register
from scripts.demo import indexed_chunks
from scripts.ingest_rag import replace_corpus
from test_documents import API, fake_embed, make_pdf, words


@pytest.fixture()
def indexing(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "documents_dir", str(tmp_path))
    monkeypatch.setattr(settings, "rag_index_on_upload", True)
    monkeypatch.setattr(document_indexing, "SessionLocal", TestingSession)
    monkeypatch.setattr(document_indexing, "embed_passages", fake_embed)
    return login(client, *ADMIN)


def upload(client, admin, text=words(250), title="Règlement"):
    r = client.post(API, files={"file": ("r.pdf", make_pdf([text]), "application/pdf")},
                    data={"title": title, "doc_type": "reglement"}, headers=admin)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def sheet(client, admin, document_id):
    return client.get(f"{API}/{document_id}", headers=admin).json()


def test_uploaded_pdf_is_indexed_but_stays_out_of_the_chat_until_published(client, db, indexing):
    document_id = upload(client, indexing)
    fiche = sheet(client, indexing, document_id)
    assert fiche["is_validated"] is False
    assert (fiche["indexing"]["state"], fiche["indexing"]["chunks"], fiche["indexing"]["searchable"]) == ("a_jour", 2, 0)

    chunks = db.scalars(select(RagChunk).order_by(RagChunk.chunk_index)).all()
    assert {c.corpus for c in chunks} == {settings.rag_corpus}  # le corpus consulté par le chat
    assert {c.embedding_model for c in chunks} == {settings.rag_embedding_model}
    db.rollback()  # la base de test n'a qu'une connexion : la libérer avant la tâche suivante

    client.post(f"{API}/{document_id}/publish", headers=indexing)
    assert sheet(client, indexing, document_id)["indexing"]["searchable"] == 2


def test_pdf_without_text_shows_the_error_then_can_be_retried(client, db, indexing, monkeypatch):
    document_id = upload(client, indexing, text="")
    state = sheet(client, indexing, document_id)["indexing"]
    assert state["state"] == "erreur"
    assert "Aucun texte" in state["error"]

    monkeypatch.setattr(document_indexing, "extract_pdf_pages", lambda path: [(1, words(50))])
    r = client.post(f"{API}/{document_id}/index", headers=indexing)
    assert r.status_code == 202
    assert r.json()["indexing"]["state"] == "en_cours"
    assert r.json()["indexing"]["error"] is None
    assert sheet(client, indexing, document_id)["indexing"]["state"] == "a_jour"


@pytest.mark.parametrize("failure, message", [
    (SemanticSearchUnavailable("pip install"), "modèle d'embedding"),
    (RuntimeError("secret technique /srv/app"), "Échec technique"),
])
def test_failed_reindexing_keeps_the_previous_passages(client, db, indexing, monkeypatch, failure, message):
    document_id = upload(client, indexing)

    def broken(texts):
        raise failure

    monkeypatch.setattr(document_indexing, "embed_passages", broken)
    assert client.post(f"{API}/{document_id}/index", headers=indexing).status_code == 202
    state = sheet(client, indexing, document_id)["indexing"]
    assert (state["state"], state["chunks"]) == ("erreur", 2)
    assert message in state["error"] and "secret" not in state["error"]


def test_indexing_is_not_started_twice_but_restarts_after_an_interruption(client, db, indexing):
    document_id = upload(client, indexing)
    document = db.get(OfficialDocument, document_id)
    document.indexing_started_at = datetime.now(timezone.utc)
    db.commit()
    r = client.post(f"{API}/{document_id}/index", headers=indexing)
    assert (r.status_code, r.json()["code"]) == (409, "INDEXING_IN_PROGRESS")

    document.indexing_started_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    assert "interrompue" in document_indexes(db, [document])[document_id].error
    db.rollback()
    assert client.post(f"{API}/{document_id}/index", headers=indexing).status_code == 202
    assert sheet(client, indexing, document_id)["indexing"]["state"] == "a_jour"


def test_indexing_route_is_for_admins_and_needs_a_file(client, db, indexing):
    page = OfficialDocument(title="Page web", doc_type="page_web", source_url="https://exemple.tn/")
    db.add(page)
    db.commit()
    r = client.post(f"{API}/{page.id}/index", headers=indexing)
    assert (r.status_code, r.json()["code"]) == (409, "DOCUMENT_WITHOUT_FILE")
    assert client.post(f"{API}/999999/index", headers=indexing).status_code == 404

    register(client, "sa94-candidat@test.tn")
    candidate = login(client, "sa94-candidat@test.tn", "motdepasse1")
    assert client.post(f"{API}/{page.id}/index", headers=candidate).status_code == 403


def test_upload_can_wait_for_a_manual_indexing(client, db, indexing, monkeypatch):
    monkeypatch.setattr(settings, "rag_index_on_upload", False)
    document_id = upload(client, indexing)
    assert sheet(client, indexing, document_id)["indexing"]["state"] == "jamais_indexe"


def test_rebuilding_the_site_corpus_keeps_the_uploaded_pdfs(client, db, indexing):
    document_id = upload(client, indexing)

    def row(name):
        return {"corpus": settings.rag_corpus, "chunk_id": name, "document_id": "a" * 64, "chunk_index": 0,
                "content_text": "texte", "chunk_metadata": {}, "embedding": fake_embed(["x"])[0],
                "embedding_model": settings.rag_embedding_model}

    replace_corpus(db, [row("ancien")], settings.rag_corpus)
    replace_corpus(db, [row("nouveau")], settings.rag_corpus)
    db.commit()
    assert set(db.scalars(select(RagChunk.chunk_id))) == {"nouveau", f"{document_id}:0", f"{document_id}:1"}
    assert db.scalar(select(func.count()).select_from(RagChunk)) == 3
    assert indexed_chunks(db) == 1  # la démo ne recalcule pas tout à cause d'un PDF déposé
