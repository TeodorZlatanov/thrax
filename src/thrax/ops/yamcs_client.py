"""What the ops service reads from Yamcs: command history, value ranges and the alarm archive."""

import itertools
import logging
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal, Protocol
from urllib.parse import quote

import httpx2
from pydantic import AfterValidator, BaseModel, Field

from thrax.made_by import MadeBy

logger = logging.getLogger(__name__)

PAGES_AT_MOST = 20
"""How many pages of 100 Commands one read follows: far more than a day of Commanding."""

type Outcome = Literal["COMPLETED", "FAILED", "TIMED OUT", "REMOVED"]

type AlarmLevel = Literal["WARN", "ALARM"]

AUTOMATIC_PASS = "automatic-pass"
"""The origin an Automatic Pass's Commands carry, which tells them from the Operator's."""

_ORIGIN = re.compile(r"(operator|instructor)-([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})")


def origin_of(by: MadeBy) -> str:
    """Return the origin of a Command `by` queues: Yamcs has no accounts, and keeps this with it."""
    return f"{by.role}-{by.account}"


def queued_by(origin: str) -> MadeBy | None:
    """Return who queued a Command of this origin; None for an Automatic Pass's or an address."""
    named = _ORIGIN.fullmatch(origin)
    if named is None:
        return None
    return MadeBy.model_validate({"role": named[1], "account": named[2]})


HOUSEKEEPING = "/BALKAN2/housekeeping"
DUMP_LINK = "UDP_FRAME_IN.vc1"
"""Dumped packets come down on virtual channel 1, which Yamcs names in each packet's link."""

DUMPED_AFTER = timedelta(minutes=1)
"""How long after its generation a sample can reach Yamcs live: any later, it came in a Dump."""

_LEVELS: dict[str, AlarmLevel] = {"WARNING": "WARN", "CRITICAL": "ALARM"}


class CommandRecord(BaseModel):
    """A Command from Yamcs's command history, and how its Command verification ended."""

    id: str
    name: str
    """The Command's name without its space system: "SET_MODE"."""
    arguments: list[str]
    """The values the Operator gave, in the order Yamcs lists them."""
    sent_at: datetime
    """When it went up, or when it was issued if it never did."""
    outcome: Outcome | None
    """None while it is still on its way."""
    message: str | None
    waiting_in_queue: bool
    """Queued and neither released nor sent: held, or lost if Yamcs restarted since."""
    origin: str = ""
    """Who issued it: `automatic-pass`, or a role and an account; an address before accounts."""
    station: str | None = None
    """The uplink station an Automatic Pass sent it through; None for any other Command."""
    accepted: bool = False
    """Whether the spacecraft reported accepting it, however it ended after that."""

    @property
    def from_automatic_pass(self) -> bool:
        """Whether an Automatic Pass sent it, not the Operator."""
        return self.origin == AUTOMATIC_PASS


class ValueRange(BaseModel):
    """A run of one value of a parameter, by the samples' generation time."""

    start: datetime
    value: str
    samples: int


type EventSeverity = Literal["INFO", "WARNING", "CRITICAL"]


class ReceivedValue(BaseModel):
    """A parameter's newest realtime value, and when Yamcs received it."""

    value: float | int | str
    """A number, or an enumeration's label."""
    received_at: datetime


class MeasuredOffset(BaseModel):
    """The onboard clock's offset, and when the packet it was measured from was received."""

    seconds: float
    """Ahead of the Sim Clock when positive."""
    received_at: datetime


def onboard_offset_of(value: dict) -> MeasuredOffset:
    """Measure the offset from a realtime Housekeeping value: its onboard time less its receipt.

    The realtime processor holds the last live packet's: dumped packets never reach it, and a
    packet stamped before SET_ONBOARD_TIME stops counting as soon as the next one arrives.
    """
    generated = datetime.fromisoformat(value["generationTime"])
    received = datetime.fromisoformat(value["acquisitionTime"])
    return MeasuredOffset(seconds=(generated - received).total_seconds(), received_at=received)


OPS_EVENTS = "/yamcs/event/ops"
"""Where Yamcs files the alarms the ops service's events raise; each is named by its type."""


