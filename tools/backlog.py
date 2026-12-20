"""Build a self-contained, read-only HTML view of the roadmap."""
import json
from pathlib import Path
from tools.traceability import ROOT, rows


def build():
    roadmap = rows("ROADMAP.md", r"M\d+\.\d+", 6)
    pages = {"Roadmap M0–M4": [dict(
        id=key,
        title=title,
        detail=detail,
        badge=status,
        meta=milestone,
        refs=[r.strip() for r in refs.split(",") if r.strip()],
    ) for key, (status, milestone, title, detail, refs) in roadmap.items()]}
    data = json.dumps(pages, ensure_ascii=False).replace("<", "\\u003c")
    template = Path(__file__).with_name("backlog.html.in").read_text(encoding="utf-8")
    return template.replace("@@DATA@@", data)


if __name__ == "__main__":
    target = ROOT / "out" / "AI-Agent-Sandbox-roadmap.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(build(), encoding="utf-8")
    print(target)
