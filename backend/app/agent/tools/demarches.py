from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.registry import REGISTRY, ToolContext, ToolKind
from app.db.models import Program, UserRole
from app.services.applications import create_application
from app.db.models_workflow import Application
from app.services.appointments import book_appointment as reserve_appointment

class PreRegistrationParams(BaseModel):
    program_code: str = Field(
        min_length=1,
        description="Code de la formation trouvé dans le catalogue.",
    )


@REGISTRY.tool(
    "create_pre_registration",
    "Crée un brouillon de préinscription pour le candidat connecté "
    "après sa confirmation explicite. Utilise un code de formation du catalogue.",
    params=PreRegistrationParams,
    roles=frozenset({UserRole.candidate.value}),
    kind=ToolKind.action,
    confirmation="Voulez-vous créer un brouillon de préinscription pour la formation {program_code} ?",
)
def create_pre_registration(
    context: ToolContext,
    params: PreRegistrationParams,
) -> dict:
    if context.user is None or context.db is None:
        return {"erreur": "Connectez-vous avec un compte candidat pour vous préinscrire."}

    program_code = params.program_code.strip().upper()
    program_id = context.db.scalar(
        select(Program.id).where(Program.code == program_code)
    )
    if program_id is None:
        return {"erreur": "Formation introuvable dans le catalogue."}

    try:
        application = create_application(
            context.db,
            candidate_id=context.user.id,
            program_id=program_id,
        )
    except ValueError as exc:
        return {"erreur": f"Impossible de créer la préinscription : {exc}"}

    return {
        "reference": application.reference,
        "statut": application.status.value,
        "program_code": program_code,
    }
class AppointmentBookingParams(BaseModel):
    
    application_reference: str = Field(
        min_length=1,
        max_length=20,
        description="Référence PRE du dossier du candidat.",
    )
    slot_id: int = Field(
    
        gt=0,
        description="Identifiant d’un créneau choisi par le candidat.",
    )

@REGISTRY.tool(
    "book_appointment",
    "Réserve le créneau choisi par le candidat pour son dossier de préinscription, "
    "après confirmation explicite. Utilise une référence de dossier et un créneau connus.",
    params=AppointmentBookingParams,
    roles=frozenset({UserRole.candidate.value}),
    kind=ToolKind.action,
    confirmation=(
        "Confirmez-vous la réservation du créneau n°{slot_id} "
        "pour le dossier {application_reference} ?"
    ),
)
def book_appointment(
    context: ToolContext,
    params: AppointmentBookingParams,
) -> dict:
    if context.user is None or context.db is None:
        return {"erreur": "Connectez-vous avec un compte candidat pour réserver."}

    reference = params.application_reference.strip().upper()
    application_id = context.db.scalar(
        select(Application.id).where(
            Application.reference == reference,
            Application.candidate_id == context.user.id,
        )
    )
    if application_id is None:
        return {"erreur": "Dossier de candidature introuvable."}

    try:
        appointment = reserve_appointment(
            context.db,
            candidate_id=context.user.id,
            application_id=application_id,
            slot_id=params.slot_id,
        )
    except ValueError as exc:
        return {"erreur": str(exc)}

    return {
        "appointment_id": str(appointment.id),
        "application_reference": reference,
        "slot_id": appointment.slot_id,
        "starts_at": appointment.starts_at.isoformat(),
        "ends_at": appointment.ends_at.isoformat(),
        "location": appointment.location,
        "statut": appointment.status.value,
    }
