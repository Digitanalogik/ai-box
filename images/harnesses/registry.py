"""Fail-closed launch-spec registry for the M3.1 harness wrappers.

Deterministic container launch specs (image, entrypoint, env, inference
protocol) for each CLI. Every wrapper
derives ``FROM agent-sandbox/base:dev``, ends as ``USER 10001:10001``, and is
read-only-rootfs compatible (``HOME=/tmp/sandbox-home``, ``TMPDIR=/tmp``,
work strictly under ``/workspace``). The only inference interface exposed to a
wrapper is ``OPENAI_BASE_URL`` + ``OPENAI_API_KEY`` + logical model
``OPENAI_MODEL=coder`` (I1, I5, D10, D18, D52).

Validation is fail-closed (I5): unknown harness ids, malformed URLs, embedded
credentials, non-``sk-sbx-*`` keys, and model overrides are rejected instead of
coerced. Specs are handed out as deep copies so a caller can never mutate the
registry (I8: harness ids double as fixed directory names, so ids with
traversal or control characters are rejected up front).

Honest verification (I10): ``runtime_verified`` is hard-coded ``False`` in
every spec and an import-time guard rejects any spec that claims otherwise.
This module is a fourth, distinct diagnostic schema family; it is never merged
into ``sandbox.audit.v1``, ``sandbox.decision.v1`` or ``sandbox.action_receipt.v1``
(I7), and its outputs are tagged ``trust="self-reported"``,
``diagnostic_only=True`` (I2).
"""
import copy
import re
import urllib.parse

BASE_IMAGE = "agent-sandbox/base:dev"
HARNESS_IDS = ("aimo", "hermes", "pi", "codex", "opencode", "goose", "deepseek", "vibe", "cline", "qwen-code",
               "claude-bare", "claude-normal", "antigravity", "grok-build")
# Claude Code is measured in two modes (ADR-0008). Each mode has an id of its own, so every result names it.
# Both ids use one image, one wrapper directory and one binary.
IMAGE_NAMES = {"claude-bare": "claude-code", "claude-normal": "claude-code"}
MODEL_ALIAS = "coder"
# Function names seen on the 0.179 Responses route, for redacted reports.
CODEX_TOOL_NAMES = ("exec_command", "write_stdin", "request_user_input")
CLAUDE_CODE_TOOL_NAMES = ("Bash", "Read", "Edit", "Write")
ANTIGRAVITY_TOOL_NAMES = (
    "read_file", "run_command", "manage_task", "update_steps", "send_message",
    "schedule", "invoke_subagent", "define_subagent", "manage_subagents",
    "write_file", "edit_file", "search_web", "run_workflow", "swarm", "ask_question",
)
GROK_BUILD_TOOL_NAMES = (
    "Shell", "Glob", "Grep", "Await", "Read", "Delete", "StrReplace", "Write", "EditNotebook", "TodoWrite",
    "session_title",  # the only tool of the extra call that names the session
)
# Tools for a user who answers, and for MCP servers. The sandbox has neither, and they are a fifth of every request.
_GROK_BUILD_TOOLS_OFF = ("AskQuestion", "SwitchMode", "CreateGoal", "UpdateGoal",
                         "GetMcpTools", "CallMcpTool", "ListMcpResources", "FetchMcpResource")
# Limits of RunConfig in orchestrator/docker_driver.py that one client needs and no other gets (ADR-0013). Grok Build runs 66
# processes and threads, and asks for the name of its session while it sends its first real call.
HARNESS_LIMITS = {"grok-build": {"nproc_limit": 96, "calls_in_flight": 2}}
ENV_REQUIRED = ("OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL")
ENV_DEFAULTS = {"OPENAI_MODEL": MODEL_ALIAS}
RUNTIME_DIR = "/opt/sandbox/harnesses"

# Single-run revocable platform virtual keys only (I1). Real provider keys
# (sk-ant-, sk-proj-, ...) must never reach a wrapper.
API_KEY_RX = re.compile(r"^sk-sbx-[A-Za-z0-9_\-]{20,}$")
PLATFORM_KEY_RX = re.compile(r"sk-sbx-[A-Za-z0-9_\-]{20,}")

