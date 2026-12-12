"""Build a self-contained, read-only Finnish index from the tracked Markdown tables."""
import json
from pathlib import Path
import re
from tools.traceability import ROOT, index


def build():
    decisions, tasks, checks = index()
    pages = {"Työt": [], "Päätökset": [], "Kokeet": []}
    phases = {m[1]: m[2] for m in re.finditer(r"^## Vaihe (\d+) · (.+)$",
              (ROOT / "docs/backlog.md").read_text(encoding="utf-8"), re.M)}
    for key, (state, title, detail, priority, links) in tasks.items():
        pages["Työt"].append(dict(id=key, title=title, detail=detail, badge=state,
            meta=f"{priority}  ·  Vaihe {key[0]}  ·  {phases[key[0]]}",
            refs=links.split(", ") + [c for c, row in checks.items() if row[-1] == key]))
    for key, (refs, title, body, reason, work) in decisions.items():
        pages["Päätökset"].append(dict(id=key, title=title, detail=body, note=reason,
            meta=f"Keskusteluviennin lähderivit {refs}", badge="Päätös", refs=work.split(", ")))
    for key, (name, body, work) in checks.items():
        group = {"B":"B:n testisarja", "A":"A:n skenaario", "G":"A:n rajapinnat"}[key[0]]
        pages["Kokeet"].append(dict(id=key, title=name, detail=body, meta=group,
            badge="Koeehto", refs=[work] + tasks[work][-1].split(", ")))
    data = json.dumps(pages, ensure_ascii=False).replace("<", "\\u003c")
    template = Path(__file__).with_name("backlog.html.in").read_text(encoding="utf-8")
    return template.replace("@@DATA@@", data)


if __name__ == "__main__":
    target = ROOT / "out" / "AI-Agent-Sandbox-v0.3.0-backlog.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(build(), encoding="utf-8")
    print(target)
