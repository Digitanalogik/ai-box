"""Local W01 setup and handoff checks. Never merges, rewrites, pushes or deletes."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BASE = "w01/base"
OUTPUTS = {
    "sensor": ("sensor/gvisor/coverage.md",),
    "receiver": ("observe/journal.py",),
    "contracts": ("contracts/decision.schema.json", "contracts/action_receipt.schema.json"),
}
OPTIONAL = {"sensor": {"tools/runsc_preflight.py"}}


def required(role):
    return {*OUTPUTS[role], f"tests/test_w01_{role}.py", f"docs/handoffs/w01/{role}.md"}


def allowed(role):
    return required(role) | OPTIONAL.get(role, set())


def git(*args, cwd=ROOT):
    raw = subprocess.check_output(["git", "--no-replace-objects", *args], cwd=cwd)
    return os.fsdecode(raw).rstrip("\n")


def ensure(ok, message):
    if not ok:
        raise ValueError(message)


def head(branch):
    name = "refs/heads/" + branch
    refs = git("for-each-ref", "--format=%(refname) %(objectname)", name)
    return next((s.split(" ")[1] for s in refs.splitlines() if s.startswith(name + " ")), None)


def clean(path):
    ensure(not git("status", "--porcelain=v1", "--untracked-files=all", cwd=path),
           f"{path} sisältää keskeneräisiä muutoksia.")
    for name in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-apply",
                 "rebase-merge", "sequencer", "BISECT_LOG"):
        marker = path / git("rev-parse", "--git-path", name, cwd=path)
        ensure(not marker.exists(), f"{path} keskeneräinen Git-operaatio ({name}).")


def path_for(role):
    return ROOT.with_name(f"{ROOT.name}-w01-{role}")


def existing():
    result = {}
    for entry in git("worktree", "list", "--porcelain", "-z").split("\0\0"):
        parts = entry.split("\0")
        if parts[0].startswith("worktree "):
            location = Path(parts[0][9:])
            branch = next((p.removeprefix("branch refs/heads/") for p in parts
                           if p.startswith("branch refs/heads/")), "")
            result[location] = branch
    return result


def same_tree(role, trees):
    path = path_for(role)
    branch = f"w01/{role}"
    ensure(trees.get(path) == branch and path.is_dir() and not path.is_symlink(),
           f"{path} ei ole haaran {branch} odotettu worktree.")
    ensure(git("symbolic-ref", "--short", "HEAD", cwd=path) == branch,
           f"Tarkista työhaara {path}.")
    ensure(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=path)
           == git("rev-parse", "--path-format=absolute", "--git-common-dir"),
           f"Väärä paikallinen repo {path}.")


def start(apply):
    trees = existing()
    current = trees.get(ROOT)
    ensure(current in {"master", "main"}, "Aja päätyöpuusta haaralla master tai main.")
    clean(ROOT)
    base = git("rev-parse", "HEAD")
    pin = head(BASE)
    ensure(pin in (None, base), "W01 on jo sidottu toiseen lähtöcommittiin.")
    ensure(BASE not in trees.values(), "Lähtöhaara on varattu vertailulle.")
    pending = []
    # Check all collisions before creating any refs. Never adopt an unknown folder.
    for role in OUTPUTS:
        path, branch = path_for(role), f"w01/{role}"
        occupied = os.path.lexists(path) or path in trees or head(branch) is not None
        if occupied:
            ensure(pin is not None, f"Polku tai haara on jo käytössä: {path} / {branch}")
            same_tree(role, trees)
            git("merge-base", "--is-ancestor", base, head(branch))
        else:
            pending.append((path, branch))
        print("säilytä" if occupied else "luo", branch, path, flush=True)
    print(f"{current} → {BASE}  {base}", flush=True)
    if apply:
        if pin is None:
            git("branch", "--no-track", BASE, base)
        for path, branch in pending:
            git("worktree", "add", "--no-track", "-b", branch, str(path), base)


def check(role):
    """Report one exact tip. A clean path list is not a code review."""
    base, branch, path = head(BASE), f"w01/{role}", path_for(role)
    ensure(base, "Lähtöhaara puuttuu.")
    trees = existing()
    ensure(trees.get(ROOT) in ("master", "main") and git("rev-parse", "HEAD") == base,
           "Tarkista luovutukset alkuperäisestä päähaarasta ennen yhdistämistä.")
    clean(ROOT)
    same_tree(role, trees)
    clean(path)
    sha = head(branch)
    ensure(sha and sha != base, f"{branch} ei sisällä toimitusta.")
    git("merge-base", "--is-ancestor", base, sha)
    span = f"{base}..{sha}"
    ensure(not git("rev-list", "--merges", span), f"{branch} sisältää yhdistämisen.")
    # Inspect intermediate commits too, including both ends of a rename.
    changed = set(git("log", "--format=", "--name-only", "--no-renames", "-z",
                      span).split("\0")) - {""}
    extra = changed - allowed(role)
    ensure(not extra, f"{branch} ylitti työnjaon: {sorted(extra)!r}")
    final = set(git("diff", "--name-only", "--no-renames", "-z", base, sha).split("\0")) - {""}
    missing = required(role) - final
    ensure(not missing, f"{branch} puuttuvat tiedostot: {sorted(missing)!r}")
    for name in final:
        entry = git("ls-tree", sha, "--", name)
        ensure(entry.startswith("100644 blob ") and int(git("cat-file", "-s", f"{sha}:{name}")) > 0,
               f"{branch} vaatii tavallisen, ei-tyhjän tiedoston: {name}")
    git("diff", "--check", base, sha)
    ensure(head(branch) == sha and head(BASE) == base, "Haara muuttui tarkistuksen aikana.")
    return sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["plan", "start", "check"])
    parser.add_argument("role", nargs="?", choices=list(OUTPUTS))
    args = parser.parse_args()
    if args.command == "check":
        if args.role:
            print(check(args.role))
        else:
            for role in OUTPUTS:
                print(role, check(role))
    else:
        if args.role:
            parser.error("Valitse rooli vain check-komennolle.")
        start(args.command == "start")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"W01 keskeytetty. {error}")
