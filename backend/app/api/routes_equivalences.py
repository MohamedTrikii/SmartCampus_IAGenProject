"""Dossiers d'équivalence : pièces PDF, extraction de relevés et matières corrigibles."""
import re
import secrets
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbDep, require_roles
from app.core.config import settings
from app.core.errors import ApiError
from app.db.models import Program, User, UserRole
from app.db.models_workflow import (
    Attachment,
    EquivalenceCourse,
    EquivalenceReport,
    EquivalenceReportStatus,
    EquivalenceRequest,
    EquivalenceStatus,
    StatusHistory,
)
from app.domain.equivalence_analysis import (
    DISCLAIMER,
    CurriculumMissingError,
    analyze_equivalence,
)
from app.domain.workflow import CANDIDAT, RESPONSABLE, TransitionError, change_status, make_reference
from app.llm.client import LLMClient, get_llm

router = APIRouter(tags=["équivalences"])

CandidateDep = Annotated[User, Depends(require_roles(UserRole.candidate))]
MANAGER_ROLES = (UserRole.admin, UserRole.direction, UserRole.academic_iit, UserRole.academic_isb)
REVIEWER_ROLES = (UserRole.admin, UserRole.academic_iit, UserRole.academic_isb)
SCOPE_BY_ROLE = {UserRole.academic_iit: "IIT", UserRole.academic_isb: "ISB"}
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 100
MAX_EXTRACTED_TEXT = 100_000
COURSE_GRADE = re.compile(
    r"^\s*(?P<name>.+?)\s+(?P<grade>\d{1,2}(?:[.,]\d{1,2})?)"
    r"\s*(?:/|sur)\s*(?P<max_grade>\d{1,2}(?:[.,]\d{1,2})?)"
    r"(?P<tail>.*)$",
    re.IGNORECASE,
)
COURSE_CREDITS = re.compile(r"(?P<credits>\d{1,3}(?:[.,]\d{1,2})?)\s*(?:ects|cr[ée]dits?)\b", re.IGNORECASE)
COURSE_HOURS = re.compile(r"(?P<hours>\d{1,4}(?:[.,]\d{1,2})?)\s*(?:h|heures?)\b", re.IGNORECASE)


class EquivalenceCreate(BaseModel):
    previous_institution: str = Field(min_length=2, max_length=200)
    previous_diploma: str = Field(min_length=2, max_length=200)
    target_program_id: int | None = Field(default=None, gt=0)
    academic_path: str | None = Field(default=None, max_length=5000)


class EquivalenceUpdate(BaseModel):
    previous_institution: str | None = Field(default=None, min_length=2, max_length=200)
    previous_diploma: str | None = Field(default=None, min_length=2, max_length=200)
    target_program_id: int | None = Field(default=None, gt=0)
    academic_path: str | None = Field(default=None, max_length=5000)


class CourseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    academic_year: str | None = Field(default=None, max_length=9)
    semester: str | None = Field(default=None, max_length=30)
    grade: Decimal | None = Field(default=None, ge=0, le=1000)
    max_grade: Decimal | None = Field(default=Decimal("20"), gt=0, le=1000)
    credits: Decimal | None = Field(default=None, gt=0, le=1000)
    hours: Decimal | None = Field(default=None, gt=0, le=5000)
    competencies: list[str] = Field(default_factory=list, max_length=30)
    description: str | None = Field(default=None, max_length=10000)
    source_attachment_id: int | None = Field(default=None, gt=0)


class CourseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    academic_year: str | None = Field(default=None, max_length=9)
    semester: str | None = Field(default=None, max_length=30)
    grade: Decimal | None = Field(default=None, ge=0, le=1000)
    max_grade: Decimal | None = Field(default=None, gt=0, le=1000)
    credits: Decimal | None = Field(default=None, gt=0, le=1000)
    hours: Decimal | None = Field(default=None, gt=0, le=5000)
    competencies: list[str] | None = Field(default=None, max_length=30)
    description: str | None = Field(default=None, max_length=10000)
    source_attachment_id: int | None = Field(default=None, gt=0)


class StatusChange(BaseModel):
    status: EquivalenceStatus
    comment: str | None = Field(default=None, max_length=5000)


