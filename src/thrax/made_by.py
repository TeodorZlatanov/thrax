"""Who makes a record: the account and the role a request comes from, as the gate names them.

Only the proxy sets the two headers, and it removes whatever a browser claims (ADR 0007). A record
keeps the account's id and never its name, so a changed name changes everywhere.
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, Header
from pydantic import BaseModel, ConfigDict


class MadeBy(BaseModel):
    """Who did something, and what they acted as."""

    model_config = ConfigDict(frozen=True)

    account: UUID
    role: Literal["operator", "instructor"]


def _from_the_gate(
    x_thrax_account: Annotated[UUID | None, Header()] = None,
    x_thrax_role: Annotated[Literal["viewer", "operator", "instructor"] | None, Header()] = None,
) -> MadeBy | None:
    if x_thrax_account is None or x_thrax_role is None or x_thrax_role == "viewer":
        return None
    return MadeBy(account=x_thrax_account, role=x_thrax_role)


type Who = Annotated[MadeBy | None, Depends(_from_the_gate)]
"""Who a request comes from; None for one that came from no browser, such as another service's."""
