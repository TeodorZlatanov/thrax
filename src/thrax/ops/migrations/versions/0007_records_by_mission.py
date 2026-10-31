"""Records by mission: each Logbook entry, Procedure run and Anomaly belongs to a mission.

The mission is `live`, or a Scenario run's id as text. Everything written before is the Live
Mission's. One Procedure run may be active in each mission.

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("logbook_entry", "procedure_run", "anomaly")


def upgrade() -> None:
    """Give every record a mission, `live` for those already written."""
    for table in _TABLES:
        op.add_column(
            table,
            sa.Column("mission", sa.Text, nullable=False, server_default=sa.text("'live'")),
        )
    op.create_index("logbook_entry_mission_at", "logbook_entry", ["mission", "at"])
    op.drop_index("procedure_run_one_active", table_name="procedure_run")
    op.create_index(
        "procedure_run_one_active",
        "procedure_run",
        ["mission"],
        unique=True,
        postgresql_where=sa.text("outcome = 'ACTIVE'"),
    )


def downgrade() -> None:
    """Drop the missions; fails while two missions each have an active Procedure run."""
    op.drop_index("procedure_run_one_active", table_name="procedure_run")
    op.create_index(
        "procedure_run_one_active",
        "procedure_run",
        ["outcome"],
        unique=True,
        postgresql_where=sa.text("outcome = 'ACTIVE'"),
    )
    op.drop_index("logbook_entry_mission_at", table_name="logbook_entry")
    for table in _TABLES:
        op.drop_column(table, "mission")
