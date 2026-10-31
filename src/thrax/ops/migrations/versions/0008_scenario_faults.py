"""Scenario Faults: each Fault of a run, drawn from its file or injected by the Instructor.

Revision ID: 0008
Revises: 0007
Create Date: 2026-10-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the Faults; once set, only clearing and knowing in advance change, and only once."""
    op.create_table(
        "scenario_fault",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("run_id", sa.BigInteger, sa.ForeignKey("scenario_run.id"), nullable=False),
        # The Fault's kind and settings, as the Simulator takes them.
        sa.Column("fault", postgresql.JSON, nullable=False),
        sa.Column("recovered_when", postgresql.JSON),
        sa.Column("onset_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("cleared_at", sa.DateTime(timezone=True)),
        sa.Column("known_in_advance", sa.Boolean, nullable=False),
        # The debrief's measured times, in Scenario seconds from the onset.
        sa.Column("detect_after_s", sa.Float),
        sa.Column("diagnose_after_s", sa.Float),
        sa.Column("recover_after_s", sa.Float),
        sa.CheckConstraint("source IN ('drawn', 'injected')", name="scenario_fault_source"),
    )
    op.create_index("scenario_fault_run", "scenario_fault", ["run_id", "onset_at"])
    op.execute(
        """
        CREATE FUNCTION scenario_fault_is_kept() RETURNS trigger AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Scenario Faults are never deleted';
          END IF;
          IF EXISTS (SELECT 1 FROM scenario_run WHERE id = OLD.run_id AND ended_at IS NOT NULL)
             AND (NEW.cleared_at IS DISTINCT FROM OLD.cleared_at
                  OR NEW.known_in_advance IS DISTINCT FROM OLD.known_in_advance) THEN
            RAISE EXCEPTION 'A finished run''s Faults are never changed';
          END IF;
          IF NEW.run_id IS DISTINCT FROM OLD.run_id
             OR NEW.fault::text IS DISTINCT FROM OLD.fault::text
             OR NEW.recovered_when::text IS DISTINCT FROM OLD.recovered_when::text
             OR NEW.onset_at IS DISTINCT FROM OLD.onset_at
             OR NEW.source IS DISTINCT FROM OLD.source
             OR (OLD.cleared_at IS NOT NULL AND NEW.cleared_at IS DISTINCT FROM OLD.cleared_at)
             OR (OLD.known_in_advance AND NOT NEW.known_in_advance) THEN
            RAISE EXCEPTION 'A Scenario Fault is never changed but to clear it or know it';
          END IF;
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER scenario_fault_kept
        BEFORE UPDATE OR DELETE ON scenario_fault
        FOR EACH ROW EXECUTE FUNCTION scenario_fault_is_kept()
        """
    )


def downgrade() -> None:
    """Drop the Faults."""
    op.execute("DROP TRIGGER scenario_fault_kept ON scenario_fault")
    op.execute("DROP FUNCTION scenario_fault_is_kept()")
    op.drop_index("scenario_fault_run", table_name="scenario_fault")
    op.drop_table("scenario_fault")
