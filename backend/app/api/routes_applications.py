from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from app.api.deps import DbDep, require_roles
from app.core.errors import ApiError
from app.db.models import Program, User, UserRole
from app.db.models_workflow import Application, ApplicationStatus
from app.domain.workflow import CANDIDAT, TransitionError, change_status
from app.services.applications import create_application
from app.services.candidate_profile import AcademicInfo, save_academic_info

router = APIRouter(prefix="/applications", tags=["préinscriptions"])

CandidateDep = Annotated[User, Depends(require_roles(UserRole.candidate))]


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
    academic: AcademicInfo | None = None  # enregistré avec le consentement, jamais avant (SA-89)
    consent: Literal[True]
    consent_text_version: str = Field(min_length=1, max_length=20)


class ApplicationOut(BaseModel):
    id: UUID
    reference: str
    program_id: int | None
    program_code: str | None
    status: ApplicationStatus


def _out(db, application: Application) -> ApplicationOut:
    program = db.get(Program, application.program_id) if application.program_id is not None else None
    return ApplicationOut(
        id=application.id,
        reference=application.reference,
        program_id=application.program_id,
        program_code=program.code if program is not None else None,
        status=application.status,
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


@router.get("", response_model=list[ApplicationOut])
def list_my_applications(db: DbDep, candidate: CandidateDep) -> list[ApplicationOut]:
    applications = db.scalars(
        select(Application)
        .where(Application.candidate_id == candidate.id)
        .order_by(Application.created_at.desc())
    )
    return [_out(db, application) for application in applications]


@router.get("/{reference}", response_model=ApplicationOut)
def get_my_application(reference: str, db: DbDep, candidate: CandidateDep) -> ApplicationOut:
    return _out(db, _own_application(db, reference, candidate))


@router.post("/{reference}/submit", response_model=ApplicationOut)
def submit_application(
    reference: str,
    payload: ApplicationSubmit,
    db: DbDep,
    candidate: CandidateDep,
) -> ApplicationOut:
    application = _own_application(db, reference, candidate, lock=True)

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

    if payload.academic is not None:
        save_academic_info(db, user_id=candidate.id, info=payload.academic)

    result = _out(db, application)
    db.commit()
    return result
