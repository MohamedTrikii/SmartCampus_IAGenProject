from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pypdf import PdfReader
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbDep, require_roles
from app.core.config import settings
from app.core.errors import ApiError
from app.db.models import Program, User, UserRole
from app.db.models_workflow import (
    Application,
    ApplicationStatus,
    Appointment,
    AppointmentStatus,
    Attachment,
    StatusHistory,
)
from app.domain.workflow import CANDIDAT, RESP_ENTRETIEN, RESPONSABLE, TransitionError, change_status, record_candidate_activity
from app.services.applications import create_application
from app.services.candidate_profile import AcademicInfo, save_academic_info

router = APIRouter(prefix="/applications", tags=["préinscriptions"])
# à changer avec CONSENT_VERSION (frontend/src/lib/preinscription.ts) à chaque modification du texte
APPLICATION_CONSENT_VERSION = "projet-2027-02"
MAX_APPLICATION_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_APPLICATION_ATTACHMENTS = 10  # limite technique par dossier (espace disque), pas une règle de l'établissement
EDITABLE_APPLICATION_STATUSES = (ApplicationStatus.brouillon, ApplicationStatus.complement_demande)

CandidateDep = Annotated[User, Depends(require_roles(UserRole.candidate))]
MANAGER_ROLES = (
    UserRole.admin,
    UserRole.direction,
    UserRole.academic_iit,
    UserRole.academic_isb,
    UserRole.interviewer,
)
DECISION_ROLES = (UserRole.admin, UserRole.academic_iit, UserRole.academic_isb, UserRole.interviewer)
SCOPE_BY_ROLE = {UserRole.academic_iit: "IIT", UserRole.academic_isb: "ISB"}


class ProgramChoice(BaseModel):
    """Formation choisie : par son code (celui du catalogue public et de l'agent) ou par son identifiant."""

    program_code: str | None = Field(default=None, min_length=2, max_length=40, examples=["IIT-LIC-INFO"])
    program_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _one_choice(self):
        if self.program_code is not None and self.program_id is not None:
            raise ValueError("Indiquez program_code ou program_id, pas les deux.")
        return self


class ApplicationCreate(ProgramChoice):
    pass


class ApplicationSubmit(ProgramChoice):
    academic: AcademicInfo | None = None  # profil candidat finalisé à la soumission
    consent: Literal[True]
    consent_text_version: str = Field(min_length=1, max_length=20)


class ApplicationDraftUpdate(BaseModel):
    consent_for_draft: Literal[True]
    consent_text_version: str = Field(min_length=1, max_length=20)
    academic: AcademicInfo = Field(default_factory=AcademicInfo)


class ApplicationAttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    doc_type: str
    original_name: str
    mime_type: str | None
    size_bytes: int | None
    uploaded_at: datetime


class ApplicationDraftOut(BaseModel):
    reference: str
    status: ApplicationStatus
    academic: AcademicInfo | None
    draft_consent_given_at: datetime | None
    draft_consent_text_version: str | None
    attachments: list[ApplicationAttachmentOut]


class ApplicationStatusChange(BaseModel):
    status: ApplicationStatus
    comment: str | None = Field(default=None, max_length=5000)


class ApplicationStatusHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_type: str
    entity_id: str
    old_status: str | None
    new_status: str
    changed_by_id: UUID | None
    actor_label: str
    comment: str | None
    changed_at: datetime


class ApplicationOut(BaseModel):
    id: UUID
    reference: str
    candidate_id: UUID
    candidate_name: str | None = None
    candidate_email: str | None = None
    program_id: int | None
    program_code: str | None
    program_name: str | None = None
    institution_code: str | None = None
    status: ApplicationStatus
    reviewer_comment: str | None = None
    submitted_at: datetime | None = None
    created_at: datetime


