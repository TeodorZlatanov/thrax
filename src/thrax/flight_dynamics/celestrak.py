"""BALKAN-2's element set from CelesTrak's GP API, the only place Thrax gets orbit data from."""

from datetime import datetime
from typing import Protocol

import httpx2

from thrax.astro.propagation import Orbit
from thrax.element_sets.store import BALKAN_2_CATALOGUE_NUMBER

CELESTRAK_URL = (
    f"https://celestrak.org/NORAD/elements/gp.php?CATNR={BALKAN_2_CATALOGUE_NUMBER}&FORMAT=JSON"
)


class CelesTrakUnavailable(Exception):
    """CelesTrak didn't answer with a usable element set; the message says why."""


class CelesTrakSource(Protocol):
    """Where element sets come from: CelesTrak in production, a fake in tests."""

    url: str

    def fetch(self) -> dict:
        """Return BALKAN-2's newest OMM element set; raises CelesTrakUnavailable."""
        ...


class CelesTrak:
    """CelesTrak's GP API, asked for one catalogue number in OMM JSON and nothing else."""

    url = CELESTRAK_URL

    def __init__(self, *, timeout_s: float = 10) -> None:
        """Give up on a request after `timeout_s` seconds."""
        self._timeout_s = timeout_s

    def fetch(self) -> dict:
        """Make exactly one request; never retries, because the caller owns the rate limit."""
        try:
            response = httpx2.get(self.url, timeout=self._timeout_s)
        except httpx2.HTTPError as error:
            raise CelesTrakUnavailable(f"No answer from CelesTrak: {error}") from error
        if response.status_code != 200:
            raise CelesTrakUnavailable(f"HTTP {response.status_code} {response.reason_phrase}")
        try:
            body = response.json()
        except ValueError as error:
            # CelesTrak answers "No GP data found" as plain text, not JSON.
            raise CelesTrakUnavailable(f"Not an element set: {response.text[:200]}") from error
        return validated_element_set(body)


def validated_element_set(body: object) -> dict:
    """Return the one BALKAN-2 element set in a GP response, or raise CelesTrakUnavailable."""
    if not (isinstance(body, list) and len(body) == 1 and isinstance(body[0], dict)):
        raise CelesTrakUnavailable("Expected exactly one element set in the response")
    element_set = body[0]
    if element_set.get("NORAD_CAT_ID") != BALKAN_2_CATALOGUE_NUMBER:
        raise CelesTrakUnavailable(
            f"Expected catalogue number {BALKAN_2_CATALOGUE_NUMBER}, "
            f"got {element_set.get('NORAD_CAT_ID')}"
        )
    try:
        datetime.fromisoformat(element_set["EPOCH"])
        Orbit(element_set)
    except (KeyError, ValueError, TypeError) as error:
        raise CelesTrakUnavailable(f"Malformed element set: {error!r}") from error
    return element_set
