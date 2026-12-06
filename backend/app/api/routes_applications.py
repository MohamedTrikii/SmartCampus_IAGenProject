from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import DbDep, require_roles
from app.core.errors import ApiError
from app.db.models import Program, User, UserRole
from app.db.models_workflow import Application, ApplicationStatus
from app.domain.workflow import CANDIDAT, TransitionError, change_status
from app.services.applications import create_application

router = APIRouter(prefix="/applications", tags=["préinscriptions"])

CandidateDep = Annotated[User, Depends(require_roles(UserRole.candidate))]


class ApplicationCreate(BaseModel):
    program_id: int | None = Field(default=None, gt=0)


class ApplicationSubmit(BaseModel):
    program_id: int | None = Field(default=None, gt=0)
    consent: Literal[True]
    consent_text_version: str = Field(min_length=1, max_length=20)


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    reference: str
    program_id: int | None
    status: ApplicationStatus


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
    try:
        application = create_application(
            db,
            candidate_id=candidate.id,
            program_id=payload.program_id,
        )
    except ValueError as exc:
        raise ApiError(
            status.HTTP_404_NOT_FOUND,
            "Formation introuvable.",
            "PROGRAM_NOT_FOUND",
        ) from exc

    result = ApplicationOut.model_validate(application)
    db.commit()
    return result


@router.post("/{application_id}/submit", response_model=ApplicationOut)
def submit_application(
    application_id: UUID,
    payload: ApplicationSubmit,
    db: DbDep,
    candidate: CandidateDep,
) -> ApplicationOut:
    application = db.scalar(
        select(Application)
        .where(
            Application.id == application_id,
            Application.candidate_id == candidate.id,
        )
        .with_for_update()
    )
    if application is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND,
            "Dossier de préinscription introuvable.",
            "APPLICATION_NOT_FOUND",
        )

    if payload.program_id is not None:
        if db.get(Program, payload.program_id) is None:
            raise ApiError(
                status.HTTP_404_NOT_FOUND,
                "Formation introuvable.",
                "PROGRAM_NOT_FOUND",
            )
        application.program_id = payload.program_id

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

    result = ApplicationOut.model_validate(application)
    db.commit()
    return result


def test_submit_application_draft(db, application, candidate):
    from app.api.routes_applications import ApplicationSubmit, submit_application

    assert application.program_id is not None

    result = submit_application(
        application_id=application.id,
        payload=ApplicationSubmit(
            consent=True,
            consent_text_version="test-v1",
        ),
        db=db,
        candidate=candidate,
    )

    assert result.id == application.id
    assert result.reference == application.reference
    assert result.status == ApplicationStatus.soumise
    assert application.submitted_at is not None