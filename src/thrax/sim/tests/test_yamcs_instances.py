"""The Yamcs test instances, which `./manage.py test-yamcs` writes to, mirror the app's."""

from pathlib import Path

import yaml

YAMCS_ETC = Path(__file__).parents[3] / "yamcs" / "src" / "main" / "yamcs" / "etc"


def instance(name: str) -> dict:
    return yaml.safe_load((YAMCS_ETC / f"yamcs.{name}.yaml").read_text())


LINKS = ["UDP_FRAME_IN", "UDP_FRAME_OUT", "SBAND_FRAME_IN"]


def bucket_of(config: dict) -> dict:
    """The CFDP service's arguments, whose bucket is each instance's own."""
    [found] = [service["args"] for service in config["services"] if service.get("name") == "cfdp"]
    return found


def with_buckets_of(config: dict, other: dict) -> None:
    """Give `config` the bucket of `other`, once each has its own."""
    assert bucket_of(config)["incomingBucket"] != bucket_of(other)["incomingBucket"]
    bucket_of(config)["incomingBucket"] = bucket_of(other)["incomingBucket"]


def link(config: dict, name: str) -> dict:
    [found] = [link for link in config["dataLinks"] if link["name"] == name]
    return found


def without_event_relay(config: dict) -> dict:
    """Take out the service only an instance restarted by itself, for each run, needs."""
    config["services"].remove({"class": "org.thrax.yamcs.EventStreamRelay"})
    return config


def test_the_test_instance_is_the_apps_with_its_own_ports():
    app = instance("thrax")
    test = instance("thrax-test")

    assert link(app, "UDP_FRAME_IN")["port"] != link(test, "UDP_FRAME_IN")["port"]
    assert link(app, "UDP_FRAME_OUT")["port"] != link(test, "UDP_FRAME_OUT")["port"]
    # The tests run in Yamcs's own network namespace and catch the test instance's Commands there.
    assert link(test, "UDP_FRAME_OUT")["host"] == "localhost"
    for name in LINKS:
        for key in ["host", "port"]:
            if key in link(app, name):
                link(test, name)[key] = link(app, name)[key]
    with_buckets_of(test, app)
    assert test == app


def test_the_simulation_time_test_instance_is_the_test_instance_on_simulation_time():
    test = instance("thrax-test")
    scenario_test = without_event_relay(instance("thrax-scenario-test"))

    assert scenario_test.pop("timeService") == {"class": "org.yamcs.time.SimulationTimeService"}
    [realtime] = [
        service["args"]
        for service in scenario_test["services"]
        if service.get("args", {}).get("name") == "realtime"
    ]
    assert realtime["type"] == "scenario-realtime"
    realtime["type"] = "realtime"
    ports = {link(config, name)["port"] for config in (test, scenario_test) for name in LINKS}
    assert len(ports) == 6
    for name in LINKS:
        link(scenario_test, name)["port"] = link(test, name)["port"]
    with_buckets_of(scenario_test, test)
    assert scenario_test == test


def test_the_scenario_instance_is_the_apps_on_simulation_time_with_its_own_links():
    app = instance("thrax")
    scenario = without_event_relay(instance("thrax-scenario"))
    scenario_test = instance("thrax-scenario-test")

    # Frames come in on a port of their own; Commands go to the Scenario's own emulator.
    assert link(scenario, "UDP_FRAME_IN")["port"] != link(app, "UDP_FRAME_IN")["port"]
    assert link(scenario, "UDP_FRAME_OUT")["host"] == "scenario-stations"
    assert scenario["timeService"] == scenario_test["timeService"]
    for name in LINKS:
        link(scenario, name).update(
            {key: value for key, value in link(app, name).items() if key in ("host", "port")}
        )
    scenario.pop("timeService")
    [realtime] = [
        service["args"]
        for service in scenario["services"]
        if service.get("args", {}).get("name") == "realtime"
    ]
    assert realtime["type"] == "scenario-realtime"
    realtime["type"] = "realtime"
    with_buckets_of(scenario, app)
    assert scenario == app


def test_a_scenario_realtime_processor_is_realtime_without_persisted_values():
    processors = yaml.safe_load((YAMCS_ETC / "processor.yaml").read_text())
    realtime = processors["realtime"]

    assert realtime["config"].pop("persistParameters") is True
    assert processors["scenario-realtime"] == realtime


def test_the_server_runs_every_instance():
    server = yaml.safe_load((YAMCS_ETC / "yamcs.yaml").read_text())

    assert server["instances"] == [
        "thrax",
        "thrax-scenario",
        "thrax-test",
        "thrax-scenario-test",
        "thrax-replay",
        "thrax-replay-test",
        "thrax-replay-esa",
        "thrax-replay-esa-test",
    ]


def test_the_replay_instances_decode_catsat_and_can_send_nothing():
    for name in ("thrax-replay", "thrax-replay-test"):
        instance = yaml.safe_load((YAMCS_ETC / f"yamcs.{name}.yaml").read_text())

        assert [link["class"] for link in instance["dataLinks"]] == ["org.yamcs.tctm.UdpTmDataLink"]
        assert instance["mdb"] == [{"type": "xtce", "spec": "mdb/catsat.xml"}]
        assert "tc" not in instance["streamConfig"]


def test_the_esa_instances_take_values_and_can_send_nothing():
    for name in ("thrax-replay-esa", "thrax-replay-esa-test"):
        instance = yaml.safe_load((YAMCS_ETC / f"yamcs.{name}.yaml").read_text())

        assert "dataLinks" not in instance
        assert instance["mdb"] == [{"type": "xtce", "spec": "mdb/esa.xml"}]
        assert "tc" not in instance["streamConfig"]
