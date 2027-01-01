"""What everyone has made a favorite, kept whatever becomes of the title.

Revision ID: b7d1f4a9c263
Revises: a4c8e2f7b916
"""

import sqlalchemy as sa
from alembic import op

revision = "b7d1f4a9c263"
down_revision = "a4c8e2f7b916"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "favorite_history",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jellyfin_user_id", sa.String(100), nullable=False),
        sa.Column("title_key", sa.String(150), nullable=False),
        sa.Column("item_key", sa.String(170), nullable=False),
        sa.Column("media_identity_id", sa.String(36)),
        sa.Column("media_type", sa.String(20), nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("year", sa.Integer()),
        sa.Column("tmdb_id", sa.Integer()),
        sa.Column("tvdb_id", sa.Integer()),
        sa.Column("imdb_id", sa.String(100)),
        sa.Column("season_number", sa.Integer()),
        sa.Column("episode_number", sa.Integer()),
        sa.Column("since", sa.DateTime(timezone=True)),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("title_gone", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("jellyfin_user_id", "item_key"),
    )
    op.create_index("ix_favorite_history_title_key", "favorite_history", ["title_key"])
    op.create_index(
        "ix_favorite_history_media_identity_id",
        "favorite_history",
        ["media_identity_id"],
    )


def downgrade():
    op.drop_table("favorite_history")
