"""BALKAN-2-SIM's Onboard Software: what runs on the onboard computer, kept apart from the physics.

It sees the physics only through readings handed to it and never imports it; an import-linter
contract in `pyproject.toml` enforces this, as real onboard software can't reach into the hardware.
"""
