"""Alarm entries: the Logbook records each alarm raised and each acknowledgement.

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Allow the alarm kind."""
    op.drop_constraint("logbook_kind", "logbook_entry", type_="check")
    op.create_check_constraint(
        "logbook_kind", "logbook_entry", "kind IN ('pass', 'command', 'mode', 'alarm', 'note')"
    )


def downgrade() -> None:
    """Refuse the alarm kind again; fails while any alarm entry exists, since none is deleted."""
    op.drop_constraint("logbook_kind", "logbook_entry", type_="check")
    op.create_check_constraint(
        "logbook_kind", "logbook_entry", "kind IN ('pass', 'command', 'mode', 'note')"
    )
