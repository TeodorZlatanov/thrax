"""Who made each record: the account and the role it acted as (D42), on every one a person makes.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0021"
down_revision: str | Sequence[str] | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MADE = (
    ("logbook_entry", "by"),
    ("procedure_run", "by"),
    ("procedure_run", "ended_by"),
    ("procedure_step", "by"),
    ("anomaly_change", "by"),
    ("anomaly_view", "by"),
    ("anomaly_link", "by"),
    ("handover", "by"),
    ("handover", "read_by"),
    ("scenario_run", "by"),
    ("scenario_action", "by"),
    ("debrief", "by"),
    ("replay_week", "by"),
    ("replay_mark", "by"),
    ("pass_plan", "by"),
    ("pass_plan_change", "by"),
)
"""Each table and the start of its two columns' names. They stay null on the records from before."""


def _handover_is_kept(*, with_signer: bool) -> None:
    """Refuse any change to a handover but marking it read, which says who read it."""
    signer = (
        "OR NEW.by_account IS DISTINCT FROM OLD.by_account "
        "OR NEW.by_role IS DISTINCT FROM OLD.by_role"
        if with_signer
        else ""
    )
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION handover_is_kept() RETURNS trigger AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Handovers are never deleted';
          END IF;
          IF OLD.read_at IS NOT NULL
             OR NEW.covers_from IS DISTINCT FROM OLD.covers_from
             OR NEW.covers_to IS DISTINCT FROM OLD.covers_to
             OR NEW.report::text IS DISTINCT FROM OLD.report::text
             OR NEW.summary IS DISTINCT FROM OLD.summary
             OR NEW.signed_at IS DISTINCT FROM OLD.signed_at
             {signer} THEN
            RAISE EXCEPTION 'A signed handover is never changed';
          END IF;
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )


def upgrade() -> None:
    """Add the columns, and the list of who changed what in Yamcs."""
    for table, name in MADE:
        op.add_column(table, sa.Column(f"{name}_account", UUID(as_uuid=True)))
        op.add_column(table, sa.Column(f"{name}_role", sa.Text))
    _handover_is_kept(with_signer=True)
    op.create_table(
        "yamcs_change",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("mission", sa.Text, nullable=False),
        sa.Column("action", sa.Text, nullable=False),
        # One of the two: a Command by Yamcs's id, or an alarm by its name and number.
        sa.Column("command_id", sa.Text),
        sa.Column("alarm_name", sa.Text),
        sa.Column("alarm_seq_num", sa.BigInteger),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("by_account", UUID(as_uuid=True)),
        sa.Column("by_role", sa.Text),
        sa.CheckConstraint(
            "(command_id IS NULL) = (alarm_name IS NOT NULL AND alarm_seq_num IS NOT NULL)",
            name="yamcs_change_is_about_one",
        ),
    )
    op.create_index("yamcs_change_mission", "yamcs_change", ["mission", "id"])
    op.create_index("yamcs_change_command", "yamcs_change", ["command_id"])
    op.create_index("yamcs_change_alarm", "yamcs_change", ["alarm_name", "alarm_seq_num"])


def downgrade() -> None:
    """Forget who made the records."""
    op.drop_table("yamcs_change")
    _handover_is_kept(with_signer=False)
    for table, name in reversed(MADE):
        op.drop_column(table, f"{name}_role")
        op.drop_column(table, f"{name}_account")
