"""Indexes for looking up history: a title's events and actions, what's
waiting, and the latest. Each lookup read the whole table.

Revision ID: e9b4c7a1d356
Revises: d5a8e3c1f742
"""

from alembic import op

revision = "e9b4c7a1d356"
down_revision = "d5a8e3c1f742"
branch_labels = None
depends_on = None

INDEXES = {
    "ix_lifecycle_events_media_identity_id": ("lifecycle_events", "media_identity_id"),
    "ix_lifecycle_events_processed_at": ("lifecycle_events", "processed_at"),
    "ix_lifecycle_actions_media_identity_id": (
        "lifecycle_actions",
        "media_identity_id",
    ),
    "ix_lifecycle_actions_candidate_id": ("lifecycle_actions", "candidate_id"),
    "ix_lifecycle_actions_event_id": ("lifecycle_actions", "event_id"),
    "ix_lifecycle_actions_state": ("lifecycle_actions", "state"),
    "ix_lifecycle_actions_created_at": ("lifecycle_actions", "created_at"),
}


def upgrade():
    for name, (table, column) in INDEXES.items():
        op.create_index(name, table, [column])


def downgrade():
    for name, (table, _column) in INDEXES.items():
        op.drop_index(name, table_name=table)
