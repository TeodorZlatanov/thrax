"""The Logbook: one row per entry, never changed or deleted once written.

Revision ID: 0001
Revises:
Create Date: 2026-10-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the Logbook, and make the database refuse any change to an entry once written."""
    op.create_table(
        "logbook_entry",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("subject_kind", sa.Text),
        sa.Column("subject_id", sa.Text),
        sa.Column("corrects_entry_id", sa.BigInteger, sa.ForeignKey("logbook_entry.id")),
        # Null only on notes; an automatic entry's key makes writing it twice do nothing.
        sa.Column("source_key", sa.Text, unique=True),
        sa.CheckConstraint("kind IN ('pass', 'command', 'mode', 'note')", name="logbook_kind"),
        sa.CheckConstraint("length(text) > 0", name="logbook_text_not_empty"),
        sa.CheckConstraint(
            "corrects_entry_id IS NULL OR kind = 'note'", name="logbook_only_notes_correct"
        ),
        sa.CheckConstraint(
            "(kind = 'note') = (source_key IS NULL)", name="logbook_automatic_entries_have_a_key"
        ),
    )
    op.create_index("logbook_entry_at", "logbook_entry", ["at"])
    # The Logbook is written once: the database itself refuses an update or a delete, so no code
    # path can rewrite history. Starting over means deleting the ops-data volume.
    op.execute(
        """
        CREATE FUNCTION logbook_entry_is_written_once() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'Logbook entries are never changed or deleted';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER logbook_entry_written_once
        BEFORE UPDATE OR DELETE ON logbook_entry
        FOR EACH ROW EXECUTE FUNCTION logbook_entry_is_written_once()
        """
    )


def downgrade() -> None:
    """Drop the Logbook and its guard."""
    op.execute("DROP TRIGGER logbook_entry_written_once ON logbook_entry")
    op.execute("DROP FUNCTION logbook_entry_is_written_once()")
    op.drop_index("logbook_entry_at", table_name="logbook_entry")
    op.drop_table("logbook_entry")
