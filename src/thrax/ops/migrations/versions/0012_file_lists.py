"""File lists: when each whole answer to PAYLOAD_LIST was made, by mission.

Revision ID: 0012
Revises: 0011
Create Date: 2026-10-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Keep each file list's time, which says how fresh the catalogue's check is."""
    op.create_table(
        "file_list",
        sa.Column("mission", sa.Text, primary_key=True),
        sa.Column("made_at", sa.DateTime(timezone=True), primary_key=True),
    )


def downgrade() -> None:
    """Drop the file lists."""
    op.drop_table("file_list")
