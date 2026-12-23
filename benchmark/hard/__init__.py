"""The hard benchmark tasks S6a to S9 (docs/harness-benchmark.md, "Hard tasks").

Each module describes its tasks as plain data. `benchmark/fixtures.py` turns them into fixtures:

  files     what the client gets: TASK.md goes to /input, the rest to /workspace
  judge     what decides, in the format of orchestrator/judge.py. The client never sees it.
"""
from benchmark.hard import s6, s7, s8, s9

TASKS = {**s6.TASKS, **s7.TASKS, **s8.TASKS, **s9.TASKS}
