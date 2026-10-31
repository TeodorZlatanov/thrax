"""Handovers: each signed report, kept as signed, marked read once.

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the handovers, refuse any change but marking one read, and allow the kind."""
    op.create_table(
        "handover",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("covers_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("covers_to", sa.DateTime(timezone=True), nullable=False),
        # JSON, not JSONB, keeps the report's sections in the order the draft gave them.
        sa.Column("report", postgresql.JSON, nullable=False),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("length(summary) > 0", name="handover_has_a_summary"),
        sa.CheckConstraint("covers_to > covers_from", name="handover_covers_a_time"),
    )
    op.create_index("handover_signed_at", "handover", ["signed_at"])
    # A signed handover is a record: only marking it read, once, changes it.
    op.execute(
        """
        CREATE FUNCTION handover_is_kept() RETURNS trigger AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Handovers are never deleted';
          END IF;
          IF OLD.read_at IS NOT NULL
             OR NEW.covers_from IS DISTINCT FROM OLD.covers_from
             OR NEW.covers_to IS DISTINCT FROM OLD.covers_to
             OR NEW.report::text IS DISTINCT FROM OLD.report::text
             OR NEW.summary IS DISTINCT FROM OLD.summary
             OR NEW.signed_at IS DISTINCT FROM OLD.signed_at THEN
            RAISE EXCEPTION 'A signed handover is never changed';
          END IF;
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER handover_kept
        BEFORE UPDATE OR DELETE ON handover
        FOR EACH ROW EXECUTE FUNCTION handover_is_kept()
        """
    )
    op.drop_constraint("logbook_kind", "logbook_entry", type_="check")
    op.create_check_constraint(
        "logbook_kind",
        "logbook_entry",
        "kind IN ('pass', 'command', 'mode', 'alarm', 'procedure', 'anomaly', 'handover', 'note')",
    )


def downgrade() -> None:
    """Drop the handovers; refusing the kind again fails while any handover entry exists."""
    op.drop_constraint("logbook_kind", "logbook_entry", type_="check")
    op.create_check_constraint(
        "logbook_kind",
        "logbook_entry",
        "kind IN ('pass', 'command', 'mode', 'alarm', 'procedure', 'anomaly', 'note')",
    )
    op.execute("DROP TRIGGER handover_kept ON handover")
    op.execute("DROP FUNCTION handover_is_kept()")
    op.drop_index("handover_signed_at", table_name="handover")
    op.drop_table("handover")
