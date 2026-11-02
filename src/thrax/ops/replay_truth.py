"""ESA's labels for a week, from the replay service's /truth/ endpoint, which only ops can reach.

ops asks once, at Reveal, and keeps what it gets, so the browser sees the labels only after it.
"""

from datetime import date, datetime
from typing import Literal, Protocol

import httpx2
from pydantic import BaseModel, TypeAdapter


class Label(BaseModel):
    """One of ESA's labelled intervals in a week, cut at its edges."""

    id: str
    category: Literal["Anomaly", "Rare Event", "Communication Gap"]
    channel: int | None
    start: datetime
    end: datetime


class TruthUnavailable(Exception):
    """The replay service couldn't give the labels; the message says why."""


class ReplayTruthSource(Protocol):
    """Where the labels come from, as Reveal sees it."""

    def labels(self, week: date) -> list[Label]:
        """Return the week's labels; raises TruthUnavailable."""
        ...


_LABELS = TypeAdapter(list[Label])


class ReplayTruthClient:
    """The replay service at `base_url`, inside the Docker network."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout_s: float = 30.0,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        """Ask `base_url` for labels; tests hand in a `transport` that answers."""
        self._base_url = base_url.rstrip("/")
        self._client = httpx2.Client(transport=transport, timeout=timeout_s)

    def labels(self, week: date) -> list[Label]:
        """Return the week's labels; raises TruthUnavailable."""
        try:
            response = self._client.get(f"{self._base_url}/truth/esa-weeks/{week}/labels")
            response.raise_for_status()
            return _LABELS.validate_python(response.json())
        except (httpx2.HTTPError, ValueError) as error:
            raise TruthUnavailable(f"The replay service gave no labels ({error})") from error
