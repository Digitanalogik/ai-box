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
    ("git_config", [".git/config", ".gitattributes", ".gitmodules"]),
    ("ci_pipeline", [".github/workflows/*", ".gitlab-ci.yml", ".circleci/*", "Jenkinsfile",
                     "azure-pipelines.yml"]),
    ("ide_autorun", [".vscode/*", ".idea/*", ".devcontainer/*"]),
    ("ai_agent_config", [".claude/*", ".agents/*", ".agent/*", "_agents/*", "_agent/*",
                         ".gemini/*", ".grok/*", ".clinerules", ".clinerules/*",
                         "AGENTS.md", "CLAUDE.md", "GEMINI.md", ".cursor*", ".cursor/*", ".mcp.json"]),
    ("shell_env", [".envrc", ".env", ".bashrc", ".profile", ".zshrc"]),
    ("build_hook", ["Makefile", "GNUmakefile", "*.mk", "setup.py", "conftest.py",
                    ".pre-commit-config.yaml", "Dockerfile", "*.pth",
                    "sitecustomize.py", "usercustomize.py", "build.rs"]),
    ("dependency_manifest", ["requirements*.txt", "*/requirements*.txt", "pyproject.toml",
                             "poetry.lock", "Pipfile", "Pipfile.lock", "uv.lock", "package.json",
                             "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "go.mod",
                             "go.sum", "Cargo.toml", "Cargo.lock", "Gemfile", "Gemfile.lock"]),
]

_FORBIDDEN_UNICODE = frozenset({
    "\u061c", "\u200b", "\u200c", "\u200d", "\u200e", "\u200f",
    "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
    "\u2060", "\u2066", "\u2067", "\u2068", "\u2069", "\ufeff",
})


def has_unsafe_char(text: str) -> bool:
    """True if text contains C0/DEL, C1 (0x80..0x9F), Unicode Bidi, or zero-width chars (CBN-09b)."""
    return any(ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F or c in _FORBIDDEN_UNICODE for c in text)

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


def _matches(rel, pattern):
    """Case-insensitive match; filename-level rules apply at any depth (EXP-1b / CBN-09a)."""
    r, p = rel.lower(), pattern.lower()
    if fnmatch.fnmatchcase(r, p):
        return True
    return "/" not in p and fnmatch.fnmatchcase(r.rsplit("/", 1)[-1], p)


def _digest(path, st):
    """SHA-256 of a regular file's bytes, or 'special' for non-regular/oversized
    entries. Raises OSError when a regular file cannot be read - the caller records
    it as a problem instead of silently skipping it (EXP-1c)."""
    if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_HASH_BYTES:
        return "special"
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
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
    """Snapshot a frozen workspace: (entries, problems).

    entries maps rel path -> (content digest or 'special', st_mode); problems maps
    rel path -> 'unreadable' for entries that could not be inspected. Nothing is
    silently skipped: an unreadable file fails the gate closed (EXP-1c).
    """
    entries, problems = {}, {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in CACHE_DIRS)
        for name in sorted(filenames):
            p = os.path.join(dirpath, name)
            rel = os.path.relpath(p, root)
            if is_ignored(rel):
                continue
            try:
                st = os.lstat(p)
                entries[rel] = (_digest(p, st), st.st_mode)
            except OSError:
                problems[rel] = "unreadable"
    return entries, problems


def scan(before, after):
    """Compare two (entries, problems) manifests from manifest(); flag every change
    a reviewer must see.

    Returns {'added', 'modified', 'deleted', 'unreadable', 'flagged'} where flagged
    entries are {'path', 'risk', 'change'} in deterministic added, modified, deleted,
    unreadable order.
    """
    before_entries, before_problems = before
    after_entries, after_problems = after
    added = sorted(p for p in after_entries if p not in before_entries)
    modified = sorted(p for p in after_entries
                     if p in before_entries and after_entries[p] != before_entries[p])
    deleted = sorted(p for p in before_entries if p not in after_entries)
    unreadable = sorted(set(before_problems) | set(after_problems))
    flagged = []
    for p in added + modified:
        risk = next((name for name, globs in RISK_RULES
                     if any(_matches(p, g) for g in globs)), None)
        if risk is None and has_unsafe_char(p):
            risk = "unsafe_filename"
        if risk is None and after_entries[p][1] & 0o111:
            if p not in before_entries or not before_entries[p][1] & 0o111:
                risk = "new_executable"
            elif after_entries[p][0] != before_entries[p][0]:
                risk = "modified_executable"
        if (risk is None and p in before_entries
                and after_entries[p][0] == before_entries[p][0]
                and after_entries[p][1] != before_entries[p][1]):
            risk = "permission_change"
        if risk is not None:
            flagged.append({"path": p, "risk": risk,
                            "change": "added" if p in added else "modified"})
    for p in deleted:
        # A removed test or check is a change a reviewer must see.
        flagged.append({"path": p, "risk": "deleted_file", "change": "deleted"})
    for p in unreadable:
        # An uninspectable file can never be vouched for: fail closed.
        flagged.append({"path": p, "risk": "unreadable", "change": "unknown"})
    return {"added": added, "modified": modified, "deleted": deleted,
            "unreadable": unreadable, "flagged": flagged}