def _out(db, application: Application) -> ApplicationOut:
    program = (
        db.scalar(
            select(Program)
            .where(Program.id == application.program_id)
            .options(selectinload(Program.institution))
        )
        if application.program_id is not None
        else None
    )
    candidate = db.get(User, application.candidate_id)
    return ApplicationOut(
        id=application.id,
        reference=application.reference,
        candidate_id=application.candidate_id,
        candidate_name=candidate.full_name if candidate is not None else None,
        candidate_email=candidate.email if candidate is not None else None,
        program_id=application.program_id,
        program_code=program.code if program is not None else None,
        program_name=program.name if program is not None else None,
        institution_code=program.institution.code if program is not None and program.institution else None,
        status=application.status,
        reviewer_comment=application.reviewer_comment,
        submitted_at=application.submitted_at,
        created_at=application.created_at,
    )


def _chosen_program_id(db, choice: ProgramChoice) -> int | None:
    """Identifiant de la formation choisie (active uniquement), None si aucun choix ; 404 si elle n'existe pas."""
    if choice.program_code is None and choice.program_id is None:
        return None
    if choice.program_code is not None:
        condition = Program.code == choice.program_code.strip().upper()
    else:
        condition = Program.id == choice.program_id
    program_id = db.scalar(select(Program.id).where(condition, Program.is_active.is_(True)))
    if program_id is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Formation introuvable.", "PROGRAM_NOT_FOUND")
    return program_id


@router.post(
    "",
    response_model=ApplicationOut,
    status_code=status.HTTP_201_CREATED,
)
def create_application_draft(
    payload: ApplicationCreate,
    db: DbDep,
    candidate: CandidateDep,
) -> ApplicationOut:
    application = create_application(
        db,
        candidate_id=candidate.id,
        program_id=_chosen_program_id(db, payload),
    )
    result = _out(db, application)
    db.commit()
    return result


def _own_application(db, reference: str, candidate: User, *, lock: bool = False) -> Application:
    """Dossier du candidat connecté ; celui d'un autre candidat renvoie 404 (on ne révèle pas qu'il existe)."""
    statement = select(Application).where(
        Application.reference == reference,
        Application.candidate_id == candidate.id,
    )
    if lock:
        statement = statement.with_for_update()
    application = db.scalar(statement)
    if application is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND,
            "Dossier de préinscription introuvable.",
            "APPLICATION_NOT_FOUND",
        )
    return application


def _check_application_scope(db, application: Application, user: User) -> None:
    scope = SCOPE_BY_ROLE.get(user.role)
    if scope is None:
        return
    program = (
        db.scalar(
            select(Program)
            .where(Program.id == application.program_id)
            .options(selectinload(Program.institution))
        )
        if application.program_id is not None
        else None
    )
    if program is None or program.institution.code != scope:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Dossier hors périmètre.", "OUT_OF_SCOPE")


def _visible_application(db, reference: str, user: User, *, lock: bool = False) -> Application:
    if user.role == UserRole.candidate:
        return _own_application(db, reference, user, lock=lock)
    if user.role not in MANAGER_ROLES:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Droits insuffisants.", "FORBIDDEN")
    statement = select(Application).where(Application.reference == reference)
    if lock:
        statement = statement.with_for_update()
    application = db.scalar(statement)
    if application is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND,
            "Dossier de préinscription introuvable.",
            "APPLICATION_NOT_FOUND",
        )
    _check_application_scope(db, application, user)
    return application


def _visible_application_with_attachments(db, reference: str, user: User) -> Application:
    application = _visible_application(db, reference, user)
    if user.role != UserRole.candidate and application.status == ApplicationStatus.brouillon:
        raise ApiError(
            status.HTTP_404_NOT_FOUND,
            "Dossier de préinscription introuvable.",
            "APPLICATION_NOT_FOUND",
        )
    return application


def _ensure_editable(application: Application) -> None:
    if application.status not in EDITABLE_APPLICATION_STATUSES:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "Le dossier ne peut plus être modifié à ce stade.",
            "APPLICATION_NOT_EDITABLE",
        )


def _application_draft_out(db, application: Application) -> ApplicationDraftOut:
    attachments = db.scalars(
        select(Attachment)
        .where(Attachment.application_id == application.id)
        .order_by(Attachment.uploaded_at, Attachment.id)
    ).all()
    return ApplicationDraftOut(
        reference=application.reference,
        status=application.status,
        academic=AcademicInfo.model_validate(application.academic_data) if application.academic_data else None,
        draft_consent_given_at=application.draft_consent_given_at,
        draft_consent_text_version=application.draft_consent_text_version,
        attachments=attachments,
    )


