"""Imaging Plans (D28): captures of Imaging Opportunities, turned into Onboard Schedule Commands.

A mission has one Draft. Its Commands and its problems are worked out each time it is read, from
the Payload Store, the Onboard Schedule and Flight Dynamics' windows as they are then. `ops` sends
no Commands: the browser sends them and hands back their ids, and the plan becomes uplinked.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Literal

from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.ops.flight_dynamics_client import AreaOfInterest, ImagingOpportunity
from thrax.ops.images import Images
from thrax.ops.logbook import LIVE
from thrax.spacecraft_model.figures import (
    MODEL_FILES,
    ImagerModel,
    ModelName,
    load_spacecraft_model,
)

type Bands = Literal["PAN", "ALL"]
type EndingMode = Literal["NADIR", "SUN"]
type Outcome = Literal["waiting", "captured", "missed"]

SLEW_BEFORE = timedelta(minutes=5)
"""ADCS_TARGET goes this long before its capture: the ADCS settles a slew within 5 minutes."""
SCENE = timedelta(seconds=3)
"""How long a capture takes, as the imager's scene does."""
ENDING_AFTER = timedelta(seconds=60)
"""The plan's last ADCS_MODE comes this long after its last capture."""
LEAD_TIME = timedelta(minutes=2)
"""A plan's first Command must be at least this far off, to reach the spacecraft in time."""
SCHEDULE_CAPACITY = 16
"""Entries the Onboard Schedule holds."""
MATCHED_WITHIN = timedelta(seconds=10)
"""A capture report this close to a capture's time is its Image: the onboard clock drifts less."""
MISSED_AFTER = timedelta(hours=12)
"""A capture with no report this long after its time is missed: held reports come down sooner."""

_IMAGERS: dict[ModelName, ImagerModel] = {
    model: load_spacecraft_model(model).imager for model in MODEL_FILES
}


def store_bytes(model: ModelName) -> int:
    """The size of the Payload Store a spacecraft model carries."""
    return int(_IMAGERS[model].payload_store_gb.value) * 1_000_000_000


def image_bytes(bands: Bands, model: ModelName = "6U") -> int:
    """The size of an Image of `bands` from `model`'s imager: one band, or all of them."""
    imager = _IMAGERS[model]
    band_bytes = int(imager.image_mb_per_band.value) * 1_000_000
    return band_bytes * (1 if bands == "PAN" else int(imager.bands.value))


class PlannedCapture(BaseModel):
    """One capture: the Area of Interest, its window, when it is taken, and how it went."""

    id: int
    area_id: str
    area_name: str
    latitude_deg: float
    longitude_deg: float
    opportunity_id: str
    """The Imaging Opportunity it captures, by Flight Dynamics' id."""
    opportunity_start: datetime
    opportunity_end: datetime
    capture_at: datetime
    bands: Bands
    command_ids: list[str]
    outcome: Outcome
    image_number: int | None
    """The Image its capture report brought; None until one does."""

    @property
    def slew_from(self) -> datetime:
        """When its ADCS_TARGET runs."""
        return self.capture_at - SLEW_BEFORE


class PlanCommand(BaseModel):
    """One Command the plan puts in the Onboard Schedule, with its arguments as Yamcs takes them."""

    name: Literal["ADCS_TARGET", "IMG_CAPTURE", "ADCS_MODE"]
    args: dict[str, str]
    run_at: datetime
    capture_id: int | None
    """The capture it belongs to; None for the plan's last ADCS_MODE."""


class PlanProblem(BaseModel):
    """Why the plan can't be uplinked, in words, and the captures it is about."""

    text: str
    capture_ids: list[int]


class CaptureView(PlannedCapture):
    """A capture as S15 shows it, with its size and slew."""

    size_bytes: int
    slew_at: datetime


class ImagingPlan(BaseModel):
    """A plan, its captures in time order, and its state."""

    id: int
    state: Literal["draft", "uplinked"]
    ending_adcs_mode: EndingMode
    created_at: datetime
    uplinked_at: datetime | None
    captures: list[CaptureView]


