"""Procedure definitions (D17): the YAML files in `operations/procedures/`, checked at start.

A file that can't be run is still listed, with its first problem in words, so the Operator finds
the mistake on S10 instead of in a log.
"""

from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from thrax.ops.mdb import MdbNames

type Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Instruction(BaseModel):
    """Text to read and do, then sign off."""

    kind: Literal["instruction"] = "instruction"
    text: str
    note: str | None = None


class CommandStep(BaseModel):
    """A Command sent from the step; an argument of None is filled in by the Operator."""

    kind: Literal["command"] = "command"
    name: str
    args: dict[str, str | None]
    """Each value as the Command form takes it: an enumeration's label, a number as text."""
    note: str | None = None


class TelemetryCheck(BaseModel):
    """A parameter checked against `min` and `max` for a number, or `labels` for an enumeration."""

    kind: Literal["check"] = "check"
    parameter: str
    min: float | None = None
    max: float | None = None
    labels: list[str] | None = None
    note: str | None = None


type Step = Annotated[Instruction | CommandStep | TelemetryCheck, Field(discriminator="kind")]


class Procedure(BaseModel):
    """One Procedure file as S10 lists it; `problem` says why it can't be run, if it can't."""

    id: str
    title: str
    version: int | None
    purpose: str | None
    steps: list[Step]
    problem: str | None


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _CommandFields(_Strict):
    name: Text
    args: dict[str, str | int | float | None] = {}


class _CheckFields(_Strict):
    parameter: Text
    min: float | None = None
    max: float | None = None
    labels: list[Text] | None = None


class _FileStep(_Strict):
    instruction: Text | None = None
    command: _CommandFields | None = None
    check: _CheckFields | None = None
    note: Text | None = None


class _ProcedureFile(_Strict):
    id: Text
    title: Text
    version: Annotated[int, Field(ge=1, strict=True)]
    purpose: Text
    steps: Annotated[list[_FileStep], Field(min_length=1)]


class _Unrunnable(Exception):
    """A file's first problem, in the words S10 shows."""


_KINDS = ("instruction", "command", "check")


def _where(location: tuple[int | str, ...]) -> str:
    if len(location) >= 2 and location[0] == "steps" and isinstance(location[1], int):
        rest = " ".join(str(part) for part in location[2:])
        return f"step {location[1] + 1}" + (f" {rest}" if rest else "")
    return " ".join(str(part) for part in location) or "the file"


def _first_problem(error: ValidationError) -> str:
    first = error.errors()[0]
    where = _where(first["loc"])
    if first["type"] == "missing":
        return f"{where} is missing"
    if first["type"] == "extra_forbidden":
        return f"{where} isn't a field a Procedure has"
    return f"{where}: {first['msg'][0].lower()}{first['msg'][1:]}"


def _check_kinds(raw: object) -> None:
    """Name a step with no kind or two, which the schema's message would only blur."""
    steps = raw.get("steps") if isinstance(raw, dict) else None
    if not isinstance(steps, list):
        return
    for number, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            raise _Unrunnable(f"step {number} isn't a step")
        kinds = [kind for kind in _KINDS if kind in step]
        if not kinds:
            raise _Unrunnable(f"step {number} has no kind")
        if len(kinds) > 1:
            raise _Unrunnable(f"step {number} has two kinds: {' and '.join(kinds)}")
        command = step.get("command")
        args = command.get("args") if isinstance(command, dict) else None
        for name, value in (args or {}).items():
            # YAML reads a bare ON, OFF, yes or no as true or false.
            if isinstance(value, bool):
                raise _Unrunnable(f"step {number}: put argument {name}'s value in quotes")


def _command_step(number: int, fields: _CommandFields, names: MdbNames) -> CommandStep:
    command = names.commands.get(fields.name)
    if command is None:
        raise _Unrunnable(f"step {number}: {fields.name} isn't a Command")
    for name in fields.args:
        if name not in command.arguments:
            raise _Unrunnable(f"step {number}: {fields.name} has no argument {name}")
    args: dict[str, str | None] = {}
    for name, labels in command.arguments.items():
        if name not in fields.args:
            raise _Unrunnable(
                f"step {number}: {fields.name} needs its argument {name} (null leaves it open)"
            )
        value = fields.args[name]
        text = None if value is None else str(value)
        if text is not None and labels is not None and text not in labels:
            raise _Unrunnable(
                f"step {number}: {name} can't be {text}; it is one of {', '.join(sorted(labels))}"
            )
        args[name] = text
    return CommandStep(name=fields.name, args=args)