class ReportDecisionIn(BaseModel):
    status: EquivalenceReportStatus
    comment: str | None = Field(default=None, max_length=5000)
    finalize_request: bool = False


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    doc_type: str
    original_name: str
    mime_type: str | None
    size_bytes: int | None
    is_verified: bool
    extracted_text: str | None
    uploaded_at: datetime


class CourseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_attachment_id: int | None
    name: str
    academic_year: str | None
    semester: str | None
    grade: Decimal | None
    max_grade: Decimal | None
    credits: Decimal | None
    hours: Decimal | None
    competencies: list[str]
    description: str | None
    extracted: bool
    created_at: datetime


class EquivalenceReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    equivalence_request_id: uuid.UUID
    target_program_id: int
    status: EquivalenceReportStatus
    indicative_rate: Decimal
    course_matches: list[dict]
    missing_courses: list[dict]
    summary: str
    analysis_source: str
    generated_by_model: str | None
    generated_by_id: uuid.UUID | None
    reviewed_by_id: uuid.UUID | None
    decision_comment: str | None
    reviewed_at: datetime | None
    created_at: datetime
    disclaimer: str = DISCLAIMER


class EquivalenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    reference: str
    candidate_id: uuid.UUID
    target_program_id: int | None
    previous_institution: str
    previous_diploma: str
    academic_path: str | None
    status: EquivalenceStatus
    reviewer_id: uuid.UUID | None
    decision_comment: str | None
    submitted_at: datetime | None
    decided_at: datetime | None
    created_at: datetime
    attachments: list[AttachmentOut] = Field(default_factory=list)
    courses: list[CourseOut] = Field(default_factory=list)
    reports: list[EquivalenceReportOut] = Field(default_factory=list)


def _loaded_request(db, reference: str) -> EquivalenceRequest:
    request = db.scalar(
        select(EquivalenceRequest)
        .where(EquivalenceRequest.reference == reference)
        .options(
            selectinload(EquivalenceRequest.attachments),
            selectinload(EquivalenceRequest.courses),
            selectinload(EquivalenceRequest.reports),
        )
    )
    if request is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Demande d'équivalence introuvable", "EQUIVALENCE_NOT_FOUND")
    return request


def _check_program(db, program_id: int | None) -> None:
    if program_id is not None and db.get(Program, program_id) is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Formation introuvable", "PROGRAM_NOT_FOUND")


def _check_view_access(db, request: EquivalenceRequest, user: User) -> None:
    if user.role == UserRole.candidate:
        if request.candidate_id != user.id:
            raise ApiError(status.HTTP_404_NOT_FOUND, "Demande d'équivalence introuvable", "EQUIVALENCE_NOT_FOUND")
        return
    if user.role not in MANAGER_ROLES:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Droits insuffisants pour consulter cette demande", "FORBIDDEN")
    _check_scope(db, request, user)


def _check_scope(db, request: EquivalenceRequest, user: User) -> None:
    institution_code = SCOPE_BY_ROLE.get(user.role)
    if institution_code is None:
        return
    program = db.get(Program, request.target_program_id) if request.target_program_id is not None else None
    if program is None or program.institution.code != institution_code:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Demande hors périmètre", "OUT_OF_SCOPE")


def _ensure_editable(request: EquivalenceRequest) -> None:
    if request.status not in (EquivalenceStatus.brouillon, EquivalenceStatus.complement_demande):
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "Le dossier ne peut plus être modifié à ce stade",
            "EQUIVALENCE_NOT_EDITABLE",
        )


def _new_reference(db) -> str:
    year = datetime.now(timezone.utc).year
    for _ in range(10):
        reference = make_reference("EQV", secrets.randbelow(999_999) + 1, year)
        if db.scalar(select(EquivalenceRequest.id).where(EquivalenceRequest.reference == reference)) is None:
            return reference
    raise ApiError(status.HTTP_503_SERVICE_UNAVAILABLE, "Impossible de générer une référence", "REFERENCE_UNAVAILABLE")


