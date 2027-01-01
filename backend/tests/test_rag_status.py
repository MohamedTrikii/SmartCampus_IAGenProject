"""État de la base vectorielle (GET /rag/status) pour le tableau de bord des responsables (SA-94)."""

from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.db.models import OfficialDocument, RagChunk
from app.services.rag_status import document_indexes, rag_status
from conftest import ADMIN, login, register

INDEXED_AT = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
LONG_TEXT = "Passage officiel suffisamment long pour être retenu par la recherche. " * 3


def _document(db, title, *, validated=True, url=None, http_status=None, changed_at=None):
    document = OfficialDocument(
        title=title,
        doc_type="reglement",
        source_url=url,
        is_validated=validated,
        http_status=http_status,
        last_changed_at=changed_at,
    )
    db.add(document)
    db.flush()
    return document


def _chunk(db, chunk_id, document_id, *, text=LONG_TEXT, metadata=None, model=None, corpus=None, created_at=INDEXED_AT):
    db.add(
        RagChunk(
            corpus=corpus or settings.rag_corpus,
            chunk_id=chunk_id,
            document_id=document_id,
            chunk_index=0,
            content_text=text,
            chunk_metadata=metadata or {},
            embedding=[0.1] * 768,
            embedding_model=model or settings.rag_embedding_model,
            created_at=created_at,
        )
    )
    db.flush()


def test_empty_index_reports_zero(db):
    status = rag_status(db)

    assert status.corpus == settings.rag_corpus
    assert status.embedding_model == settings.rag_embedding_model
    assert (status.chunks_total, status.chunks_searchable, status.documents_total) == (0, 0, 0)
    assert status.last_indexed_at is None
    assert status.to_index == [] and status.to_index_total == 0


def test_status_follows_search_publication_rules(db):
    by_id = _document(db, "Règlement des études")
    by_url = _document(db, "Calendrier", url="https://iit.tn/calendrier.pdf")
    never = _document(db, "Brochure jamais indexée")
    changed = _document(db, "Frais modifiés", changed_at=INDEXED_AT + timedelta(days=2))
    draft = _document(db, "Brouillon non publié", validated=False)
    broken = _document(db, "Lien cassé", http_status=404)

    _chunk(db, "a-0", str(by_id.id))  # consultable
    _chunk(db, "a-1", str(by_id.id), text="trop court")  # sous RAG_MIN_CHUNK_CHARS
    _chunk(db, "b-0", "autre-id", metadata={"url": by_url.source_url})  # relié par l'URL : consultable
    _chunk(db, "b-1", "autre-id", metadata={"url": by_url.source_url, "archived": True})
    _chunk(db, "c-0", str(changed.id), created_at=INDEXED_AT + timedelta(hours=1))  # consultable, mais périmé
    _chunk(db, "d-0", str(draft.id))  # document non publié
    _chunk(db, "e-0", str(broken.id))  # document injoignable
    _chunk(db, "f-0", "inconnu")  # orphelin
    _chunk(db, "g-0", str(by_id.id), model="ancien-modele")  # consultable, mais autre modèle
    _chunk(db, "h-0", str(by_id.id), corpus="autre-corpus")  # autre corpus : ignoré

    status = rag_status(db)

    assert status.chunks_total == 9
    assert status.chunks_searchable == 4  # a-0, b-0, c-0, g-0
    assert status.chunks_other_model == 1
    assert status.chunks_orphan == 1
    assert status.documents_total == 6
    assert status.documents_published == 5
    assert status.documents_indexed == 5  # tous sauf « never »
    assert status.documents_unreachable == 1
    assert status.last_indexed_at == INDEXED_AT + timedelta(hours=1)
    assert status.last_document_change_at == INDEXED_AT + timedelta(days=2)
    assert [(item.id, item.reason) for item in status.to_index] == [
        (never.id, "jamais_indexe"),
        (changed.id, "modifie_depuis_indexation"),
    ]
    assert status.to_index_total == 2


def test_document_reindexed_after_change_is_up_to_date(db):
    document = _document(db, "Règlement", changed_at=INDEXED_AT)
    _chunk(db, "r-0", str(document.id), created_at=INDEXED_AT + timedelta(minutes=5))

    assert rag_status(db).to_index == []


def test_admin_reads_status_via_api(client, db):
    document = _document(db, "Règlement des études")
    _chunk(db, "api-0", str(document.id))
    db.commit()

    response = client.get("/api/v1/rag/status", headers=login(client, *ADMIN))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["corpus"] == settings.rag_corpus
    assert body["chunks"] == {"total": 1, "searchable": 1, "other_model": 0, "orphan": 0}
    assert body["documents"]["indexed"] == 1
    assert body["last_indexed_at"].startswith("2026-12-20T10:00:00")
    assert body["to_index"] == {"total": 0, "items": []}


def test_status_is_admin_only(client):
    assert client.get("/api/v1/rag/status").status_code == 401
    register(client, "sa94-candidat@test.tn", "motdepasse1")
    candidate = login(client, "sa94-candidat@test.tn", "motdepasse1")
    assert client.get("/api/v1/rag/status", headers=candidate).status_code == 403


def test_each_document_reports_its_own_indexing_state(db):
    ok = _document(db, "À jour", changed_at=INDEXED_AT)
    never = _document(db, "Jamais indexé")
    changed = _document(db, "Modifié", changed_at=INDEXED_AT + timedelta(days=1))
    old_model = _document(db, "Ancien modèle")
    broken = _document(db, "Lien cassé", http_status=404)
    draft = _document(db, "Non publié", validated=False, url="https://iit.tn/x.pdf")
    _chunk(db, "s-0", str(ok.id))
    _chunk(db, "s-1", str(ok.id), text="court", created_at=INDEXED_AT + timedelta(hours=1))
    _chunk(db, "s-2", str(changed.id))
    _chunk(db, "s-3", str(old_model.id), model="ancien-modele")
    _chunk(db, "s-4", str(broken.id))
    _chunk(db, "s-5", "autre-id", metadata={"url": draft.source_url})
    _chunk(db, "s-6", "inconnu")

    documents = [ok, never, changed, old_model, broken, draft]
    indexes = document_indexes(db, documents)
    assert [indexes[d.id].state for d in documents] == [
        "a_jour", "jamais_indexe", "modifie_depuis_indexation", "autre_modele", "source_inaccessible", "a_jour",
    ]
    assert (indexes[ok.id].chunks, indexes[ok.id].searchable) == (2, 1)
    assert indexes[ok.id].indexed_at == INDEXED_AT + timedelta(hours=1)
    assert (indexes[draft.id].chunks, indexes[draft.id].searchable) == (1, 0)
    assert indexes[never.id].indexed_at is None
