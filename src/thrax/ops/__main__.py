"""Run the ops service: `python -m thrax.ops`."""

from thrax.serve import serve

serve("thrax.ops.app:app", port=8004)
