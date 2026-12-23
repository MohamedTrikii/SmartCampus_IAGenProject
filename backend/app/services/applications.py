import secrets
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Program
from app.db.models_workflow import Application, ApplicationStatus
from app.domain.workflow import make_reference


def create_application(
    db: Session,
    *,
    candidate_id: UUID,
    program_id: int | None = None,
) -> Application:
    """Crée un brouillon et laisse l'appelant valider la transaction."""
    if program_id is not None and db.get(Program, program_id) is None:
        raise ValueError("Formation introuvable.")

    for _ in range(10):
        reference = make_reference("PRE", secrets.randbelow(999_999) + 1)

        try:
            with db.begin_nested():
                application = Application(
                    reference=reference,
                    candidate_id=candidate_id,
                    program_id=program_id,
                    status=ApplicationStatus.brouillon,
                )
                db.add(application)
                db.flush()
        except IntegrityError as exc:
            # On réessaie uniquement si la référence est déjà utilisée.
            if getattr(exc.orig, "sqlstate", None) != "23505":
                raise
            existing = db.scalar(
                select(Application.id).where(Application.reference == reference)
            )
            if existing is None:
                raise
        else:
            return application

    raise RuntimeError("Impossible de générer une référence de préinscription.")