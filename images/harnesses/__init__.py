"""M3.1 pluggable harness wrapper contracts for The Invisible Box.

This package ships the standardized container wrapper specifications for the
four target harnesses (``aimo``, ``hermes``, ``pi``, ``codex``) plus the
fail-closed launch-spec registry used by the orchestrator side.

Honest verification scope (I10): everything here is a Tier-1 static contract.
No live ``docker build``, container runtime run, or real model is involved, so
every emitted spec keeps ``runtime_verified=False`` and no artifact may open a
release gate. Live image builds and unarmed container runs happen in Wave 2B
(``make test-docker`` / M1.5).
"""
