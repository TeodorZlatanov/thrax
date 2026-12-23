"""The rules (F79): which role may do what, at every address a browser can ask for.

This is the one table of access in Thrax. Whatever it doesn't list as a change is refused, so an
endpoint added to a service stays closed until it is given a role here.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import unquote

READING = frozenset({"GET", "HEAD", "OPTIONS"})


class Role(StrEnum):
    """What someone acts as. Everyone signed in is at least a Viewer."""

    VIEWER = "viewer"
    OPERATOR = "operator"
    INSTRUCTOR = "instructor"


@dataclass(frozen=True)
class Refusal:
    """Why a request isn't let through; `needs` is the role that could make it, if one could."""

    problem: str
    needs: Role | None = None


@dataclass(frozen=True)
class Rule:
    """One action, or one restricted read; each `{}` in `address` is one part of a path."""

    role: Role
    method: str
    address: str

    def matches(self, method: str, address: str) -> bool:
        """Whether a request for `address` is this one."""
        pattern = re.escape(self.address).replace(re.escape("{}"), "[^/]+")
        return method == self.method and re.fullmatch(pattern, address) is not None


def _rules(role: Role, *actions: str) -> tuple[Rule, ...]:
    return tuple(Rule(role, *action.split(maxsplit=1)) for action in actions)


CHANGES = (
    *_rules(
        Role.OPERATOR,
        # Commands and alarms, which ops passes on to Yamcs.
        "POST /api/ops/commands",
        "POST /api/ops/commands/{}/release",
        "DELETE /api/ops/commands/{}",
        "POST /api/ops/alarms/acknowledge",
        "POST /api/ops/alarms/shelve",
        "POST /api/ops/alarms/unshelve",
        # The records of a shift.
        "POST /api/ops/logbook/notes",
        "POST /api/ops/procedures/{}/runs",
        "POST /api/ops/runs/{}/steps/{}/sign-off",
        "PUT /api/ops/runs/{}/steps/{}/command",
        "POST /api/ops/runs/{}/steps/{}/skip",
        "POST /api/ops/runs/{}/abort",
        "POST /api/ops/anomalies",
        "PATCH /api/ops/anomalies/{}",
        "POST /api/ops/anomalies/{}/state",
        "POST /api/ops/anomalies/{}/views",
        "POST /api/ops/anomalies/{}/links",
        "POST /api/ops/handovers",
        "POST /api/ops/handovers/{}/read",
        # Imaging Plans, the Pass plan, Station choices and the Fleet.
        "POST /api/ops/imaging-plans/draft/captures",
        "DELETE /api/ops/imaging-plans/draft/captures/{}",
        "PUT /api/ops/imaging-plans/draft",
        "POST /api/ops/imaging-plans/draft/uplinked",
        "PUT /api/ops/pass-plan/change",
        "POST /api/ops/pass-plan/approve",
        "POST /api/stations/conflicts/{}/choice",
        "POST /api/fd/fleet",
        "POST /api/fd/fleet/{}/retire",
        "PUT /api/fd/fleet/{}/automatic-passes",
        "PUT /api/fd/fleet/{}/priority",
        # Replay, and what the Operator says of a Scenario run once it is over.
        "POST /api/replay/fetch",
        "DELETE /api/replay/stretches/{}",
        "POST /api/replay/stretches/{}/element-set",
        "POST /api/replay/stretches/{}/open",
        "POST /api/replay/esa/weeks/{}/open",
        "PATCH /api/replay/playhead",
        "POST /api/ops/replay-weeks/{}/reveal",
        "POST /api/ops/replay-weeks/{}/marks",
        "PUT /api/ops/replay-weeks/{}/marks/{}",
        "DELETE /api/ops/replay-weeks/{}/marks/{}",
        "POST /api/ops/debriefs/{}/sign",
    ),
    *_rules(
        Role.INSTRUCTOR,
        "POST /api/ops/scenario-runs",
        "PUT /api/ops/scenario-runs/active/clock",
        "POST /api/ops/scenario-runs/active/faults",
        "POST /api/ops/scenario-runs/active/faults/{}/clear",
        "POST /api/ops/scenario-runs/active/reveal",
        "POST /api/ops/scenario-runs/active/end",
    ),
)
"""Every change a browser may ask for, by the role that may."""

RESTRICTED_READS = _rules(
    Role.INSTRUCTOR,
    "GET /api/ops/scenarios",
    "GET /api/ops/scenario-runs/live-start",
    "GET /api/ops/scenario-runs/active/faults",
)
"""What the Instructor screen alone may read. Everything else, anyone signed in may."""

SERVICES = (
    "/api/ops",
    "/api/fd",
    "/api/sim",
    "/api/stations",
    "/api/replay",
    "/api/scenario/sim",
    "/api/scenario/fd",
    "/api/scenario/stations",
)

_YAMCS_READS_BY_POST = (
    re.compile(r"/yamcs/api/archive/[a-z0-9-]+/(packets|events):list"),
    re.compile(
        r"/yamcs/api/archive/[a-z0-9-]+"
        r":stream(Packet|Parameter|Command|Event|Completeness)Index"
    ),
)
"""What Yamcs's web interface asks for by POST and yet only reads: its Packets, Events and Archive
pages."""

_NO_SUCH_ADDRESS = Refusal("Thrax has no such address.")
_NOBODY = Refusal("Nobody can do this from a browser.")


def _odd_part(part: str) -> bool:
    """Whether a part of a path could be read as another path by whatever stands behind."""
    return part in (".", "..") or any(each in "/\\%" or ord(each) < 32 for each in part)


def _service_address(path: str) -> str | None:
    """Return `path` as the rules write it; None if it isn't plainly one of a service's.

    The proxy and the services read `//`, `..`, `%2F` and capitals each in their own way. Thrax's
    own pages never use them, so one that does is refused, not guessed at.
    """
    parts = [unquote(part) for part in path.removesuffix("/").split("/")[1:]]
    if any(part == "" or _odd_part(part) for part in parts):
        return None
    address = "/" + "/".join(parts)
    known = any(address.startswith(f"{service}/") for service in SERVICES)
    return address if known else None


def refusal(role: Role, method: str, uri: str) -> Refusal | None:
    """Say why someone acting as `role` can't have `uri`; None lets the request through."""
    path = uri.partition("?")[0]
    if path == "/yamcs" or path.startswith("/yamcs/"):
        if any(part in (".", "..") for part in re.split(r"[/\\]", unquote(path))):
            return _NO_SUCH_ADDRESS
        reads = method in READING or (
            method == "POST" and any(each.fullmatch(path) for each in _YAMCS_READS_BY_POST)
        )
        return None if reads else _NOBODY
    address = _service_address(path)
    if address is None:
        return _NO_SUCH_ADDRESS
    # A HEAD tells what a GET would answer, so it follows the same rule.
    asked = "GET" if method in READING else method
    rule = next(
        (each for each in (*CHANGES, *RESTRICTED_READS) if each.matches(asked, address)), None
    )
    if rule is None:
        return None if method in READING else _NOBODY
    if rule.role is role:
        return None
    return Refusal(f"Only an {rule.role.capitalize()} can do this.", rule.role)
