"""Scenario files written for the ops tests, beside the shipped ones."""

COLD = """\
id: cold
title: Cold
version: 1
purpose: A heater that sticks, and one Fault of two.
start:
  epoch: 2026-10-29T23:40:00Z
  element_set: balkan-2-2026-10-29.json
  state_of_charge_pct: 70
  mode: NOMINAL
  adcs_mode: NADIR
  heater: AUTO
length_hours: 12
faults:
  - kind: heater_stuck
    state: "OFF"
    window: [1, 6]
    recovered_when: { parameter: BAT_T, min: 0 }
  - one_of:
      - { kind: battery_cell_degraded, recovered_when: { parameter: BAT_SOC, min: 40 } }
      - { kind: array_string_lost, recovered_when: { parameter: BAT_SOC, min: 40 } }
    window: [2, 8]
"""
"""Cold: a heater that sticks somewhere in hours 1 to 6, then one Fault of two in hours 2 to 8."""
