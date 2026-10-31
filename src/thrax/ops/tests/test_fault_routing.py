"""Faults go by kind: station outages to the emulator, every other kind to the Simulator."""

from datetime import UTC, datetime
from typing import cast

from thrax.ops.scenario_services import (
    ScenarioGround,
    ScenarioServiceSet,
    ScenarioSimulator,
    ScenarioYamcs,
)

ONSET = datetime(2026, 10, 30, 1, tzinfo=UTC)


class Recorder:
    """Stands in for a service and its Instructor channel, keeping each call."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def __getattr__(self, name: str):
        def record(*args: object) -> datetime:
            self.calls.append((name, *args))
            return ONSET

        return record


def test_outages_go_to_the_emulator_and_the_rest_to_the_simulator():
    simulator, ground = Recorder(), Recorder()
    services = ScenarioServiceSet(
        simulator=cast(ScenarioSimulator, simulator),
        ground=cast(ScenarioGround, ground),
        yamcs=cast(ScenarioYamcs, Recorder()),
    )
    outage = {"kind": "station_outage", "station": "dubbo", "hours": 6}
    stuck = {"kind": "heater_stuck", "state": "OFF"}

    services.schedule_faults(
        [{"id": 1, "fault": outage, "onset": "x"}, {"id": 2, "fault": stuck, "onset": "y"}]
    )
    services.inject_fault(3, outage)
    services.inject_fault(4, stuck)
    services.clear_fault(3, outage)
    services.clear_fault(4, stuck)

    assert ground.calls == [
        ("schedule_outages", [{"id": 1, "fault": outage, "onset": "x"}]),
        ("inject_outage", 3, outage),
        ("clear_outage", 3),
    ]
    assert simulator.calls == [
        ("schedule_faults", [{"id": 2, "fault": stuck, "onset": "y"}]),
        ("inject_fault", 4, stuck),
        ("clear_fault", 4),
    ]
