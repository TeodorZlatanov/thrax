"""Run the Simulator: `python -m thrax.sim`; THRAX_SCENARIO=1 runs its Scenario form."""

import os

from thrax.serve import serve

if os.environ.get("THRAX_SCENARIO") == "1":
    serve("thrax.sim.scenario_app:app", port=8001)
else:
    serve("thrax.sim.app:app", port=8001)
