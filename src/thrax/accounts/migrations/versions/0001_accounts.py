"""Accounts (D42), their sessions (D43), links (D44) and changes (D45), and the sign-in tries.

Revision ID: 0001
Revises:
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column:
    return sa.Column(
        "id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")
    )


def _time(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _account(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, UUID(as_uuid=True), sa.ForeignKey("account.id"), nullable=nullable)


def upgrade() -> None:
    """Create the tables. An account change can be added, but never changed or removed."""
    op.create_table(
        "account",
        _id(),
        # Null once the account is erased, which keeps only the row that records point at.
        sa.Column("name", sa.Text),
        sa.Column("username", sa.Text, unique=True),
        sa.Column("password_hash", sa.Text),
        sa.Column("is_operator", sa.Boolean, nullable=False),
        sa.Column("is_instructor", sa.Boolean, nullable=False),
        sa.Column("manages_accounts", sa.Boolean, nullable=False),
        sa.Column("active", sa.Boolean, nullable=False),
        _time("created_at"),
        _time("erased_at", nullable=True),
    )
    op.create_table(
        "session",
        _id(),
        _account("account_id"),
        sa.Column("token_hash", sa.LargeBinary, nullable=False, unique=True),
        sa.Column("browser", sa.Text, nullable=False),
        _time("started_at"),
        _time("last_used_at"),
        _time("ended_at", nullable=True),
    )
    op.create_index("session_account_id", "session", ["account_id"])
    op.create_table(
        "link",
        _id(),
        sa.Column("kind", sa.Text, sa.CheckConstraint("kind IN ('password')"), nullable=False),
        sa.Column("token_hash", sa.LargeBinary, nullable=False, unique=True),
        _account("account_id"),
        # Null when it was made on the computer running Thrax.
        _account("made_by", nullable=True),
        _time("made_at"),
        _time("expires_at"),
        _time("used_at", nullable=True),
        _time("cancelled_at", nullable=True),
    )
    op.create_index("link_account_id", "link", ["account_id"])
    op.create_table(
        "sign_in_try",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("username_hash", sa.LargeBinary, nullable=False),
        _time("at"),
    )
    op.create_index("sign_in_try_username_hash", "sign_in_try", ["username_hash", "at"])
    op.create_table(
        "account_change",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        _time("at"),
        # Null when nobody signed in did it: a lock, or a link made on the computer.
        _account("by_account_id", nullable=True),
        _account("account_id"),
        sa.Column("kind", sa.Text, nullable=False),
    )
    op.execute(
        """
        CREATE FUNCTION account_change_is_kept() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Account changes are never changed or deleted';
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER account_change_is_kept BEFORE UPDATE OR DELETE ON account_change "
        "FOR EACH ROW EXECUTE FUNCTION account_change_is_kept()"
    )


def downgrade() -> None:
    """Forget every account."""
    for table in ("account_change", "sign_in_try", "link", "session", "account"):
        op.drop_table(table)
    op.execute("DROP FUNCTION account_change_is_kept()")
