"""Procedure files: read at start, checked against the spacecraft database, listed if broken."""

from pathlib import Path

import pytest

from thrax.ops.app import PROCEDURES_DIRECTORY, SPACECRAFT_DATABASE
from thrax.ops.mdb import read_mdb_names
from thrax.ops.procedures import CommandStep, Instruction, TelemetryCheck, load_procedures

NAMES = read_mdb_names(SPACECRAFT_DATABASE)

VALID = """\
id: safe-mode-recovery
title: Safe mode recovery
version: 1
purpose: Bring BALKAN-2-SIM back to NOMINAL after safe mode.
steps:
  - instruction: Read SAFE_REASON on Subsystems.
    note: It says why safe mode began.
  - check: { parameter: BAT_SOC, min: 30 }
  - command: { name: SET_MODE, args: { mode: NOMINAL } }
  - check: { parameter: OBC_MODE, labels: [NOMINAL] }
  - command: { name: HK_INTERVAL, args: { interval: 10 } }
  - command: { name: DUMP, args: { from: null, to: null } }
"""


def write(directory: Path, text: str, name: str = "safe-mode-recovery") -> Path:
    path = directory / f"{name}.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_spacecraft_database_gives_the_operators_names():
    assert NAMES.parameters["BAT_SOC"].labels is None
    assert NAMES.parameters["OBC_MODE"].labels == {"NOMINAL", "SAFE"}
    assert "apid" not in NAMES.parameters
    assert NAMES.commands["SET_MODE"].arguments == {"mode": frozenset({"NOMINAL", "SAFE"})}
    assert NAMES.commands["DUMP"].arguments == {"from": None, "to": None}
    assert NAMES.commands["PING"].arguments == {}
    assert "perform_function" not in NAMES.commands


def test_a_valid_file_lists_its_steps_with_arguments_as_the_command_form_takes_them(tmp_path):
    write(tmp_path, VALID)

    [procedure] = load_procedures(tmp_path, NAMES)

    assert procedure.problem is None
    assert (procedure.id, procedure.title, procedure.version) == (
        "safe-mode-recovery",
        "Safe mode recovery",
        1,
    )
    assert procedure.steps == [
        Instruction(text="Read SAFE_REASON on Subsystems.", note="It says why safe mode began."),
        TelemetryCheck(parameter="BAT_SOC", min=30),
        CommandStep(name="SET_MODE", args={"mode": "NOMINAL"}),
        TelemetryCheck(parameter="OBC_MODE", labels=["NOMINAL"]),
        CommandStep(name="HK_INTERVAL", args={"interval": "10"}),
        CommandStep(name="DUMP", args={"from": None, "to": None}),
    ]


def test_procedures_are_listed_by_title_and_a_missing_directory_has_none(tmp_path):
    write(tmp_path, VALID.replace("Safe mode recovery", "Zulu"), "safe-mode-recovery")
    write(
        tmp_path,
        VALID.replace("safe-mode-recovery", "alpha").replace("Safe mode", "Alpha"),
        "alpha",
    )

    assert [each.title for each in load_procedures(tmp_path, NAMES)] == ["Alpha recovery", "Zulu"]
    assert load_procedures(tmp_path / "nowhere", NAMES) == []


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("steps: [", "the YAML can't be read at line 1"),
        ("- just a list", "the file isn't a Procedure"),
        (
            VALID.replace("  - check: { parameter: BAT_SOC, min: 30 }", "  - note: nothing"),
            "step 2 has no kind",
        ),
        (
            VALID.replace(
                "  - check: { parameter: BAT_SOC, min: 30 }",
                "  - { instruction: Read it, check: { parameter: BAT_SOC, min: 30 } }",
            ),
            "step 2 has two kinds: instruction and check",
        ),
        (VALID.replace("version: 1\n", ""), "version is missing"),
        (VALID.replace("version: 1", "version: '1'"), "version: input should be a valid integer"),
        (VALID.replace("purpose:", "porpoise:"), "purpose is missing"),
        (VALID + "author: me\n", "author isn't a field a Procedure has"),
        (
            VALID.replace("id: safe-mode-recovery", "id: recovery"),
            "its id is recovery, but the file is named safe-mode-recovery",
        ),
        (VALID.replace("SET_MODE", "SET_MOOD"), "step 3: SET_MOOD isn't a Command"),
        (VALID.replace("mode: NOMINAL", "mood: NOMINAL"), "step 3: SET_MODE has no argument mood"),
        (
            VALID.replace("args: { mode: NOMINAL }", "args: {}"),
            "step 3: SET_MODE needs its argument mode (null leaves it open)",
        ),
        (
            VALID.replace("mode: NOMINAL", "mode: NOMINL"),
            "step 3: mode can't be NOMINL; it is one of NOMINAL, SAFE",
        ),
        (
            VALID.replace("mode: NOMINAL", "mode: off"),
            "step 3: put argument mode's value in quotes",
        ),
        (VALID.replace("BAT_SOC", "BAT_SOX"), "step 2: BAT_SOX isn't a Telemetry parameter"),
        (
            VALID.replace("min: 30", "labels: [HIGH]"),
            "step 2: BAT_SOC is a number, so its check gives min or max",
        ),
        (VALID.replace("min: 30", "min: 30, max: 20"), "step 2: min is above max"),
        (
            VALID.replace("labels: [NOMINAL]", "min: 1"),
            "step 4: OBC_MODE is an enumeration, so its check gives labels",
        ),
        (
            VALID.replace("labels: [NOMINAL]", "labels: [ASLEEP]"),
            "step 4: OBC_MODE is never ASLEEP",
        ),
        (
            VALID.replace("Read SAFE_REASON on Subsystems.", "' '"),
            "step 1 instruction: string should have at least 1 character",
        ),
    ],
)
def test_a_file_with_a_mistake_is_listed_with_its_problem_and_no_steps(tmp_path, text, problem):
    write(tmp_path, text)

    [procedure] = load_procedures(tmp_path, NAMES)

    assert procedure.problem == problem
    assert procedure.id == "safe-mode-recovery"
    assert procedure.steps == []


def test_a_broken_file_keeps_its_title_and_version_where_it_can(tmp_path):
    write(tmp_path, VALID.replace("SET_MODE", "SET_MOOD"))

    [procedure] = load_procedures(tmp_path, NAMES)

    assert (procedure.title, procedure.version) == ("Safe mode recovery", 1)
    assert procedure.purpose == "Bring BALKAN-2-SIM back to NOMINAL after safe mode."


def test_every_shipped_procedure_can_be_run():
    shipped = load_procedures(PROCEDURES_DIRECTORY, NAMES)

    assert {procedure.id: procedure.problem for procedure in shipped} == {
        "dump-the-onboard-store": None,
        "onboard-clock-correction": None,
        "pass-operations": None,
        "safe-mode-recovery": None,
    }
