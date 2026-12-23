"""Journal des appels d'outils de l'agent (SA-63) : qui a demandé quoi, et ce que le backend a fait.

Une ligne par appel : exécuté, refusé (rôle, outil inconnu ou coupé), paramètres invalides, en erreur,
en attente de confirmation, puis confirmé, annulé ou expiré. Sert au suivi par la direction et à la soutenance.
"""
import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import Base, utcnow


class AgentToolCall(Base):
    __tablename__ = "agent_tool_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    role: Mapped[str] = mapped_column(String(20))  # visitor, candidate…
    tool: Mapped[str] = mapped_column(String(60), index=True)
    kind: Mapped[str | None] = mapped_column(String(10))  # read | action (vide si outil inconnu)
    arguments: Mapped[dict] = mapped_column(JSON, default=dict)
    # executed | refused | invalid | error | pending_confirmation | confirmed | cancelled | expired
    status: Mapped[str] = mapped_column(String(25), index=True)
    result: Mapped[str | None] = mapped_column(Text)  # résumé (1000 caractères au plus)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
