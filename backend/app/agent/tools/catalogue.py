"""Outils de consultation du catalogue. SA-67 : établissements ; SA-65 ajoutera formations et frais."""
from sqlalchemy import select

from app.agent.registry import REGISTRY, NoParams, ToolContext
from app.api.schemas import InstitutionOut
from app.db.models import Institution


@REGISTRY.tool(
    "list_institutions",
    "Liste les établissements couverts par SmartCampus (code, nom, ville). À utiliser quand le candidat demande "
    "quels établissements ou écoles existent.",
)
def list_institutions(context: ToolContext, _: NoParams) -> list[InstitutionOut]:
    institutions = context.db.scalars(select(Institution).order_by(Institution.code)).all()
    return [InstitutionOut.model_validate(i) for i in institutions]
