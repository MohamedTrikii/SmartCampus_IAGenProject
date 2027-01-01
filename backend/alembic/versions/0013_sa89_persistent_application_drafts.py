"""Persist candidate draft consent and academic data for SA-89.

Revision ID: 0013
Revises: 0012
Create Date: 2027-01-01
"""
from alembic import op
import sqlalchemy as sa


revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("applications", sa.Column("draft_consent_given_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("applications", sa.Column("draft_consent_text_version", sa.String(length=20), nullable=True))
    op.add_column("applications", sa.Column("academic_data", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("applications", "academic_data")
    op.drop_column("applications", "draft_consent_text_version")
    op.drop_column("applications", "draft_consent_given_at")