class AlarmRecord(BaseModel):
    """An alarm from Yamcs's alarm archive, and its acknowledgement once it has had one."""

    name: str
    """The parameter, "/BALKAN2/BAT_SOC", or the event, "/yamcs/event/ops/stations-offline"."""
    seq_num: int
    level: AlarmLevel
    triggered_at: datetime
    """The generation time of the sample or event that raised it."""
    label: str
    """What an entry calls it: the parameter, "BAT_SOC", or the event's message."""
    value: str | None
    """The value that raised a parameter alarm: "10", "47.25", "SAFE"; None for an event."""
    dumped: bool
    acknowledged_at: datetime | None
    comment: str | None
    """The acknowledgement's comment, if it had one."""


class ArchivedPacket(BaseModel):
    """A packet in Yamcs's archive, as its listing names it."""

    generated_at: datetime
    sequence_number: int
    """Yamcs's own number for it, which with its time picks it out."""


type AlarmProcessor = Literal["realtime", "dump"]
"""Which of Yamcs's processors holds an alarm: the live one, or the one a Dump comes down in."""


type AlarmAction = Literal["acknowledge", "shelve", "unshelve"]

type AlarmSettings = dict[str, str | int]
"""What goes with an alarm action, as Yamcs names it: a comment, or how long to shelve for."""

type CommandArguments = dict[str, str | int | float]


def _alarm_name(name: str) -> str:
    """Refuse a name that isn't one plain path, since it becomes part of Yamcs's address."""
    root, *parts = name.split("/")
    if root or not parts or any(part in ("", ".", "..") for part in parts):
        raise ValueError("not an alarm's name")
    return name


class ActiveAlarm(BaseModel):
    """An active alarm as Yamcs names it."""

    processor: AlarmProcessor
    name: Annotated[str, AfterValidator(_alarm_name), Field(max_length=300)]
    """As in an AlarmRecord."""
    seq_num: Annotated[int, Field(ge=0)]


class YamcsRefused(Exception):
    """Yamcs wouldn't do what the Operator asked; the message is its own reason."""


class YamcsUnreachable(Exception):
    """Yamcs gave no answer, so whether it did what was asked isn't known."""


type TransferState = Literal["QUEUED", "RUNNING", "PAUSED", "CANCELLING", "COMPLETED", "FAILED"]


class FileTransfer(BaseModel):
    """One CFDP transfer as Yamcs's file transfer service keeps it."""

    id: str
    state: TransferState
    bucket: str
    object_name: str
    """The file's name, the Image's name: IMG-000042-PAN."""
    total_size: int
    size_transferred: int
    created_at: datetime
    transaction: int
    """The CFDP transaction number BALKAN-2-SIM gave it."""


