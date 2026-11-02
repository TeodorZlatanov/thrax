"""CatSat's element set from CelesTrak's GP API, kept with each stretch for its orbit."""

from datetime import datetime

import httpx2

from thrax.astro.propagation import Orbit
from thrax.replay.satnogs import CATSAT_NORAD_ID

CELESTRAK_URL = "https://celestrak.org/NORAD/elements/gp.php"


class CelesTrakUnavailable(Exception):
    """CelesTrak didn't give CatSat's element set; the message says why."""


class CatSatElementSets:
    """Asks CelesTrak for CatSat's newest element set, as OMM: once per fetch, or once on asking."""

    def __init__(
        self,
        url: str = CELESTRAK_URL,
        *,
        timeout_s: float = 30.0,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        """Ask CelesTrak at `url`; tests hand in a `transport` that answers."""
        self._url = url
        self._timeout_s = timeout_s
        self._transport = transport

    def newest(self) -> dict:
        """Return CatSat's newest element set; raises CelesTrakUnavailable."""
        try:
            with httpx2.Client(transport=self._transport, timeout=self._timeout_s) as client:
                response = client.get(
                    self._url, params={"CATNR": str(CATSAT_NORAD_ID), "FORMAT": "JSON"}
                )
            body = response.json() if response.status_code == 200 else None
        except (httpx2.HTTPError, ValueError) as error:
            raise CelesTrakUnavailable(f"No element set from CelesTrak ({error})") from error
        if not (isinstance(body, list) and len(body) == 1 and isinstance(body[0], dict)):
            raise CelesTrakUnavailable("CelesTrak gave no element set for CatSat")
        element_set = body[0]
        if element_set.get("NORAD_CAT_ID") != CATSAT_NORAD_ID:
            raise CelesTrakUnavailable("CelesTrak's element set isn't CatSat's")
        try:
            datetime.fromisoformat(element_set["EPOCH"])
            Orbit(element_set)
        except (KeyError, ValueError, TypeError) as error:
            raise CelesTrakUnavailable(f"CatSat's element set can't be read ({error!r})") from error
        return element_set
