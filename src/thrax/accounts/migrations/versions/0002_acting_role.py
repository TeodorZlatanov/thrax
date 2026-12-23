"""The role a session acts as (D43).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Keep the role chosen in each session; null is the first its account holds."""
    op.add_column(
        "session",
        sa.Column(
            "acting_role", sa.Text, sa.CheckConstraint("acting_role IN ('operator', 'instructor')")
        ),
    )


def downgrade() -> None:
    """Forget the chosen roles."""
    op.drop_column("session", "acting_role")
