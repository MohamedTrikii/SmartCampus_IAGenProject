"""règles métier définies par les responsables (SA-83)

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-28 23:30:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

# le type program_level existe déjà (table programs, 0001) : on le réutilise sans le recréer
PROGRAM_LEVEL = sa.Enum('licence', 'prepa', 'ingenieur', 'master', 'autre', name='program_level').with_variant(
    postgresql.ENUM('licence', 'prepa', 'ingenieur', 'master', 'autre', name='program_level', create_type=False),
    'postgresql',
)


def upgrade() -> None:
    op.create_table('business_rules',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.Enum('eligibility', 'discount', 'required_info', name='rule_kind'), nullable=False),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('institution_id', sa.Integer(), nullable=True),
    sa.Column('program_level', PROGRAM_LEVEL, nullable=True),
    sa.Column('program_id', sa.Integer(), nullable=True),
    sa.Column('field', sa.String(length=50), nullable=False),
    sa.Column('operator', sa.String(length=10), nullable=True),
    sa.Column('value', sa.JSON(), nullable=True),
    sa.Column('discount_percent', sa.Numeric(precision=5, scale=2), nullable=True),
    sa.Column('fee_type', sa.String(length=50), nullable=True),
    sa.Column('question', sa.String(length=300), nullable=True),
    sa.Column('message', sa.Text(), nullable=True),
    sa.Column('priority', sa.Integer(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_by_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('discount_percent IS NULL OR (discount_percent > 0 AND discount_percent <= 100)',
                       name='discount_percent_range'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['institution_id'], ['institutions.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['program_id'], ['programs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_business_rules_institution_id'), 'business_rules', ['institution_id'], unique=False)
    op.create_index(op.f('ix_business_rules_kind'), 'business_rules', ['kind'], unique=False)
    op.create_index(op.f('ix_business_rules_program_id'), 'business_rules', ['program_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_business_rules_program_id'), table_name='business_rules')
    op.drop_index(op.f('ix_business_rules_kind'), table_name='business_rules')
    op.drop_index(op.f('ix_business_rules_institution_id'), table_name='business_rules')
    op.drop_table('business_rules')
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TYPE IF EXISTS rule_kind")  # program_level reste : il appartient à programs
