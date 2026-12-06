from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import DbDep, require_roles
from app.core.errors import ApiError
from app.db.models import User, UserRole
from app.db.models_workflow import AppointmentStatus
from app.services.appointments import book_appointment

router = APIRouter(prefix="/appointments", tags=["rendez-vous"])

CandidateDep = Annotated[User, Depends(require_roles(UserRole.candidate))]


class AppointmentCreate(BaseModel):
    application_id: UUID
    slot_id: int = Field(gt=0)


class AppointmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    application_id: UUID
    slot_id: int
    starts_at: datetime
    ends_at: datetime
    location: str | None
    status: AppointmentStatus


@router.post("", response_model=AppointmentOut, status_code=status.HTTP_201_CREATED)
def create_appointment(
    payload: AppointmentCreate,
    db: DbDep,
    candidate: CandidateDep,
) -> AppointmentOut:
    try:
        appointment = book_appointment(
            db,
            candidate_id=candidate.id,
            application_id=payload.application_id,
            slot_id=payload.slot_id,
        )
    except ValueError as exc:
        db.rollback()
        raise ApiError(
            status.HTTP_400_BAD_REQUEST,
            str(exc),
            "APPOINTMENT_BOOKING_REJECTED",
        ) from exc

    result = AppointmentOut.model_validate(appointment)
    db.commit()
    return result
