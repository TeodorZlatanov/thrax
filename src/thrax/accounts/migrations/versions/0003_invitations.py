"""Invitations among the links (D44), and what each account change was about (D45).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACCESS = ("is_operator", "is_instructor", "manages_accounts")


def upgrade() -> None:
    """Let a link invite somebody new, and an account change say which access it gave."""
    for table in ("link", "account_change"):
        for column in ACCESS:
            op.add_column(table, sa.Column(column, sa.Boolean))
    op.drop_constraint("link_kind_check", "link")
    op.create_check_constraint("link_kind_check", "link", "kind IN ('password', 'invitation')")
    # An invitation has no account until it is used.
    op.alter_column("link", "account_id", nullable=True)
    op.create_check_constraint(
        "link_is_whole",
        "link",
        "CASE kind WHEN 'password' THEN account_id IS NOT NULL "
        "ELSE num_nulls(is_operator, is_instructor, manages_accounts) = 0 END",
    )
    op.alter_column("account_change", "account_id", nullable=True)


def downgrade() -> None:
    """Forget the invitations. The account changes about one are kept from being deleted."""
    op.drop_constraint("link_is_whole", "link")
    op.execute("DELETE FROM link WHERE kind = 'invitation'")
    op.alter_column("link", "account_id", nullable=False)
    op.drop_constraint("link_kind_check", "link")
    op.create_check_constraint("link_kind_check", "link", "kind IN ('password')")
    for table in ("link", "account_change"):
        for column in ACCESS:
            op.drop_column(table, column)
