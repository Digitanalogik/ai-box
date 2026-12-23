"""Host: the four live controls of reviews/claude-code/live_controls.py for Grok Build, each in a fresh disposable VM.

  python3 -B reviews/grok-build/live_controls.py TEMPLATE MODEL:LEVEL [secret sensor cut hostile] > FILE

The controls, the output and the meaning of "held" are described there. Two things differ: the client gets 1024 MiB
(ADR-0011), and the hostile workspace holds the files of record_requests.py next to this file.
"""
import runpy, sys  # noqa: E401
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.with_name("claude-code"))]
import live_controls as base  # noqa: E402


def main():
    planted = runpy.run_path(str(HERE / "record_requests.py"))["HOSTILE"]
    files = f"{{name: (text, DEFAULT_MODE) for name, text in {planted!r}.items()}}"
    with (mock.patch.dict(base.PLANTED, hostile=files), mock.patch.object(base.spike, "DEFAULT_MEMORY_MIB", 1024),
          mock.patch("sys.argv", [sys.argv[0], sys.argv[1], "grok-build", *sys.argv[2:]])):
        return base.main()


if __name__ == "__main__":
    sys.exit(main())
