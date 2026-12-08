from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy import select

from app.api.deps import DbDep, require_roles
from app.api.schemas import OfficialDocumentOut
from app.core.config import settings
from app.core.errors import ApiError
from app.db.models import OfficialDocument, UserRole
from app.scraping.fetcher import MAX_DOCUMENT_BYTES
from app.services.documents import save_official_document

router = APIRouter(prefix="/rag/documents", tags=["Documents"])

MAX_PDF_SIZE = MAX_DOCUMENT_BYTES  # 10 Mio


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.admin))],
)
def upload_document(
    db: DbDep,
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
):
    statement = (
        select(OfficialDocument)
        .order_by(OfficialDocument.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return db.scalars(statement).all()


@router.get(
    "/{document_id}",
    response_model=OfficialDocumentOut,
    dependencies=[Depends(require_roles(UserRole.admin))],
)
def get_document(document_id: int, db: DbDep):
    document = db.get(OfficialDocument, document_id)
    if document is None:
        raise ApiError(404, "Document introuvable.", "DOCUMENT_NOT_FOUND")

    return document
