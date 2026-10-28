"""Start one Thrax service under Granian."""

import os
from pathlib import Path

from granian import Granian
from granian.constants import Interfaces


def serve(target: str, port: int) -> None:
    """Serve an ASGI app inside its container, reloading on code changes when THRAX_RELOAD=1.

    Args:
        target: The app's import path, e.g. ``"thrax.sim.app:app"``.
        port: The port to listen on inside the container.
    """
    Granian(
        target,
        # All interfaces inside the container; compose publishes only to 127.0.0.1.
        address="0.0.0.0",
        port=port,
        interface=Interfaces.ASGI,
        reload=os.environ.get("THRAX_RELOAD") == "1",
        reload_paths=[Path("src/thrax")],
    ).serve()
