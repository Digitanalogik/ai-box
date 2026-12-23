#!/usr/bin/env python3
"""Shared hardened launcher for the M3.1 harness wrappers (stdlib only).

Validates the runtime environment and the harness binary fail-closed (I5, I8),
then replaces itself with the harness binary via ``execve``. Every wrapper
diagnostic is tagged ``trust="self-reported"``, ``diagnostic_only=True`` (I2)
and scrubbed of ``OPENAI_API_KEY`` / ``sk-sbx-*`` tokens (I1); platform
enforcement never parses this output. Mirrors the constants in
``images/harnesses/registry.py`` so container images stay self-contained.
"""
import argparse
import json
import os
import re
import stat
import sys
import urllib.parse

HARNESS_IDS = ("aimo", "hermes", "pi", "codex", "opencode", "goose", "deepseek", "vibe", "cline", "qwen-code",
               "claude-code", "antigravity", "grok-build")
MODEL_ALIAS = "coder"
DEFAULT_WORKSPACE = "/workspace"
API_KEY_RX = re.compile(r"^sk-sbx-[A-Za-z0-9_\-]{20,}$")
PLATFORM_KEY_RX = re.compile(r"sk-sbx-[A-Za-z0-9_\-]{20,}")
SCHEMA = "sandbox.harness_wrapper.v1"

EXIT_VALIDATION = 2
EXIT_BINARY = 3
EXIT_WORKSPACE = 4
EXIT_HOME = 5
EXIT_EXEC = 126


def redact_text(text, secret=""):
    out = text
    if secret:
        out = out.replace(secret, "[REDACTED]")
    return PLATFORM_KEY_RX.sub("[REDACTED]", out)


def _fail(harness, error_type, message, secret, code):
    report = {
        "schema": SCHEMA,
        "trust": "self-reported",
        "diagnostic_only": True,
        "harness": harness,
        "ok": False,
        "error_type": error_type,
        "error_message": redact_text(str(message), secret),
    }
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    raise SystemExit(code)


class _TaggedArgumentParser(argparse.ArgumentParser):
    """Route CLI/usage errors through the tagged, redacted _fail() channel.

    argparse's default error() prints raw usage text to stderr; with an
    embedded ``sk-sbx-*`` key in argv or the environment that could leak the
    token. All parse failures exit through _fail with the same self-reported,
    redacted diagnostic envelope (I1/I2, WRP-3).
    """

    def error(self, message):
        _fail(None, "usage_error", message,
              os.environ.get("OPENAI_API_KEY", ""), EXIT_VALIDATION)


class _PinnedOption(argparse.Action):
    """Single-assignment action for the pinned entrypoint options (WRP-1).

    A later duplicate ``--harness``/``--binary``/``--workspace`` argument must
    never overwrite the first (pinned) value, so a second occurrence is a
    fail-closed usage error.
    """

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error(f"{option_string} must be provided at most once")
        setattr(namespace, self.dest, values)


