"""Indexation des PDF officiels dans la base vectorielle (SA-49, SA-94).

Un PDF déposé est indexé en arrière-plan, même non publié : la recherche filtre sur `is_validated`, donc le chat
ne le consulte qu'après la publication par un responsable.
"""
import logging
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

from pypdf.errors import DependencyError, PyPdfError
from sqlalchemy import delete, or_, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import OfficialDocument, RagChunk
from app.db.session import SessionLocal
from app.services.pdf_text import extract_pdf_pages, split_pdf_pages
from app.services.semantic_search import SemanticSearchUnavailable, _load_embedding_model

log = logging.getLogger("smartcampus.rag.index")

# au-delà, l'indexation est considérée comme interrompue (serveur arrêté) et peut être relancée
INDEXING_TIMEOUT = timedelta(minutes=30)
_one_at_a_time = Lock()  # les embeddings occupent tout le processeur : un document à la fois


class IndexingError(ValueError):
    """Échec dont le message peut être montré à l'administrateur."""


def index_pdf_document(
    db: Session,
    *,
    pdf_path: Path,
    corpus: str,
    document_id: str,
    embedding_model: str,
    embed_passages: Callable[[list[str]], list[list[float]]],
) -> int:
    passages = split_pdf_pages(extract_pdf_pages(pdf_path))
    if not passages:
        raise IndexingError("Aucun texte extrait du PDF. Un document scanné doit d'abord être converti en texte.")

    vectors = embed_passages([content for _, content in passages])
    if len(vectors) != len(passages) or any(len(vector) != 768 for vector in vectors):
        raise IndexingError("Un vecteur de 768 valeurs est attendu par passage.")

    chunks = [
        RagChunk(
            corpus=corpus,
            chunk_id=f"{document_id}:{index}",
            document_id=document_id,
            chunk_index=index,
            content_text=content,
            chunk_metadata={"page_number": page_number},
            embedding=vector,
            embedding_model=embedding_model,
        )
        for index, ((page_number, content), vector) in enumerate(
            zip(passages, vectors, strict=True)
        )
    ]

    db.execute(
        delete(RagChunk).where(
            RagChunk.corpus == corpus,
            RagChunk.document_id == document_id,
        )
    )
    db.add_all(chunks)
    db.flush()
    return len(chunks)


def embed_passages(texts: list[str]) -> list[list[float]]:
    """Embeddings E5 des passages (préfixe `passage:`, comme scripts/ingest_rag.py)."""
    encoded = _load_embedding_model(settings.rag_embedding_model).encode(
        [f"passage: {text}" for text in texts],
        batch_size=16,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return [[float(value) for value in vector] for vector in encoded]


def claim_indexing(db: Session, document_id: int) -> bool:
    """Réserve l'indexation du document ; False si elle est déjà en cours."""
    now = datetime.now(timezone.utc)
    started = OfficialDocument.indexing_started_at
    claimed = db.execute(
        update(OfficialDocument)
        .where(OfficialDocument.id == document_id, or_(started.is_(None), started < now - INDEXING_TIMEOUT))
        .values(indexing_started_at=now, index_error=None)
        .execution_options(synchronize_session=False)
    ).rowcount
    db.commit()
    return bool(claimed)


def _finish(db: Session, document_id: int, error: str | None) -> None:
    db.execute(
        update(OfficialDocument)
        .where(OfficialDocument.id == document_id)
        .values(indexing_started_at=None, index_error=error)
        .execution_options(synchronize_session=False)
    )
    db.commit()


def run_indexing(document_id: int) -> None:
    """Tâche d'arrière-plan, après `claim_indexing`. En cas d'échec, les anciens passages sont conservés."""
    with _one_at_a_time, SessionLocal() as db:
        try:
            document = db.get(OfficialDocument, document_id)
            if document is None or not document.file_path:
                raise IndexingError("Aucun fichier pour ce document.")
            count = index_pdf_document(
                db,
                pdf_path=Path(document.file_path),
                corpus=settings.rag_corpus,
                document_id=str(document_id),
                embedding_model=settings.rag_embedding_model,
                embed_passages=embed_passages,
            )
            _finish(db, document_id, None)  # même transaction que les passages
            log.info("document %s indexé : %s passages", document_id, count)
        except Exception as exc:  # toute erreur doit être visible dans le suivi, jamais perdue
            db.rollback()
            log.exception("échec de l'indexation du document %s", document_id)
            _finish(db, document_id, _error_message(exc))


def _error_message(exc: Exception) -> str:
    """Message pour l'administrateur : le détail technique reste dans le journal du serveur."""
    if isinstance(exc, IndexingError):
        return str(exc)
    if isinstance(exc, SemanticSearchUnavailable):
        return "Le modèle d'embedding n'est pas installé sur le serveur (requirements-rag.txt)."
    if isinstance(exc, (PyPdfError, DependencyError)):
        return "Le PDF n'a pas pu être lu : fichier abîmé ou protégé."
    if isinstance(exc, FileNotFoundError):
        return "Le fichier du document est introuvable sur le serveur."
    return "Échec technique pendant l'indexation : voir le journal du serveur."
