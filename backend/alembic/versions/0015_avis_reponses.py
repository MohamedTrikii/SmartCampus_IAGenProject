"""Avis 👍 / 👎 du candidat sur une réponse du chat (SA-58).

Revision ID: 0015
Revises: 0014
Create Date: 2027-01-02
"""
from alembic import op
import sqlalchemy as sa


revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("feedback", sa.String(4), nullable=True))
    op.add_column("messages", sa.Column("feedback_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_messages_feedback_at", "messages", ["feedback_at"])


def downgrade() -> None:
    op.drop_index("ix_messages_feedback_at", table_name="messages")
    op.drop_column("messages", "feedback_at")
    op.drop_column("messages", "feedback")
