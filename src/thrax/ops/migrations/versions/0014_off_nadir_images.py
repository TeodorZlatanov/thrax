"""Off-nadir Images: the angle between the imager and straight down when an Image was taken.

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Keep each Image's off-nadir angle; capture reports from before it carry none."""
    op.add_column("image", sa.Column("off_nadir_deg", sa.Float))


def downgrade() -> None:
    """Forget the off-nadir angle."""
    op.drop_column("image", "off_nadir_deg")