class YamcsSource(Protocol):
    """Yamcs as the ops service sees it, or a fake in tests."""

    def commands_since(self, start: datetime) -> list[CommandRecord] | None:
        """Return the Commands issued since `start`, or None when Yamcs can't be read."""
        ...

    def held_command_ids(self) -> set[str] | None:
        """Return the ids of the Commands held in the next-pass queue, or None if unreadable."""
        ...

    def value_ranges(self, parameter: str, start: datetime) -> list[ValueRange] | None:
        """Return `parameter`'s value ranges since `start`, oldest first; None if unreadable."""
        ...

    def alarms_since(self, start: datetime) -> list[AlarmRecord] | None:
        """Return the alarms raised since `start`, oldest first; None if unreadable."""
        ...

    def raised_event_alarms(self) -> dict[str, AlarmLevel] | None:
        """Return the ops events' alarms not yet back to normal, by type; None if unreadable."""
        ...

    def post_event(self, severity: EventSeverity, event_type: str, message: str) -> bool:
        """Post an ops event; return whether Yamcs took it."""
        ...

    def received_value(self, parameter: str) -> ReceivedValue | None:
        """Return `parameter`'s newest realtime value; None if it has none or can't be read."""
        ...

    def onboard_offset(self) -> MeasuredOffset | None:
        """Return the onboard clock's offset from the newest live Housekeeping; None if none."""
        ...

    def set_onboard_offset(self, seconds: float) -> bool:
        """Set ONBOARD_OFFSET in the realtime processor; return whether Yamcs took it."""
        ...

    def packets_since(self, name: str, start: datetime) -> list[ArchivedPacket] | None:
        """Return the archived packets of container `name` since `start`; None if unreadable."""
        ...

    def extract(self, name: str, packet: ArchivedPacket) -> dict[str, object] | None:
        """Return `packet`'s values by parameter, decoded by Yamcs; None if it can't be read."""
        ...

    def file_transfers(self, start: datetime) -> list[FileTransfer] | None:
        """Return the File Downlinks created since `start`; None if Yamcs can't be read."""
        ...

    def resume_transfer(self, transfer_id: str) -> bool:
        """Resume a paused File Downlink; return whether Yamcs took it."""
        ...

    def send_automatic(self, name: str, arguments: dict[str, str], station: str) -> str | None:
        """Send an Automatic Pass's Command now through `station`; return its id, or None."""
        ...

    def reject_held(self, command_ids: list[str]) -> bool:
        """Take held Commands out of the next-pass queue; return whether they are all out of it."""
        ...

    def newest_dumped_in(self, start: datetime, end: datetime) -> datetime | None:
        """Return when the newest dumped sample in [`start`, `end`) was recorded.

        `start` when none was; None when the archive can't be read.
        """
        ...

    def issue(
        self,
        name: str,
        arguments: CommandArguments,
        run_at: datetime | None,
        *,
        by: MadeBy | None,
    ) -> str:
        """Put the Operator's Command in the next-pass queue, and return its id.

        With `run_at` it goes up to the Onboard Schedule, to run then. Raises YamcsRefused or
        YamcsUnreachable, as the next three do.
        """
        ...

    def release_held(self, command_id: str) -> None:
        """Send a Command held in the next-pass queue."""
        ...

    def remove_held(self, command_id: str) -> None:
        """Take one of the Operator's Commands out of the next-pass queue."""
        ...

    def change_alarm(
        self, alarm: ActiveAlarm, action: AlarmAction, settings: AlarmSettings
    ) -> None:
        """Acknowledge, shelve or unshelve an active alarm."""
        ...


def _value(value: dict) -> object:
    """A Yamcs value as Python: a time as text, a number as a number, anything else as text."""
    for key in ("stringValue", "uint32Value", "sint32Value", "uint64Value", "sint64Value"):
        if key in value:
            return value[key]
    for key in ("floatValue", "doubleValue", "booleanValue"):
        if key in value:
            return value[key]
    return value.get("type")


def _plain(value: dict) -> object:
    """A Yamcs value as Python, arrays as lists and aggregates as dicts by member."""
    if "arrayValue" in value:
        return [_plain(element) for element in value["arrayValue"]]
    if "aggregateValue" in value:
        aggregate = value["aggregateValue"]
        return {
            name: _plain(member)
            for name, member in zip(aggregate["name"], aggregate["value"], strict=True)
        }
    return _value(value)


def outcome_of(attributes: dict[str, object]) -> tuple[Outcome, str | None] | None:
    """How a Command's verification ended, from its history attributes; None while on its way.

    The same rules as the Commanding screen's history, less the stages a Command passes through.
    """

    def status(key: str) -> object:
        return attributes.get(f"{key}_Status")

    def message(key: str) -> str:
        text = attributes.get(f"{key}_Message")
        return text if isinstance(text, str) and text else "no reason given"

    for key, stage in (
        ("Verifier_Acceptance", "acceptance"),
        ("Verifier_Completion", "completion"),
    ):
        if status(key) == "NOK":
            return "FAILED", f"failed at {stage}: {message(key)}"
    if status("Acknowledge_Released") == "NOK" and message("Acknowledge_Released").startswith(
        "Rejected"
    ):
        return "REMOVED", "removed from the queue"
    for key in ("Acknowledge_Queued", "Acknowledge_Released", "Acknowledge_Sent"):
        if status(key) == "NOK":
            return "FAILED", f"not sent: {message(key)}"
    for key, stage in (
        ("Verifier_Acceptance", "acceptance"),
        ("Verifier_Completion", "completion"),
    ):
        if status(key) == "TIMEOUT":
            return "TIMED OUT", f"no {stage} report"
    if status("Verifier_Completion") == "OK":
        return "COMPLETED", None
    return None


