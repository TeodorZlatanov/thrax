"""Scenario runs: each run as it went, and every Instructor action in it.

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the runs and their actions; one run at a time, and a finished run never changes."""
    op.create_table(
        "scenario_run",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("scenario_id", sa.Text, nullable=False),
        sa.Column("scenario_version", sa.Integer, nullable=False),
        # The Scenario as it was run: its title, length and start, whatever the file says later.
        sa.Column("scenario", postgresql.JSON, nullable=False),
        sa.Column("started_from", sa.Text, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("clock_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("clock_end", sa.DateTime(timezone=True)),
        sa.Column("ended_by", sa.Text),
        sa.CheckConstraint("started_from IN ('file', 'live')", name="scenario_run_started_from"),
        sa.CheckConstraint(
            "ended_by IN ('plan', 'instructor', 'restart')", name="scenario_run_ended_by"
        ),
        sa.CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL) AND (ended_at IS NULL) = (clock_end IS NULL)",
            name="scenario_run_ends_whole",
        ),
    )
    # One run at a time: the Scenario services fly one run.
    op.create_index(
        "scenario_run_one_active",
        "scenario_run",
        [sa.text("(ended_at IS NULL)")],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_index("scenario_run_scenario", "scenario_run", ["scenario_id", "ended_at"])
    op.execute(
        """
        CREATE FUNCTION scenario_run_is_kept() RETURNS trigger AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Scenario runs are never deleted';
          END IF;
          IF OLD.ended_at IS NOT NULL
             OR NEW.scenario_id IS DISTINCT FROM OLD.scenario_id
             OR NEW.scenario_version IS DISTINCT FROM OLD.scenario_version
             OR NEW.scenario::text IS DISTINCT FROM OLD.scenario::text
             OR NEW.started_from IS DISTINCT FROM OLD.started_from
             OR NEW.started_at IS DISTINCT FROM OLD.started_at
             OR NEW.clock_start IS DISTINCT FROM OLD.clock_start THEN
            RAISE EXCEPTION 'A finished Scenario run is never changed';
          END IF;
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER scenario_run_kept
        BEFORE UPDATE OR DELETE ON scenario_run
        FOR EACH ROW EXECUTE FUNCTION scenario_run_is_kept()
        """
    )
    op.create_table(
        "scenario_action",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("run_id", sa.BigInteger, sa.ForeignKey("scenario_run.id"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scenario_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("action", sa.Text, nullable=False),
        sa.Column("detail", postgresql.JSON, nullable=False),
        sa.CheckConstraint(
            "action IN ('clock', 'inject', 'clear', 'reveal', 'end')", name="scenario_action_kind"
        ),
    )
    op.create_index("scenario_action_run", "scenario_action", ["run_id", "at"])
    op.execute(
        """
        CREATE FUNCTION scenario_action_is_kept() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'Instructor actions are never changed or deleted';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER scenario_action_kept
        BEFORE UPDATE OR DELETE ON scenario_action
        FOR EACH ROW EXECUTE FUNCTION scenario_action_is_kept()
        """
    )


def downgrade() -> None:
    """Drop the runs and their actions."""
    op.execute("DROP TRIGGER scenario_action_kept ON scenario_action")
    op.execute("DROP FUNCTION scenario_action_is_kept()")
    op.drop_index("scenario_action_run", table_name="scenario_action")
    op.drop_table("scenario_action")
    op.execute("DROP TRIGGER scenario_run_kept ON scenario_run")
    op.execute("DROP FUNCTION scenario_run_is_kept()")
    op.drop_index("scenario_run_scenario", table_name="scenario_run")
    op.drop_index("scenario_run_one_active", table_name="scenario_run")
    op.drop_table("scenario_run")