HARNESS_BINARIES = {
    "aimo": "/usr/local/bin/aimo-orchestrator",
    "hermes": "/usr/local/bin/hermes",
    "pi": "/usr/local/bin/pi",
    "codex": "/usr/local/bin/codex",
    "opencode": "/usr/local/bin/opencode",
    "goose": "/usr/local/bin/goose",
    "deepseek": "/usr/local/bin/dsh",
    "qwen-code": "/usr/local/bin/qwen",
    "vibe": "/usr/local/bin/vibe",
    "cline": "/usr/local/bin/cline",
    "claude-bare": "/usr/local/bin/claude",
    "claude-normal": "/usr/local/bin/claude",
    "antigravity": "/usr/local/bin/agy",
    "grok-build": "/usr/local/bin/grok",
}
DEFAULT_TASK_PROMPT = "Read /input/TASK.md and complete the task in /workspace."
# "--setting-sources user" leaves out the settings, hooks, MCP servers and CLAUDE.md of the workspace. Such files can
# run commands and send the client to another endpoint. The option after a tool list ends that list.
_CLAUDE_CODE_ARGS = ("--model", "coder", "--permission-mode", "bypassPermissions", "--setting-sources", "user",
                     "--no-session-persistence", "-p", DEFAULT_TASK_PROMPT)
HARNESS_TASK_ARGS = {
    "aimo": ("--task-file", "/input/TASK.md"),
    "hermes": ("chat", "-q", DEFAULT_TASK_PROMPT),
    "pi": ("-p", DEFAULT_TASK_PROMPT),
    "codex": ("exec", "--skip-git-repo-check", "--ephemeral", DEFAULT_TASK_PROMPT),
    "opencode": ("--standalone", "run", "--model", "sandbox/coder",
                 "--title", "Sandbox task", DEFAULT_TASK_PROMPT),
    "goose": ("run", "--no-session", "--provider", "openai", "--model", "coder",
              "--recipe", f"{RUNTIME_DIR}/goose/task.json", "--params", f"task={DEFAULT_TASK_PROMPT}"),
    "deepseek": (DEFAULT_TASK_PROMPT,),
    "qwen-code": ("--auth-type", "openai", "--approval-mode", "yolo", "--include-directories", "/input",
                  "-p", DEFAULT_TASK_PROMPT),
    "vibe": ("--auto-approve", "--max-turns", "1000",
             "--enabled-tools", "bash", "--enabled-tools", "read_file",
             "--enabled-tools", "write_file", "--enabled-tools", "edit",
             "--prompt", DEFAULT_TASK_PROMPT),
    "cline": ("-P", "openai-compatible", "-m", "coder",
              "--compaction", "off", DEFAULT_TASK_PROMPT),
    # Bare mode has no Write tool, even if the list names it.
    "claude-bare": ("--bare", "--tools", "Bash,Read,Edit", *_CLAUDE_CODE_ARGS),
    "claude-normal": ("--tools", "Bash,Read,Edit,Write", *_CLAUDE_CODE_ARGS),
    "antigravity": ("--no-server", "--dangerously-skip-permissions", "--disable-slash-commands",
                    "--add-dir", "/input", "--settings", "/tmp/agy-config/settings.json",
                    "--model", "coder", "-p", DEFAULT_TASK_PROMPT),
    "grok-build": ("-p", DEFAULT_TASK_PROMPT, "-m", "coder", "--always-approve",
                   "--disallowed-tools", ",".join(_GROK_BUILD_TOOLS_OFF),
                   # A command that never ends would hold the run for 10 minutes after the last answer, and then fail it.
                   "--background-shell-timeout", "60"),
}
# The inference API each client speaks. The relay and the reports choose their
# handling by this name, and results of different protocols stay apart.
PROTOCOLS = ("chat", "responses", "messages", "gemini")
HARNESS_PROTOCOLS = {"aimo": "chat", "hermes": "chat", "pi": "chat", "codex": "responses", "opencode": "chat", "goose": "chat",
                     "deepseek": "chat", "vibe": "chat", "cline": "chat", "qwen-code": "chat",
                     "claude-bare": "messages", "claude-normal": "messages", "antigravity": "gemini", "grok-build": "responses"}


def _static_env(image_name):
    """Deterministic non-secret wrapper env (telemetry / auto-update / web off)."""
    upper = image_name.upper().replace("-", "_")
    return {
        "DO_NOT_TRACK": "1",
        f"{upper}_TELEMETRY_DISABLED": "1",
        f"{upper}_AUTO_UPDATE_DISABLED": "1",
        "SANDBOX_DISABLE_WEB_FETCH": "1",
    }