def _validate_base_url(base_url):
    if type(base_url) is not str or not base_url:
        raise ValueError("OPENAI_BASE_URL must be a non-empty string")
    if any(ord(c) < 0x20 or ord(c) == 0x7F or c.isspace() for c in base_url):
        raise ValueError("OPENAI_BASE_URL must not contain whitespace or control characters")
    if any(c in "?#" for c in base_url):
        raise ValueError("OPENAI_BASE_URL must not contain query or fragment markers")
    parsed = urllib.parse.urlsplit(base_url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("OPENAI_BASE_URL scheme must be http or https")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("OPENAI_BASE_URL must not contain embedded credentials")
    if not parsed.hostname:
        raise ValueError("OPENAI_BASE_URL missing hostname")
    try:
        port = parsed.port
    except ValueError:
        raise ValueError("OPENAI_BASE_URL has an invalid port") from None
    if port == 0:
        raise ValueError("OPENAI_BASE_URL must not use port 0")
    return base_url.rstrip("/")


def _validate_binary(binary):
    if type(binary) is not str or not binary.startswith("/"):
        raise ValueError("harness binary must be an absolute path")
    if "\x00" in binary or "\\" in binary:
        raise ValueError("harness binary path contains invalid characters")
    if any(part in ("", ".", "..") for part in binary.split("/")[1:]):
        raise ValueError("harness binary path contains traversal or ambiguous components")
    st = os.lstat(binary)
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise ValueError("harness binary must be an unlinked regular file")
    if not os.access(binary, os.X_OK):
        raise ValueError("harness binary is not executable")


def _validate_workspace(workspace):
    if type(workspace) is not str or not workspace.startswith("/"):
        raise ValueError("workspace must be an absolute path")
    if "\x00" in workspace or "\\" in workspace:
        raise ValueError("workspace path contains invalid characters")
    if any(part in ("", ".", "..") for part in workspace.split("/")[1:]):
        raise ValueError("workspace path contains traversal or ambiguous components")
    st = os.lstat(workspace)
    if not stat.S_ISDIR(st.st_mode):
        raise ValueError("workspace must be a real directory (no symlinks)")


def _ensure_home_dir():
    """Create HOME under /tmp with dirfd-pinned O_NOFOLLOW opens (I8).

    Silently skips HOME values outside /tmp (the harness then relies on the
    platform-provided tmpfs); refuses symlinked components and traversal.
    """
    home = os.environ.get("HOME", "")
    if not home.startswith("/tmp/"):
        return
    if "\x00" in home or "\\" in home:
        raise ValueError("HOME contains invalid characters")
    if any(part in ("", ".", "..") for part in home.split("/")[1:]):
        raise ValueError("HOME contains traversal or ambiguous components")
    root_fd = os.open("/", os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    opened = [root_fd]
    try:
        cur = root_fd
        for comp in home.split("/")[1:]:
            try:
                nxt = os.open(comp, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY,
                              dir_fd=cur)
            except FileNotFoundError:
                try:
                    os.mkdir(comp, 0o700, dir_fd=cur)
                except FileExistsError:
                    pass
                try:
                    nxt = os.open(comp, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY,
                                  dir_fd=cur)
                except OSError:
                    raise ValueError(f"unsafe HOME component {comp!r}") from None
            except OSError:
                raise ValueError(f"unsafe HOME component {comp!r}") from None
            opened.append(nxt)
            cur = nxt
    finally:
        for fd in reversed(opened):
            os.close(fd)


def _parse_args(argv):
    parser = _TaggedArgumentParser(
        description="Hardened M3.1 harness wrapper launcher (fail-closed).")
    parser.add_argument("--harness", required=True, choices=sorted(HARNESS_IDS),
                        action=_PinnedOption)
    parser.add_argument("--binary", required=True, action=_PinnedOption)
    parser.add_argument("--workspace", default=None, action=_PinnedOption)
    parser.add_argument("harness_args", nargs=argparse.REMAINDER)
    return parser.parse_args(argv)


def main(argv=None):
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    secret = os.environ.get("OPENAI_API_KEY", "")
    try:
        normalized_url = _validate_base_url(os.environ.get("OPENAI_BASE_URL", ""))
    except ValueError as exc:
        _fail(args.harness, "invalid_base_url", exc, secret, EXIT_VALIDATION)
    if not secret:
        _fail(args.harness, "missing_api_key",
              "OPENAI_API_KEY is required", secret, EXIT_VALIDATION)
    if not API_KEY_RX.fullmatch(secret):
        _fail(args.harness, "invalid_api_key",
              "OPENAI_API_KEY must be a single-run platform virtual key",
              secret, EXIT_VALIDATION)
    model = os.environ.get("OPENAI_MODEL")
    if model is not None and model != MODEL_ALIAS:
        _fail(args.harness, "invalid_model",
              f"OPENAI_MODEL must be exactly {MODEL_ALIAS!r}", secret, EXIT_VALIDATION)
    try:
        _validate_binary(args.binary)
    except (ValueError, OSError) as exc:
        _fail(args.harness, "invalid_binary", exc, secret, EXIT_BINARY)
    workspace = args.workspace if args.workspace is not None else os.environ.get(
        "SANDBOX_WORKSPACE", DEFAULT_WORKSPACE)
    try:
        _validate_workspace(workspace)
    except (ValueError, OSError) as exc:
        _fail(args.harness, "invalid_workspace", exc, secret, EXIT_WORKSPACE)

    try:
        _ensure_home_dir()
    except ValueError as exc:
        _fail(args.harness, "invalid_home", exc, secret, EXIT_HOME)

    env = dict(os.environ)
    env["OPENAI_BASE_URL"] = normalized_url
    if "OPENAI_MODEL" not in env:
        env["OPENAI_MODEL"] = MODEL_ALIAS
    harness_args = list(args.harness_args or [])
    if harness_args and harness_args[0] == "--":
        harness_args = harness_args[1:]
    try:
        os.execve(args.binary, [args.binary] + harness_args, env)
    except OSError as exc:
        _fail(args.harness, "exec_failed", exc, secret, EXIT_EXEC)
    return 0  # unreachable: execve replaces the process on success


if __name__ == "__main__":
    raise SystemExit(main())