def _station_of(entry: dict, attributes: dict[str, object]) -> str | None:
    """The uplink station an Automatic Pass's Command went through, kept as its comment."""
    comment = attributes.get("comment")
    if entry.get("origin") != AUTOMATIC_PASS or not isinstance(comment, str):
        return None
    return comment


def command_record(entry: dict) -> CommandRecord:
    """One entry of Yamcs's command history as the ops service reads it."""
    attributes = {attribute["name"]: _value(attribute["value"]) for attribute in entry["attr"]}
    # Whole-second times read better without Yamcs's milliseconds: "2026-10-30T08:40:00Z".
    arguments = [
        str(_value(assignment["value"])).replace(".000Z", "Z")
        for assignment in entry.get("assignments", [])
        if assignment.get("userInput")
    ]
    sent = attributes.get("Acknowledge_Sent_Time")
    sent_at = datetime.fromisoformat(sent if isinstance(sent, str) else entry["generationTime"])
    outcome = outcome_of(attributes)
    waiting = attributes.get("Acknowledge_Queued_Status") == "OK" and not any(
        f"{key}_Status" in attributes for key in ("Acknowledge_Released", "Acknowledge_Sent")
    )
    return CommandRecord(
        id=entry["id"],
        name=entry["commandName"].rsplit("/", 1)[-1],
        arguments=arguments,
        sent_at=sent_at,
        outcome=outcome[0] if outcome else None,
        message=outcome[1] if outcome else None,
        waiting_in_queue=waiting and outcome is None,
        origin=entry.get("origin", ""),
        station=_station_of(entry, attributes),
        accepted=attributes.get("Verifier_Acceptance_Status") == "OK",
    )


def _number_text(value: object) -> str:
    """A value as an entry writes it: 10, 18.2, 47.25, without trailing zeros."""
    if isinstance(value, float):
        return f"{round(value, 2):g}"
    return str(value)


def _qualified(identity: dict) -> str:
    """An alarm's name whole: the active list, and the archive for events, split the namespace."""
    namespace = identity.get("namespace")
    return f"{namespace}/{identity['name']}" if namespace else identity["name"]


def alarm_record(entry: dict) -> AlarmRecord:
    """One alarm of Yamcs's alarm archive, from a parameter or an event, as ops reads it."""
    name = _qualified(entry["id"])
    if entry["type"] == "EVENT":
        label: str = entry["eventDetail"]["triggerEvent"]["message"]
        value = None
        dumped = False
    else:
        trigger = entry["parameterDetail"]["triggerValue"]
        generated = datetime.fromisoformat(trigger["generationTime"])
        received = datetime.fromisoformat(trigger["acquisitionTime"])
        label = name.rsplit("/", 1)[-1]
        value = _number_text(_value(trigger["engValue"]))
        dumped = received - generated > DUMPED_AFTER
    acknowledgement = entry.get("acknowledgeInfo")
    return AlarmRecord(
        name=name,
        seq_num=entry["seqNum"],
        level=_LEVELS[entry["severity"]],
        triggered_at=datetime.fromisoformat(entry["triggerTime"]),
        label=label,
        value=value,
        dumped=dumped,
        acknowledged_at=(
            datetime.fromisoformat(acknowledgement["acknowledgeTime"]) if acknowledgement else None
        ),
        comment=(acknowledgement or {}).get("acknowledgeMessage") or None,
    )


