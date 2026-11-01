"""Run the replay service: `python -m thrax.replay`."""

from thrax.serve import serve

serve("thrax.replay.app:app", port=8005)
