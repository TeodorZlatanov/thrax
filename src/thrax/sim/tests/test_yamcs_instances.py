"""The thrax-test Yamcs instance, which `./manage.py test-yamcs` writes to, mirrors the app's."""

from pathlib import Path

import yaml

YAMCS_ETC = Path(__file__).parents[3] / "yamcs" / "src" / "main" / "yamcs" / "etc"


def instance(name: str) -> dict:
    return yaml.safe_load((YAMCS_ETC / f"yamcs.{name}.yaml").read_text())


def link(config: dict, name: str) -> dict:
    [found] = [link for link in config["dataLinks"] if link["name"] == name]
    return found


def test_the_test_instance_is_the_apps_with_its_own_ports():
    app = instance("thrax")
    test = instance("thrax-test")

    assert link(app, "UDP_FRAME_IN")["port"] != link(test, "UDP_FRAME_IN")["port"]
    assert link(app, "UDP_FRAME_OUT")["port"] != link(test, "UDP_FRAME_OUT")["port"]
    # The tests run in Yamcs's own network namespace and catch the test instance's Commands there.
    assert link(test, "UDP_FRAME_OUT")["host"] == "localhost"
    for name in ["UDP_FRAME_IN", "UDP_FRAME_OUT"]:
        for key in ["host", "port"]:
            if key in link(app, name):
                link(test, name)[key] = link(app, name)[key]
    assert test == app


def test_the_server_runs_both_instances():
    server = yaml.safe_load((YAMCS_ETC / "yamcs.yaml").read_text())

    assert server["instances"] == ["thrax", "thrax-test"]