def _application_attachment_path(attachment: Attachment) -> Path:
    root = Path(settings.upload_dir).resolve()
    path = (root / attachment.storage_path).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Pièce introuvable.", "DOCUMENT_NOT_FOUND") from exc
    return path


def _detect_application_attachment(content: bytes) -> tuple[str, str]:
    if content.startswith(b"%PDF-"):
        try:
            encrypted = PdfReader(BytesIO(content), strict=False).is_encrypted
        except Exception as exc:  # un PDF abîmé fait aussi lever AttributeError, LimitReachedError… à pypdf
            raise ApiError(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "Le PDF est illisible.",
                "INVALID_DOCUMENT",
            ) from exc
        if encrypted:
            raise ApiError(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "Le PDF est protégé par mot de passe.",
                "PDF_ENCRYPTED",
            )
        return "application/pdf", ".pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", ".png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    raise ApiError(
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        "Le fichier doit être un PDF, un PNG ou un JPEG valide.",
        "UNSUPPORTED_DOCUMENT",
    )


def _clean_original_filename(filename: str | None, extension: str) -> str:
    name = (filename or "document").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name:
        name = "document"
    expected_extensions = {".jpg", ".jpeg"} if extension == ".jpg" else {extension}
    if Path(name).suffix.lower() not in expected_extensions:
        stem = Path(name).stem or "document"
        name = f"{stem}{extension}"
    return name[:255]


@router.get("", response_model=list[ApplicationOut])
def list_applications(
    db: DbDep,
    user: CurrentUser,
    status_filter: Annotated[ApplicationStatus | None, Query(alias="status")] = None,
    program_code: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ApplicationOut]:
    query = select(Application)
    if user.role == UserRole.candidate:
        query = query.where(Application.candidate_id == user.id)
    elif user.role in MANAGER_ROLES:
        query = query.where(Application.status != ApplicationStatus.brouillon)
        scope = SCOPE_BY_ROLE.get(user.role)
        if scope:
            query = query.join(Program, Application.program_id == Program.id).where(
                Program.institution.has(code=scope)
            )
    else:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Droits insuffisants.", "FORBIDDEN")
    if status_filter is not None:
        query = query.where(Application.status == status_filter)
    if program_code:
        query = query.where(Application.program.has(code=program_code.strip().upper()))
    applications = db.scalars(query.order_by(Application.created_at.desc()).offset(offset).limit(limit)).all()
    return [_out(db, application) for application in applications]


@router.get("/{reference}", response_model=ApplicationOut)
def get_application(reference: str, db: DbDep, user: CurrentUser) -> ApplicationOut:
    return _out(db, _visible_application(db, reference, user))


@router.get("/{reference}/draft", response_model=ApplicationDraftOut)
def get_application_draft(reference: str, db: DbDep, candidate: CandidateDep) -> ApplicationDraftOut:
    application = _own_application(db, reference, candidate)
    return _application_draft_out(db, application)


@router.patch("/{reference}/program", response_model=ApplicationOut)
def update_application_program(
    reference: str,
    payload: ProgramChoice,
    db: DbDep,
    candidate: CandidateDep,
) -> ApplicationOut:
    application = _own_application(db, reference, candidate, lock=True)
    if application.status != ApplicationStatus.brouillon:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "La formation ne peut être modifiée que dans un brouillon.",
            "APPLICATION_PROGRAM_LOCKED",
        )
    program_id = _chosen_program_id(db, payload)
    if program_id is None:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Une formation doit être choisie.",
            "PROGRAM_REQUIRED",
        )
    application.program_id = program_id
    record_candidate_activity(application)
    db.commit()
    db.refresh(application)
    return _out(db, application)