class YamcsClient:
    """Reads Yamcs's command history, values and alarms over its HTTP API, and posts events."""

    def __init__(self, base_url: str, *, instance: str = "thrax", timeout_s: float = 5.0) -> None:
        """Read the Yamcs at `base_url`, such as `http://yamcs:8090/yamcs`, for `instance`."""
        self._base_url = base_url.rstrip("/")
        self._instance = instance
        self._timeout_s = timeout_s
        # Yamcs names a Command by its time, origin and number: two in one millisecond differ. They
        # start from the clock, as a paused Scenario clock gives Commands sent before and after a
        # restart of ops the same time.
        self._sequence_numbers = itertools.count(int(time.time() * 1000) % 1_000_000_000)

    def commands_since(self, start: datetime) -> list[CommandRecord] | None:
        """Return the Commands issued since `start`, oldest first; None if Yamcs can't be read."""
        url = f"{self._base_url}/api/archive/{self._instance}/commands"
        params: dict[str, str | int] = {
            "start": start.isoformat().replace("+00:00", "Z"),
            "order": "asc",
            "limit": 100,
        }
        records: list[CommandRecord] = []
        try:
            for _ in range(PAGES_AT_MOST):
                response = httpx2.get(url, params=params, timeout=self._timeout_s)
                response.raise_for_status()
                page = response.json()
                records.extend(command_record(entry) for entry in page.get("commands", []))
                token = page.get("continuationToken")
                if not token:
                    break
                params["next"] = token
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("Yamcs's command history can't be read (%s)", error)
            return None
        return records

    def held_command_ids(self) -> set[str] | None:
        """Return the ids of the Commands held in the next-pass queue, or None if unreadable."""
        try:
            response = httpx2.get(self._held_queue(), timeout=self._timeout_s)
            response.raise_for_status()
            return {command["id"] for command in response.json().get("commands", [])}
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("Yamcs's next-pass queue can't be read (%s)", error)
            return None

    def value_ranges(self, parameter: str, start: datetime) -> list[ValueRange] | None:
        """Return `parameter`'s value ranges since `start`, oldest first; None if unreadable.

        Ranges are by generation time, so samples a Dump brings down later slot into place.
        """
        url = f"{self._base_url}/api/archive/{self._instance}/parameters/BALKAN2/{parameter}/ranges"
        try:
            response = httpx2.get(
                url,
                params={"start": start.isoformat().replace("+00:00", "Z")},
                timeout=self._timeout_s,
            )
            response.raise_for_status()
            return [value_range(entry) for entry in response.json().get("range", [])]
        except (httpx2.HTTPError, ValueError, KeyError, TypeError, IndexError) as error:
            logger.warning("Yamcs's ranges of %s can't be read (%s)", parameter, error)
            return None

    def alarms_since(self, start: datetime) -> list[AlarmRecord] | None:
        """Return the alarms raised since `start`, oldest first; None if Yamcs can't be read.

        Read from the archive, not the active list: an alarm acknowledged once its value is back
        in limits leaves the active list at once, and only the archive keeps the acknowledgement.
        """
        url = f"{self._base_url}/api/archive/{self._instance}/alarms"
        params: dict[str, str | int] = {
            "start": start.isoformat().replace("+00:00", "Z"),
            "order": "asc",
            "limit": 100,
        }
        records: list[AlarmRecord] = []
        try:
            for _ in range(PAGES_AT_MOST):
                response = httpx2.get(url, params=params, timeout=self._timeout_s)
                response.raise_for_status()
                page = response.json()
                records.extend(
                    alarm_record(entry)
                    for entry in page.get("alarms", [])
                    if entry.get("type") in ("PARAMETER", "EVENT")
                )
                token = page.get("continuationToken")
                if not token:
                    break
                params["next"] = token
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("Yamcs's alarm archive can't be read (%s)", error)
            return None
        return records

    def raised_event_alarms(self) -> dict[str, AlarmLevel] | None:
        """Return the ops events' alarms not yet back to normal, by type; None if unreadable.

        Read from Yamcs each time rather than remembered, so a restart of either service neither
        raises an alarm twice nor misses putting one back to normal.
        """
        url = f"{self._base_url}/api/processors/{self._instance}/realtime/alarms"
        try:
            response = httpx2.get(url, timeout=self._timeout_s)
            response.raise_for_status()
            return {
                alarm["id"]["name"]: _LEVELS[alarm["severity"]]
                for alarm in response.json().get("alarms", [])
                if alarm.get("type") == "EVENT"
                and _qualified(alarm["id"]).startswith(f"{OPS_EVENTS}/")
                and not alarm.get("processOK", False)
            }
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("Yamcs's active alarms can't be read (%s)", error)
            return None

    def post_event(self, severity: EventSeverity, event_type: str, message: str) -> bool:
        """Post an ops event; return whether Yamcs took it.

        WARNING and CRITICAL raise an alarm named by `event_type`; INFO puts it back to normal.
        """
        url = f"{self._base_url}/api/archive/{self._instance}/events"
        body = {"source": "ops", "type": event_type, "severity": severity, "message": message}
        try:
            httpx2.post(url, json=body, timeout=self._timeout_s).raise_for_status()
        except httpx2.HTTPError as error:
            logger.warning("Yamcs refused the %s event %s (%s)", severity, event_type, error)
            return False
        return True

    def onboard_offset(self) -> MeasuredOffset | None:
        """Return the onboard clock's offset from the newest live Housekeeping; None if none."""
        url = (
            f"{self._base_url}/api/processors/{self._instance}/realtime/parameters/BALKAN2/HK_COUNT"
        )
        try:
            response = httpx2.get(url, timeout=self._timeout_s)
            response.raise_for_status()
            value = response.json()
            if "generationTime" not in value:
                return None
            return onboard_offset_of(value)
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("Yamcs's newest Housekeeping can't be read (%s)", error)
            return None

    def set_onboard_offset(self, seconds: float) -> bool:
        """Set ONBOARD_OFFSET in the realtime processor; return whether Yamcs took it."""
        url = (
            f"{self._base_url}/api/processors/{self._instance}/realtime/parameters"
            "/BALKAN2/ONBOARD_OFFSET"
        )
        try:
            httpx2.put(
                url, json={"type": "DOUBLE", "doubleValue": seconds}, timeout=self._timeout_s
            ).raise_for_status()
        except httpx2.HTTPError as error:
            logger.warning("Yamcs didn't take ONBOARD_OFFSET (%s)", error)
            return False
        return True

    def packets_since(self, name: str, start: datetime) -> list[ArchivedPacket] | None:
        """Return the archived packets of container `name` since `start`; None if unreadable.

        By generation time, oldest first, so a report a later Pass brings down slots into place.
        """
        url = f"{self._base_url}/api/archive/{self._instance}/packets"
        params: dict[str, str | int] = {
            "name": name,
            "start": start.isoformat().replace("+00:00", "Z"),
            "order": "asc",
            "limit": 100,
        }
        packets: list[ArchivedPacket] = []
        try:
            for _ in range(PAGES_AT_MOST):
                response = httpx2.get(url, params=params, timeout=self._timeout_s)
                response.raise_for_status()
                page = response.json()
                packets.extend(_archived_packet(entry) for entry in page.get("packet", []))
                token = page.get("continuationToken")
                if not token:
                    break
                params["next"] = token
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("Yamcs's archived %s packets can't be read (%s)", name, error)
            return None
        return packets

    def extract(self, name: str, packet: ArchivedPacket) -> dict[str, object] | None:
        """Return `packet`'s values by parameter, decoded by Yamcs; None if it can't be read.

        Yamcs decodes it by the XTCE database, so the layout stays in one place.
        """
        generated = packet.generated_at.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        url = (
            f"{self._base_url}/api/archive/{self._instance}/packets/"
            f"{quote(name, safe='')}/{generated}/{packet.sequence_number}:extract"
        )
        try:
            response = httpx2.get(url, timeout=self._timeout_s)
            response.raise_for_status()
            return {
                value["parameter"]["name"]: _plain(value["engValue"])
                for value in response.json().get("parameterValues", [])
            }
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("Yamcs can't extract a %s packet (%s)", name, error)
            return None

    def file_transfers(self, start: datetime) -> list[FileTransfer] | None:
        """Return the File Downlinks created since `start`; None if Yamcs can't be read."""
        url = f"{self._base_url}/api/filetransfer/{self._instance}/cfdp/transfers"
        try:
            response = httpx2.get(
                url,
                params={"start": start.isoformat().replace("+00:00", "Z"), "limit": 500},
                timeout=self._timeout_s,
            )
            response.raise_for_status()
            return [
                FileTransfer(
                    id=entry["id"],
                    state=entry["state"],
                    bucket=entry.get("bucket", ""),
                    object_name=entry.get("objectName", ""),
                    total_size=int(entry.get("totalSize", 0)),
                    size_transferred=int(entry.get("sizeTransferred", 0)),
                    created_at=datetime.fromisoformat(entry["creationTime"]),
                    transaction=int(entry["transactionId"]["sequenceNumber"]),
                )
                for entry in response.json().get("transfers", [])
                if entry.get("direction") == "DOWNLOAD"
            ]
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("Yamcs's file transfers can't be read (%s)", error)
            return None

    def resume_transfer(self, transfer_id: str) -> bool:
        """Resume a paused File Downlink; return whether Yamcs took it."""
        url = f"{self._base_url}/api/filetransfer/{self._instance}/cfdp/transfers/{transfer_id}"
        try:
            httpx2.post(f"{url}:resume", timeout=self._timeout_s).raise_for_status()
        except httpx2.HTTPError as error:
            logger.warning("Yamcs didn't resume File Downlink %s (%s)", transfer_id, error)
            return False
        return True

    def send_automatic(self, name: str, arguments: dict[str, str], station: str) -> str | None:
        """Send an Automatic Pass's Command now; return its id, or None if it didn't go.

        `station`, the uplink station, is its comment in the command history, for S17 to name.

        Every Command waits in the held next-pass queue, so this one is accepted by its id at once,
        as the browser's Send does, and the Operator's stay held. One that can't be accepted is
        rejected, so it is never left among them.
        """
        realtime = f"{self._base_url}/api/processors/{self._instance}/realtime"
        try:
            issued = httpx2.post(
                f"{realtime}/commands/BALKAN2/{name}",
                json={
                    "args": arguments,
                    "origin": AUTOMATIC_PASS,
                    "sequenceNumber": next(self._sequence_numbers),
                    "comment": station,
                },
                timeout=self._timeout_s,
            )
            issued.raise_for_status()
            command_id = issued.json()["id"]
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("Yamcs didn't take the Automatic Pass's %s (%s)", name, error)
            return None
        held = f"{self._held_queue()}/{quote(command_id, safe='')}"
        try:
            httpx2.post(f"{held}:accept", timeout=self._timeout_s).raise_for_status()
        except httpx2.HTTPError as error:
            logger.warning("Yamcs didn't release the Automatic Pass's %s (%s)", name, error)
            self.reject_held([command_id])
            return None
        return command_id

    def reject_held(self, command_ids: list[str]) -> bool:
        """Take held Commands out of the next-pass queue; return whether they are all out of it.

        One already gone, released or lost to a restart of Yamcs, is out of it too. The queue is
        read first: Yamcs answers 500 to a reject of a Command it doesn't hold.
        """
        held = self.held_command_ids()
        if held is None:
            return False
        out = True
        for command_id in (each for each in command_ids if each in held):
            try:
                httpx2.post(
                    f"{self._held_queue()}/{quote(command_id, safe='')}:reject",
                    timeout=self._timeout_s,
                ).raise_for_status()
            except httpx2.HTTPError as error:
                logger.error("Held Command %s is left in the queue (%s)", command_id, error)
                out = False
        return out

    def issue(
        self,
        name: str,
        arguments: CommandArguments,
        run_at: datetime | None,
        *,
        by: MadeBy | None,
    ) -> str:
        """Put the Operator's Command in the next-pass queue, and return its id."""
        body: dict[str, object] = {
            "args": arguments,
            "sequenceNumber": next(self._sequence_numbers),
        }
        if by is not None:
            body["origin"] = origin_of(by)
        if run_at is not None:
            # Yamcs wraps a Command with this option in a TC[11,4] insert for the Onboard Schedule.
            # A TIMESTAMP value would be Yamcs's own time, 37 leap seconds off, so it goes as text.
            at = run_at.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            body["extra"] = {"pus11ScheduleAt": {"type": "STRING", "stringValue": at}}
        issued = self._ask(f"realtime/commands/BALKAN2/{quote(name, safe='')}", body)
        command_id = issued.get("id")
        if not isinstance(command_id, str):
            raise YamcsUnreachable("Yamcs took the Command and didn't say its id.")
        return command_id

    def release_held(self, command_id: str) -> None:
        """Send a Command held in the next-pass queue."""
        self._change_held(command_id, "accept")

    def remove_held(self, command_id: str) -> None:
        """Take one of the Operator's Commands out of the next-pass queue."""
        self._change_held(command_id, "reject")

    def change_alarm(
        self, alarm: ActiveAlarm, action: AlarmAction, settings: AlarmSettings
    ) -> None:
        """Acknowledge, shelve or unshelve an active alarm."""
        self._ask(f"{alarm.processor}/alarms{quote(alarm.name)}/{alarm.seq_num}:{action}", settings)

    def _change_held(self, command_id: str, action: Literal["accept", "reject"]) -> None:
        held = self.held_command_ids()
        if held is None:
            raise YamcsUnreachable("Yamcs isn't responding.")
        # Yamcs answers 500, with no reason, about a Command it doesn't hold.
        if command_id not in held:
            raise YamcsRefused("That Command isn't in the next-pass queue any more.")
        self._ask(f"realtime/queues/next-pass/commands/{quote(command_id, safe='')}:{action}", None)

    def _ask(self, path: str, body: dict | None) -> dict:
        """Ask one of the instance's processors for a change; raise with Yamcs's own reason."""
        url = f"{self._base_url}/api/processors/{self._instance}/{path}"
        try:
            response = httpx2.post(url, json=body, timeout=self._timeout_s)
        except httpx2.HTTPError as error:
            raise YamcsUnreachable("Yamcs isn't responding.") from error
        try:
            answer = response.json() if response.content else {}
        except ValueError:
            answer = {}
        if not isinstance(answer, dict):
            answer = {}
        if response.is_success:
            return answer
        reason = answer.get("msg")
        if response.status_code >= 500 and not reason:
            raise YamcsUnreachable(f"Yamcs failed (HTTP {response.status_code}).")
        raise YamcsRefused(reason or f"Yamcs refused (HTTP {response.status_code}).")

    def _held_queue(self) -> str:
        return (
            f"{self._base_url}/api/processors/{self._instance}/realtime/queues/next-pass/commands"
        )

    def newest_dumped_in(self, start: datetime, end: datetime) -> datetime | None:
        """Return when the newest dumped sample in [`start`, `end`) was recorded.

        `start` when none was; None when the archive can't be read. Yamcs filters by the link,
        so the live packets of the Passes since are never read.
        """
        url = f"{self._base_url}/api/archive/{self._instance}/packets"
        params: dict[str, str | int] = {
            "name": HOUSEKEEPING,
            "start": start.isoformat().replace("+00:00", "Z"),
            "stop": end.isoformat().replace("+00:00", "Z"),
            "order": "desc",
            "limit": 1,
            "filter": f'link = "{DUMP_LINK}"',
        }
        try:
            response = httpx2.get(url, params=params, timeout=self._timeout_s)
            response.raise_for_status()
            newest = response.json().get("packet", [])
            return datetime.fromisoformat(newest[0]["generationTime"]) if newest else start
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("Yamcs's archived Housekeeping can't be read (%s)", error)
            return None

    def received_value(self, parameter: str) -> ReceivedValue | None:
        """Return `parameter`'s newest realtime value; None if it has none or can't be read.

        From the realtime processor only, so a sample a Dump brings down late never counts: it
        goes to the `dump` processor.
        """
        realtime = f"{self._base_url}/api/processors/{self._instance}/realtime"
        url = f"{realtime}/parameters/BALKAN2/{parameter}"
        try:
            response = httpx2.get(url, timeout=self._timeout_s)
            response.raise_for_status()
            entry = response.json()
            if "engValue" not in entry:
                return None
            value = _value(entry["engValue"])
            if not isinstance(value, float | int | str) or isinstance(value, bool):
                return None
            # Yamcs gives 64-bit integers as text, so they survive JSON; a label stays text.
            if entry["engValue"].get("type") in ("UINT64", "SINT64"):
                value = int(value)
            return ReceivedValue(
                value=value, received_at=datetime.fromisoformat(entry["acquisitionTime"])
            )
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("Yamcs's value of %s can't be read (%s)", parameter, error)
            return None


def _archived_packet(entry: dict) -> ArchivedPacket:
    return ArchivedPacket(
        generated_at=datetime.fromisoformat(entry["generationTime"]),
        sequence_number=int(entry["sequenceNumber"]),
    )


def value_range(entry: dict) -> ValueRange:
    """One of Yamcs's value ranges; of several values in one range, the most sampled."""
    _, most_sampled = max(
        zip(entry["counts"], entry["engValues"], strict=True), key=lambda pair: pair[0]
    )
    return ValueRange(
        start=datetime.fromisoformat(entry["start"]),
        value=str(_value(most_sampled)),
        samples=sum(entry["counts"]),
    )
