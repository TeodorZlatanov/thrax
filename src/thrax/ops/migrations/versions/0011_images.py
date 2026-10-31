"""Images: the catalogue of every Image the spacecraft reports, by mission.

Revision ID: 0011
Revises: 0010
Create Date: 2026-10-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the catalogue; an Image's number is its name within its mission."""
    op.create_table(
        "image",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("mission", sa.Text, nullable=False),
        sa.Column("number", sa.BigInteger, nullable=False),
        sa.Column("file_name", sa.Text, nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("size_bytes", sa.BigInteger, nullable=False),
        sa.Column("bands", sa.Text, nullable=False),
        # The footprint centre and how it was seen; none when -Z missed the Earth, or when the
        # Image is known only from a file list.
        sa.Column("latitude_deg", sa.Float),
        sa.Column("longitude_deg", sa.Float),
        sa.Column("slant_range_km", sa.Float),
        sa.Column("heading_deg", sa.Float),
        # The attitude at capture, for the quality judged later; none from a file list.
        sa.Column("body_rate_deg_s", sa.Float),
        sa.Column("pointing_error_deg", sa.Float),
        sa.Column("adcs_mode", sa.Text),
        sa.Column("state", sa.Text, nullable=False, server_default="onboard"),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("mission", "number", name="image_number"),
        sa.CheckConstraint("bands IN ('PAN', 'ALL')", name="image_bands"),
        sa.CheckConstraint("state IN ('onboard', 'deleted')", name="image_state"),
    )
    op.create_index("image_newest", "image", ["mission", "captured_at"])


def downgrade() -> None:
    """Drop the catalogue."""
    op.drop_table("image")
