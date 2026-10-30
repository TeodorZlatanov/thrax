"""Procedure runs: each run, a copy of its steps, and each step's outcome; and their entries.

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the runs and their steps, allow one active run, and allow the procedure kind."""
    op.create_table(
        "procedure_run",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("procedure_id", sa.Text, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        # The steps as the file gave them at the start, so the run reads right after it changes.
        # JSON, not JSONB, keeps a Command's arguments in the order the Command form lists them.
        sa.Column("steps", postgresql.JSON, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("outcome", sa.Text, nullable=False),
        sa.Column("reason", sa.Text),
        sa.CheckConstraint(
            "outcome IN ('ACTIVE', 'COMPLETED', 'ABORTED')", name="procedure_run_outcome"
        ),
        sa.CheckConstraint(
            "(outcome = 'ACTIVE') = (ended_at IS NULL)", name="procedure_run_ends_when_finished"
        ),
        sa.CheckConstraint(
            "(outcome = 'ABORTED') = (reason IS NOT NULL)", name="procedure_run_abort_has_reason"
        ),
    )
    # Two runs at once could send Commands over each other.
    op.create_index(
        "procedure_run_one_active",
        "procedure_run",
        ["outcome"],
        unique=True,
        postgresql_where=sa.text("outcome = 'ACTIVE'"),
    )
    op.create_index("procedure_run_started_at", "procedure_run", ["started_at"])
    op.create_table(
        "procedure_step",
        sa.Column("run_id", sa.BigInteger, sa.ForeignKey("procedure_run.id"), primary_key=True),
        sa.Column("index", sa.Integer, primary_key=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("done_at", sa.DateTime(timezone=True)),
        sa.Column("outcome", sa.Text),
        sa.Column("reason", sa.Text),
        sa.Column("value", sa.Text),
        sa.Column("command_id", sa.Text),
        sa.Column("command_outcome", sa.Text),
        sa.CheckConstraint(
            "outcome IN ('SIGNED OFF', 'SKIPPED', 'PASS', 'FAIL', 'FAILED')",
            name="procedure_step_outcome",
        ),
        sa.CheckConstraint(
            "(outcome IS NULL) = (done_at IS NULL)", name="procedure_step_done_has_time"
        ),
        sa.CheckConstraint(
            "(outcome = 'SKIPPED') = (reason IS NOT NULL)", name="procedure_step_skip_has_reason"
        ),
    )
    # A finished run, and a done step, are a record: the database refuses to change them.
    op.execute(
        """
        CREATE FUNCTION procedure_record_is_kept() RETURNS trigger AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Procedure runs are never deleted';
          END IF;
          IF TG_TABLE_NAME = 'procedure_run' AND OLD.outcome <> 'ACTIVE' THEN
            RAISE EXCEPTION 'A finished Procedure run is never changed';
          END IF;
          IF TG_TABLE_NAME = 'procedure_step' AND OLD.outcome IS NOT NULL THEN
            RAISE EXCEPTION 'A done Procedure step is never changed';
          END IF;
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    for table in ("procedure_run", "procedure_step"):
        op.execute(
            f"""
            CREATE TRIGGER {table}_kept
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION procedure_record_is_kept()
            """
        )
    op.drop_constraint("logbook_kind", "logbook_entry", type_="check")
    op.create_check_constraint(
        "logbook_kind",
        "logbook_entry",
        "kind IN ('pass', 'command', 'mode', 'alarm', 'procedure', 'note')",
    )


def downgrade() -> None:
    """Drop the runs; refusing the procedure kind again fails while any procedure entry exists."""
    op.drop_constraint("logbook_kind", "logbook_entry", type_="check")
    op.create_check_constraint(
        "logbook_kind", "logbook_entry", "kind IN ('pass', 'command', 'mode', 'alarm', 'note')"
    )
    for table in ("procedure_step", "procedure_run"):
        op.execute(f"DROP TRIGGER {table}_kept ON {table}")
    op.execute("DROP FUNCTION procedure_record_is_kept()")
    op.drop_table("procedure_step")
    op.drop_index("procedure_run_started_at", table_name="procedure_run")
    op.drop_index("procedure_run_one_active", table_name="procedure_run")
    op.drop_table("procedure_run")