class CheckProblem(ValueError):
    """A Telemetry check that doesn't fit the spacecraft database, in words to show."""


def telemetry_check(
    where: str,
    parameter: str,
    names: MdbNames,
    *,
    min: float | None = None,
    max: float | None = None,
    labels: list[str] | None = None,
) -> TelemetryCheck:
    """Return the check, checked against the spacecraft database; raises CheckProblem.

    `where` starts each problem's words, such as "step 3" or "fault 1 recovered_when".
    """
    kind = names.parameters.get(parameter)
    if kind is None:
        raise CheckProblem(f"{where}: {parameter} isn't a Telemetry parameter")
    if kind.labels is not None:
        if min is not None or max is not None or not labels:
            raise CheckProblem(f"{where}: {parameter} is an enumeration, so its check gives labels")
        unknown = [label for label in labels if label not in kind.labels]
        if unknown:
            raise CheckProblem(f"{where}: {parameter} is never {unknown[0]}")
    else:
        if labels is not None or (min is None and max is None):
            raise CheckProblem(f"{where}: {parameter} is a number, so its check gives min or max")
        if min is not None and max is not None and min > max:
            raise CheckProblem(f"{where}: min is above max")
    return TelemetryCheck(parameter=parameter, min=min, max=max, labels=labels)


def _telemetry_check(number: int, fields: _CheckFields, names: MdbNames) -> TelemetryCheck:
    try:
        return telemetry_check(
            f"step {number}",
            fields.parameter,
            names,
            min=fields.min,
            max=fields.max,
            labels=fields.labels,
        )
    except CheckProblem as problem:
        raise _Unrunnable(str(problem)) from problem


def _step(number: int, fields: _FileStep, names: MdbNames) -> Step:
    step: Step
    if fields.instruction is not None:
        step = Instruction(text=fields.instruction)
    elif fields.command is not None:
        step = _command_step(number, fields.command, names)
    else:
        assert fields.check is not None
        step = _telemetry_check(number, fields.check, names)
    return step.model_copy(update={"note": fields.note})


def _text_or_none(raw: object, key: str) -> str | None:
    value = raw.get(key) if isinstance(raw, dict) else None
    return value.strip() if isinstance(value, str) and value.strip() else None


def load_procedure(path: Path, names: MdbNames) -> Procedure:
    """Read one Procedure file; one that can't be run comes back with its problem."""
    file_id = path.stem
    raw: object = None
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise _Unrunnable("the file isn't a Procedure")
        _check_kinds(raw)
        try:
            parsed = _ProcedureFile.model_validate(raw)
        except ValidationError as error:
            raise _Unrunnable(_first_problem(error)) from error
        if parsed.id != file_id:
            raise _Unrunnable(f"its id is {parsed.id}, but the file is named {file_id}")
        steps = [
            _step(number, fields, names) for number, fields in enumerate(parsed.steps, start=1)
        ]
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        line = f" at line {mark.line + 1}" if mark is not None else ""
        return _unrunnable(file_id, raw, f"the YAML can't be read{line}")
    except _Unrunnable as problem:
        return _unrunnable(file_id, raw, str(problem))
    return Procedure(
        id=parsed.id,
        title=parsed.title,
        version=parsed.version,
        purpose=parsed.purpose,
        steps=steps,
        problem=None,
    )


def _unrunnable(file_id: str, raw: object, problem: str) -> Procedure:
    version = raw.get("version") if isinstance(raw, dict) else None
    return Procedure(
        id=file_id,
        title=_text_or_none(raw, "title") or file_id,
        version=version if type(version) is int else None,
        purpose=_text_or_none(raw, "purpose"),
        steps=[],
        problem=problem,
    )


def load_procedures(directory: Path, names: MdbNames) -> list[Procedure]:
    """Read every `*.yaml` file in `directory`, by title; a missing directory has none."""
    paths = sorted(directory.glob("*.yaml")) if directory.is_dir() else []
    return sorted(
        (load_procedure(path, names) for path in paths), key=lambda each: each.title.lower()
    )
