"""Imaging Plans: each mission's Draft and uplinked plans, and every capture's outcome.

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the plans and their captures; a mission has at most one Draft."""
    op.create_table(
        "imaging_plan",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("mission", sa.Text, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("ending_adcs_mode", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("uplinked_at", sa.DateTime(timezone=True)),
        # Every Command the plan sent, in time order, as Yamcs named them.
        sa.Column("command_ids", postgresql.ARRAY(sa.Text), nullable=False, server_default="{}"),
        sa.CheckConstraint("state IN ('draft', 'uplinked')", name="imaging_plan_state"),
        sa.CheckConstraint("ending_adcs_mode IN ('NADIR', 'SUN')", name="imaging_plan_ending"),
    )
    op.create_index(
        "imaging_plan_one_draft",
        "imaging_plan",
        ["mission"],
        unique=True,
        postgresql_where=sa.text("state = 'draft'"),
    )
    op.create_table(
        "imaging_capture",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "plan_id",
            sa.BigInteger,
            sa.ForeignKey("imaging_plan.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # The Area of Interest as it was when the capture was planned: its file may change.
        sa.Column("area_id", sa.Text, nullable=False),
        sa.Column("area_name", sa.Text, nullable=False),
        sa.Column("latitude_deg", sa.Float, nullable=False),
        sa.Column("longitude_deg", sa.Float, nullable=False),
        sa.Column("opportunity_id", sa.Text, nullable=False),
        sa.Column("opportunity_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("opportunity_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("capture_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("bands", sa.Text, nullable=False),
        sa.Column("command_ids", postgresql.ARRAY(sa.Text), nullable=False, server_default="{}"),
        sa.Column("outcome", sa.Text, nullable=False, server_default="waiting"),
        # The Image the capture report brought, by its number in the mission's catalogue.
        sa.Column("image_number", sa.BigInteger),
        sa.CheckConstraint("bands IN ('PAN', 'ALL')", name="imaging_capture_bands"),
        sa.CheckConstraint(
            "outcome IN ('waiting', 'captured', 'missed')", name="imaging_capture_outcome"
        ),
    )


def downgrade() -> None:
    """Forget every Imaging Plan."""
    op.drop_table("imaging_capture")
    op.drop_index("imaging_plan_one_draft", "imaging_plan")
    op.drop_table("imaging_plan")
