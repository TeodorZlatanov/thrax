"""Pass plans (D41): each approved plan, and the Operator's changes to the proposal.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Keep each approved plan whole, and the changes by the overlap they are about."""
    op.create_table(
        "pass_plan",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("plan", JSONB, nullable=False),
    )
    op.create_table(
        "pass_plan_change",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("station_id", sa.Text, nullable=False),
        sa.Column("first_spacecraft", sa.BigInteger, nullable=False),
        sa.Column("second_spacecraft", sa.BigInteger, nullable=False),
        sa.Column("overlap_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("overlap_end", sa.DateTime(timezone=True), nullable=False),
        # Null gives the conflict back to its points.
        sa.Column("chosen", sa.BigInteger),
        sa.Column("made_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("pass_plan_change_overlap_end", "pass_plan_change", ["overlap_end"])


def downgrade() -> None:
    """Forget the plans and the changes."""
    op.drop_table("pass_plan_change")
    op.drop_table("pass_plan")
