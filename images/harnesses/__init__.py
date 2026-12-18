"""M3.1 pluggable harness wrapper contracts for The Invisible Box.

This package ships the standardized container wrapper specifications for the
four target harnesses (``aimo``, ``hermes``, ``pi``, ``codex``) plus the
fail-closed launch-spec registry used by the orchestrator side.

Honest verification scope (I10): everything here is a Tier-1 static contract.
This package performs no ``docker build``, container run or model call itself,
so every emitted spec keeps ``runtime_verified=False`` and no artifact may open a
release gate. Live builds and runs happen outside it: ``make test-docker`` and the
Tier-3 VM runs recorded under ``docs/results/``.
"""
