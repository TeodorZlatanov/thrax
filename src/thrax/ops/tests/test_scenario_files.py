"""Scenario files: read at start, checked against the spacecraft database, listed if broken."""

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import SCENARIOS_DIRECTORY, SPACECRAFT_DATABASE, create_app
from thrax.ops.fault_kinds import FAULT_KINDS
from thrax.ops.mdb import read_mdb_names
from thrax.ops.scenarios import load_scenarios
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeYamcs, NoStations

NAMES = read_mdb_names(SPACECRAFT_DATABASE)

VALID = """\
id: quiet-day
title: Quiet day
version: 1
purpose: Fly a normal day of Passes at speed, with no Fault.
start:
  epoch: 2026-10-29T23:40:00Z
  element_set: balkan-2.json
  state_of_charge_pct: 90
  mode: NOMINAL
  adcs_mode: NADIR
  heater: AUTO
length_hours: 24
faults: []
"""

ELEMENT_SET = {
    "element_set": {"OBJECT_NAME": "BALKAN-2", "EPOCH": "2026-10-29T17:37:24.430656"},
    "fetched_at": "2026-10-30T08:00:00+00:00",
    "source_url": "https://celestrak.org/NORAD/elements/gp.php?CATNR=69024&FORMAT=JSON",
}


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    (tmp_path / "element-sets").mkdir()
    (tmp_path / "element-sets" / "balkan-2.json").write_text(json.dumps(ELEMENT_SET))
    return tmp_path


def write(directory: Path, text: str, name: str = "quiet-day") -> None:
    (directory / f"{name}.yaml").write_text(text, encoding="utf-8")


def test_a_valid_file_gives_its_start_with_the_recorded_element_set(directory):
    write(directory, VALID)

    [scenario] = load_scenarios(directory, NAMES)

    assert scenario.problem is None
    assert (scenario.id, scenario.title, scenario.version, scenario.length_hours) == (
        "quiet-day",
        "Quiet day",
        1,
        24,
    )
    assert scenario.faults == []
    start = scenario.start
    assert start is not None
    assert start.epoch == datetime(2026, 10, 29, 23, 40, tzinfo=UTC)
    assert start.element_set == ELEMENT_SET["element_set"]
    assert (start.state_of_charge_pct, start.mode, start.adcs_mode, start.heater) == (
        90,
        "NOMINAL",
        "NADIR",
        "AUTO",
    )


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (("mode: NOMINAL", "mode: SLEEP"), "start mode: SLEEP isn't one of NOMINAL, SAFE"),
        (("adcs_mode: NADIR", "adcs_mode: SPIN"), "start adcs_mode: SPIN isn't one of"),
        (("heater: AUTO", "heater: ON_FULL"), "start heater: ON_FULL isn't one of AUTO, OFF"),
        (("state_of_charge_pct: 90", "state_of_charge_pct: 120"), "start state_of_charge_pct:"),
        (("balkan-2.json", "missing.json"), "start element_set: there is no element-sets/"),
        (("epoch: 2026-10-29T23:40:00Z", "epoch: 2026-10-29T23:40:00"), "start epoch:"),
        (("length_hours: 24\n", ""), "length_hours is missing"),
        (("version: 1", "version: one"), "version:"),
        (("id: quiet-day", "id: quiet-night"), "its id is quiet-night"),
        (("faults: []", "faults: []\nscore: 10"), "score isn't a field a Scenario has"),
    ],
)
def test_a_file_that_cant_be_run_is_listed_with_its_first_problem(directory, change, problem):
    write(directory, VALID.replace(*change))

    [scenario] = load_scenarios(directory, NAMES)

    assert scenario.start is None
    assert scenario.problem is not None
    assert scenario.problem.startswith(problem)
    assert scenario.title in ("Quiet day", "quiet-day")


STUCK = """\
faults:
  - kind: heater_stuck
    state: "OFF"
    window: [1, 6]
    recovered_when: { parameter: BAT_T, min: 0 }
  - one_of:
      - { kind: battery_cell_degraded, recovered_when: { parameter: BAT_SOC, min: 40 } }
      - kind: array_string_lost
        output_lost: 0.5
        recovered_when: { parameter: BAT_SOC, min: 40 }
    window: [0, 6]
"""


def with_faults(text: str) -> str:
    return VALID.replace("faults: []\n", text)


