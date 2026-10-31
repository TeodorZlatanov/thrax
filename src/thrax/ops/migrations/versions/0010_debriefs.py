"""Debriefs: the Operator's signed reflection on a run, never changed once signed.

Revision ID: 0010
Revises: 0009
Create Date: 2026-10-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the debriefs; a signed one is never changed or deleted."""
    op.create_table(
        "debrief",
        sa.Column("run_id", sa.BigInteger, sa.ForeignKey("scenario_run.id"), primary_key=True),
        sa.Column("went_well", sa.Text, nullable=False),
        sa.Column("do_differently", sa.Text, nullable=False),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "length(went_well) > 0 AND length(do_differently) > 0", name="debrief_has_both"
        ),
    )
    op.execute(
        """
        CREATE FUNCTION debrief_is_kept() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'A signed debrief is never changed or deleted';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER debrief_kept
        BEFORE UPDATE OR DELETE ON debrief
        FOR EACH ROW EXECUTE FUNCTION debrief_is_kept()
        """
    )


def downgrade() -> None:
    """Drop the debriefs."""
    op.execute("DROP TRIGGER debrief_kept ON debrief")
    op.execute("DROP FUNCTION debrief_is_kept()")
    op.drop_table("debrief")
