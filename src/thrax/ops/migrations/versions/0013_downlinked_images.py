"""Downlinked Images: an Image that came down whole by File Downlink, and where it is kept.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Let an Image be downlinked, with when and its bucket object."""
    op.add_column("image", sa.Column("downlinked_at", sa.DateTime(timezone=True)))
    op.add_column("image", sa.Column("bucket_object", sa.Text))
    op.drop_constraint("image_state", "image", type_="check")
    op.create_check_constraint(
        "image_state", "image", "state IN ('onboard', 'downlinked', 'deleted')"
    )


def downgrade() -> None:
    """Forget downlinked Images."""
    op.execute("UPDATE image SET state = 'onboard' WHERE state = 'downlinked'")
    op.drop_constraint("image_state", "image", type_="check")
    op.create_check_constraint("image_state", "image", "state IN ('onboard', 'deleted')")
    op.drop_column("image", "bucket_object")
    op.drop_column("image", "downlinked_at")
