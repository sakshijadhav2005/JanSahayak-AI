"""rule authors

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-12 09:00:00

Records who drafted each eligibility rule so a different person has to approve it.
Existing rows take their author from the audit log's rule.create_draft event; a row with
no such event keeps a null author.
"""
from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('eligibility_rules', schema=None) as batch_op:
        batch_op.add_column(sa.Column('created_by', sa.String(length=100), nullable=True))
    op.execute(
        "UPDATE eligibility_rules SET created_by = ("
        " SELECT MIN(a.actor_id) FROM audit_events a"
        " WHERE a.entity_type = 'eligibility_rule' AND a.entity_id = eligibility_rules.id"
        " AND a.action = 'rule.create_draft')"
    )


def downgrade() -> None:
    with op.batch_alter_table('eligibility_rules', schema=None) as batch_op:
        batch_op.drop_column('created_by')
