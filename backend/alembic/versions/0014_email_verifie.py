"""Adresse email vérifiée et version des jetons (SA-84).

Les comptes existants restent « non vérifiés » : personne n'a prouvé qu'il lit cette adresse.

Revision ID: 0014
Revises: 0013
Create Date: 2027-01-01
"""
from alembic import op
import sqlalchemy as sa


revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("users", "token_version")
    op.drop_column("users", "email_verified_at")
