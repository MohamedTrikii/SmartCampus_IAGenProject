"""Suivi de l'indexation des PDF officiels : début et dernière erreur (SA-94).

Revision ID: 0012
Revises: 0011
Create Date: 2027-01-01 16:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("official_documents", sa.Column("indexing_started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("official_documents", sa.Column("index_error", sa.String(length=300), nullable=True))


def downgrade() -> None:
    op.drop_column("official_documents", "index_error")
    op.drop_column("official_documents", "indexing_started_at")