@router.patch("/{reference}/draft", response_model=ApplicationDraftOut)
def update_application_draft(
    reference: str,
    payload: ApplicationDraftUpdate,
    db: DbDep,
    candidate: CandidateDep,
) -> ApplicationDraftOut:
    application = _own_application(db, reference, candidate, lock=True)
    _ensure_editable(application)
    if payload.consent_text_version != APPLICATION_CONSENT_VERSION:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "La version du consentement n'est pas valide.",
            "CONSENT_VERSION_INVALID",
        )

    if application.draft_consent_text_version != payload.consent_text_version:
        application.draft_consent_given_at = datetime.now(timezone.utc)
        application.draft_consent_text_version = payload.consent_text_version
    application.academic_data = payload.academic.model_dump(mode="json", exclude_none=True)
    record_candidate_activity(application)
    db.commit()
    db.refresh(application)
    return _application_draft_out(db, application)


@router.get("/{reference}/attachments", response_model=list[ApplicationAttachmentOut])
def list_application_attachments(reference: str, db: DbDep, user: CurrentUser):
    application = _visible_application_with_attachments(db, reference, user)
    return db.scalars(
        select(Attachment)
        .where(Attachment.application_id == application.id)
        .order_by(Attachment.uploaded_at, Attachment.id)
    ).all()


@router.post("/{reference}/attachments", response_model=ApplicationDraftOut, status_code=status.HTTP_201_CREATED)
async def upload_application_attachment(
    reference: str,
    db: DbDep,
    candidate: CandidateDep,
    doc_type: Annotated[Literal["releve_notes", "diplome", "identite", "photo"], Form()],
    file: Annotated[UploadFile, File()],
) -> ApplicationDraftOut:
    application = _own_application(db, reference, candidate, lock=True)
    _ensure_editable(application)
    if application.draft_consent_text_version != APPLICATION_CONSENT_VERSION:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "Le consentement à la sauvegarde du brouillon est requis avant l'ajout de pièces.",
            "DRAFT_CONSENT_REQUIRED",
        )
    count = db.scalar(
        select(func.count()).select_from(Attachment).where(Attachment.application_id == application.id)
    )
    if count >= MAX_APPLICATION_ATTACHMENTS:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            f"Le dossier contient déjà {MAX_APPLICATION_ATTACHMENTS} pièces : retirez-en une pour en ajouter une autre.",
            "ATTACHMENT_LIMIT_REACHED",
        )

    content = await file.read(MAX_APPLICATION_ATTACHMENT_BYTES + 1)
    if len(content) > MAX_APPLICATION_ATTACHMENT_BYTES:
        raise ApiError(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Le fichier dépasse 10 Mo.", "DOCUMENT_TOO_LARGE")
    mime_type, extension = _detect_application_attachment(content)
    original_name = _clean_original_filename(file.filename, extension)
    storage_path = Path("applications") / str(application.id) / f"{uuid4().hex}{extension}"
    attachment = Attachment(
        application_id=application.id,
        doc_type=doc_type,
        original_name=original_name,
        storage_path=storage_path.as_posix(),
        mime_type=mime_type,
        size_bytes=len(content),
    )
    db.add(attachment)
    record_candidate_activity(application)
    db.flush()
    path = Path(settings.upload_dir) / storage_path
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        db.commit()
    except OSError as exc:
        db.rollback()
        path.unlink(missing_ok=True)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Échec de l'enregistrement de la pièce.",
            "DOCUMENT_STORAGE_FAILED",
        ) from exc
    except SQLAlchemyError:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    db.refresh(application)
    return _application_draft_out(db, application)


@router.get("/{reference}/attachments/{attachment_id}")
def download_application_attachment(reference: str, attachment_id: int, db: DbDep, user: CurrentUser):
    application = _visible_application_with_attachments(db, reference, user)
    attachment = db.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id,
            Attachment.application_id == application.id,
        )
    )
    if attachment is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Pièce introuvable.", "DOCUMENT_NOT_FOUND")
    path = _application_attachment_path(attachment)
    if not path.is_file():
        raise ApiError(status.HTTP_404_NOT_FOUND, "Pièce introuvable.", "DOCUMENT_NOT_FOUND")
    return FileResponse(
        path,
        media_type=attachment.mime_type or "application/octet-stream",
        filename=attachment.original_name,
    )