class DraftPlan(ImagingPlan):
    """The Draft, with the Commands it would send and why it can't be sent yet."""

    total_bytes: int
    free_bytes: int | None
    """The Payload Store's free space from the newest Housekeeping; None before any."""
    commands: list[PlanCommand]
    problems: list[PlanProblem]


class ImagingPlans(BaseModel):
    """S15's Imaging Plan card: the Draft, then the uplinked plans, newest first."""

    draft: DraftPlan
    uplinked: list[ImagingPlan]


def plan_commands(captures: list[PlannedCapture], ending: EndingMode) -> list[PlanCommand]:
    """Return the plan's Commands in time order: TARGET and the capture for each, then the end."""
    commands: list[PlanCommand] = []
    for capture in sorted(captures, key=lambda each: each.capture_at):
        commands.append(
            PlanCommand(
                name="ADCS_TARGET",
                args={
                    "latitude": f"{capture.latitude_deg:.6f}",
                    "longitude": f"{capture.longitude_deg:.6f}",
                },
                run_at=capture.slew_from,
                capture_id=capture.id,
            )
        )
        commands.append(
            PlanCommand(
                name="IMG_CAPTURE",
                args={"bands": capture.bands},
                run_at=capture.capture_at,
                capture_id=capture.id,
            )
        )
    if captures:
        last = max(capture.capture_at for capture in captures)
        commands.append(
            PlanCommand(
                name="ADCS_MODE",
                args={"mode": ending},
                run_at=last + ENDING_AFTER,
                capture_id=None,
            )
        )
    return commands


def plan_problems(
    captures: list[PlannedCapture],
    *,
    now: datetime,
    opportunities: list[ImagingOpportunity] | None,
    free_bytes: int | None,
    schedule_entries: int | None,
    model: ModelName = "6U",
) -> list[PlanProblem]:
    """Return every reason the plan can't fly, soonest capture first; empty when it can.

    `schedule_entries` is how many the Onboard Schedule held when it last said; None counts none.
    """
    ordered = sorted(captures, key=lambda each: each.capture_at)
    problems: list[PlanProblem] = []
    if ordered and ordered[0].slew_from < now + LEAD_TIME:
        problems.append(
            PlanProblem(
                text=f"The first Command, at {_time(ordered[0].slew_from)}, is less than 2 "
                "minutes away. Remove that capture.",
                capture_ids=[ordered[0].id],
            )
        )
    for first, second in pairwise(ordered):
        if second.slew_from < first.capture_at + SCENE:
            problems.append(
                PlanProblem(
                    text=f"{first.area_name} at {_time(first.capture_at)} and "
                    f"{second.area_name} at {_time(second.capture_at)} overlap: the second "
                    "slew starts before the first scene ends.",
                    capture_ids=[first.id, second.id],
                )
            )
    if opportunities is None:
        if ordered:
            problems.append(
                PlanProblem(
                    text="Flight Dynamics isn't answering, so the windows can't be checked.",
                    capture_ids=[],
                )
            )
    else:
        for capture in ordered:
            if not any(
                each.area_id == capture.area_id and each.start <= capture.capture_at <= each.end
                for each in opportunities
            ):
                problems.append(
                    PlanProblem(
                        text=f"{capture.area_name} at {_time(capture.capture_at)} is outside "
                        "its Imaging Opportunity now. Remove it and add the new one.",
                        capture_ids=[capture.id],
                    )
                )
    total = sum(image_bytes(capture.bands, model) for capture in ordered)
    if free_bytes is not None and total > free_bytes:
        problems.append(
            PlanProblem(
                text=f"The plan's Images need {_size(total)}, and the Payload Store has "
                f"{_size(free_bytes)} free.",
                capture_ids=[],
            )
        )
    needed = 2 * len(ordered) + 1 if ordered else 0
    free_entries = SCHEDULE_CAPACITY - (schedule_entries or 0)
    if needed > free_entries:
        problems.append(
            PlanProblem(
                text=f"The plan needs {needed} Onboard Schedule entries, and {free_entries} are "
                "free.",
                capture_ids=[],
            )
        )
    return problems


