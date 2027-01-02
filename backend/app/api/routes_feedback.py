"""Avis 👍 / 👎 sur les réponses du chat (SA-58) : donné par le candidat, lu par l'administrateur.

L'avis est gardé avec le message : il disparaît donc avec la conversation (purge des sessions anonymes).
"""
import re
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.api.deps import DbDep, require_roles
from app.api.routes_chat import IdentityDep, _visible
from app.core.errors import ApiError
from app.db.models import Conversation, Message, MessageRole, UserRole

Feedback = Literal["up", "down"]
router = APIRouter(prefix="/chat", tags=["chat"])
admin_router = APIRouter(prefix="/admin/chat-feedback", tags=["administration"],
                         dependencies=[Depends(require_roles(UserRole.admin))])

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_LONG_NUMBER = re.compile(r"\+?\d(?:[\s.-]?\d){7,}")  # téléphone, CIN


class FeedbackIn(BaseModel):
    value: Feedback | None  # null = avis retiré


class FeedbackOut(BaseModel):
    message_id: uuid.UUID
    feedback: Feedback | None


class FeedbackItemOut(BaseModel):
    message_id: uuid.UUID
    question: str | None
    reply: str
    language: str | None
    model: str | None
    feedback: Feedback
    feedback_at: datetime


class FeedbackReportOut(BaseModel):
    up: int
    down: int
    items: list[FeedbackItemOut]


def without_contact(text: str | None) -> str | None:
    """Question lue par l'administrateur : sans email, téléphone ni numéro de carte d'identité."""
    if text is None:
        return None
    return _LONG_NUMBER.sub("[numéro masqué]", _EMAIL.sub("[email masqué]", text))


@router.put("/messages/{message_id}/feedback", response_model=FeedbackOut)
def give_feedback(message_id: uuid.UUID, payload: FeedbackIn, db: DbDep, identity: IdentityDep):
    message = db.scalar(select(Message).join(Conversation).where(
        Message.id == message_id, Message.role == MessageRole.assistant, _visible(identity)))
    if message is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "Réponse introuvable", "MESSAGE_NOT_FOUND")
    message.feedback = payload.value
    message.feedback_at = datetime.now(timezone.utc) if payload.value else None
    db.commit()
    return FeedbackOut(message_id=message.id, feedback=message.feedback)


@admin_router.get("", response_model=FeedbackReportOut)
def feedback_report(db: DbDep, value: Feedback = "down", limit: int = Query(50, ge=1, le=200)):
    """Nombre d'avis et dernières réponses jugées, avec la question posée juste avant ; jamais qui l'a posée."""
    counts = dict(db.execute(select(Message.feedback, func.count()).where(Message.feedback.is_not(None))
                             .group_by(Message.feedback)).all())
    asked = aliased(Message)
    question = (select(asked.content)
                .where(asked.conversation_id == Message.conversation_id, asked.role == MessageRole.user,
                       asked.created_at <= Message.created_at)
                .order_by(asked.created_at.desc()).limit(1).correlate(Message).scalar_subquery())
    rows = db.execute(select(Message, question).where(Message.feedback == value)
                      .order_by(Message.feedback_at.desc()).limit(limit)).all()
    return FeedbackReportOut(up=counts.get("up", 0), down=counts.get("down", 0), items=[
        FeedbackItemOut(message_id=m.id, question=without_contact(q), reply=m.content, language=m.language,
                        model=m.model, feedback=m.feedback, feedback_at=m.feedback_at) for m, q in rows])
