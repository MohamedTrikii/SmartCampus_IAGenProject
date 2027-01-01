from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbDep, require_roles
from app.core.errors import ApiError
from app.db.models import Program, User, UserRole
from app.db.models_workflow import Application, ApplicationStatus, Appointment, AppointmentStatus, StatusHistory
from app.domain.workflow import CANDIDAT, RESP_ENTRETIEN, RESPONSABLE, TransitionError, change_status
from app.services.applications import create_application
from app.services.candidate_profile import AcademicInfo, save_academic_info

router = APIRouter(prefix="/applications", tags=["préinscriptions"])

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
    academic: AcademicInfo | None = None  # enregistré avec le consentement, jamais avant (SA-89)
    consent: Literal[True]
    consent_text_version: str = Field(min_length=1, max_length=20)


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
