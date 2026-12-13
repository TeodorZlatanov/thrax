"""Sentinel-2 Views (D37): each downlinked Image's scene, or that none was clear.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | Sequence[str] | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Keep Views apart from the catalogue, so reading the catalogue never reads a picture."""
    op.create_table(
        "sentinel_view",
        sa.Column("mission", sa.Text, primary_key=True),
        sa.Column("image_number", sa.BigInteger, primary_key=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        # All four, or none of them when the year before the Image had no clear scene.
        sa.Column("scene_id", sa.Text),
        sa.Column("scene_at", sa.DateTime(timezone=True)),
        sa.Column("metres_per_pixel", sa.Float),
        sa.Column("picture", sa.LargeBinary),
        sa.ForeignKeyConstraint(["mission", "image_number"], ["image.mission", "image.number"]),
        sa.CheckConstraint(
            "num_nonnulls(scene_id, scene_at, metres_per_pixel, picture) IN (0, 4)",
            name="sentinel_view_whole",
        ),
    )


def downgrade() -> None:
    """Forget the Views."""
    op.drop_table("sentinel_view")
