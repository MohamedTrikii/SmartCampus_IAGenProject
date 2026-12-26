"""État de la base vectorielle pour le tableau de bord des responsables (SA-94).

Lecture seule. Les règles de publication sont celles de la recherche (app/services/semantic_search.py) :
un passage n'est consultable par le chat que s'il appartient au corpus configuré, à un document publié
(is_validated) et joignable (http_status 200 ou inconnu), s'il est assez long et ni archivé, ni supprimé,
ni dans un autre statut que « published ». L'expiration (expires_at) est vérifiée à la recherche.
Les passages calculés avec un autre modèle d'embedding restent consultables mais sont signalés à part :
leurs vecteurs ne sont pas comparables à ceux des questions, il faut réindexer.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import OfficialDocument, RagChunk

TO_INDEX_MAX_ITEMS = 50


@dataclass
class DocumentToIndex:
    id: int
    title: str
    reason: str  # jamais_indexe | modifie_depuis_indexation


@dataclass
class RagStatus:
    corpus: str
    embedding_model: str
    chunks_total: int = 0
    chunks_searchable: int = 0
    chunks_other_model: int = 0
    chunks_orphan: int = 0
    documents_total: int = 0
    documents_published: int = 0
    documents_indexed: int = 0
    documents_unreachable: int = 0
    last_indexed_at: datetime | None = None
    last_document_change_at: datetime | None = None
    to_index: list[DocumentToIndex] = field(default_factory=list)
    to_index_total: int = 0


def _aware(value: datetime | None) -> datetime | None:
    """SQLite rend des dates sans fuseau : on les considère en UTC, comme à l'écriture."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _latest(*values: datetime | None) -> datetime | None:
    present = [_aware(v) for v in values if v is not None]
    return max(present) if present else None


def _published_chunk(metadata: dict) -> bool:
    status = metadata.get("status")
    return (status is None or status == "published") and not metadata.get("archived") and not metadata.get("deleted")


def rag_status(db: Session) -> RagStatus:
    status = RagStatus(corpus=settings.rag_corpus, embedding_model=settings.rag_embedding_model)

    documents = db.scalars(select(OfficialDocument).order_by(OfficialDocument.id)).all()
    by_id = {str(document.id): document for document in documents}
    by_url = {document.source_url: document for document in documents if document.source_url}

    # colonnes légères seulement : jamais les embeddings
    rows = db.execute(
        select(
            RagChunk.document_id,
            RagChunk.chunk_metadata,
            func.length(RagChunk.content_text),
            RagChunk.embedding_model,
            RagChunk.created_at,
        ).where(RagChunk.corpus == settings.rag_corpus)
    ).all()

    indexed_at: dict[int, datetime] = {}
    for document_id, metadata, length, model, created_at in rows:
        metadata = metadata or {}
        status.chunks_total += 1
        status.last_indexed_at = _latest(status.last_indexed_at, created_at)
        if model != settings.rag_embedding_model:
            status.chunks_other_model += 1

        document = by_id.get(document_id) or by_url.get(metadata.get("url"))
        if document is None:
            status.chunks_orphan += 1
            continue
        indexed_at[document.id] = _latest(indexed_at.get(document.id), created_at)

        reachable = document.http_status is None or document.http_status == 200
        if (
            document.is_validated
            and reachable
            and (length or 0) >= settings.rag_min_chunk_chars
            and _published_chunk(metadata)
        ):
            status.chunks_searchable += 1

    to_index: list[DocumentToIndex] = []
    for document in documents:
        status.documents_total += 1
        status.last_document_change_at = _latest(status.last_document_change_at, document.last_changed_at)
        if document.is_validated:
            status.documents_published += 1
        if document.http_status is not None and document.http_status != 200:
            status.documents_unreachable += 1

        last_indexed = indexed_at.get(document.id)
        if last_indexed is not None:
            status.documents_indexed += 1
        if not document.is_validated:
            continue  # un document non publié n'a pas besoin d'être indexé tout de suite
        if last_indexed is None:
            to_index.append(DocumentToIndex(document.id, document.title, "jamais_indexe"))
        elif (changed := _aware(document.last_changed_at)) is not None and changed > last_indexed:
            to_index.append(DocumentToIndex(document.id, document.title, "modifie_depuis_indexation"))

    status.to_index_total = len(to_index)
    status.to_index = to_index[:TO_INDEX_MAX_ITEMS]
    return status
