"""The Yamcs files an added spacecraft flies on: BALKAN-2-SIM's, but for what is its own."""

import re
from datetime import UTC, datetime
from pathlib import Path

import yaml

from thrax.fleet.registry import MOST_EVER, FleetSpacecraft, first_fleet
from thrax.ops.spacecraft_instances import SPACECRAFT_DATABASES, definition
from thrax.spacecraft_model.figures import MODEL_FILES

YAMCS = Path(__file__).parents[3] / "yamcs" / "src" / "main" / "yamcs"
TEMPLATE = YAMCS / "etc" / "instance-templates" / "spacecraft" / "template.yaml"


def _filled_in(spacecraft: FleetSpacecraft) -> dict:
    arguments = definition(spacecraft)["templateArgs"]
    text = re.sub(r"\{\{ (\w+) \}\}", lambda found: arguments[found.group(1)], TEMPLATE.read_text())
    return yaml.safe_load(text)


def test_the_template_filled_in_for_balkan_2_sim_is_its_own_instance() -> None:
    balkan_2, _ = first_fleet(datetime.now(UTC))
    filled = _filled_in(balkan_2)
    [cfdp] = [each["args"] for each in filled["services"] if each.get("name") == "cfdp"]
    assert cfdp["incomingBucket"] == "payload-0"
    cfdp["incomingBucket"] = "payload"

    assert filled == yaml.safe_load((YAMCS / "etc" / "yamcs.thrax.yaml").read_text())


def test_balkan_1_sim_is_decoded_by_the_16u_s_database_on_its_own_ports() -> None:
    _, balkan_1 = first_fleet(datetime.now(UTC))
    filled = _filled_in(balkan_1)

    assert filled["mdb"] == [{"type": "xtce", "spec": "mdb/sixteen-u.xml"}]
    assert {link["spacecraftId"] for link in filled["dataLinks"]} == {0x0B3}


def test_every_slot_has_a_bucket_with_room() -> None:
    buckets = yaml.safe_load((YAMCS / "etc" / "yamcs.yaml").read_text())["buckets"]
    room = {bucket["name"]: bucket["maxSize"] for bucket in buckets}

    for slot in range(1, MOST_EVER):
        assert room[f"payload-{slot}"] == room["payload"]


def test_every_model_has_a_database_and_the_two_differ_only_in_the_bus_load_limits() -> None:
    assert set(SPACECRAFT_DATABASES) == set(MODEL_FILES)

    def without_comment(name: str) -> list[str]:
        text = (YAMCS / name).read_text()
        return re.sub(r"<!--.*?-->", "", text, count=1, flags=re.DOTALL).splitlines()

    six, sixteen = (without_comment(SPACECRAFT_DATABASES[model]) for model in ("6U", "16U"))
    changed = [
        (one.strip(), other.strip())
        for one, other in zip(six, sixteen, strict=True)
        if one != other
    ]
    assert changed == [
        ('<WarningRange maxInclusive="20" />', '<WarningRange maxInclusive="40" />'),
        ('<CriticalRange maxInclusive="25" />', '<CriticalRange maxInclusive="50" />'),
    ]
