"""Run the Ground Station Emulator: `python -m thrax.stations`."""

from thrax.serve import serve

serve("thrax.stations.app:app", port=8003)
