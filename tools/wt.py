"""Lightweight local Git worktree manager for parallel milestone slices (feat/<slice>)."""
import argparse
from pathlib import Path
import re
import subprocess
import sys

SLICE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")


def git(cwd, *args, check=True):
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise SystemExit(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc


def repo_root(cwd=None):
    return Path(git(cwd, "rev-parse", "--show-toplevel").stdout.strip()).resolve()


def validate_slice(name):
    if not SLICE_RE.fullmatch(name):
        raise SystemExit(f"invalid slice name {name!r}: use lowercase letters, digits, hyphens (2-40 chars)")
    return name


def paths_for(root, slice_name):
    branch = f"feat/{slice_name}"
    wt_dir = root.parent / f"{root.name}-{slice_name}"
    return branch, wt_dir


def cmd_create(root, args):
    slice_name = validate_slice(args.slice)
    branch, wt_dir = paths_for(root, slice_name)
    base_sha = git(root, "rev-parse", "--verify", f"{args.base}^{{commit}}").stdout.strip()
    if wt_dir.exists() or wt_dir.is_symlink():
        raise SystemExit(f"target worktree path already exists: {wt_dir}")
    exists = git(root, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False).returncode == 0
    if exists:
        raise SystemExit(f"branch already exists: {branch}")
    git(root, "worktree", "add", "--no-track", "-b", branch, str(wt_dir), base_sha)
    print(f"Created worktree: {wt_dir}")
    print(f"Branch:           {branch} (base {args.base} @ {base_sha[:12]})")
    print(f"Next:             cd {wt_dir} && make check")


def cmd_list(root, _args):
    print(git(root, "worktree", "list").stdout.rstrip())


def cmd_check(root, args):
    slice_name = validate_slice(args.slice)
    branch, wt_dir = paths_for(root, slice_name)
    if not wt_dir.is_dir():
        raise SystemExit(f"worktree directory not found: {wt_dir}")
    current = git(wt_dir, "branch", "--show-current").stdout.strip()
    if current != branch:
        raise SystemExit(f"expected branch {branch}, found {current or '(detached)'}")
    dirty = git(wt_dir, "status", "--porcelain").stdout.strip()
    if dirty:
        raise SystemExit(f"worktree has uncommitted changes:\n{dirty}")
    base_sha = git(root, "rev-parse", "--verify", f"{args.base}^{{commit}}").stdout.strip()
    head_sha = git(wt_dir, "rev-parse", "HEAD").stdout.strip()
    if git(wt_dir, "merge-base", "--is-ancestor", base_sha, head_sha, check=False).returncode != 0:
        raise SystemExit(f"{branch} is not descended from {args.base} ({base_sha[:12]})")
    merges = git(wt_dir, "rev-list", "--merges", f"{base_sha}..{head_sha}").stdout.strip()
    if merges:
        raise SystemExit(f"{branch} contains merge commits; keep feature branches linear")
    ws = git(wt_dir, "diff", "--check", f"{base_sha}..{head_sha}", check=False)
    if ws.returncode != 0:
        raise SystemExit(f"whitespace errors in {branch}:\n{ws.stdout.strip()}")
    stat = git(wt_dir, "diff", "--stat", f"{base_sha}..{head_sha}").stdout.strip()
    print(head_sha)
    if stat:
        print(stat, file=sys.stderr)


def cmd_remove(root, args):
    slice_name = validate_slice(args.slice)
    branch, wt_dir = paths_for(root, slice_name)
    if not wt_dir.is_dir():
        raise SystemExit(f"worktree directory not found: {wt_dir}")
    dirty = git(wt_dir, "status", "--porcelain").stdout.strip()
    if dirty:
        raise SystemExit(f"refusing to remove dirty worktree {wt_dir}:\n{dirty}")
    merged = git(root, "merge-base", "--is-ancestor", branch, args.base, check=False).returncode == 0
    if not merged and not args.allow_unmerged:
        raise SystemExit(
            f"refusing to remove unmerged branch {branch} (not in {args.base}); "
            "merge first or pass --allow-unmerged"
        )
    git(root, "worktree", "remove", str(wt_dir))
    git(root, "branch", "-D" if args.allow_unmerged else "-d", branch)
    print(f"Removed worktree {wt_dir} and branch {branch}")


def main(argv=None, cwd=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("create", help="create a sibling worktree on feat/<slice>")
    c.add_argument("slice", help="slice identifier, e.g. m1-gateway")
    c.add_argument("--base", default="master", help="base ref (default: master)")

    sub.add_parser("list", help="list active worktrees")

    k = sub.add_parser("check", help="verify a slice worktree is clean, linear, and ready to integrate")
    k.add_argument("slice", help="slice identifier")
    k.add_argument("--base", default="master", help="base ref (default: master)")

    r = sub.add_parser("remove", help="safely remove a merged sibling worktree and its branch")
    r.add_argument("slice", help="slice identifier")
    r.add_argument("--base", default="master", help="base ref to check merge status against (default: master)")
    r.add_argument("--allow-unmerged", action="store_true", help="remove even if not merged into base")

    args = parser.parse_args(argv)
    root = repo_root(cwd)
    {"create": cmd_create, "list": cmd_list, "check": cmd_check, "remove": cmd_remove}[args.cmd](root, args)


if __name__ == "__main__":
    main()
