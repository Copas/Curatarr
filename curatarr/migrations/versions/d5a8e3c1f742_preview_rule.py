"""Which rules last looked for an episode's "next time" preview.

Revision ID: d5a8e3c1f742
Revises: c7d2e9a4f611
"""

import sqlalchemy as sa
from alembic import op

revision = "d5a8e3c1f742"
down_revision = "c7d2e9a4f611"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("chapter_states", sa.Column("preview_rule", sa.Integer()))


def downgrade():
    with op.batch_alter_table("chapter_states") as batch:
        batch.drop_column("preview_rule")
