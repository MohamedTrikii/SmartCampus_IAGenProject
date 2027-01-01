import logging
from collections.abc import Sequence
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.api.deps import CurrentUser, DbDep, require_roles
from app.api.schemas import (
    DocumentIndexingOut,
    OfficialDocumentOut,
    RagChunksStatusOut,
    RagDocumentsStatusOut,
    RagDocumentToIndexOut,
    RagStatusOut,
    RagToIndexOut,
)
from app.core.config import settings
from app.core.errors import ApiError
from app.db.models import OfficialDocument, UserRole
from app.scraping.fetcher import MAX_DOCUMENT_BYTES
from app.services.document_indexing import claim_indexing, run_indexing
from app.services.documents import save_official_document
from app.services.rag_status import document_indexes, rag_status

router = APIRouter(prefix="/rag/documents", tags=["Documents"])
status_router = APIRouter(prefix="/rag", tags=["Documents"])
log = logging.getLogger(__name__)

MAX_PDF_SIZE = MAX_DOCUMENT_BYTES  # 10 Mio


def _stored_file(document: OfficialDocument) -> Path | None:
    """PDF du document, seulement s'il est bien rangé dans DOCUMENTS_DIR."""
    if not document.file_path:
        return None
    path = Path(document.file_path).resolve()
    if not path.is_relative_to(Path(settings.documents_dir).resolve()) or not path.is_file():
        return None
    return path


def _out(db: DbDep, documents: Sequence[OfficialDocument]) -> list[OfficialDocumentOut]:
    indexes = document_indexes(db, documents)
    result = []
    for document in documents:
        item = OfficialDocumentOut.model_validate(document)
        item.has_file = _stored_file(document) is not None
        item.indexing = DocumentIndexingOut.model_validate(indexes[document.id])
        result.append(item)
    return result


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.admin))],
)
def upload_document(
    db: DbDep,
    background: BackgroundTasks,
    file: UploadFile = File(...),
    title: str = Form(...),
    doc_type: str = Form(...),
    institution_id: int | None = Form(None),
) -> dict[str, int]:
    pdf_content = file.file.read(MAX_PDF_SIZE + 1)
    if len(pdf_content) > MAX_PDF_SIZE:
        raise ApiError(413, "Le PDF dépasse 10 Mio.", "DOCUMENT_TOO_LARGE")

    try:
        document_id = save_official_document(
            db,
            pdf_content=pdf_content,
            title=title,
            doc_type=doc_type,
            institution_id=institution_id,
            storage_dir=Path(settings.documents_dir),
        )
    except ValueError as exc:
        raise ApiError(400, str(exc), "INVALID_DOCUMENT") from exc

    if settings.rag_index_on_upload and claim_indexing(db, document_id):
        background.add_task(run_indexing, document_id)
    return {"id": document_id}


@router.get(
    "",
    response_model=list[OfficialDocumentOut],
    dependencies=[Depends(require_roles(UserRole.admin))],
)
def list_documents(
    db: DbDep,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    is_validated: bool | None = Query(None, description="false = documents en attente de publication"),
):
    statement = select(OfficialDocument)
    if is_validated is not None:
        statement = statement.where(OfficialDocument.is_validated.is_(is_validated))
    statement = statement.order_by(OfficialDocument.id.desc()).offset(offset).limit(limit)
    return _out(db, db.scalars(statement).all())


@router.get(
    "/{document_id}",
    response_model=OfficialDocumentOut,
    dependencies=[Depends(require_roles(UserRole.admin))],
)
def get_document(document_id: int, db: DbDep):
    document = db.get(OfficialDocument, document_id)
    if document is None:
        raise ApiError(404, "Document introuvable.", "DOCUMENT_NOT_FOUND")

    return _out(db, [document])[0]


