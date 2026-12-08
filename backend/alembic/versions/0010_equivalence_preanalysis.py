"""Programme officiel des formations et rapports de pré-analyse d'équivalence (SA-71, SA-72).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-05 17:38:00
"""
from alembic import op
import sqlalchemy as sa


revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

EQUIVALENCE_REPORT_STATUS = sa.Enum(
    "a_examiner", "valide", "refuse", name="equivalence_report_status"
)


def upgrade() -> None:
    op.create_table(
        "program_courses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("program_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("semester", sa.String(length=30), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("competencies", sa.JSON(), nullable=False),
        sa.Column("credits", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("hours", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("is_required", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.CheckConstraint("credits IS NULL OR credits > 0", name="ck_program_courses_credits"),
        sa.CheckConstraint("hours IS NULL OR hours > 0", name="ck_program_courses_hours"),
        sa.CheckConstraint("position >= 0", name="ck_program_courses_position"),
        sa.CheckConstraint("length(name) > 0", name="ck_program_courses_name"),
        sa.ForeignKeyConstraint(["program_id"], ["programs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_program_courses_program_id"), "program_courses", ["program_id"], unique=False)

    op.add_column("equivalence_courses", sa.Column("hours", sa.Numeric(precision=6, scale=2), nullable=True))
    op.add_column(
        "equivalence_courses",
        sa.Column("competencies", sa.JSON(), server_default="[]", nullable=False),
    )
    op.create_check_constraint(
        "ck_equivalence_courses_hours",
        "equivalence_courses",
        "hours IS NULL OR hours > 0",
    )

    op.create_table(
        "equivalence_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("equivalence_request_id", sa.Uuid(), nullable=False),
        sa.Column("target_program_id", sa.Integer(), nullable=False),
        sa.Column("status", EQUIVALENCE_REPORT_STATUS, nullable=False),
        sa.Column("indicative_rate", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("course_matches", sa.JSON(), nullable=False),
        sa.Column("missing_courses", sa.JSON(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("analysis_source", sa.String(length=30), nullable=False),
        sa.Column("generated_by_model", sa.String(length=100), nullable=True),
        sa.Column("generated_by_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_by_id", sa.Uuid(), nullable=True),
        sa.Column("decision_comment", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "indicative_rate >= 0 AND indicative_rate <= 100",
            name="ck_equivalence_reports_indicative_rate",
        ),
        sa.ForeignKeyConstraint(
            ["equivalence_request_id"], ["equivalence_requests.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["generated_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["target_program_id"], ["programs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_equivalence_reports_equivalence_request_id"),
        "equivalence_reports",
        ["equivalence_request_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_equivalence_reports_status"), "equivalence_reports", ["status"], unique=False
    )
    op.create_index(
        op.f("ix_equivalence_reports_target_program_id"),
        "equivalence_reports",
        ["target_program_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_equivalence_reports_target_program_id"), table_name="equivalence_reports")
    op.drop_index(op.f("ix_equivalence_reports_status"), table_name="equivalence_reports")
    op.drop_index(op.f("ix_equivalence_reports_equivalence_request_id"), table_name="equivalence_reports")
    op.drop_table("equivalence_reports")
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TYPE IF EXISTS equivalence_report_status")

    op.drop_constraint("ck_equivalence_courses_hours", "equivalence_courses", type_="check")
    op.drop_column("equivalence_courses", "competencies")
    op.drop_column("equivalence_courses", "hours")

    op.drop_index(op.f("ix_program_courses_program_id"), table_name="program_courses")
    op.drop_table("program_courses")
