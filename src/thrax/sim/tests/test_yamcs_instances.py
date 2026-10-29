"""The thrax-test Yamcs instance, which `./manage.py test-yamcs` writes to, mirrors the app's."""

from pathlib import Path

import yaml

YAMCS_ETC = Path(__file__).parents[3] / "yamcs" / "src" / "main" / "yamcs" / "etc"


def instance(name: str) -> dict:
    return yaml.safe_load((YAMCS_ETC / f"yamcs.{name}.yaml").read_text())


def frame_link(config: dict) -> dict:
    [link] = config["dataLinks"]
    return link


def test_the_test_instance_is_the_apps_with_its_own_frame_port():
    app = instance("thrax")
    test = instance("thrax-test")

    assert frame_link(app)["port"] != frame_link(test)["port"]
    frame_link(test)["port"] = frame_link(app)["port"]
    assert test == app


def test_the_server_runs_both_instances():
    server = yaml.safe_load((YAMCS_ETC / "yamcs.yaml").read_text())

    assert server["instances"] == ["thrax", "thrax-test"]
