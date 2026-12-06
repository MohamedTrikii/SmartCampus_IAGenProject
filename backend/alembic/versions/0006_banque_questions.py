"""Banque de questions et critères de notation par formation.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-01 21:43:00
"""
from alembic import op
import sqlalchemy as sa


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

QUESTION_DIMENSION = sa.Enum(
    "connaissances", "motivation", "accompagnement", name="question_dimension"
)
QUESTION_TYPE = sa.Enum("choix_unique", "choix_multiple", "ouverte", name="question_type")
QUESTION_DIFFICULTY = sa.Enum("facile", "moyenne", "difficile", name="question_difficulty")


def upgrade() -> None:
    op.create_table(
        "question_bank_questions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("program_id", sa.Integer(), nullable=False),
        sa.Column("dimension", QUESTION_DIMENSION, nullable=False),
        sa.Column("question_type", QUESTION_TYPE, nullable=False),
        sa.Column("difficulty", QUESTION_DIFFICULTY, nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("max_score", sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["program_id"], ["programs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_question_bank_questions_program_id"), "question_bank_questions", ["program_id"], unique=False
    )
    op.create_index(
        op.f("ix_question_bank_questions_dimension"), "question_bank_questions", ["dimension"], unique=False
    )
    op.create_index(
        op.f("ix_question_bank_questions_difficulty"), "question_bank_questions", ["difficulty"], unique=False
    )
    op.create_index(
        op.f("ix_question_bank_questions_is_active"), "question_bank_questions", ["is_active"], unique=False
    )
    op.create_table(
        "question_reference_answers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.CheckConstraint("position >= 0", name="ck_question_reference_answers_position"),
        sa.CheckConstraint("length(answer_text) > 0", name="ck_question_reference_answers_text"),
        sa.ForeignKeyConstraint(["question_id"], ["question_bank_questions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_question_reference_answers_question_id"),
        "question_reference_answers",
        ["question_id"],
        unique=False,
    )
    op.create_table(
        "question_evaluation_criteria",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("max_points", sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.CheckConstraint("max_points > 0", name="ck_question_evaluation_criteria_max_points"),
        sa.CheckConstraint("position >= 0", name="ck_question_evaluation_criteria_position"),
        sa.CheckConstraint("length(name) > 0", name="ck_question_evaluation_criteria_name"),
        sa.ForeignKeyConstraint(["question_id"], ["question_bank_questions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_question_evaluation_criteria_question_id"),
        "question_evaluation_criteria",
        ["question_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_question_evaluation_criteria_question_id"), table_name="question_evaluation_criteria"
    )
    op.drop_table("question_evaluation_criteria")
    op.drop_index(
        op.f("ix_question_reference_answers_question_id"), table_name="question_reference_answers"
    )
    op.drop_table("question_reference_answers")
    op.drop_index(op.f("ix_question_bank_questions_is_active"), table_name="question_bank_questions")
    op.drop_index(op.f("ix_question_bank_questions_difficulty"), table_name="question_bank_questions")
    op.drop_index(op.f("ix_question_bank_questions_dimension"), table_name="question_bank_questions")
    op.drop_index(op.f("ix_question_bank_questions_program_id"), table_name="question_bank_questions")
    op.drop_table("question_bank_questions")
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TYPE IF EXISTS question_difficulty")
        op.execute("DROP TYPE IF EXISTS question_type")
        op.execute("DROP TYPE IF EXISTS question_dimension")
