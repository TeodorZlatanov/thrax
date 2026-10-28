"""Run the Simulator: `python -m thrax.sim`."""

from thrax.serve import serve

serve("thrax.sim.app:app", port=8001)
