"""Informations académiques déclarées par le candidat à la préinscription (SA-89)."""
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models_workflow import CandidateProfile


class AcademicInfo(BaseModel):
    """Tout est facultatif et déclaratif : le responsable vérifie ces informations, aucune décision n'en découle."""

    model_config = ConfigDict(str_strip_whitespace=True)

    current_level: str | None = Field(default=None, min_length=1, max_length=50, examples=["Bac obtenu"])
    bac_section: str | None = Field(default=None, min_length=1, max_length=100)
    bac_year: int | None = Field(default=None, ge=1950, le=2100)
    bac_average: Decimal | None = Field(default=None, ge=0, le=20, max_digits=4, decimal_places=2)


def save_academic_info(db: Session, *, user_id: UUID, info: AcademicInfo) -> None:
    """Complète le profil sans effacer ce qui n'est pas envoyé ; l'appelant valide la transaction.

    À n'appeler qu'avec le consentement du candidat (docs/architecture.md, règle 7).
    """
    values = info.model_dump(exclude_none=True)
    if not values:
        return
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
    if profile is None:
        profile = CandidateProfile(user_id=user_id)
        db.add(profile)
    for field, value in values.items():
        setattr(profile, field, value)
