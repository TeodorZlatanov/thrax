"""Replay marks (D36): the Operator's marks on each ESA week, and each week's Reveal.

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018"
down_revision: str | Sequence[str] | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Keep each ESA week marked or revealed, and its marks; neither belongs to a mission."""
    op.create_table(
        "replay_week",
        sa.Column("week_start", sa.Date, primary_key=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revealed_at", sa.DateTime(timezone=True)),
        sa.Column("labels", postgresql.JSONB),
        sa.Column("hits", sa.Integer),
        sa.Column("misses", sa.Integer),
        sa.Column("false_marks", sa.Integer),
    )
    op.create_table(
        "replay_mark",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("week_start", sa.Date, sa.ForeignKey("replay_week.week_start"), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("channel", sa.Integer),
        sa.Column("note", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("edited_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("end_at > start_at", name="replay_mark_has_length"),
        sa.CheckConstraint("channel BETWEEN 1 AND 100", name="replay_mark_channel"),
    )
    op.create_index("replay_mark_by_week", "replay_mark", ["week_start", "start_at"])


def downgrade() -> None:
    """Forget the marks and the weeks."""
    op.drop_table("replay_mark")
    op.drop_table("replay_week")
