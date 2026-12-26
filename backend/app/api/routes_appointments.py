from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import CurrentUser, DbDep, require_roles
from app.core.errors import ApiError
from app.db.models import User, UserRole
from app.db.models_workflow import AppointmentStatus
from app.services.appointments import (
    SLOTS_MAX_LIMIT,
    book_appointment,
    list_available_slots,
    list_candidate_appointments,
)

router = APIRouter(prefix="/appointments", tags=["rendez-vous"])
slots_router = APIRouter(prefix="/availability-slots", tags=["rendez-vous"])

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


class AvailabilitySlotOut(BaseModel):
    """Créneau libre vu par le candidat : sans l'identité du responsable d'entretien."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    starts_at: datetime
    ends_at: datetime
    location: str | None


@slots_router.get("", response_model=list[AvailabilitySlotOut])
def list_slots(
    db: DbDep,
    _user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=SLOTS_MAX_LIMIT)] = 50,
) -> list[AvailabilitySlotOut]:
    return [AvailabilitySlotOut.model_validate(slot) for slot in list_available_slots(db, limit=limit)]


@router.get("", response_model=list[AppointmentOut])
def list_my_appointments(db: DbDep, candidate: CandidateDep) -> list[AppointmentOut]:
    return [
        AppointmentOut.model_validate(appointment)
        for appointment in list_candidate_appointments(db, candidate_id=candidate.id)
    ]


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
