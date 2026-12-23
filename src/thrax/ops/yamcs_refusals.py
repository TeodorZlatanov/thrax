"""What the Operator is told when Yamcs doesn't do what they asked."""

from collections.abc import Generator
from contextlib import contextmanager

from fastapi import HTTPException

from thrax.ops.yamcs_client import YamcsRefused, YamcsUnreachable


@contextmanager
def yamcs_refusals() -> Generator[None]:
    """Answer 409 with Yamcs's own reason when it refuses, and 503 when it doesn't respond."""
    try:
        yield
    except YamcsRefused as refused:
        raise HTTPException(409, str(refused)) from refused
    except YamcsUnreachable as unreachable:
        raise HTTPException(503, str(unreachable)) from unreachable
