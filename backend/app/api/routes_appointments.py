from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, computed_field

from app.api.deps import CurrentUser, DbDep, require_roles
from app.core.errors import ApiError
from app.db.models import User, UserRole
from app.db.models_workflow import AppointmentStatus
from app.domain.workflow import MAX_RESCHEDULES
from app.services.appointments import (
    INTERVIEWER_ROLES,
    SLOTS_MAX_LIMIT,
    AppointmentRejected,
    SlotRejected,
    book_appointment,
    cancel_appointment,
    create_slot,
    list_available_slots,
    list_candidate_appointments,
    reschedule_appointment,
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
    reschedule_count: int = Field(default=0, exclude=True)

    @computed_field
    @property
    def reschedules_left(self) -> int:
        """Nombre de fois où le candidat peut encore changer la date."""
        return max(0, MAX_RESCHEDULES - self.reschedule_count)


class AppointmentMove(BaseModel):
    slot_id: int = Field(gt=0)


class AppointmentCancel(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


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


def _changed(db, change) -> AppointmentOut:
    try:
        appointment = change()
    except AppointmentRejected as exc:
        db.rollback()
        raise ApiError(exc.status_code, str(exc), exc.code) from exc
    result = AppointmentOut.model_validate(appointment)
    db.commit()
    return result


@router.patch("/{appointment_id}", response_model=AppointmentOut, summary="Changer la date (2 fois au maximum)")
def move_appointment(appointment_id: UUID, payload: AppointmentMove, db: DbDep, candidate: CandidateDep) -> AppointmentOut:
    return _changed(db, lambda: reschedule_appointment(
        db, candidate_id=candidate.id, appointment_id=appointment_id, slot_id=payload.slot_id))


@router.post("/{appointment_id}/cancel", response_model=AppointmentOut, summary="Annuler le rendez-vous")
def cancel_my_appointment(appointment_id: UUID, payload: AppointmentCancel, db: DbDep,
                          candidate: CandidateDep) -> AppointmentOut:
    return _changed(db, lambda: cancel_appointment(
        db, candidate_id=candidate.id, appointment_id=appointment_id, reason=payload.reason))
