"""Configuration de l'agent (SA-67) : liste des outils, pour l'équipe et les responsables."""
from fastapi import APIRouter, Depends

from app.agent.tools import REGISTRY
from app.api.deps import require_roles
from app.db.models import UserRole

router = APIRouter(prefix="/agent", tags=["agent"])
Viewer = Depends(require_roles(UserRole.admin, UserRole.direction, UserRole.academic_iit, UserRole.academic_isb))


@router.get("/tools", dependencies=[Viewer])
def list_tools():
    """Outils déclarés : catégorie, rôles autorisés, activé ou non (AGENT_DISABLED_TOOLS), paramètres attendus."""
    return [
        {
            "name": t.name, "description": t.description, "kind": t.kind.value, "roles": sorted(t.roles),
            "enabled": REGISTRY.enabled(t), "confirmation": t.confirmation,
            "parameters": t.openai_schema()["function"]["parameters"],
        }
        for t in sorted(REGISTRY.tools.values(), key=lambda t: t.name)
    ]
