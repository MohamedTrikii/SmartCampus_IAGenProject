"""Notifications de la personne connectée, affichées dans « Mon espace » même si l'envoi d'emails est désactivé."""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update

from app.api.deps import CurrentUser, DbDep
from app.db.models_workflow import Notification, NotificationType

router = APIRouter(prefix="/notifications", tags=["notifications"])
MAX_LISTED = 50


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: UUID | None
    type: NotificationType
    subject: str
    body: str
    scheduled_for: datetime
    read_at: datetime | None


@router.get("", response_model=list[NotificationOut])
def list_notifications(db: DbDep, user: CurrentUser):
    return db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id, Notification.scheduled_for <= datetime.now(timezone.utc))
        .order_by(Notification.scheduled_for.desc(), Notification.id.desc()).limit(MAX_LISTED)
    ).all()


@router.post("/read", status_code=status.HTTP_204_NO_CONTENT, summary="Marquer toutes ses notifications comme lues")
def mark_all_read(db: DbDep, user: CurrentUser) -> None:
    now = datetime.now(timezone.utc)
    db.execute(update(Notification).where(
        Notification.user_id == user.id, Notification.read_at.is_(None), Notification.scheduled_for <= now,
    ).values(read_at=now))
    db.commit()