def test_faults_are_read_with_their_defaults_and_described_without_their_draws(directory):
    write(directory, with_faults(STUCK))

    [scenario] = load_scenarios(directory, NAMES)

    assert scenario.problem is None
    assert scenario.faults == [
        "heater stuck OFF, at a random time in hours 1 to 6",
        "one Fault of 2, at a random time in hours 0 to 6",
    ]
    stuck, choice = scenario.fault_entries
    assert stuck.choices[0].fault == {"kind": "heater_stuck", "state": "OFF"}
    assert stuck.choices[0].recovered_when.parameter == "BAT_T"
    assert (stuck.from_hours, stuck.to_hours) == (1, 6)
    assert [each.fault for each in choice.choices] == [
        {"kind": "battery_cell_degraded", "capacity_lost": 0.25},
        {"kind": "array_string_lost", "output_lost": 0.5},
    ]


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (("kind: heater_stuck", "kind: wheel_stuck"), "fault 1: wheel_stuck isn't a Fault"),
        (("kind: heater_stuck", "kind: heater_melted"), "fault 1: heater_melted isn't a Fault"),
        (('state: "OFF"', "state: OFF"), "fault 1: put state's value in quotes"),
        (('state: "OFF"', 'state: "WARM"'), "fault 1 state:"),
        (("output_lost: 0.5", "output_lost: 1.5"), "fault 2 choice 2 output_lost:"),
        (
            ("    recovered_when: { parameter: BAT_T, min: 0 }\n", ""),
            "fault 1 has no recovered-when",
        ),
        (("parameter: BAT_T, min: 0", "parameter: BAT_X, min: 0"), "fault 1 recovered_when: BAT_X"),
        (("window: [1, 6]", "window: [6, 1]"), "fault 1: its window must run forwards"),
        (("window: [1, 6]", "window: [1, 30]"), "fault 1: its window must run forwards"),
        (("    window: [1, 6]\n", ""), "fault 1 has no window"),
    ],
)
def test_a_fault_that_cant_be_run_is_the_files_first_problem(directory, change, problem):
    write(directory, with_faults(STUCK.replace(*change)))

    [scenario] = load_scenarios(directory, NAMES)

    assert scenario.problem is not None
    assert scenario.problem.startswith(problem)


def test_an_element_set_file_that_isnt_one_is_a_problem(directory):
    (directory / "element-sets" / "balkan-2.json").write_text('{"fetched_at": "today"}')
    write(directory, VALID)

    [scenario] = load_scenarios(directory, NAMES)

    assert scenario.problem == "start element_set: balkan-2.json isn't an element set"


def test_unreadable_yaml_names_its_line(directory):
    write(directory, "id: quiet-day\ntitle: [Quiet day\n")

    [scenario] = load_scenarios(directory, NAMES)

    assert scenario.problem is not None
    assert scenario.problem.startswith("the YAML can't be read at line")


def test_the_shipped_scenarios_can_all_be_run(tmp_path):
    shutil.copytree(SCENARIOS_DIRECTORY, tmp_path, dirs_exist_ok=True)

    scenarios = load_scenarios(tmp_path, NAMES)

    assert [(scenario.id, scenario.problem) for scenario in scenarios] == [
        ("anything-can-happen", None),
        ("cold-night", None),
        ("power-crunch", None),
        ("quiet-day", None),
        ("silent-pass", None),
        ("wheel-trouble", None),
    ]


def test_s13_lists_each_scenario_by_title_with_where_its_clock_starts(database_url, directory):
    write(directory, VALID)
    write(directory, VALID.replace("mode: NOMINAL", "mode: SLEEP"), "broken")
    app = create_app(
        database_url=database_url,
        stations=NoStations(),
        flight_dynamics=FakeFlightDynamics(),
        yamcs=FakeYamcs(lambda: datetime(2026, 10, 31, 9, 0, tzinfo=UTC)),
        scenarios_directory=directory,
    )
    with TestClient(app) as client:
        listed = client.get("/scenarios").json()

    assert listed == [
        {
            "id": "broken",
            "title": "Quiet day",
            "version": 1,
            "purpose": "Fly a normal day of Passes at speed, with no Fault.",
            "length_hours": 24.0,
            "faults": [],
            "starts_at": None,
            "problem": "its id is quiet-day, but the file is named broken",
            "last_run_ended_at": None,
        },
        {
            "id": "quiet-day",
            "title": "Quiet day",
            "version": 1,
            "purpose": "Fly a normal day of Passes at speed, with no Fault.",
            "length_hours": 24.0,
            "faults": [],
            "starts_at": "2026-10-29T23:40:00Z",
            "problem": None,
            "last_run_ended_at": None,
        },
    ]


def test_anything_can_happen_draws_one_of_six_faults():
    [scenario] = [
        each
        for each in load_scenarios(SCENARIOS_DIRECTORY, NAMES)
        if each.id == "anything-can-happen"
    ]

    assert scenario.faults == ["one Fault of 6, at a random time in hours 1 to 6"]
    [entry] = scenario.fault_entries
    # Neither shows in this run: NADIR hides a degraded cell, and a warm battery a stuck heater.
    drawn = set(FAULT_KINDS) - {"battery_cell_degraded", "heater_stuck"}
    assert sorted(choice.fault["kind"] for choice in entry.choices) == sorted(drawn)
