"""Field types the ops service's requests share."""

from typing import Annotated

from pydantic import StringConstraints

type Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
"""Text the Operator writes, which can't be blank."""
