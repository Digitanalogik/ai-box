"""Diff gate: baseline vs. final workspace manifests, flagged by RISK_RULES (M1.3 / F09).

The workspace is a two-way channel: whatever an agent leaves here may later run on a
developer machine or in CI. This scanner flags changes that execute automatically
elsewhere and never inspects build caches or git internals.
"""
import fnmatch
import hashlib
import os
import stat

RISK_RULES = [
    ("git_hook", [".git/hooks/*"]),
    ("git_config", [".git/config"]),
    ("ci_pipeline", [".github/workflows/*", ".gitlab-ci.yml", ".circleci/*", "Jenkinsfile",
                     "azure-pipelines.yml"]),
    ("ide_autorun", [".vscode/*", ".idea/*", ".devcontainer/*"]),
    ("shell_env", [".envrc", ".env", ".bashrc", ".profile", ".zshrc"]),
    ("build_hook", ["Makefile", "*.mk", "setup.py", "conftest.py", ".pre-commit-config.yaml",
                    "Dockerfile"]),
    ("dependency_manifest", ["requirements*.txt", "*/requirements*.txt", "pyproject.toml",
                             "poetry.lock", "Pipfile", "Pipfile.lock", "uv.lock", "package.json",
                             "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "go.mod",
                             "go.sum", "Cargo.toml", "Cargo.lock", "Gemfile", "Gemfile.lock"]),
]

# Build caches that never leave the sandbox (not part of the exported change set).
EXPORT_IGNORE = [".venv/*", "node_modules/*", "*__pycache__*", ".pytest_cache/*"]
CACHE_DIRS = frozenset({"__pycache__", ".pytest_cache", ".venv", "node_modules"})
# Git objects/refs are repository plumbing, not change-set content; hooks and config ARE.
GIT_INTERNAL_OK = [".git/objects/*", ".git/logs/*", ".git/refs/*", ".git/index",
                   ".git/COMMIT_EDITMSG", ".git/ORIG_HEAD", ".git/HEAD"]

MAX_HASH_BYTES = 50_000_000


def is_ignored(rel):
    """True for build caches and git internals: never part of the exported change set."""
    return any(fnmatch.fnmatchcase(rel, g) for g in GIT_INTERNAL_OK + EXPORT_IGNORE)


def _digest(path, st):
    """SHA-256 of a regular file's bytes. Never follows symlinks; oversized/special -> 'special'."""
    if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_HASH_BYTES:
        return "special"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return "special"
    try:
        h = hashlib.sha256()
        while True:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                break
            h.update(chunk)
        return h.hexdigest()
    finally:
        os.close(fd)


def manifest(root):
    """Snapshot a frozen workspace: rel path -> (content digest or 'special', st_mode)."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in CACHE_DIRS)
        for name in sorted(filenames):
            p = os.path.join(dirpath, name)
            rel = os.path.relpath(p, root)
            if is_ignored(rel):
                continue
            try:
                st = os.lstat(p)
            except OSError:
                continue
            out[rel] = (_digest(p, st), st.st_mode)
    return out


def scan(before, after):
    """Compare two manifests; flag every change a reviewer must see.

    Returns {'added', 'modified', 'deleted', 'flagged'} where flagged entries are
    {'path', 'risk', 'change'} in deterministic added, modified, deleted order.
    """
    added = sorted(p for p in after if p not in before)
    modified = sorted(p for p in after if p in before and after[p] != before[p])
    deleted = sorted(p for p in before if p not in after)
    flagged = []
    for p in added + modified:
        risk = next((name for name, globs in RISK_RULES
                     if any(fnmatch.fnmatchcase(p, g) for g in globs)), None)
        if risk is None and after[p][1] & 0o111 and (p not in before or not before[p][1] & 0o111):
            risk = "new_executable"
        if (risk is None and p in before and after[p][0] == before[p][0]
                and after[p][1] != before[p][1]):
            risk = "permission_change"
        if risk is not None:
            flagged.append({"path": p, "risk": risk,
                            "change": "added" if p in added else "modified"})
    for p in deleted:
        # A removed test or check is a change a reviewer must see.
        flagged.append({"path": p, "risk": "deleted_file", "change": "deleted"})
    return {"added": added, "modified": modified, "deleted": deleted, "flagged": flagged}