def _course_rows(text: str) -> list[dict]:
    rows = []
    seen = set()
    for line in text.splitlines():
        match = COURSE_GRADE.match(line.strip().strip("|"))
        if match is None:
            continue
        name = " ".join(match.group("name").split()).strip(" -:;|")
        if not name or len(name) > 200 or name.casefold() in seen:
            continue
        grade = Decimal(match.group("grade").replace(",", "."))
        max_grade = Decimal(match.group("max_grade").replace(",", "."))
        if max_grade <= 0 or grade > max_grade:
            continue
        seen.add(name.casefold())
        row: dict = {"name": name, "grade": grade, "max_grade": max_grade, "extracted": True}
        tail = match.group("tail") or ""
        if c_match := COURSE_CREDITS.search(tail):
            credits = Decimal(c_match.group("credits").replace(",", "."))
            if 0 < credits <= 1000:
                row["credits"] = credits
        if h_match := COURSE_HOURS.search(tail):
            hours = Decimal(h_match.group("hours").replace(",", "."))
            if 0 < hours <= 5000:
                row["hours"] = hours
        rows.append(row)
    return rows


def _extract_pdf(content: bytes) -> str:
    if not content.startswith(b"%PDF-"):
        raise ApiError(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Le document doit être un PDF", "UNSUPPORTED_DOCUMENT")
    try:
        reader = PdfReader(BytesIO(content), strict=False)
        if reader.is_encrypted:
            raise ApiError(status.HTTP_422_UNPROCESSABLE_ENTITY, "Le PDF est protégé par mot de passe", "PDF_ENCRYPTED")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ApiError(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Le PDF dépasse 100 pages", "DOCUMENT_TOO_LARGE")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except (PdfReadError, ValueError, OSError) as exc:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_ENTITY, "Le PDF est illisible", "INVALID_DOCUMENT") from exc
    return text[:MAX_EXTRACTED_TEXT]


def _file_path(attachment: Attachment) -> Path:
    root = Path(settings.upload_dir).resolve()
    path = (root / attachment.storage_path).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Fichier introuvable", "DOCUMENT_NOT_FOUND") from exc
    if not path.is_file():
        raise ApiError(status.HTTP_404_NOT_FOUND, "Fichier introuvable", "DOCUMENT_NOT_FOUND")
    return path


@router.post("/equivalences", response_model=EquivalenceOut, status_code=status.HTTP_201_CREATED)
def create_equivalence(payload: EquivalenceCreate, db: DbDep, user: CandidateDep):
    _check_program(db, payload.target_program_id)
    request = EquivalenceRequest(
        reference=_new_reference(db),
        candidate_id=user.id,
        previous_institution=payload.previous_institution.strip(),
        previous_diploma=payload.previous_diploma.strip(),
        target_program_id=payload.target_program_id,
        academic_path=payload.academic_path,
    )
    db.add(request)
    db.commit()
    return _loaded_request(db, request.reference)


@router.get("/equivalences", response_model=list[EquivalenceOut])
def list_equivalences(
    db: DbDep,
    user: CurrentUser,
    status_filter: Annotated[EquivalenceStatus | None, Query(alias="status")] = None,
    program_code: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    query = select(EquivalenceRequest).options(
        selectinload(EquivalenceRequest.attachments),
        selectinload(EquivalenceRequest.courses),
        selectinload(EquivalenceRequest.reports),
    )
    if user.role == UserRole.candidate:
        query = query.where(EquivalenceRequest.candidate_id == user.id)
    elif user.role in MANAGER_ROLES:
        institution_code = SCOPE_BY_ROLE.get(user.role)
        if institution_code:
            query = query.join(Program, EquivalenceRequest.target_program_id == Program.id).where(
                Program.institution.has(code=institution_code)
            )
    else:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Droits insuffisants pour consulter les demandes", "FORBIDDEN")
    if status_filter is not None:
        query = query.where(EquivalenceRequest.status == status_filter)
    if program_code:
        query = query.where(EquivalenceRequest.target_program.has(code=program_code.strip().upper()))
    return db.scalars(
        query.order_by(EquivalenceRequest.created_at.desc()).offset(offset).limit(limit)
    ).all()


@router.get("/equivalences/{reference}", response_model=EquivalenceOut)
def read_equivalence(reference: str, db: DbDep, user: CurrentUser):
    request = _loaded_request(db, reference)
    _check_view_access(db, request, user)
    return request


@router.patch("/equivalences/{reference}", response_model=EquivalenceOut)
def update_equivalence(reference: str, payload: EquivalenceUpdate, db: DbDep, user: CandidateDep):
    request = _loaded_request(db, reference)
    _check_view_access(db, request, user)
    _ensure_editable(request)
    values = payload.model_dump(exclude_unset=True)
    if "target_program_id" in values:
        _check_program(db, values["target_program_id"])
    for field, value in values.items():
        setattr(request, field, value.strip() if field in ("previous_institution", "previous_diploma") and value else value)
    db.commit()
    return _loaded_request(db, reference)


@router.post("/equivalences/{reference}/attachments", response_model=EquivalenceOut, status_code=201)
async def upload_equivalence_attachment(
    reference: str,
    db: DbDep,
    user: CandidateDep,
    doc_type: Annotated[Literal["releve_notes", "descriptif_matiere"], Form()],
    file: Annotated[UploadFile, File()],
):
    request = _loaded_request(db, reference)
    _check_view_access(db, request, user)
    _ensure_editable(request)
    original_name = (file.filename or "document.pdf").replace("\\", "/").rsplit("/", 1)[-1][:255]
    content = await file.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise ApiError(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Le document dépasse 10 Mo", "DOCUMENT_TOO_LARGE")
    text = _extract_pdf(content)
    attachment = Attachment(
        equivalence_request_id=request.id,
        doc_type=doc_type,
        original_name=original_name,
        storage_path=f"equivalences/{request.id}/{uuid.uuid4()}.pdf",
        mime_type="application/pdf",
        size_bytes=len(content),
        extracted_text=text or None,
    )
    db.add(attachment)
    db.flush()
    if doc_type == "releve_notes":
        for row in _course_rows(text):
            db.add(EquivalenceCourse(equivalence_request_id=request.id, source_attachment_id=attachment.id, **row))
    path = Path(settings.upload_dir) / attachment.storage_path
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        db.commit()
    except OSError as exc:
        db.rollback()
        path.unlink(missing_ok=True)
        raise ApiError(status.HTTP_500_INTERNAL_SERVER_ERROR, "Échec de l'enregistrement du document",
                       "DOCUMENT_STORAGE_FAILED") from exc
    except SQLAlchemyError:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    db.expire(request, ["attachments", "courses"])
    return _loaded_request(db, reference)


@router.get("/equivalences/{reference}/attachments/{attachment_id}")
def download_equivalence_attachment(
    reference: str, attachment_id: int, db: DbDep, user: CurrentUser
):
    request = _loaded_request(db, reference)
    _check_view_access(db, request, user)
    attachment = db.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id, Attachment.equivalence_request_id == request.id
        )
    )
    if attachment is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Pièce introuvable", "DOCUMENT_NOT_FOUND")
    return FileResponse(_file_path(attachment), media_type="application/pdf", filename=attachment.original_name)


@router.delete("/equivalences/{reference}/attachments/{attachment_id}", status_code=204)
def delete_equivalence_attachment(reference: str, attachment_id: int, db: DbDep, user: CandidateDep):
    request = _loaded_request(db, reference)
    _check_view_access(db, request, user)
    _ensure_editable(request)
    attachment = db.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id, Attachment.equivalence_request_id == request.id
        )
    )
    if attachment is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Pièce introuvable", "DOCUMENT_NOT_FOUND")
    path = _file_path(attachment)
    db.delete(attachment)
    db.commit()
    path.unlink(missing_ok=True)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _check_source_attachment(db, request: EquivalenceRequest, attachment_id: int | None) -> None:
    if attachment_id is not None and db.scalar(
        select(Attachment.id).where(
            Attachment.id == attachment_id, Attachment.equivalence_request_id == request.id
        )
    ) is None:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_ENTITY, "La pièce ne fait pas partie de ce dossier",
                       "INVALID_SOURCE_DOCUMENT")


