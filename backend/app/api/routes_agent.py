"""Configuration de l'agent (SA-67) et journal de ses appels d'outils (SA-63)."""
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select

from app.agent.tools import REGISTRY
from app.api.deps import DbDep, require_roles
from app.db.models import UserRole
from app.db.models_agent import AgentToolCall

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


class ToolCallOut(BaseModel):
    id: int
    conversation_id: uuid.UUID | None
    role: str
    tool: str
    kind: str | None
    arguments: dict
    status: str
    result: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("/tool-calls", response_model=list[ToolCallOut],
            dependencies=[Depends(require_roles(UserRole.admin, UserRole.direction))])
def list_tool_calls(
    db: DbDep,
    tool: str | None = None,
    status: str | None = Query(None, description="executed, refused, invalid, error, pending_confirmation, "
                                                 "confirmed, cancelled, expired"),
    limit: int = Query(50, ge=1, le=500),
):
    """Journal des appels d'outils de l'agent (SA-63), du plus récent au plus ancien."""
    query = select(AgentToolCall)
    if tool:
        query = query.where(AgentToolCall.tool == tool)
    if status:
        query = query.where(AgentToolCall.status == status)
    return db.scalars(query.order_by(AgentToolCall.id.desc()).limit(limit)).all()
