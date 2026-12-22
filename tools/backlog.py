"""Build a self-contained, read-only HTML view of the roadmap."""
import json
from pathlib import Path
from tools.traceability import ROOT, WORK_ITEM, rows


def build():
    items = [dict(id=key, when=when, title=title, done=done, size=size, refs=refs)
             for key, (when, title, done, size, refs) in rows("ROADMAP.md", WORK_ITEM, 6).items()]
    data = json.dumps(items, ensure_ascii=False).replace("<", "\\u003c")
    template = Path(__file__).with_name("backlog.html.in").read_text(encoding="utf-8")
    return template.replace("@@DATA@@", data)


if __name__ == "__main__":
    target = ROOT / "out" / "AI-Agent-Sandbox-roadmap.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(build(), encoding="utf-8")
    print(target)
