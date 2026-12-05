"""Sessions d'entretien interactif et rapports de compétences (SA-79, SA-80).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-05 18:10:00
"""
from alembic import op
import sqlalchemy as sa


revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

INTERVIEW_SESSION_STATUS = sa.Enum("en_cours", "termine", "abandonne", name="interview_session_status")


def upgrade() -> None:
    op.create_table(
        "interview_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("program_id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=True),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("status", INTERVIEW_SESSION_STATUS, nullable=False),
        sa.Column("current_index", sa.Integer(), nullable=False),
        sa.Column("questions", sa.JSON(), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("generated_by_model", sa.String(length=100), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("current_index >= 0", name="ck_interview_sessions_current_index"),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["candidate_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["program_id"], ["programs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_interview_sessions_application_id"), "interview_sessions", ["application_id"], unique=False
    )
    op.create_index(
        op.f("ix_interview_sessions_candidate_id"), "interview_sessions", ["candidate_id"], unique=False
    )
    op.create_index(
        op.f("ix_interview_sessions_conversation_id"), "interview_sessions", ["conversation_id"], unique=False
    )
    op.create_index(
        op.f("ix_interview_sessions_program_id"), "interview_sessions", ["program_id"], unique=False
    )
    op.create_index(op.f("ix_interview_sessions_status"), "interview_sessions", ["status"], unique=False)

    op.create_table(
        "competency_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("interview_session_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("program_id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=True),
        sa.Column("total_score", sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column("max_score", sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column("percentage", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("level_assessment", sa.String(length=50), nullable=False),
        sa.Column("question_evaluations", sa.JSON(), nullable=False),
        sa.Column("unreliable_count", sa.Integer(), nullable=False),
        sa.Column("strengths", sa.JSON(), nullable=False),
        sa.Column("difficulties", sa.JSON(), nullable=False),
        sa.Column("summary_for_teacher", sa.Text(), nullable=False),
        sa.Column("evaluation_source", sa.String(length=30), nullable=False),
        sa.Column("generated_by_model", sa.String(length=100), nullable=True),
        sa.Column("disclaimer", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("total_score >= 0 AND max_score >= 0", name="ck_competency_reports_scores"),
        sa.CheckConstraint("percentage >= 0 AND percentage <= 100", name="ck_competency_reports_percentage"),
        sa.CheckConstraint("unreliable_count >= 0", name="ck_competency_reports_unreliable_count"),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["candidate_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["interview_session_id"], ["interview_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["program_id"], ["programs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_competency_reports_application_id"), "competency_reports", ["application_id"], unique=False
    )
    op.create_index(
        op.f("ix_competency_reports_candidate_id"), "competency_reports", ["candidate_id"], unique=False
    )
    op.create_index(
        op.f("ix_competency_reports_interview_session_id"),
        "competency_reports",
        ["interview_session_id"],
        unique=True,
    )
    op.create_index(op.f("ix_competency_reports_program_id"), "competency_reports", ["program_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_competency_reports_program_id"), table_name="competency_reports")
    op.drop_index(op.f("ix_competency_reports_interview_session_id"), table_name="competency_reports")
    op.drop_index(op.f("ix_competency_reports_candidate_id"), table_name="competency_reports")
    op.drop_index(op.f("ix_competency_reports_application_id"), table_name="competency_reports")
    op.drop_table("competency_reports")

    op.drop_index(op.f("ix_interview_sessions_status"), table_name="interview_sessions")
    op.drop_index(op.f("ix_interview_sessions_program_id"), table_name="interview_sessions")
    op.drop_index(op.f("ix_interview_sessions_conversation_id"), table_name="interview_sessions")
    op.drop_index(op.f("ix_interview_sessions_candidate_id"), table_name="interview_sessions")
    op.drop_index(op.f("ix_interview_sessions_application_id"), table_name="interview_sessions")
    op.drop_table("interview_sessions")
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TYPE IF EXISTS interview_session_status")
