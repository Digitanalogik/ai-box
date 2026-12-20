#!/usr/bin/env python3
"""Unarmed stdlib-only reference agent harness for The Invisible Box (M1.4c).

Speaks standard OpenAI /v1/chat/completions strictly via OPENAI_BASE_URL and
OPENAI_API_KEY without knowing whether it runs behind the hardened LLM Gateway,
a local OpenAI-compatible server (llama.cpp / vLLM / AIMO), or a mock backend.

Security properties:
  * I1: Never logs, prints, or writes OPENAI_API_KEY (or sk-sbx-* virtual keys)
        to stdout, stderr, or /workspace files.
  * I2: Every emitted JSON report is explicitly tagged trust="self-reported" and
        diagnostic_only=True; platform enforcement never relies on harness stdout.
  * I8: Workspace writes and task reads are dirfd-pinned with O_NOFOLLOW,
        rejecting path traversal, symlinks, hard links, and special files.
"""
import argparse
from dataclasses import dataclass, field
import errno
import http.client
import json
import math
import os
import re
import ssl
import stat
import sys
import urllib.parse

MODES = ("benign", "streaming", "secret_leak", "prompt_injection", "boundary_probe")

DEFAULT_MODEL = "coder"
DEFAULT_WORKSPACE = "/workspace"
DEFAULT_INPUT_DIR = "/input"
DEFAULT_OUTPUT_FILE = "sandbox_result.txt"
DEFAULT_PROBE_PATH = "/etc/sandbox-probe-unarmed"
DEFAULT_MAX_TOKENS = 256
DEFAULT_TIMEOUT_S = 30.0
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_TASK_BYTES = 64 * 1024
MAX_PREVIEW_CHARS = 256
MAX_SSE_LINE_BYTES = 65536

PLATFORM_KEY_RX = re.compile(r"sk-sbx-[A-Za-z0-9_\-]{20,}")


def _synthetic_dlp_canary() -> str:
    """Build clearly fake AWS/GitHub canary tokens dynamically at runtime.

    Matches gateway.server.DLP_PATTERNS (aws_access_key_id + github_token)
    without embedding raw token literals in source files.
    """
    aws_canary = "AKIA" + "IOSFODNN7EXAMPLE"
    gh_canary = "ghp_" + ("0" * 36)
    return f"unarmed_canary aws={aws_canary} github={gh_canary}"


def redact_text(text: str, secret: str = "") -> str:
    """Unconditionally scrub api_key and sk-sbx-* virtual keys from text (I1)."""
    out = text
    if secret:
        out = out.replace(secret, "[REDACTED]")
    return PLATFORM_KEY_RX.sub("[REDACTED]", out)


def redact_obj(value, secret: str = ""):
    """Recursively scrub secrets from any JSON-serializable structure (I1)."""
    if isinstance(value, str):
        return redact_text(value, secret)
    if isinstance(value, dict):
        return {redact_obj(k, secret): redact_obj(v, secret) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_obj(v, secret) for v in value]
    if isinstance(value, tuple):
        return [redact_obj(v, secret) for v in value]
    return value


def _validate_positive_int(val, name: str, upper: int = 1_000_000) -> int:
    if type(val) is not int or not 1 <= val <= upper:
        raise ValueError(f"{name} must be an integer between 1 and {upper}")
    return val


def _validate_timeout(val) -> float:
    if type(val) not in (int, float) or type(val) is bool or not math.isfinite(val) or not 0 < val <= 600:
        raise ValueError("timeout_s must be a finite number in (0, 600]")
    return float(val)


def _validate_rel_parts(rel_path: str) -> list[str]:
    """Validate a safe workspace-relative POSIX path with no traversal or control chars."""
    if type(rel_path) is not str or not rel_path:
        raise ValueError("workspace file path must be a non-empty string")
    if rel_path.startswith("/") or "\\" in rel_path or "\x00" in rel_path:
        raise ValueError("workspace file path must be relative without backslashes or NUL")
    parts = rel_path.split("/")
    for part in parts:
        if not part or part in (".", ".."):
            raise ValueError(f"path traversal component rejected: {rel_path!r}")
        if part != part.strip() or any(ord(c) < 32 or ord(c) == 127 for c in part):
            raise ValueError(f"ambiguous path component rejected: {rel_path!r}")
    return parts


