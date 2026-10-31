"""Scenario definitions (D21): the YAML files in `operations/scenarios/`, checked at start.

A file that can't be run is still listed, with its first problem in words, so the Instructor
finds the mistake on S13 instead of in a log. Its recorded element sets live beside the files, in
`element-sets/`, in the format Flight Dynamics stores them.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from thrax.ops.mdb import MdbNames

type Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

ELEMENT_SETS = "element-sets"

# Each start setting is a value of the Command that sets it, so a file can't name a Mode the
# Onboard Software doesn't have.
_SETTING_COMMANDS = {"mode": "SET_MODE", "adcs_mode": "ADCS_MODE", "heater": "HEATER"}


class ScenarioStart(BaseModel):
    """Where a run begins: the Scenario clock's epoch, the orbit and the spacecraft's state."""

    epoch: datetime
    element_set_file: str
    element_set: dict
    """The OMM element set, as Flight Dynamics stores it under `element_set`."""
    element_set_fetched_at: datetime
    """When it was fetched from CelesTrak, before it was recorded for the Scenario."""
    element_set_source: str
    """Where it was taken from: the Scenario's element set file, or the Live Mission."""
    state_of_charge_pct: float
    mode: str
    adcs_mode: str
    heater: str


class Scenario(BaseModel):
    """One Scenario file as S13 lists it; `problem` says why it can't be run, if it can't."""

    id: str
    title: str
    version: int | None
    purpose: str | None
    length_hours: float | None
    faults: list[str]
    """Each Fault described without its draw, as S13 shows it."""
    start: ScenarioStart | None
    problem: str | None


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _StartFields(_Strict):
    epoch: AwareDatetime
    element_set: Text
    state_of_charge_pct: Annotated[float, Field(ge=0, le=100)]
    mode: Text
    adcs_mode: Text
    heater: Text


class _ScenarioFile(_Strict):
    id: Text
    title: Text
    version: Annotated[int, Field(ge=1, strict=True)]
    purpose: Text
    start: _StartFields
    length_hours: Annotated[float, Field(gt=0)]
    faults: list[object]


class _Unrunnable(Exception):
    """A file's first problem, in the words S13 shows."""


def _first_problem(error: ValidationError) -> str:
    first = error.errors()[0]
    where = " ".join(str(part) for part in first["loc"]) or "the file"
    if first["type"] == "missing":
        return f"{where} is missing"
    if first["type"] == "extra_forbidden":
        return f"{where} isn't a field a Scenario has"
    return f"{where}: {first['msg'][0].lower()}{first['msg'][1:]}"


def _setting(name: str, value: str, names: MdbNames) -> str:
    command = names.commands.get(_SETTING_COMMANDS[name])
    labels = command.arguments.get("mode") if command else None
    if labels is None:
        raise _Unrunnable(f"start {name}: the spacecraft database has no {_SETTING_COMMANDS[name]}")
    if value not in labels:
        raise _Unrunnable(f"start {name}: {value} isn't one of {', '.join(sorted(labels))}")
    return value


def _element_set(directory: Path, file_name: str) -> tuple[dict, datetime]:
    path = directory / ELEMENT_SETS / file_name
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
        element_set = stored["element_set"]
        datetime.fromisoformat(element_set["EPOCH"])
        fetched_at = datetime.fromisoformat(stored["fetched_at"])
    except FileNotFoundError as error:
        raise _Unrunnable(f"start element_set: there is no {ELEMENT_SETS}/{file_name}") from error
    except (ValueError, KeyError, TypeError) as error:
        raise _Unrunnable(f"start element_set: {file_name} isn't an element set") from error
    if not isinstance(element_set, dict):
        raise _Unrunnable(f"start element_set: {file_name} isn't an element set")
    return element_set, fetched_at


def _start(directory: Path, fields: _StartFields, names: MdbNames) -> ScenarioStart:
    element_set, fetched_at = _element_set(directory, fields.element_set)
    return ScenarioStart(
        epoch=fields.epoch.astimezone(UTC),
        element_set_file=fields.element_set,
        element_set=element_set,
        element_set_fetched_at=fetched_at,
        element_set_source=f"operations/scenarios/{ELEMENT_SETS}/{fields.element_set}",
        state_of_charge_pct=fields.state_of_charge_pct,
        mode=_setting("mode", fields.mode, names),
        adcs_mode=_setting("adcs_mode", fields.adcs_mode, names),
        heater=_setting("heater", fields.heater, names),
    )


def _text_or_none(raw: object, key: str) -> str | None:
    value = raw.get(key) if isinstance(raw, dict) else None
    return value.strip() if isinstance(value, str) and value.strip() else None


def load_scenario(path: Path, names: MdbNames) -> Scenario:
    """Read one Scenario file; one that can't be run comes back with its problem."""
    file_id = path.stem
    raw: object = None
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise _Unrunnable("the file isn't a Scenario")
        try:
            parsed = _ScenarioFile.model_validate(raw)
        except ValidationError as error:
            raise _Unrunnable(_first_problem(error)) from error
        if parsed.id != file_id:
            raise _Unrunnable(f"its id is {parsed.id}, but the file is named {file_id}")
        if parsed.faults:
            raise _Unrunnable("fault 1: Faults come in Stage 21")
        start = _start(path.parent, parsed.start, names)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        line = f" at line {mark.line + 1}" if mark is not None else ""
        return _unrunnable(file_id, raw, f"the YAML can't be read{line}")
    except _Unrunnable as problem:
        return _unrunnable(file_id, raw, str(problem))
    return Scenario(
        id=parsed.id,
        title=parsed.title,
        version=parsed.version,
        purpose=parsed.purpose,
        length_hours=parsed.length_hours,
        faults=[],
        start=start,
        problem=None,
    )


def _unrunnable(file_id: str, raw: object, problem: str) -> Scenario:
    version = raw.get("version") if isinstance(raw, dict) else None
    length = raw.get("length_hours") if isinstance(raw, dict) else None
    return Scenario(
        id=file_id,
        title=_text_or_none(raw, "title") or file_id,
        version=version if type(version) is int else None,
        purpose=_text_or_none(raw, "purpose"),
        length_hours=float(length) if isinstance(length, int | float) else None,
        faults=[],
        start=None,
        problem=problem,
    )


def load_scenarios(directory: Path, names: MdbNames) -> list[Scenario]:
    """Read every `*.yaml` file in `directory`, by title; a missing directory has none."""
    paths = sorted(directory.glob("*.yaml")) if directory.is_dir() else []
    return sorted(
        (load_scenario(path, names) for path in paths), key=lambda each: each.title.lower()
    )
