from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.registry import REGISTRY, ToolContext, ToolKind
from app.db.models import Program, UserRole
from app.services.applications import create_application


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
    confirmation="Veux-tu créer un brouillon de préinscription pour la formation {program_code} ?",
)
def create_pre_registration(
    context: ToolContext,
    params: PreRegistrationParams,
) -> dict:
    if context.user is None or context.db is None:
        return {"erreur": "Connecte-toi avec un compte candidat pour te préinscrire."}

    program_code = params.program_code.strip().upper()
    program_id = context.db.scalar(
        select(Program.id).where(Program.code == program_code)
    )
    if program_id is None:
        return {"erreur": "Formation introuvable dans le catalogue."}

    application = create_application(
        context.db,
        candidate_id=context.user.id,
        program_id=program_id,
    )
    return {
        "reference": application.reference,
        "statut": application.status.value,
        "program_code": program_code,
    }