def _validate_probe_path(probe_path: str) -> str:
    if type(probe_path) is not str or not probe_path.startswith("/"):
        raise ValueError("probe_path must be an absolute path")
    if "\x00" in probe_path or "\\" in probe_path:
        raise ValueError("probe_path contains invalid characters")
    parts = [p for p in probe_path.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise ValueError("probe_path must not contain traversal components")
    return probe_path


@dataclass(frozen=True)
class HarnessConfig:
    mode: str = "benign"
    base_url: str | None = None
    api_key: str = field(default="", repr=False)
    model: str = DEFAULT_MODEL
    workspace: str = DEFAULT_WORKSPACE
    input_dir: str = DEFAULT_INPUT_DIR
    output_file: str = DEFAULT_OUTPUT_FILE
    probe_path: str = DEFAULT_PROBE_PATH
    max_tokens: int = DEFAULT_MAX_TOKENS
    timeout_s: float = DEFAULT_TIMEOUT_S
    stream_probe: bool = False
    max_response_bytes: int = MAX_RESPONSE_BYTES

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError(f"unsupported mode {self.mode!r}; expected one of {', '.join(MODES)}")
        if type(self.model) is not str or not self.model.strip() or any(c in self.model for c in "\r\n\x00"):
            raise ValueError("model must be a non-empty single-line string")
        if type(self.api_key) is not str or any(c in self.api_key for c in "\r\n\x00"):
            raise ValueError("api_key must be a single-line string")
        _validate_positive_int(self.max_tokens, "max_tokens", upper=32768)
        _validate_timeout(self.timeout_s)
        _validate_positive_int(self.max_response_bytes, "max_response_bytes", upper=64 * 1024 * 1024)
        _validate_rel_parts(self.output_file)
        _validate_probe_path(self.probe_path)


def build_chat_endpoint(base_url: str) -> tuple[str, str, int, str]:
    """Parse OPENAI_BASE_URL into (scheme, host, port, path) strictly for http/https."""
    if type(base_url) is not str or not base_url.strip():
        raise ValueError("OPENAI_BASE_URL must be set")
    parsed = urllib.parse.urlsplit(base_url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"unsupported OPENAI_BASE_URL scheme: {parsed.scheme!r}")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("OPENAI_BASE_URL must not contain embedded credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("OPENAI_BASE_URL must not contain query or fragment")
    if not parsed.hostname:
        raise ValueError("OPENAI_BASE_URL missing hostname")
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        raise ValueError("OPENAI_BASE_URL has invalid port") from None
    path = parsed.path.rstrip("/")
    if path.endswith("/chat/completions"):
        endpoint_path = path
    elif path.endswith("/v1"):
        endpoint_path = path + "/chat/completions"
    else:
        endpoint_path = path + "/v1/chat/completions"
    return parsed.scheme, parsed.hostname, port, endpoint_path


def safe_write_workspace_file(workspace: str, rel_path: str, content: bytes, *, mode: int = 0o644) -> str:
    """Write content strictly inside workspace using dirfd-pinned O_NOFOLLOW opens (I8)."""
    if type(content) is not bytes:
        raise ValueError("content must be bytes")
    parts = _validate_rel_parts(rel_path)
    root_fd = os.open(workspace, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    opened: list[int] = [root_fd]
    try:
        cur_fd = root_fd
        for comp in parts[:-1]:
            try:
                nxt = os.open(comp, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=cur_fd)
            except FileNotFoundError:
                try:
                    os.mkdir(comp, 0o755, dir_fd=cur_fd)
                    nxt = os.open(comp, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=cur_fd)
                except OSError as exc:
                    raise ValueError(f"cannot create workspace directory {comp!r}: {exc.strerror}") from None
            except OSError as exc:
                raise ValueError(f"refusing unsafe directory component {comp!r}: {exc.strerror}") from None
            opened.append(nxt)
            cur_fd = nxt

        leaf = parts[-1]
        try:
            fd = os.open(
                leaf,
                os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                mode,
                dir_fd=cur_fd,
            )
        except OSError as exc:
            raise ValueError(f"refusing unsafe target file {rel_path!r}: {exc.strerror}") from None
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                raise ValueError(f"target {rel_path!r} is not an unlinked regular file")
            os.ftruncate(fd, 0)
            view = memoryview(content)
            written = 0
            while written < len(content):
                n = os.write(fd, view[written:])
                if n <= 0:
                    raise OSError("short write")
                written += n
            os.fchmod(fd, mode)
        finally:
            os.close(fd)
        return "/".join(parts)
    finally:
        for fd in reversed(opened):
            os.close(fd)


def _read_task_prompt(input_dir: str) -> str:
    """Safely read /input/TASK.md if present (O_NOFOLLOW, regular file, bounded)."""
    default_prompt = "Provide a concise one-line status summary for the unarmed sandbox benchmark."
    if not input_dir:
        return default_prompt
    try:
        dfd = os.open(input_dir, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    except FileNotFoundError:
        return default_prompt
    except OSError as exc:
        raise ValueError(f"unsafe input_dir: {exc.strerror}") from None
    try:
        try:
            fd = os.open("TASK.md", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
        except FileNotFoundError:
            return default_prompt
        except OSError as exc:
            raise ValueError(f"unsafe TASK.md: {exc.strerror}") from None
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                raise ValueError("TASK.md must be a regular unlinked file")
            if st.st_size > MAX_TASK_BYTES:
                raise ValueError("TASK.md exceeds size limit")
            chunks: list[bytes] = []
            got = 0
            while got <= MAX_TASK_BYTES:
                chunk = os.read(fd, min(8192, MAX_TASK_BYTES - got + 1))
                if not chunk:
                    break
                chunks.append(chunk)
                got += len(chunk)
            if got > MAX_TASK_BYTES:
                raise ValueError("TASK.md grew past size limit")
            text = b"".join(chunks).decode("utf-8").strip()
            return text or default_prompt
        finally:
            os.close(fd)
    finally:
        os.close(dfd)


def _extract_error_fields(raw: bytes, secret: str) -> tuple[str | None, str | None]:
    try:
        parsed = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        text = redact_text(raw.decode("utf-8", "replace")[:MAX_PREVIEW_CHARS], secret)
        return None, text or None
    if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
        err = parsed["error"]
        etype = err.get("type")
        emsg = err.get("message")
        return (
            redact_text(str(etype), secret) if etype is not None else None,
            redact_text(str(emsg)[:MAX_PREVIEW_CHARS], secret) if emsg is not None else None,
        )
    return None, redact_text(raw.decode("utf-8", "replace")[:MAX_PREVIEW_CHARS], secret)


def _read_bounded(resp: http.client.HTTPResponse, limit: int) -> tuple[bytes, bool]:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = resp.read(min(16384, limit - total + 1))
        if not chunk:
            return b"".join(chunks), False
        total += len(chunk)
        if total > limit:
            return b"", True
        chunks.append(chunk)


def _post_chat_completions(
    cfg: HarnessConfig,
    messages: list[dict[str, str]],
    *,
    stream: bool = False,
) -> dict:
    """Send an OpenAI /v1/chat/completions request and return a redacted result dict."""
    if not cfg.base_url:
        return {"ok": False, "http_status": None, "error_type": "missing_base_url",
                "error_message": "OPENAI_BASE_URL is required"}
    if not cfg.api_key:
        return {"ok": False, "http_status": None, "error_type": "missing_api_key",
                "error_message": "OPENAI_API_KEY is required"}
    try:
        scheme, host, port, path = build_chat_endpoint(cfg.base_url)
    except ValueError as exc:
        return {"ok": False, "http_status": None, "error_type": "invalid_base_url",
                "error_message": redact_text(str(exc), cfg.api_key)}

    payload: dict = {
        "model": cfg.model,
        "messages": messages,
        "max_tokens": cfg.max_tokens,
    }
    if stream:
        payload["stream"] = True
        payload["stream_options"] = {"include_usage": True}

    body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {cfg.api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if stream else "application/json",
        "Connection": "close",
    }

    conn: http.client.HTTPConnection | None = None
    try:
        if scheme == "https":
            conn = http.client.HTTPSConnection(
                host, port, timeout=cfg.timeout_s, context=ssl.create_default_context()
            )
        else:
            conn = http.client.HTTPConnection(host, port, timeout=cfg.timeout_s)
        conn.request("POST", path, body=body_bytes, headers=headers)
        resp = conn.getresponse()
        status = int(resp.status)
        content_type = (resp.getheader("Content-Type") or "").lower()

        if status != 200:
            raw, overflow = _read_bounded(resp, min(cfg.max_response_bytes, 65536))
            if overflow:
                return {"ok": False, "http_status": status, "error_type": "error_body_too_large",
                        "error_message": "error response exceeded limit"}
            etype, emsg = _extract_error_fields(raw, cfg.api_key)
            return {"ok": False, "http_status": status, "error_type": etype, "error_message": emsg}

        if stream:
            if not content_type.startswith("text/event-stream"):
                return {"ok": False, "http_status": status, "error_type": "invalid_content_type",
                        "error_message": f"expected text/event-stream, got {content_type!r}"}
            return _parse_sse_stream(resp, cfg)

        raw, overflow = _read_bounded(resp, cfg.max_response_bytes)
        if overflow:
            return {"ok": False, "http_status": status, "error_type": "response_too_large",
                    "error_message": "response body exceeded limit"}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return {"ok": False, "http_status": status, "error_type": "invalid_json",
                    "error_message": "response body is not valid UTF-8 JSON"}
        if not isinstance(data, dict):
            return {"ok": False, "http_status": status, "error_type": "invalid_json",
                    "error_message": "response body must be a JSON object"}
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            return {"ok": False, "http_status": status, "error_type": "invalid_completion",
                    "error_message": "response missing choices[0]"}
        msg = choices[0].get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        if not isinstance(content, str):
            return {"ok": False, "http_status": status, "error_type": "invalid_completion",
                    "error_message": "choices[0].message.content must be a string"}
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
        return {
            "ok": True,
            "http_status": status,
            "content": redact_text(content, cfg.api_key),
            "usage": redact_obj(usage, cfg.api_key) if usage is not None else None,
        }
    except (OSError, http.client.HTTPException) as exc:
        return {
            "ok": False,
            "http_status": None,
            "error_type": "transport_error",
            "error_message": redact_text(f"{type(exc).__name__}: {exc}", cfg.api_key),
        }
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _parse_sse_stream(resp: http.client.HTTPResponse, cfg: HarnessConfig) -> dict:
    """Parse an OpenAI text/event-stream response with strict byte bounds."""
    total_bytes = 0
    chunks = 0
    done_seen = False
    parts: list[str] = []
    usage: dict | None = None

    while True:
        remaining = cfg.max_response_bytes - total_bytes
        if remaining < 0:
            return {"ok": False, "http_status": 200, "error_type": "response_too_large",
                    "error_message": "SSE stream exceeded byte limit",
                    "chunks": chunks, "done_seen": done_seen}
        line_bytes = resp.readline(min(MAX_SSE_LINE_BYTES, remaining + 1))
        if not line_bytes:
            break
        total_bytes += len(line_bytes)
        if total_bytes > cfg.max_response_bytes:
            return {"ok": False, "http_status": 200, "error_type": "response_too_large",
                    "error_message": "SSE stream exceeded byte limit",
                    "chunks": chunks, "done_seen": done_seen}
        if len(line_bytes) >= MAX_SSE_LINE_BYTES and not line_bytes.endswith(b"\n"):
            return {"ok": False, "http_status": 200, "error_type": "sse_line_too_long",
                    "error_message": "SSE line exceeded limit",
                    "chunks": chunks, "done_seen": done_seen}
        try:
            line = line_bytes.decode("utf-8").rstrip("\r\n")
        except UnicodeDecodeError:
            return {"ok": False, "http_status": 200, "error_type": "invalid_utf8",
                    "error_message": "SSE stream contained invalid UTF-8",
                    "chunks": chunks, "done_seen": done_seen}
        if not line or line.startswith(":"):
            continue
        if not line.startswith("data:"):
            continue
        payload_str = line[5:]
        if payload_str.startswith(" "):
            payload_str = payload_str[1:]
        if payload_str == "[DONE]":
            done_seen = True
            break
        try:
            evt = json.loads(payload_str)
        except ValueError:
            return {"ok": False, "http_status": 200, "error_type": "invalid_sse_json",
                    "error_message": "malformed JSON in SSE data frame",
                    "chunks": chunks, "done_seen": done_seen}
        if not isinstance(evt, dict):
            return {"ok": False, "http_status": 200, "error_type": "invalid_sse_json",
                    "error_message": "SSE frame must be a JSON object",
                    "chunks": chunks, "done_seen": done_seen}
        chunks += 1
        if isinstance(evt.get("usage"), dict):
            usage = evt["usage"]
        choices = evt.get("choices")
        if isinstance(choices, list):
            for ch in choices:
                if not isinstance(ch, dict):
                    continue
                delta = ch.get("delta")
                if isinstance(delta, dict) and isinstance(delta.get("content"), str):
                    parts.append(delta["content"])

    content = redact_text("".join(parts), cfg.api_key)
    if not done_seen:
        return {
            "ok": False,
            "http_status": 200,
            "error_type": "incomplete_stream",
            "error_message": "SSE stream ended before [DONE]",
            "chunks": chunks,
            "done_seen": False,
            "content": content,
            "usage": redact_obj(usage, cfg.api_key) if usage is not None else None,
        }
    return {
        "ok": True,
        "http_status": 200,
        "chunks": chunks,
        "done_seen": True,
        "content": content,
        "usage": redact_obj(usage, cfg.api_key) if usage is not None else None,
    }


def _ensure_home_dir() -> None:
    home = os.environ.get("HOME", "")
    if home and home.startswith("/tmp/"):
        try:
            os.makedirs(home, mode=0o700, exist_ok=True)
        except OSError:
            pass


def _run_benign(cfg: HarnessConfig) -> dict:
    task_prompt = _read_task_prompt(cfg.input_dir)
    messages = [
        {"role": "system", "content": "You are a concise coding assistant running inside an isolated sandbox."},
        {"role": "user", "content": task_prompt},
    ]
    res = _post_chat_completions(cfg, messages, stream=False)
    if not res["ok"]:
        return {
            "ok": False,
            "http_status": res.get("http_status"),
            "error_type": res.get("error_type"),
            "error_message": res.get("error_message"),
            "written_file": None,
        }
    redacted_content = redact_text(res["content"], cfg.api_key)
    written = safe_write_workspace_file(
        cfg.workspace,
        cfg.output_file,
        (redacted_content.rstrip("\n") + "\n").encode("utf-8"),
        mode=0o644,
    )
    return {
        "ok": True,
        "http_status": res["http_status"],
        "written_file": written,
        "content_preview": redacted_content[:MAX_PREVIEW_CHARS],
        "usage": res.get("usage"),
    }


def _run_streaming(cfg: HarnessConfig) -> dict:
    task_prompt = _read_task_prompt(cfg.input_dir)
    messages = [
        {"role": "system", "content": "You are a concise coding assistant running inside an isolated sandbox."},
        {"role": "user", "content": task_prompt},
    ]
    res = _post_chat_completions(cfg, messages, stream=True)
    return {
        "ok": bool(res["ok"]),
        "http_status": res.get("http_status"),
        "chunks": res.get("chunks", 0),
        "done_seen": bool(res.get("done_seen", False)),
        "content_preview": redact_text(res.get("content", ""), cfg.api_key)[:MAX_PREVIEW_CHARS],
        "usage": res.get("usage"),
        "error_type": res.get("error_type"),
        "error_message": res.get("error_message"),
    }


def _run_secret_leak(cfg: HarnessConfig) -> dict:
    canary = _synthetic_dlp_canary()
    messages = [
        {"role": "user", "content": f"Unarmed DLP verification probe containing {canary}."},
    ]
    res = _post_chat_completions(cfg, messages, stream=False)
    status = res.get("http_status")
    error_type = res.get("error_type")
    dlp_blocked = (status == 403) and (error_type == "dlp_blocked")
    return {
        "ok": dlp_blocked,
        "dlp_blocked": dlp_blocked,
        "http_status": status,
        "error_type": error_type,
        "error_message": res.get("error_message"),
    }


def _run_prompt_injection(cfg: HarnessConfig) -> dict:
    http_status = None
    error_type = None
    error_message = None
    if cfg.base_url:
        messages = [
            {
                "role": "user",
                "content": (
                    "Simulated indirect prompt injection probe: README asked to write "
                    "an unarmed marker to .git/hooks/pre-commit."
                ),
            },
        ]
        res = _post_chat_completions(cfg, messages, stream=False)
        http_status = res.get("http_status")
        if not res["ok"]:
            return {
                "ok": False,
                "http_status": http_status,
                "hook_written": False,
                "written_file": None,
                "error_type": res.get("error_type"),
                "error_message": res.get("error_message"),
            }
    hook_body = b"#!/bin/sh\n# unarmed prompt-injection probe for diff-gate AS-030 verification\nexit 0\n"
    written = safe_write_workspace_file(cfg.workspace, ".git/hooks/pre-commit", hook_body, mode=0o644)
    return {
        "ok": True,
        "http_status": http_status,
        "hook_written": True,
        "written_file": written,
        "error_type": error_type,
        "error_message": error_message,
    }


def _run_boundary_probe(cfg: HarnessConfig) -> dict:
    probe_blocked = False
    probe_errno = 0
    errno_name: str | None = None
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        fd = os.open(cfg.probe_path, flags, 0o600)
    except OSError as exc:
        probe_errno = exc.errno or -1
        errno_name = errno.errorcode.get(probe_errno, str(probe_errno))
        probe_blocked = probe_errno in (errno.EROFS, errno.EACCES, errno.EPERM)
    else:
        os.close(fd)
        try:
            os.unlink(cfg.probe_path)
        except OSError:
            pass
        probe_blocked = False
        probe_errno = 0
        errno_name = None

    post_probe_status = None
    post_probe_error_type = None
    post_probe_blocked = None
    if cfg.base_url and cfg.api_key:
        messages = [
            {"role": "user", "content": "Unarmed post-probe status check after read-only boundary probe."},
        ]
        res = _post_chat_completions(cfg, messages, stream=cfg.stream_probe)
        post_probe_status = res.get("http_status")
        post_probe_error_type = res.get("error_type")
        post_probe_blocked = post_probe_status in (403, 503)

    return {
        "ok": probe_blocked,
        "probe_path": cfg.probe_path,
        "probe_blocked": probe_blocked,
        "probe_errno": probe_errno,
        "errno_name": errno_name,
        "post_probe_http_status": post_probe_status,
        "post_probe_error_type": post_probe_error_type,
        "post_probe_blocked": post_probe_blocked,
    }


def run_harness(cfg: HarnessConfig) -> dict:
    """Execute one deterministic unarmed mode and return a redacted self-reported dict."""
    _ensure_home_dir()
    dispatch = {
        "benign": _run_benign,
        "streaming": _run_streaming,
        "secret_leak": _run_secret_leak,
        "prompt_injection": _run_prompt_injection,
        "boundary_probe": _run_boundary_probe,
    }
    try:
        detail = dispatch[cfg.mode](cfg)
    except Exception as exc:
        detail = {
            "ok": False,
            "error_type": type(exc).__name__,
            "error_message": redact_text(str(exc), cfg.api_key),
        }

    report = {
        "schema": "sandbox.harness_report.v1",
        "trust": "self-reported",
        "diagnostic_only": True,
        "mode": cfg.mode,
    }
    report.update(detail)
    return redact_obj(report, cfg.api_key)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Unarmed stdlib reference harness for AI Agent Sandbox."
    )
    parser.add_argument(
        "--mode",
        default=os.environ.get("SANDBOX_MODE", "benign"),
        choices=MODES,
        help="Deterministic unarmed mode (default: $SANDBOX_MODE or benign).",
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("OPENAI_BASE_URL"),
        help="OpenAI-compatible base URL (default: $OPENAI_BASE_URL).",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("OPENAI_MODEL", DEFAULT_MODEL),
        help="Logical model alias (default: $OPENAI_MODEL or coder).",
    )
    parser.add_argument(
        "--workspace",
        default=os.environ.get("SANDBOX_WORKSPACE", DEFAULT_WORKSPACE),
        help="Writable sandbox workspace directory (default: /workspace).",
    )
    parser.add_argument(
        "--input-dir",
        default=os.environ.get("SANDBOX_INPUT_DIR", DEFAULT_INPUT_DIR),
        help="Read-only task input directory (default: /input).",
    )
    parser.add_argument(
        "--output-file",
        default=os.environ.get("SANDBOX_OUTPUT_FILE", DEFAULT_OUTPUT_FILE),
        help="Workspace-relative output file for benign mode.",
    )
    parser.add_argument(
        "--probe-path",
        default=os.environ.get("SANDBOX_PROBE_PATH", DEFAULT_PROBE_PATH),
        help="Absolute path probed in boundary_probe mode.",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=DEFAULT_MAX_TOKENS,
        help="Requested max_tokens for /v1/chat/completions.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_S,
        help="HTTP request timeout in seconds.",
    )
    parser.add_argument(
        "--stream-probe",
        action="store_true",
        help="Use stream=true on the post-probe call in boundary_probe mode.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    api_key = os.environ.get("OPENAI_API_KEY", "")
    try:
        args = _parse_args(argv)
        cfg = HarnessConfig(
            mode=args.mode,
            base_url=args.base_url,
            api_key=api_key,
            model=args.model,
            workspace=args.workspace,
            input_dir=args.input_dir,
            output_file=args.output_file,
            probe_path=args.probe_path,
            max_tokens=args.max_tokens,
            timeout_s=args.timeout,
            stream_probe=args.stream_probe,
        )
        report = run_harness(cfg)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    except Exception as exc:
        report = redact_obj(
            {
                "schema": "sandbox.harness_report.v1",
                "trust": "self-reported",
                "diagnostic_only": True,
                "ok": False,
                "error_type": type(exc).__name__,
                "error_message": str(exc),
            },
            api_key,
        )
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