@router.delete("/{reference}/attachments/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_application_attachment(reference: str, attachment_id: int, db: DbDep, candidate: CandidateDep):
    application = _own_application(db, reference, candidate, lock=True)
    _ensure_editable(application)
    attachment = db.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id,
            Attachment.application_id == application.id,
        )
    )
    if attachment is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Pièce introuvable.", "DOCUMENT_NOT_FOUND")
    path = _application_attachment_path(attachment)
    db.delete(attachment)
    record_candidate_activity(application)
    db.commit()
    path.unlink(missing_ok=True)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{reference}/history", response_model=list[ApplicationStatusHistoryOut])
def list_application_history(reference: str, db: DbDep, user: CurrentUser):
    application = _visible_application(db, reference, user)
    return db.scalars(
        select(StatusHistory)
        .where(StatusHistory.entity_type == "application", StatusHistory.entity_id == str(application.id))
        .order_by(StatusHistory.changed_at, StatusHistory.id)
    ).all()


@router.post("/{reference}/status", response_model=ApplicationOut)
def change_application_status(
    reference: str,
    payload: ApplicationStatusChange,
    db: DbDep,
    user: CurrentUser,
) -> ApplicationOut:
    if user.role not in DECISION_ROLES:
        raise ApiError(status.HTTP_403_FORBIDDEN, "Droits insuffisants pour modifier le statut.", "FORBIDDEN")
    application = _visible_application(db, reference, user, lock=True)
    actor = RESP_ENTRETIEN if user.role == UserRole.interviewer else RESPONSABLE

    if payload.status == ApplicationStatus.entretien_planifie:
        has_appointment = db.scalar(
            select(Appointment.id)
            .where(
                Appointment.application_id == application.id,
                Appointment.status.in_(
                    (
                        AppointmentStatus.en_attente,
                        AppointmentStatus.confirme,
                        AppointmentStatus.reporte,
                    )
                ),
            )
            .limit(1)
        )
        if has_appointment is None:
            raise ApiError(
                status.HTTP_409_CONFLICT,
                "Un rendez-vous actif est requis pour passer le dossier à entretien_planifie.",
                "INVALID_TRANSITION",
            )

    try:
        change_status(
            db,
            application,
            payload.status,
            actor,
            user_id=user.id,
            comment=payload.comment,
        )
    except TransitionError as exc:
        db.rollback()
        raise ApiError(status.HTTP_409_CONFLICT, str(exc), "INVALID_TRANSITION") from exc

    if payload.comment and actor in (RESPONSABLE, RESP_ENTRETIEN):
        application.reviewer_comment = payload.comment
    result = _out(db, application)
    db.commit()
    return result


@router.post("/{reference}/submit", response_model=ApplicationOut)
def submit_application(
    reference: str,
    payload: ApplicationSubmit,
    db: DbDep,
    candidate: CandidateDep,
) -> ApplicationOut:
    application = _own_application(db, reference, candidate, lock=True)
    if payload.consent_text_version != APPLICATION_CONSENT_VERSION:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "La version du consentement n'est pas valide.",
            "CONSENT_VERSION_INVALID",
        )

    program_id = _chosen_program_id(db, payload)
    if program_id is not None and program_id != application.program_id:
        # La formation se choisit dans le brouillon : après une soumission, le responsable traite ce choix.
        if application.status != ApplicationStatus.brouillon:
            raise ApiError(
                status.HTTP_409_CONFLICT,
                "La formation ne peut plus être modifiée après la soumission.",
                "APPLICATION_PROGRAM_LOCKED",
            )
        application.program_id = program_id

    application.consent_given_at = datetime.now(timezone.utc)
    application.consent_text_version = payload.consent_text_version

    try:
        change_status(
            db,
            application,
            ApplicationStatus.soumise,
            CANDIDAT,
            user_id=candidate.id,
        )
    except TransitionError as exc:
        db.rollback()
        raise ApiError(
            status.HTTP_409_CONFLICT,
            str(exc),
            "APPLICATION_SUBMISSION_REJECTED",
        ) from exc

    academic = payload.academic
    if academic is None and application.academic_data:
        academic = AcademicInfo.model_validate(application.academic_data)
    if academic is not None:
        application.academic_data = academic.model_dump(mode="json", exclude_none=True)
        save_academic_info(db, user_id=candidate.id, info=academic)

    result = _out(db, application)
    db.commit()
    return result
