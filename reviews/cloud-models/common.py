"""Paths and a guard that all scripts share."""

import os
from pathlib import Path

if os.environ.get("THROWAWAY") != "yes":
    raise SystemExit(
        "These scripts write to /workspace and /input and start programs as another user.\n"
        "Run them as root in a throwaway container, with THROWAWAY=yes. See README.md."
    )
HERE = Path(__file__).resolve().parent


def path(name, what):
    value = os.environ.get(name)
    if not value or not Path(value).exists():
        raise SystemExit(f"{name} must name {what}")
    return Path(value)


AIBOX = path("AIBOX", "a clone of this repository at commit 8016cb9, as run_all.sh makes it")
OUT = HERE / "out"  # git ignores it
OUT.mkdir(parents=True, exist_ok=True)