def _validate_course_grade(grade: Decimal | None, max_grade: Decimal | None) -> None:
    if grade is not None and max_grade is not None and grade > max_grade:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_ENTITY, "La note dépasse la note maximale", "INVALID_COURSE_GRADE")


@router.post("/equivalences/{reference}/courses", response_model=CourseOut, status_code=201)
def create_equivalence_course(reference: str, payload: CourseCreate, db: DbDep, user: CandidateDep):
    request = _loaded_request(db, reference)
    _check_view_access(db, request, user)
    _ensure_editable(request)
    name = payload.name.strip()
    if not name:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_ENTITY, "Le nom de la matière est obligatoire",
                       "INVALID_COURSE")
    _check_source_attachment(db, request, payload.source_attachment_id)
    _validate_course_grade(payload.grade, payload.max_grade)
    competencies = [c.strip() for c in payload.competencies if c and c.strip()]
    course = EquivalenceCourse(
        equivalence_request_id=request.id,
        **{
            **payload.model_dump(exclude={"name", "competencies"}),
            "name": name,
            "competencies": competencies,
        },
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    return course


@router.patch("/equivalences/{reference}/courses/{course_id}", response_model=CourseOut)
def update_equivalence_course(
    reference: str, course_id: int, payload: CourseUpdate, db: DbDep, user: CandidateDep
):
    request = _loaded_request(db, reference)
    _check_view_access(db, request, user)
    _ensure_editable(request)
    course = db.scalar(
        select(EquivalenceCourse).where(
            EquivalenceCourse.id == course_id, EquivalenceCourse.equivalence_request_id == request.id
        )
    )
    if course is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Matière introuvable", "COURSE_NOT_FOUND")
    values = payload.model_dump(exclude_unset=True)
    _check_source_attachment(db, request, values.get("source_attachment_id"))
    name = values.get("name")
    if name is not None:
        values["name"] = name.strip()
        if not values["name"]:
            raise ApiError(status.HTTP_422_UNPROCESSABLE_ENTITY, "Le nom de la matière est obligatoire",
                           "INVALID_COURSE")
    grade = values.get("grade", course.grade)
    max_grade = values.get("max_grade", course.max_grade)
    _validate_course_grade(grade, max_grade)
    if "competencies" in values and values["competencies"] is not None:
        values["competencies"] = [c.strip() for c in values["competencies"] if c and c.strip()]
    for field, value in values.items():
        setattr(course, field, value)
    course.extracted = False
    db.commit()
    db.refresh(course)
    return course


@router.delete("/equivalences/{reference}/courses/{course_id}", status_code=204)
def delete_equivalence_course(reference: str, course_id: int, db: DbDep, user: CandidateDep):
    request = _loaded_request(db, reference)
    _check_view_access(db, request, user)
    _ensure_editable(request)
    course = db.scalar(
        select(EquivalenceCourse).where(
            EquivalenceCourse.id == course_id, EquivalenceCourse.equivalence_request_id == request.id
        )
    )
    if course is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Matière introuvable", "COURSE_NOT_FOUND")
    db.delete(course)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/equivalences/{reference}/status", response_model=EquivalenceOut)
def change_equivalence_status(reference: str, payload: StatusChange, db: DbDep, user: CurrentUser):
    request = _loaded_request(db, reference)
    if user.role == UserRole.candidate:
        _check_view_access(db, request, user)
        actor = CANDIDAT
    elif user.role in REVIEWER_ROLES:
        _check_scope(db, request, user)
        actor = RESPONSABLE
    else:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Droits insuffisants pour modifier le statut", "FORBIDDEN")
    try:
        change_status(db, request, payload.status, actor, user_id=user.id, comment=payload.comment)
    except TransitionError as exc:
        raise ApiError(status.HTTP_409_CONFLICT, str(exc), "INVALID_TRANSITION") from exc
    db.commit()
    return _loaded_request(db, reference)


class StatusHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_type: str
    entity_id: str
    old_status: str | None
    new_status: str
    changed_by_id: uuid.UUID | None
    actor_label: str
    comment: str | None
    changed_at: datetime


@router.get("/equivalences/{reference}/history", response_model=list[StatusHistoryOut])
def list_equivalence_history(reference: str, db: DbDep, user: CurrentUser):
    request = _loaded_request(db, reference)
    _check_view_access(db, request, user)
    report_ids = [str(r.id) for r in request.reports]
    filters = [(StatusHistory.entity_type == "equivalence") & (StatusHistory.entity_id == str(request.id))]
    if report_ids:
        filters.append((StatusHistory.entity_type == "equivalence_report") & (StatusHistory.entity_id.in_(report_ids)))
    return db.scalars(select(StatusHistory).where(or_(*filters)).order_by(StatusHistory.changed_at, StatusHistory.id)).all()


def _get_report(db, request: EquivalenceRequest, report_id: uuid.UUID) -> EquivalenceReport:
    report = db.scalar(
        select(EquivalenceReport).where(
            EquivalenceReport.id == report_id,
            EquivalenceReport.equivalence_request_id == request.id,
        )
    )
    if report is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Rapport de pré-analyse introuvable", "REPORT_NOT_FOUND")
    return report


@router.post(
    "/equivalences/{reference}/reports",
    response_model=EquivalenceReportOut,
    status_code=status.HTTP_201_CREATED,
)
def generate_equivalence_report(
    reference: str,
    db: DbDep,
    user: CurrentUser,
    llm: Annotated[LLMClient, Depends(get_llm)],
):
    request = _loaded_request(db, reference)
    if user.role == UserRole.candidate:
        _check_view_access(db, request, user)
    elif user.role in REVIEWER_ROLES:
        _check_scope(db, request, user)
    else:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Droits insuffisants pour lancer la pré-analyse", "FORBIDDEN")

    if request.status in (EquivalenceStatus.acceptee, EquivalenceStatus.refusee):
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "Le dossier a déjà fait l'objet d'une décision finale",
            "EQUIVALENCE_NOT_EDITABLE",
        )
    if request.target_program_id is None:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Une formation visée doit être sélectionnée avant la pré-analyse",
            "TARGET_PROGRAM_REQUIRED",
        )
    if not request.courses:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Au moins une matière suivie est requise pour lancer la pré-analyse",
            "EQUIVALENCE_COURSES_REQUIRED",
        )

    program = db.scalar(
        select(Program)
        .where(Program.id == request.target_program_id)
        .options(selectinload(Program.courses))
    )
    if program is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Formation introuvable", "PROGRAM_NOT_FOUND")

    try:
        analysis = analyze_equivalence(request, program, llm)
    except CurriculumMissingError as exc:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc), "PROGRAM_CURRICULUM_MISSING") from exc

    report = EquivalenceReport(
        equivalence_request_id=request.id,
        target_program_id=program.id,
        status=EquivalenceReportStatus.a_examiner,
        indicative_rate=analysis.indicative_rate,
        course_matches=analysis.course_matches,
        missing_courses=analysis.missing_courses,
        summary=analysis.summary,
        analysis_source=analysis.analysis_source,
        generated_by_model=analysis.generated_by_model,
        generated_by_id=user.id,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


@router.get("/equivalences/{reference}/reports", response_model=list[EquivalenceReportOut])
def list_equivalence_reports(reference: str, db: DbDep, user: CurrentUser):
    request = _loaded_request(db, reference)
    _check_view_access(db, request, user)
    return request.reports


@router.get("/equivalences/{reference}/reports/{report_id}", response_model=EquivalenceReportOut)
def read_equivalence_report(reference: str, report_id: uuid.UUID, db: DbDep, user: CurrentUser):
    request = _loaded_request(db, reference)
    _check_view_access(db, request, user)
    return _get_report(db, request, report_id)


@router.post("/equivalences/{reference}/reports/{report_id}/decision", response_model=EquivalenceReportOut)
def decide_equivalence_report(
    reference: str,
    report_id: uuid.UUID,
    payload: ReportDecisionIn,
    db: DbDep,
    user: CurrentUser,
):
    if user.role not in REVIEWER_ROLES:
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "Seul un responsable académique peut valider ou refuser un rapport d'équivalence",
            "FORBIDDEN",
        )
    request = _loaded_request(db, reference)
    _check_scope(db, request, user)
    report = _get_report(db, request, report_id)
    try:
        change_status(db, report, payload.status, RESPONSABLE, user_id=user.id, comment=payload.comment)
        if payload.finalize_request:
            target_req_status = (
                EquivalenceStatus.acceptee
                if payload.status == EquivalenceReportStatus.valide
                else EquivalenceStatus.refusee
            )
            if request.status == EquivalenceStatus.soumise:
                change_status(
                    db, request, EquivalenceStatus.en_traitement, RESPONSABLE, user_id=user.id, comment=payload.comment
                )
            change_status(db, request, target_req_status, RESPONSABLE, user_id=user.id, comment=payload.comment)
    except TransitionError as exc:
        db.rollback()
        raise ApiError(status.HTTP_409_CONFLICT, str(exc), "INVALID_TRANSITION") from exc
    db.commit()
    db.refresh(report)
    return report
