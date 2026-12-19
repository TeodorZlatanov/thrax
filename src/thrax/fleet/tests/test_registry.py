"""The fleet's file: what each spacecraft is given, and what survives a bad file."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from thrax.fleet.registry import (
    BALKAN_1,
    BALKAN_2,
    MOST_EVER,
    FleetFile,
    FleetSpacecraft,
    first_fleet,
    flying,
)

NOW = datetime(2026, 12, 19, 10, tzinfo=UTC)


def _spacecraft(slot: int, norad_id: int = 50_000) -> FleetSpacecraft:
    return FleetSpacecraft(
        norad_id=norad_id + slot,
        name=f"TEST-{slot}-SIM",
        colour="teal",
        model="6U",
        slot=slot,
        added_at=NOW,
    )


def test_balkan_2_sim_keeps_the_addresses_and_records_it_had_alone() -> None:
    balkan_2 = first_fleet(NOW)[0]

    assert balkan_2.norad_id == BALKAN_2
    assert balkan_2.spacecraft_id == 0x0B2
    assert balkan_2.ports.yamcs_frames == 10015
    assert (balkan_2.yamcs_instance, balkan_2.mission) == ("thrax", "live")
    assert balkan_2.folder_in(Path("/state")) == Path("/state")


def test_every_spacecraft_has_its_own_ports_id_instance_and_records() -> None:
    fleet = [_spacecraft(slot) for slot in range(MOST_EVER)]
    ports = [port for each in fleet for port in each.ports.model_dump().values()]

    assert len(set(ports)) == len(ports)
    assert len({each.spacecraft_id for each in fleet}) == MOST_EVER
    assert len({each.yamcs_instance for each in fleet}) == MOST_EVER
    assert len({each.mission for each in fleet}) == MOST_EVER
    # A CCSDS spacecraft ID has ten bits.
    assert max(each.spacecraft_id for each in fleet) < 1 << 10


def test_the_first_start_writes_both_balkans(tmp_path: Path) -> None:
    file = FleetFile(tmp_path)

    assert file.read() is None
    assert [each.norad_id for each in file.load_or_start(NOW)] == [BALKAN_2, BALKAN_1]
    assert file.read() == first_fleet(NOW)


def test_an_unreadable_file_is_kept_aside(tmp_path: Path) -> None:
    (tmp_path / "fleet.json").write_text("{not json")

    assert len(FleetFile(tmp_path).load_or_start(NOW)) == 2

    aside = next(tmp_path.glob("fleet.unreadable-*"))
    assert aside.read_text() == "{not json"


def test_a_retired_spacecraft_is_not_flying() -> None:
    gone = _spacecraft(1).model_copy(update={"retired_at": NOW})

    assert flying([_spacecraft(2), gone, _spacecraft(0)]) == [_spacecraft(0), _spacecraft(2)]


def test_a_name_without_sim_is_refused() -> None:
    with pytest.raises(ValidationError):
        FleetSpacecraft.model_validate({**_spacecraft(1).model_dump(), "name": "BALKAN-3"})


def test_a_file_the_disk_will_not_give_is_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = FleetFile(tmp_path)
    flown = [*first_fleet(NOW), _spacecraft(2)]
    file.write(flown)

    def fail(_: Path) -> bytes:
        raise OSError("Input/output error")

    with monkeypatch.context() as patched:
        patched.setattr(Path, "read_bytes", fail)
        with pytest.raises(OSError, match="Input/output"):
            file.load_or_start(NOW)

    assert file.load_or_start(NOW) == flown


def test_a_fleet_kept_before_imagers_could_be_left_out_has_them(tmp_path: Path) -> None:
    file = FleetFile(tmp_path)
    file.write(first_fleet(NOW))
    kept = json.loads((tmp_path / "fleet.json").read_text())
    for spacecraft in kept:
        del spacecraft["has_imager"]
    (tmp_path / "fleet.json").write_text(json.dumps(kept))

    assert file.read() == first_fleet(NOW)
