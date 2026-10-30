"""The names a Procedure may use, read from BALKAN-2-SIM's spacecraft database (D9).

`ops` reads the XTCE file Yamcs is built from, not Yamcs, so it can check the Procedure files at
start whether or not Yamcs is up, and the names can never drift from the ones Yamcs knows.
"""

from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

_XTCE = "{http://www.omg.org/spec/XTCE/20180204}"


@dataclass(frozen=True)
class ParameterKind:
    """A Telemetry parameter: a number, or an enumeration with its labels."""

    labels: frozenset[str] | None
    """The labels an enumeration takes; None for a number."""


@dataclass(frozen=True)
class CommandKind:
    """A Command the Operator can send: its arguments, each with its labels if it is one."""

    arguments: dict[str, frozenset[str] | None]


@dataclass(frozen=True)
class MdbNames:
    """The Operator's parameters and Commands by name, without header fields or abstract bases."""

    parameters: dict[str, ParameterKind]
    commands: dict[str, CommandKind]


def _labels(type_element: ElementTree.Element) -> frozenset[str] | None:
    if not type_element.tag.endswith("EnumeratedParameterType") and not type_element.tag.endswith(
        "EnumeratedArgumentType"
    ):
        return None
    return frozenset(each.attrib["label"] for each in type_element.iter(f"{_XTCE}Enumeration"))


def _numeric_or_enumerated(type_element: ElementTree.Element) -> bool:
    kind = type_element.tag.removeprefix(_XTCE)
    return kind.startswith(("Integer", "Float", "Enumerated"))


def read_mdb_names(path: Path) -> MdbNames:
    """Read the names from the XTCE file at `path`; raises OSError or ParseError if it can't."""
    root = ElementTree.parse(path).getroot()
    parameter_types = {
        each.attrib["name"]: each
        for type_set in root.iter(f"{_XTCE}ParameterTypeSet")
        for each in type_set
    }
    argument_types = {
        each.attrib["name"]: each
        for type_set in root.iter(f"{_XTCE}ArgumentTypeSet")
        for each in type_set
    }
    parameters = {}
    for parameter in root.iter(f"{_XTCE}Parameter"):
        type_element = parameter_types.get(parameter.attrib.get("parameterTypeRef", ""))
        # Upper-case names are the Operator's Telemetry; lower-case ones are packet header fields.
        name = parameter.attrib["name"]
        if type_element is not None and name.isupper() and _numeric_or_enumerated(type_element):
            parameters[name] = ParameterKind(labels=_labels(type_element))
    commands = {}
    for command in root.iter(f"{_XTCE}MetaCommand"):
        if command.attrib.get("abstract") == "true":
            continue
        arguments = {}
        for argument in command.iterfind(f"{_XTCE}ArgumentList/{_XTCE}Argument"):
            type_element = argument_types.get(argument.attrib["argumentTypeRef"])
            arguments[argument.attrib["name"]] = (
                None if type_element is None else _labels(type_element)
            )
        commands[command.attrib["name"]] = CommandKind(arguments=arguments)
    return MdbNames(parameters=parameters, commands=commands)
