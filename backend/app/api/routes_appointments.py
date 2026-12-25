from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.api.deps import CurrentUser, DbDep, require_roles
from app.core.errors import ApiError
from app.db.models import User, UserRole
from app.db.models_workflow import AppointmentStatus
from app.services.appointments import (
    INTERVIEWER_ROLES,
    SLOTS_MAX_LIMIT,
    SlotRejected,
    book_appointment,
    create_slot,
    list_available_slots,
    list_candidate_appointments,
)

router = APIRouter(prefix="/appointments", tags=["rendez-vous"])
slots_router = APIRouter(prefix="/availability-slots", tags=["rendez-vous"])

CandidateDep = Annotated[User, Depends(require_roles(UserRole.candidate))]
InterviewerDep = Annotated[User, Depends(require_roles(*INTERVIEWER_ROLES))]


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


class AvailabilitySlotCreate(BaseModel):
    starts_at: AwareDatetime  # avec fuseau, ex. 2027-01-05T09:00:00+01:00
    ends_at: AwareDatetime
    location: str | None = Field(default=None, max_length=200)  # salle ou lien visio
    interviewer_id: UUID | None = None  # admin seulement ; sinon le responsable connecté


class AvailabilitySlotStaffOut(AvailabilitySlotOut):
    interviewer_id: UUID
    is_booked: bool


@slots_router.post("", response_model=AvailabilitySlotStaffOut, status_code=status.HTTP_201_CREATED)
def create_availability_slot(
    payload: AvailabilitySlotCreate,
    db: DbDep,
    user: InterviewerDep,
) -> AvailabilitySlotStaffOut:
    interviewer_id = payload.interviewer_id or user.id
    if interviewer_id != user.id and user.role != UserRole.admin:
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "Un responsable d'entretien ne crée des créneaux que pour lui-même.",
            "FORBIDDEN",
        )
    try:
        slot = create_slot(
            db,
            interviewer_id=interviewer_id,
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
            location=payload.location,
        )
    except SlotRejected as exc:
        db.rollback()
        raise ApiError(exc.status_code, str(exc), exc.code) from exc

    result = AvailabilitySlotStaffOut.model_validate(slot)
    db.commit()
    return result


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