def _time(utc: datetime) -> str:
    return f"{utc:%H:%M:%S}"


def _size(octets: int) -> str:
    return f"{octets / 1e9:.1f} GB" if octets >= 1_000_000_000 else f"{octets // 1_000_000} MB"


def capture_view(capture: PlannedCapture, model: ModelName = "6U") -> CaptureView:
    """`capture` with its size and slew, as S15 shows it."""
    return CaptureView(
        **capture.model_dump(),
        size_bytes=image_bytes(capture.bands, model),
        slew_at=capture.slew_from,
    )


_CAPTURE_COLUMNS = (
    "id, area_id, area_name, latitude_deg, longitude_deg, opportunity_id, opportunity_start,"
    " opportunity_end,"
    " capture_at, bands, command_ids, outcome, image_number"
)


class ImagingPlanStore:
    """One mission's Imaging Plans in PostgreSQL."""

    def __init__(self, pool: ConnectionPool, mission: str = LIVE, model: ModelName = "6U") -> None:
        """Keep `mission`'s plans, flown by a `model`, in the database behind `pool`."""
        self._pool = pool
        self.mission = mission
        self._model: ModelName = model

    def draft_id(self, now: datetime) -> int:
        """Return the Draft's id, starting an empty one at `now` if there is none."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT id FROM imaging_plan WHERE mission = %s AND state = 'draft'",
                (self.mission,),
            ).fetchone()
            if row is not None:
                return row[0]
            created = connection.execute(
                "INSERT INTO imaging_plan (mission, state, ending_adcs_mode, created_at) "
                "VALUES (%s, 'draft', 'NADIR', %s) RETURNING id",
                (self.mission, now),
            ).fetchone()
        assert created is not None
        return created[0]

    def add_capture(
        self,
        now: datetime,
        area: AreaOfInterest,
        opportunity: ImagingOpportunity,
        bands: Bands,
    ) -> PlannedCapture:
        """Add a capture of `opportunity` at its best moment to the Draft."""
        plan = self.draft_id(now)
        with self._pool.connection() as connection:
            row = connection.execute(
                "INSERT INTO imaging_capture (plan_id, area_id, area_name, latitude_deg,"
                " longitude_deg, opportunity_id, opportunity_start, opportunity_end, capture_at,"
                " bands) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                f"RETURNING {_CAPTURE_COLUMNS}",
                (
                    plan,
                    area.id,
                    area.name,
                    area.latitude_deg,
                    area.longitude_deg,
                    opportunity.id,
                    opportunity.start,
                    opportunity.end,
                    opportunity.best_at,
                    bands,
                ),
            ).fetchone()
        assert row is not None
        return _capture(row)

    def remove_capture(self, now: datetime, capture_id: int) -> bool:
        """Take a capture out of the Draft; False when the Draft has no such capture."""
        plan = self.draft_id(now)
        with self._pool.connection() as connection:
            removed = connection.execute(
                "DELETE FROM imaging_capture WHERE id = %s AND plan_id = %s", (capture_id, plan)
            )
        return removed.rowcount == 1

    def set_ending(self, now: datetime, mode: EndingMode) -> None:
        """Set the ADCS mode the Draft ends in."""
        plan = self.draft_id(now)
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE imaging_plan SET ending_adcs_mode = %s WHERE id = %s", (mode, plan)
            )

    def uplink(self, now: datetime, commands: list[PlanCommand], command_ids: list[str]) -> None:
        """Record the Draft's Commands as sent, by id in `commands`' order; a new Draft follows."""
        plan = self.draft_id(now)
        by_capture: dict[int, list[str]] = {}
        for command, command_id in zip(commands, command_ids, strict=True):
            if command.capture_id is not None:
                by_capture.setdefault(command.capture_id, []).append(command_id)
        with self._pool.connection() as connection, connection.transaction():
            for capture_id, ids in by_capture.items():
                connection.execute(
                    "UPDATE imaging_capture SET command_ids = %s WHERE id = %s AND plan_id = %s",
                    (ids, capture_id, plan),
                )
            connection.execute(
                "UPDATE imaging_plan SET state = 'uplinked', uplinked_at = %s, command_ids = %s"
                " WHERE id = %s",
                (now, command_ids, plan),
            )

    def plans(self, now: datetime) -> tuple[ImagingPlan, list[ImagingPlan]]:
        """Return the Draft, and the uplinked plans newest first."""
        draft = self.draft_id(now)
        with self._pool.connection() as connection:
            plans = connection.execute(
                "SELECT id, state, ending_adcs_mode, created_at, uplinked_at FROM imaging_plan "
                "WHERE mission = %s ORDER BY uplinked_at DESC NULLS FIRST, id DESC",
                (self.mission,),
            ).fetchall()
            captures = connection.execute(
                f"SELECT plan_id, {_CAPTURE_COLUMNS} FROM imaging_capture "
                "WHERE plan_id IN (SELECT id FROM imaging_plan WHERE mission = %s) "
                "ORDER BY capture_at, id",
                (self.mission,),
            ).fetchall()
        by_plan: dict[int, list[CaptureView]] = {}
        for plan_id, *row in captures:
            by_plan.setdefault(plan_id, []).append(capture_view(_capture(tuple(row)), self._model))
        found = [
            ImagingPlan(
                id=plan_id,
                state=state,
                ending_adcs_mode=ending,
                created_at=created,
                uplinked_at=uplinked,
                captures=by_plan.get(plan_id, []),
            )
            for plan_id, state, ending, created, uplinked in plans
        ]
        [draft_plan] = [plan for plan in found if plan.id == draft]
        return draft_plan, [plan for plan in found if plan.state == "uplinked"]

    def waiting(self) -> list[PlannedCapture]:
        """Return the uplinked captures that are still waiting for their capture report."""
        with self._pool.connection() as connection:
            rows = connection.execute(
                f"SELECT {_CAPTURE_COLUMNS} FROM imaging_capture WHERE outcome = 'waiting' "
                "AND plan_id IN (SELECT id FROM imaging_plan WHERE mission = %s "
                "AND state = 'uplinked') ORDER BY capture_at",
                (self.mission,),
            ).fetchall()
        return [_capture(row) for row in rows]

    def settle(self, capture_id: int, outcome: Outcome, image_number: int | None = None) -> None:
        """Mark a waiting capture captured, with its Image, or missed."""
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE imaging_capture SET outcome = %s, image_number = %s "
                "WHERE id = %s AND outcome = 'waiting'",
                (outcome, image_number, capture_id),
            )


def _capture(row: tuple) -> PlannedCapture:
    fields = list(PlannedCapture.model_fields)
    return PlannedCapture(**dict(zip(fields, row, strict=True)))


class CaptureWatcher:
    """Settles each uplinked capture: captured by its capture report's Image, or missed."""

    def __init__(
        self, plans: ImagingPlanStore, images: Images, now: Callable[[], datetime]
    ) -> None:
        """Watch `plans`' waiting captures against `images`, on the mission's clock `now`."""
        self._plans = plans
        self._images = images
        self._now = now

    def check(self) -> None:
        """Mark each waiting capture whose Image has come, or whose time is long past."""
        waiting = self._plans.waiting()
        if not waiting:
            return
        reported = [image for image in self._images.all() if image.adcs_mode is not None]
        now = self._now()
        for capture in waiting:
            image = next(
                (
                    each
                    for each in reported
                    if abs(each.captured_at - capture.capture_at) <= MATCHED_WITHIN
                ),
                None,
            )
            if image is not None:
                self._plans.settle(capture.id, "captured", image.number)
            elif now - capture.capture_at > MISSED_AFTER:
                self._plans.settle(capture.id, "missed")