@router.get(
    "/{document_id}/file",
    response_class=FileResponse,
    dependencies=[Depends(require_roles(UserRole.admin))],
    summary="Lire le PDF, pour le vérifier avant de le publier",
)
def read_document_file(document_id: int, db: DbDep):
    document = db.get(OfficialDocument, document_id)
    path = _stored_file(document) if document is not None else None
    if path is None:
        raise ApiError(404, "Aucun fichier pour ce document.", "DOCUMENT_NOT_FOUND")
    return FileResponse(path, media_type="application/pdf", filename=f"document-{document_id}.pdf",
                        content_disposition_type="inline")


@router.post(
    "/{document_id}/index",
    response_model=OfficialDocumentOut,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_roles(UserRole.admin))],
    summary="Indexer ou réindexer le PDF, en arrière-plan",
)
def index_document(document_id: int, db: DbDep, background: BackgroundTasks):
    document = db.get(OfficialDocument, document_id)
    if document is None:
        raise ApiError(404, "Document introuvable.", "DOCUMENT_NOT_FOUND")
    if _stored_file(document) is None:
        raise ApiError(409, "Aucun PDF à indexer pour ce document.", "DOCUMENT_WITHOUT_FILE")
    if not claim_indexing(db, document_id):
        raise ApiError(409, "L'indexation de ce document est déjà en cours.", "INDEXING_IN_PROGRESS")
    background.add_task(run_indexing, document_id)
    db.refresh(document)
    return _out(db, [document])[0]


def _set_published(db: DbDep, document_id: int, published: bool, user_id) -> OfficialDocumentOut:
    """Publication décidée par un responsable : seuls les documents validés alimentent le RAG
    (filtre is_validated de app/services/semantic_search.py). Appeler deux fois ne change rien."""
    document = db.get(OfficialDocument, document_id)
    if document is None:
        raise ApiError(404, "Document introuvable.", "DOCUMENT_NOT_FOUND")
    if document.is_validated != published:
        document.is_validated = published
        db.commit()
        db.refresh(document)
        log.info("document %s %s par l'utilisateur %s", document.id, "publié" if published else "retiré", user_id)
    return _out(db, [document])[0]


@router.post(
    "/{document_id}/publish",
    response_model=OfficialDocumentOut,
    dependencies=[Depends(require_roles(UserRole.admin))],
    summary="Publier un document : ses passages deviennent consultables par le chat",
)
def publish_document(document_id: int, db: DbDep, user: CurrentUser):
    return _set_published(db, document_id, True, user.id)


@router.post(
    "/{document_id}/unpublish",
    response_model=OfficialDocumentOut,
    dependencies=[Depends(require_roles(UserRole.admin))],
    summary="Retirer un document de la publication : le chat ne le consulte plus",
)
def unpublish_document(document_id: int, db: DbDep, user: CurrentUser):
    return _set_published(db, document_id, False, user.id)


@status_router.get(
    "/status",
    response_model=RagStatusOut,
    dependencies=[Depends(require_roles(UserRole.admin))],
    summary="État de la base vectorielle : passages consultables, documents à indexer, dernière indexation",
)
def get_rag_status(db: DbDep) -> RagStatusOut:
    current = rag_status(db)
    return RagStatusOut(
        corpus=current.corpus,
        embedding_model=current.embedding_model,
        chunks=RagChunksStatusOut(
            total=current.chunks_total,
            searchable=current.chunks_searchable,
            other_model=current.chunks_other_model,
            orphan=current.chunks_orphan,
        ),
        documents=RagDocumentsStatusOut(
            total=current.documents_total,
            published=current.documents_published,
            indexed=current.documents_indexed,
            unreachable=current.documents_unreachable,
        ),
        last_indexed_at=current.last_indexed_at,
        last_document_change_at=current.last_document_change_at,
        to_index=RagToIndexOut(
            total=current.to_index_total,
            items=[
                RagDocumentToIndexOut(id=item.id, title=item.title, reason=item.reason)
                for item in current.to_index
            ],
        ),
    )
