"""journal des appels d'outils de l'agent (SA-63)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-01 23:30:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('agent_tool_calls',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('conversation_id', sa.Uuid(), nullable=True),
    sa.Column('user_id', sa.Uuid(), nullable=True),
    sa.Column('role', sa.String(length=20), nullable=False),
    sa.Column('tool', sa.String(length=60), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=True),
    sa.Column('arguments', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=25), nullable=False),
    sa.Column('result', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_agent_tool_calls_conversation_id'), 'agent_tool_calls', ['conversation_id'], unique=False)
    op.create_index(op.f('ix_agent_tool_calls_created_at'), 'agent_tool_calls', ['created_at'], unique=False)
    op.create_index(op.f('ix_agent_tool_calls_status'), 'agent_tool_calls', ['status'], unique=False)
    op.create_index(op.f('ix_agent_tool_calls_tool'), 'agent_tool_calls', ['tool'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_agent_tool_calls_tool'), table_name='agent_tool_calls')
    op.drop_index(op.f('ix_agent_tool_calls_status'), table_name='agent_tool_calls')
    op.drop_index(op.f('ix_agent_tool_calls_created_at'), table_name='agent_tool_calls')
    op.drop_index(op.f('ix_agent_tool_calls_conversation_id'), table_name='agent_tool_calls')
    op.drop_table('agent_tool_calls')
