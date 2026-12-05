"""Matières suivies et extraction des documents d'équivalence.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-01 20:35:00
"""
from alembic import op
import sqlalchemy as sa


revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("attachments", sa.Column("extracted_text", sa.Text(), nullable=True))
    op.create_table(
        "equivalence_courses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("equivalence_request_id", sa.Uuid(), nullable=False),
        sa.Column("source_attachment_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("academic_year", sa.String(length=9), nullable=True),
        sa.Column("semester", sa.String(length=30), nullable=True),
        sa.Column("grade", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("max_grade", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("credits", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("extracted", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(grade IS NULL OR grade >= 0) AND "
            "(max_grade IS NULL OR max_grade > 0) AND "
            "(grade IS NULL OR max_grade IS NULL OR grade <= max_grade) AND "
            "(credits IS NULL OR credits > 0)",
            name="ck_equivalence_courses_grade_credits",
        ),
        sa.ForeignKeyConstraint(
            ["equivalence_request_id"], ["equivalence_requests.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["source_attachment_id"], ["attachments.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_equivalence_courses_equivalence_request_id"),
        "equivalence_courses",
        ["equivalence_request_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_equivalence_courses_source_attachment_id"),
        "equivalence_courses",
        ["source_attachment_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_equivalence_courses_source_attachment_id"), table_name="equivalence_courses")
    op.drop_index(op.f("ix_equivalence_courses_equivalence_request_id"), table_name="equivalence_courses")
    op.drop_table("equivalence_courses")
    op.drop_column("attachments", "extracted_text")
