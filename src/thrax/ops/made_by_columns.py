"""How a table keeps who made a record: two columns, both null when nobody did or nobody knows."""

from typing import LiteralString
from uuid import UUID

from thrax.made_by import MadeBy


def made_by(name: LiteralString = "by") -> LiteralString:
    """Select the pair of columns `name` starts, as a MadeBy or null under `name`."""
    return (
        f"CASE WHEN {name}_account IS NULL THEN NULL ELSE "
        f"jsonb_build_object('account', {name}_account, 'role', {name}_role) END AS {name}"
    )


def kept(by: MadeBy | None) -> tuple[UUID | None, str | None]:
    """Return the two columns' values."""
    return (None, None) if by is None else (by.account, by.role)
