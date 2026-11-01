"""Cloud cover: Open-Meteo's answers by place and hour, and each Image's from them.

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | Sequence[str] | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Keep Open-Meteo's cloud cover by place, rounded to 0.1°, and hour, and each Image's."""
    op.create_table(
        "cloud_cover",
        sa.Column("latitude_tenths", sa.Integer, primary_key=True),
        sa.Column("longitude_tenths", sa.Integer, primary_key=True),
        sa.Column("hour", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("cover_pct", sa.Float, nullable=False),
    )
    op.add_column("image", sa.Column("cloud_cover_pct", sa.Float))


def downgrade() -> None:
    """Forget the cloud cover."""
    op.drop_column("image", "cloud_cover_pct")
    op.drop_table("cloud_cover")
