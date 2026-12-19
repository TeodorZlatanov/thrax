"""Each added spacecraft's Yamcs instance, made from the template in `instance-templates/`."""

import logging
from typing import Protocol

import httpx2

from thrax.fleet.registry import FleetSpacecraft
from thrax.spacecraft_model.figures import ModelName

TEMPLATE = "spacecraft"

SPACECRAFT_DATABASES: dict[ModelName, str] = {
    "3U": "mdb/balkan2.xml",
    "6U": "mdb/balkan2.xml",
    "8U": "mdb/sixteen-u.xml",
    "16U": "mdb/sixteen-u.xml",
}
"""The XTCE file each spacecraft model is decoded and commanded by, with its folder: Yamcs's
template fills in whole values only. The two files differ in the bus load's limits: 20 and 25 W
suit a 3U and a 6U, 40 and 50 W an 8U and a 16U."""

logger = logging.getLogger(__name__)


class InstanceUnavailable(Exception):
    """Yamcs didn't make, start or stop the instance; the message says why."""


class SpacecraftInstances(Protocol):
    """Yamcs as the fleet needs it, or a fake in tests."""

    def keep_running(self, spacecraft: FleetSpacecraft) -> bool:
        """Make the spacecraft's instance, or start it; return whether it runs already."""
        ...

    def keep_stopped(self, spacecraft: FleetSpacecraft) -> None:
        """Stop a retired spacecraft's instance; its archive is kept."""
        ...


class YamcsInstances:
    """Makes, starts and stops instances over Yamcs's HTTP API.

    Every call looks at what is there first, so one that failed halfway is finished by the next.
    """

    def __init__(self, base_url: str, *, timeout_s: float = 30.0) -> None:
        """Keep the instances of the Yamcs at `base_url`, such as `http://yamcs:8090/yamcs`."""
        self._instances = f"{base_url.rstrip('/')}/api/instances"
        self._timeout_s = timeout_s

    def keep_running(self, spacecraft: FleetSpacecraft) -> bool:
        """Make the spacecraft's instance, or start it; return whether it runs already."""
        match self._state(spacecraft.yamcs_instance):
            case None:
                self._post("", definition(spacecraft))
                logger.info("Made Yamcs's %s", spacecraft.yamcs_instance)
            case "RUNNING":
                return True
            case "STARTING" | "INITIALIZING" | "INITIALIZED":
                pass
            case "OFFLINE":
                self._post(f"/{spacecraft.yamcs_instance}:start")
            case _:
                # A failed one keeps the definition it was made with, which may be what is wrong.
                self._post(
                    f"/{spacecraft.yamcs_instance}:reconfigure",
                    {"templateArgs": definition(spacecraft)["templateArgs"]},
                )
                self._post(f"/{spacecraft.yamcs_instance}:restart")
        return False

    def keep_stopped(self, spacecraft: FleetSpacecraft) -> None:
        """Stop a retired spacecraft's instance; its archive is kept."""
        if self._state(spacecraft.yamcs_instance) == "RUNNING":
            self._post(f"/{spacecraft.yamcs_instance}:stop")

    def _state(self, instance: str) -> str | None:
        try:
            response = httpx2.get(f"{self._instances}/{instance}", timeout=self._timeout_s)
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()["state"]
        except (httpx2.HTTPError, ValueError, KeyError) as error:
            raise InstanceUnavailable(f"Yamcs can't be read ({error})") from error

    def _post(self, path: str, body: dict | None = None) -> None:
        try:
            httpx2.post(
                f"{self._instances}{path}", json=body, timeout=self._timeout_s
            ).raise_for_status()
        except httpx2.HTTPError as error:
            raise InstanceUnavailable(f"Yamcs refused {path or 'a new instance'}: {error}") from (
                error
            )


def definition(spacecraft: FleetSpacecraft) -> dict:
    """What Yamcs fills the template in with; it takes every argument as text."""
    return {
        "name": spacecraft.yamcs_instance,
        "template": TEMPLATE,
        "templateArgs": {
            "yamcsFrames": str(spacecraft.ports.yamcs_frames),
            "yamcsSband": str(spacecraft.ports.yamcs_sband),
            "stationsCommands": str(spacecraft.ports.stations_commands),
            "spacecraftId": str(spacecraft.spacecraft_id),
            "bucket": f"payload-{spacecraft.slot}",
            "spacecraftDatabase": SPACECRAFT_DATABASES[spacecraft.model],
        },
    }
