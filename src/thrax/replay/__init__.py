"""Replay: real spacecraft's recorded telemetry, played back read-only (milestone 8).

The replay service fetches CatSat's Frames from SatNOGS, keeps each stretch, and feeds an opened
one into Yamcs's thrax-replay instance, which decodes it through CatSat's own spacecraft database.
"""