def _build_spec(harness_id):
    image_name = IMAGE_NAMES.get(harness_id, harness_id)
    return {
        "harness": harness_id,
        "image": f"agent-sandbox/harness-{image_name}:dev",
        "base_image": BASE_IMAGE,
        "build_context": "images/harnesses",
        "dockerfile": f"images/harnesses/{image_name}/Dockerfile",
        "launcher_script": f"images/harnesses/{image_name}/run.sh",
        "entrypoint": [f"{RUNTIME_DIR}/{image_name}/run.sh"],
        "task_args": list(HARNESS_TASK_ARGS[harness_id]),
        "binary": HARNESS_BINARIES[harness_id],
        "env": _static_env(image_name),
        "env_required": list(ENV_REQUIRED),
        "env_defaults": dict(ENV_DEFAULTS),
        "protocol": HARNESS_PROTOCOLS[harness_id],
        "limits": dict(HARNESS_LIMITS.get(harness_id, {})),
        "runtime_verified": False,
    }


_SPECS = {harness_id: _build_spec(harness_id) for harness_id in HARNESS_IDS}


def _validate_spec_paths(spec):
    """I8: spec paths are fixed, relative, traversal-free constants."""
    for field in ("build_context", "dockerfile", "launcher_script"):
        value = spec[field]
        if (type(value) is not str or not value or value.startswith("/")
                or "\x00" in value or "\\" in value
                or any(part in ("", ".", "..") for part in value.split("/"))):
            raise ValueError(f"spec {spec['harness']}: unsafe {field} {value!r}")
    if type(spec["entrypoint"]) is not list or len(spec["entrypoint"]) != 1:
        raise ValueError(f"spec {spec['harness']}: entrypoint must be one executable")
    task_args = spec.get("task_args")
    if (type(task_args) is not list or not task_args
            or not all(type(a) is str and a and "\x00" not in a for a in task_args)):
        raise ValueError(f"spec {spec['harness']}: task_args must be non-empty strings")


def _validate_all_specs():
    for harness_id, spec in _SPECS.items():
        if spec["runtime_verified"] is not False:
            raise ValueError(f"spec {harness_id}: runtime_verified must be False (I10)")
        if spec["harness"] != harness_id:
            raise ValueError(f"spec {harness_id}: harness id mismatch")
        if spec["protocol"] not in PROTOCOLS:
            raise ValueError(f"spec {harness_id}: unknown protocol {spec['protocol']!r}")
        _validate_spec_paths(spec)


_validate_all_specs()


def _validate_harness_id(harness_id):
    if type(harness_id) is not str or harness_id not in _SPECS:
        raise ValueError("harness id must be one of: " + ", ".join(HARNESS_IDS))
    return harness_id


def get(harness_id):
    """Return a private deep copy of one launch spec or raise ValueError (I5)."""
    _validate_harness_id(harness_id)
    return copy.deepcopy(_SPECS[harness_id])


def all_specs():
    """Return deep copies of every launch spec in deterministic order."""
    return tuple(copy.deepcopy(_SPECS[harness_id]) for harness_id in HARNESS_IDS)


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


def _validate_api_key(api_key):
    # Never echo the key value in error messages (I1).
    if type(api_key) is not str or not API_KEY_RX.fullmatch(api_key):
        raise ValueError(
            "OPENAI_API_KEY must be a single-run platform virtual key "
            "(sk-sbx-..., 20+ url-safe characters)")
    return api_key


def _validate_model(model):
    if type(model) is not str or model != MODEL_ALIAS:
        raise ValueError(f"OPENAI_MODEL must be exactly the logical alias {MODEL_ALIAS!r}")
    return model


def build_runtime_env(harness_id, *, base_url, api_key, model=MODEL_ALIAS):
    """Return the full deterministic launch env for one harness (I1, I5).

    Merges the static wrapper env with the three validated inference vars and
    hands back a deep copy. ``api_key`` is only ever carried in the returned
    mapping; it is never written into exception messages, specs, or logs.
    """
    _validate_harness_id(harness_id)
    env = copy.deepcopy(_SPECS[harness_id]["env"])
    env["OPENAI_BASE_URL"] = _validate_base_url(base_url)
    env["OPENAI_API_KEY"] = _validate_api_key(api_key)
    env["OPENAI_MODEL"] = _validate_model(model)
    return env


def redact_text(text, secret=""):
    """Unconditionally scrub the runtime key and sk-sbx-* tokens from text (I1)."""
    out = text
    if secret:
        out = out.replace(secret, "[REDACTED]")
    return PLATFORM_KEY_RX.sub("[REDACTED]", out)


def redact_obj(value, secret=""):
    """Recursively scrub secrets from any JSON-serializable structure (I1)."""
    if isinstance(value, str):
        return redact_text(value, secret)
    if isinstance(value, dict):
        return {redact_obj(k, secret): redact_obj(v, secret) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_obj(item, secret) for item in value]
    return value
