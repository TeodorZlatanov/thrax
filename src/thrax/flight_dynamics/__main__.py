"""Run Flight Dynamics: `python -m thrax.flight_dynamics`."""

from thrax.serve import serve

serve("thrax.flight_dynamics.app:app", port=8002)
