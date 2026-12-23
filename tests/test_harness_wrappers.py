"""Tier-1 tests for the M3.1 pluggable harness wrappers (D10, D18, D52).

Covers static Dockerfile/launcher security linting, fail-closed registry
validation (I5, I8), redaction of wrapper diagnostics (I1), trust tagging of
diagnostics (I2), zero baked secrets / zero DLP hits, and the honest
``runtime_verified=False`` claim (I10). Live ``docker build`` and container
runs remain Wave 2B (``make test-docker``); nothing here may open a release
gate.
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from types import SimpleNamespace
import unittest
from unittest import mock
from pathlib import Path

import yaml

from gateway.server import DLP_PATTERNS

ROOT = Path(__file__).resolve().parent.parent
HARNESSES_DIR = ROOT / "images" / "harnesses"
LAUNCHER = HARNESSES_DIR / "launcher.py"
IMAGE_NAMES = ("aimo", "hermes", "pi", "codex", "opencode", "goose", "deepseek", "vibe", "cline", "qwen-code", "claude-code", "antigravity",
               "grok-build")
HARNESS_IDS = (*IMAGE_NAMES[:-3], "claude-bare", "claude-normal", *IMAGE_NAMES[-2:])  # the two modes of Claude Code share an image
PIP_PACKAGES = {"aimo": "aimo-orchestrator", "hermes": "hermes-agent", "vibe": "mistral-vibe"}
OFFLINE_RELEASES = {
    "codex": ("0.179.0", "codex-x86_64-unknown-linux-musl.tar.gz",
              "8b465d21c85547983e2b4c789f5c05075b746fcff7cd67455b65481c78c93e74"),
    "qwen-code": ("0.30.6", "qwen-code-0.30.6.tgz",
                  "cac81bc88cb8b262ae89eca119a332c28dd4e83870998294c4578dc1061f5a66"),
    "pi": ("1.10.0", "pi-linux-x64.tar.gz",
           "9d3ab63c88f9974b74526b206592f50b2ef6e5858a5016d174a0234b28a6bd82"),
    "opencode": ("2.6.4", "opencode-linux-x64.tar.gz",
                 "df2551f1e95cb7f2a2582643303693faf09d0cda16689d5f9f7b1ff380bdd170"),
    "goose": ("1.64.0", "goose-x86_64-unknown-linux-musl.tar.gz",
              "b5e60faa5ba4a90d146ecd2dd49d10a4d87155a0ef87bf12e0069ddae095e5f2"),
    "deepseek": ("0.3.0-rc.4", "dsh-0.3.0-rc.4-linux-x64.tar.gz",
                 "8332cd0a3b6907aa82379e5a52b8a3b3aa20f6f457f891ddca798fe34ddf9c15"),
    "cline": ("3.0.77", "cline-linux-x64-3.0.77.tar.gz",
              "6f9f6e3f7aae2b1a68a1fdfddcfa59c1326931e9ca8dfd80e8ef0cc7a60e43f2"),
    "claude-code": ("2.1.355", "claude-code-linux-x64-2.1.355.tgz",
                    "b117921a1b74f2c6a3f97325ec3ca185cdc0180ab8d83eeba8441947632f831f"),
    "antigravity": ("1.6.2", "antigravity-cli-linux-x64-1.6.2.tar.gz",
                    "5d27b2b25f8a142815bf412d9a0bbde5e0cba4839f04616e6032f142b190736a"),
    "grok-build": ("2.0.25", "agent-host-2.0.25-linux-x86_64",
                   "beab55874d800d0c12946f349f2508e83c64cf4773c03f377611dafcf30e6f6f"),
}
TEST_KEY = "sk-sbx-testephemeralkey9876543210abcdef"
CHAT_CONTEXT = 262144  # one declared context for every client (ADR-0012)
CHAT_OUTPUT_LIMIT = 64000  # common output limit of one reply for every client (ADR-0012)

FORBIDDEN_TOOLS = re.compile(r"\b(sudo|curl|wget|nc|ncat|netcat|ssh|scp|dnsutils|su)\b", re.I)
SECRET_TOKENS = re.compile(
    r"(sk-sbx-|sk-ant-|sk-proj-|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|"
    r"BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY|OPENAI_API_KEY\s*=|ANTHROPIC_API_KEY\s*=)"
)


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


registry = _load_module("m31_harness_registry", HARNESSES_DIR / "registry.py")
launcher = _load_module("m31_launcher", LAUNCHER)


def _strict_guard_line(var, rc=False):
    """The exact fail-closed strict-numeric version guard line (WRP-4); rc also admits -rc.N."""
    return ('RUN echo "${' + var + '_VERSION}" | grep -Eq ' + chr(39)
            + r"^[0-9]+\.[0-9]+\.[0-9]+" + (r"(-rc\.[0-9]+)?" if rc else "") + "$" + chr(39)
            + ' || { echo "' + var
            + '_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }')


def spec_of(image_name):
    """A launch spec that uses this image."""
    return next(s for s in registry.all_specs() if s["image"] == f"agent-sandbox/harness-{image_name}:dev")


def lint_dockerfile(text, harness_id):
    """Return a list of security-contract violations for one wrapper Dockerfile."""
    problems = []
    upper = harness_id.upper().replace("-", "_")
    # WRP-5: strip # comment lines so commented-out directives cannot satisfy
    # or spoof the lint. Security scans below intentionally stay full-text.
    directive_text = "\n".join(ln for ln in text.splitlines()
                               if not ln.strip().startswith("#"))
    lines = [ln.strip() for ln in directive_text.splitlines()]
    from_lines = [ln for ln in lines if ln.startswith("FROM ")]
    if len(from_lines) != 1 or from_lines[0] != f"FROM {registry.BASE_IMAGE}":
        problems.append("from")
    if ":latest" in text.lower():
        problems.append("latest-tag")
    user_lines = [ln for ln in lines if ln.startswith("USER ")]
    if not user_lines:
        problems.append("user-missing")
    else:
        if not re.match(r"^USER 10001(:10001)?$", user_lines[-1]):
            problems.append("user-final-nonroot")
        for ln in user_lines:
            if not re.match(r"^USER (root|10001(:10001)?)$", ln):
                problems.append("user-allowlist")
    if f"ARG {upper}_VERSION" not in directive_text:
        problems.append("version-arg-missing")
    # DeepSeek Harness publishes release candidates only; every other pin stays numeric.
    if _strict_guard_line(upper, rc=harness_id == "deepseek") not in directive_text:
        problems.append("version-guard-missing")
    pkg = PIP_PACKAGES.get(harness_id)
    if pkg is not None:
        if f'"{pkg}==${{{upper}_VERSION}}"' not in directive_text:
            problems.append("pin-missing")
        if "--no-cache-dir" not in directive_text:
            problems.append("pip-cache")
    elif harness_id in OFFLINE_RELEASES:
        version, archive, digest = OFFLINE_RELEASES[harness_id]
        if (f'test "${upper}_VERSION" = "{version}"' not in directive_text
                or f"{digest}  /tmp/{archive}" not in directive_text
                or "sha256sum -c -" not in directive_text):
            problems.append("pin-missing")
    elif f'"@openai/codex@${{{upper}_VERSION}}"' not in directive_text:
        problems.append("pin-missing")
    if harness_id == "codex":
        # C2/WRP-4: the standalone musl binary is installed as a root-owned 0555
        # regular file (never a symlink), the layer's SUID bits are re-stripped,
        # and the attested non-root UID must be able to run the pinned version.
        for frag in ("install -m 0555 -o root -g root", "perm /6000", "codex --version",
                     "ln -s /usr/local/bin/codex /usr/local/bin/apply_patch"):
            if frag not in directive_text:
                problems.append("codex-install-missing")
        if "npm" in directive_text or "apt-get" in directive_text or "node" in directive_text:
            problems.append("codex-network-build")
    for key, value in spec_of(harness_id)["env"].items():
        if f"{key}={value}" not in directive_text:
            problems.append(f"env-missing:{key}")
    if "WORKDIR /workspace" not in directive_text:
        problems.append("workdir")
    if f'ENTRYPOINT ["/opt/sandbox/harnesses/{harness_id}/run.sh"]' not in directive_text:
        problems.append("entrypoint")
    if "CMD []" not in directive_text:
        problems.append("cmd")
    if "chmod 0555" not in directive_text:
        problems.append("immutable-launcher")
    if FORBIDDEN_TOOLS.search(text):
        problems.append("forbidden-tools")
    if SECRET_TOKENS.search(text):
        problems.append("secret-token")
    return problems


def lint_run_sh(text, harness_id):
    """Return a list of security-contract violations for one launcher script."""
    problems = []
    if not text.startswith("#!/bin/sh"):
        problems.append("shebang")
    if "set -eu" not in text:
        problems.append("strict-mode")
    if f"--harness {harness_id}" not in text:
        problems.append("harness-id")
    if f"--binary {spec_of(harness_id)['binary']}" not in text:
        problems.append("binary-path")
    if "exec python3 -B /opt/sandbox/harnesses/launcher.py" not in text:
        problems.append("exec-launcher")
    # WRP-1: the argument separator keeps harness flags away from launcher argparse.
    if '-- "$@"' not in text:
        problems.append("arg-separator")
    if FORBIDDEN_TOOLS.search(text):
        problems.append("forbidden-tools")
    if SECRET_TOKENS.search(text):
        problems.append("secret-token")
    return problems


def wrapper_files():
    """Every committed file under images/harnesses/."""
    return sorted(p for p in HARNESSES_DIR.rglob("*") if p.is_file())


class DockerfileSecurityTests(unittest.TestCase):
    """Static linting of the wrapper Dockerfiles and launchers (I1, D10, D18, D52)."""

    def test_all_wrapper_dockerfiles_pass_the_security_lint(self):
        for harness_id in IMAGE_NAMES:
            path = HARNESSES_DIR / harness_id / "Dockerfile"
            self.assertTrue(path.is_file(), f"missing {path}")
            problems = lint_dockerfile(path.read_text(encoding="utf-8"), harness_id)
            self.assertEqual(problems, [], f"{harness_id}: {problems}")

    def test_dockerfiles_derive_from_the_hardened_base_and_end_non_root(self):
        for harness_id in IMAGE_NAMES:
            text = (HARNESSES_DIR / harness_id / "Dockerfile").read_text(encoding="utf-8")
            self.assertIn(f"FROM {registry.BASE_IMAGE}", text)
            user_lines = [ln.strip() for ln in text.splitlines()
                          if ln.strip().startswith("USER ")]
            self.assertEqual(user_lines[-1], "USER 10001:10001")
            # root is only transient, for the pinned install step (D18).
            self.assertLess(text.index("USER root"), text.rindex("USER 10001:10001"))

    def test_dockerfiles_disable_telemetry_auto_update_and_web_fetch(self):
        for harness_id in IMAGE_NAMES:
            spec = spec_of(harness_id)
            text = (HARNESSES_DIR / harness_id / "Dockerfile").read_text(encoding="utf-8")
            for key, value in spec["env"].items():
                self.assertIn(f"{key}={value}", text)
            self.assertIn("DO_NOT_TRACK=1", text)
            self.assertIn("SANDBOX_DISABLE_WEB_FETCH=1", text)

    def test_lint_rejects_adversarial_dockerfiles(self):
        base = f"FROM {registry.BASE_IMAGE}\n"
        hostile = {
            "root-final": base + "USER root\n",
            "uid-zero": base + "USER 0\nUSER 10001:10001\n",
            "wrong-base": "FROM python:3.12-slim-bookworm\nUSER 10001:10001\n",
            "latest-tag": base + "USER 10001:10001\n# image :latest\n",
            "transfer-tool": base + "USER 10001:10001\nRUN curl https://example.invalid\n",
            "baked-key": base + "USER 10001:10001\nENV OPENAI_API_KEY=sk-sbx-aaaaaaaaaaaaaaaaaaaa\n",
            "unpinned": (base + "ARG AIMO_VERSION\nUSER root\n"
                         "RUN python3 -m pip install aimo-orchestrator\nUSER 10001:10001\n"),
            "no-workdir": base + "USER root\nUSER 10001:10001\n",
        }
        for name, text in hostile.items():
            with self.subTest(hostile=name):
                self.assertNotEqual(lint_dockerfile(text, "aimo"), [])

    def test_lint_rejects_loose_version_guard_and_broken_codex_install(self):
        # WRP-4: only the strict numeric guard satisfies the lint; the codex
        # offline install fragments (0555 regular file, SUID re-strip, UID
        # version check) are required, and no network build step may return.
        strict = _strict_guard_line("AIMO")
        loose = ('RUN test -n "${AIMO_VERSION}" || { echo "AIMO_VERSION build arg is '
                 'required (D18 pin)" >&2; exit 1; }')
        real = (HARNESSES_DIR / "aimo" / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn(strict, real)
        self.assertIn("version-guard-missing",
                      lint_dockerfile(real.replace(strict, loose), "aimo"))

        codex = (HARNESSES_DIR / "codex" / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("install -m 0555 -o root -g root", codex)
        self.assertIn("codex-x86_64-unknown-linux-musl.tar.gz", codex)
        tampered = codex.replace("install -m 0555 -o root -g root", "cp")
        self.assertIn("codex-install-missing", lint_dockerfile(tampered, "codex"))
        # C2: the npm/apt route could not resolve nodejs or npm under --network=none.
        readded = codex.replace("USER root\n", "USER root\nRUN apt-get install -y nodejs npm\n", 1)
        self.assertIn("codex-network-build", lint_dockerfile(readded, "codex"))

        # The release-candidate exception for DeepSeek Harness must not loosen other wrappers.
        goose = (HARNESSES_DIR / "goose" / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("version-guard-missing", lint_dockerfile(
            goose.replace(_strict_guard_line("GOOSE"), _strict_guard_line("GOOSE", rc=True)), "goose"))

    def test_offline_releases_require_checksum(self):
        for hid, (_, _, digest) in OFFLINE_RELEASES.items():
            image = (HARNESSES_DIR / hid / "Dockerfile").read_text(encoding="utf-8")
            for missing in (digest, "sha256sum -c -"):
                with self.subTest(harness=hid, missing=missing):
                    self.assertIn("pin-missing", lint_dockerfile(image.replace(missing, "true"), hid))
        self.assertIn("PI_OFFLINE=1", (HARNESSES_DIR / "pi" / "Dockerfile").read_text())

    def test_qwen_code_offline_chat_configuration(self):
        directory = HARNESSES_DIR / "qwen-code"
        image = (directory / "Dockerfile").read_text()
        self.assertIn("dde10a3a9dc4b3a942ecd0aef322dd9ed3ad869eebe7988cfba8101efd6ea937"
                      "  /tmp/node-v24.24.0-linux-x64.tar.gz", image)
        self.assertIn("qwen-code/settings.json /etc/qwen-code/settings.json", image)
        self.assertIn("--liftoff-only", image)
        for flag in ("QWEN_TELEMETRY_ENABLED=false", "QWEN_USAGE_STATISTICS_ENABLED=false",
                     "QWEN_CODE_DISABLE_PRECONNECT=1", "QWEN_DISABLE_AUTO_TITLE=1", "QWEN_CODE_DISABLE_ARTIFACT=1"):
            self.assertIn(flag, image)
        settings = json.loads((directory / "settings.json").read_text())
        self.assertEqual(settings["modelProviders"], {"openai": [{
            "id": "coder", "baseUrl": "$OPENAI_BASE_URL", "envKey": "OPENAI_API_KEY",
            "wireApi": "chat-completions",
            "generationConfig": {"contextWindowSize": CHAT_CONTEXT,
                                 "samplingParams": {"max_tokens": CHAT_OUTPUT_LIMIT, "temperature": 0, "top_p": 1}},
        }]})
        self.assertEqual(settings["tools"]["core"], ["read_file", "edit", "write_file", "run_shell_command"])
        # These tools were still advertised on the first S1 despite tools.core.
        self.assertEqual(set(settings["tools"]["disabled"]), {
            "agent", "list_agents", "send_message", "task_stop", "skill", "enter_worktree",
            "exit_worktree", "get_goal", "update_goal", "prune_tool_result", "record_artifact", "report_findings",
        })
        self.assertEqual(set(settings["skills"]["disabledLevels"]), {"project", "user", "extension", "bundled"})
        self.assertFalse(settings["tools"]["toolSearch"]["enabled"])
        self.assertFalse(settings["tools"]["workflowsEnabled"])
        self.assertFalse(settings["model"]["catalogRefresh"])
        self.assertFalse(settings["general"]["enableAutoUpdate"])
        self.assertFalse(settings["general"]["preventSystemSleep"])
        self.assertEqual(settings["mcp"]["allowed"], [])
        self.assertEqual(settings["context"]["fileName"], ".sandbox-no-context")
        self.assertFalse(settings["privacy"]["usageStatisticsEnabled"])
        self.assertFalse(settings["ui"]["enableFollowupSuggestions"])
        for flag in ("enableManagedAutoMemory", "enableManagedAutoDream", "enableAutoSkill", "enableTeamMemory"):
            self.assertFalse(settings["memory"][flag])
        for key in ("maxSessionTurns", "maxToolCalls", "maxWallTimeSeconds", "sessionTokenLimit"):
            self.assertEqual(settings["model"][key], -1)
        self.assertEqual(settings["context"]["autoCompactThreshold"], 1)

    def test_goose_fixed_recipe_and_per_run_state(self):
        directory = HARNESSES_DIR / "goose"
        image = (directory / "Dockerfile").read_text()
        for flag in (f"GOOSE_MAX_TOKENS={CHAT_OUTPUT_LIMIT}", f"GOOSE_CONTEXT_LIMIT={CHAT_CONTEXT}",
                     "GOOSE_AUTO_COMPACT_THRESHOLD=0",
                     "GOOSE_DISABLE_SESSION_NAMING=true", "GOOSE_TELEMETRY_ENABLED=false",
                     "GOOSE_DISABLE_KEYRING=1", "GOOSE_MODE=auto"):
            self.assertIn(flag, image)
        self.assertIn("GOOSE_PATH_ROOT=$(mktemp -d /tmp/", (directory / "run.sh").read_text())
        recipe = json.loads((directory / "task.json").read_text())
        self.assertEqual(recipe["prompt"], "{{ task }}")
        self.assertNotIn("instructions", recipe)
        self.assertEqual(recipe["extensions"], [
            {"type": "platform", "name": "developer", "available_tools": ["shell", "edit", "write", "tree"]}
        ])

    def test_opencode_uses_only_the_run_provider_and_local_tools(self):
        directory = HARNESSES_DIR / "opencode"
        image = (directory / "Dockerfile").read_text()
        self.assertIn("OPENCODE_CONFIG=/opt/sandbox/harnesses/opencode/opencode.json", image)
        for option in ("MODELS_FETCH", "AUTOUPDATE", "PROJECT_CONFIG", "FREE_MODELS"):
            self.assertIn(f"OPENCODE_DISABLE_{option}=1", image)
        config = json.loads((directory / "opencode.json").read_text())
        self.assertEqual(list(config["providers"]), ["sandbox"])
        provider = config["providers"]["sandbox"]
        self.assertEqual(provider["env"], ["OPENAI_API_KEY"])
        self.assertEqual(provider["settings"], {"baseURL": "{env:OPENAI_BASE_URL}"})
        self.assertEqual(provider["package"], "@opencode/ai/providers/openai-compatible")
        self.assertEqual(list(provider["models"]), ["coder"])
        self.assertEqual(provider["models"]["coder"]["limit"]["output"], CHAT_OUTPUT_LIMIT)
        self.assertEqual(config["permissions"][0], {"action": "*", "resource": "*", "effect": "deny"})
        self.assertEqual({(p["action"], p["resource"]) for p in config["permissions"] if p["effect"] == "allow"},
                         {("read", "*"), ("edit", "*"), ("shell", "*"), ("external_directory", "/input/*")})
        self.assertTrue({"-opencode.tools", "-opencode.tool.webfetch", "-opencode.tool.websearch",
                         "-opencode.tool.subagent"}.issubset(config["plugins"]))
        self.assertEqual(config["share"], "disabled")
        self.assertEqual(config["compaction"], {"auto": False, "background": False})
        self.assertTrue(config["agents"]["title"]["disabled"])

    def test_chat_wrappers_share_one_context_without_automatic_summaries(self):
        """A context that differs by client, or a hidden summary request, would skew a comparison."""
        files = {"pi": "run.sh", "hermes": "run.sh", "opencode": "opencode.json", "goose": "Dockerfile",
                 "deepseek": "sandbox.cordis.yml", "vibe": "run.sh", "cline": "run.sh", "grok-build": "run.sh"}
        text = {hid: (HARNESSES_DIR / hid / name).read_text(encoding="utf-8") for hid, name in files.items()}
        pattern = {"pi": r'"contextWindow": (\d+)', "hermes": r'"context_length": (\d+)',
                   "opencode": r'"limit": \{"context": (\d+)', "goose": r"GOOSE_CONTEXT_LIMIT=(\d+)",
                   "deepseek": r"contextWindow: (\d+)", "vibe": r"max_context_length = (\d+)",
                   "cline": r'"contextWindow": (\d+)', "grok-build": r"context_window = (\d+)"}
        declared = {hid: re.findall(rx, text[hid]) for hid, rx in pattern.items()}
        self.assertEqual(declared, dict.fromkeys(files, [str(CHAT_CONTEXT)]))
        for hid, off in (("pi", '{"compaction":{"enabled":false}}'), ("hermes", '"compression": {"enabled": False}'),
                         ("opencode", '"compaction": {"auto": false, "background": false}'),
                         ("goose", "GOOSE_AUTO_COMPACT_THRESHOLD=0"), ("deepseek", "auto: false"),
                         ("vibe", "auto_compact_threshold = 198144"),  # cannot be off; leaves room for 64,000
                         ("cline", '"compactionStrategy": "off"'), ("grok-build", "auto_compact_threshold_percent = 100")):
            self.assertIn(off, text[hid], hid)

    def test_chat_wrappers_share_one_output_limit(self):
        """ADR-0005: one per-call output ceiling for every Chat client; Cline is the control."""
        files = {"pi": "run.sh", "hermes": "run.sh", "opencode": "opencode.json", "goose": "Dockerfile",
                 "deepseek": "sandbox.cordis.yml", "vibe": "run.sh", "cline": "run.sh",
                 "qwen-code": "settings.json", "grok-build": "run.sh"}
        pattern = {"pi": r'"maxTokens": (\d+)', "hermes": r'"max_tokens": (\d+)',
                   "opencode": r'"output": (\d+)', "goose": r"GOOSE_MAX_TOKENS=(\d+)",
                   "deepseek": r"maxTokens: (\d+)", "vibe": r"agent_max_output_tokens = (\d+)",
                   "cline": r'"maxTokens": (\d+)', "qwen-code": r'"max_tokens": (\d+)',
                   "grok-build": r"max_completion_tokens = (\d+)"}
        for hid, rx in pattern.items():
            text = (HARNESSES_DIR / hid / files[hid]).read_text(encoding="utf-8")
            with self.subTest(harness=hid):
                self.assertEqual(re.findall(rx, text), [str(CHAT_OUTPUT_LIMIT)])

    def test_pi_and_hermes_generators_declare_the_common_limit(self):
        """Run the real generators: the declared value must be what the wrapper writes."""
        for hid, env_key in (("pi", "PI_CODING_AGENT_DIR"), ("hermes", "HERMES_HOME")):
            run_sh = (HARNESSES_DIR / hid / "run.sh").read_text(encoding="utf-8")
            script = run_sh.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
            with tempfile.TemporaryDirectory() as home, self.subTest(harness=hid):
                subprocess.run([sys.executable, "-B", "-c", script], check=True,
                               env={env_key: home, "OPENAI_BASE_URL": "http://10.0.0.5:8080/v1/"})
                if hid == "pi":
                    model = json.loads((Path(home) / "models.json").read_text())
                    model = model["providers"]["sandbox"]["models"][0]
                    found = (model["maxTokens"], model["contextWindow"])
                else:
                    model = json.loads((Path(home) / "config.yaml").read_text())["model"]
                    found = (model["max_tokens"], model["context_length"])
                self.assertEqual(found, (CHAT_OUTPUT_LIMIT, CHAT_CONTEXT))

    def test_only_the_host_call_limit_can_stop_a_task(self):
        """A lower turn or time cap inside one client would end larger tasks early and look like giving up."""
        from tools import m2_d1_spike as spike
        hermes = (HARNESSES_DIR / "hermes" / "run.sh").read_text(encoding="utf-8")
        goose = (HARNESSES_DIR / "goose" / "Dockerfile").read_text(encoding="utf-8")
        vibe = " ".join(registry.HARNESS_TASK_ARGS["vibe"])
        caps = re.findall(r"--max-turns (\d+) ", hermes + vibe) + re.findall(r"GOOSE_MAX_TURNS=(\d+)", goose)
        self.assertEqual(caps, ["1000"] * 3)
        self.assertNotIn("--time-limit", vibe)
        base = ["pi", "--run-id", "x", "--max-calls"]
        with mock.patch.object(spike, "run_pi", return_value={}) as host, contextlib.redirect_stdout(io.StringIO()):
            spike.main(base + caps[:1])
        self.assertEqual(host.call_args.args[5], 1000)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            spike.main(base + ["1001"])

    def test_deepseek_overlay_routes_only_the_gateway(self):
        directory = HARNESSES_DIR / "deepseek"
        image = (directory / "Dockerfile").read_text()
        self.assertIn("dde10a3a9dc4b3a942ecd0aef322dd9ed3ad869eebe7988cfba8101efd6ea937"
                      "  /tmp/node-v24.24.0-linux-x64.tar.gz", image)
        self.assertNotIn("npm install", image)
        for flag in ("DSH_TELEMETRY_DISABLED=1", "DSH_TELEMETRY_MODE=DISABLED",
                     "DSH_PERMISSION_MODE=danger-full-access", "NARB_DISABLE_NATIVE_CACHE=1"):
            self.assertIn(flag, image)
        class Loader(yaml.SafeLoader):
            """Keeps dsh !!js expressions as marked text instead of evaluating them."""
        Loader.add_constructor("tag:yaml.org,2002:js", lambda loader, node: "js:" + loader.construct_scalar(node))
        rows = yaml.load((directory / "sandbox.cordis.yml").read_text(), Loader=Loader)
        config = {row["id"]: row.get("config") for row in rows if not row.get("disabled")}
        disabled = {row["id"] for row in rows if row.get("disabled") is True}
        self.assertEqual(len(rows), len(config) + len(disabled))
        self.assertEqual(config, {
            "llm-pi-ai": {"providers": {"sandbox": {
                "displayName": "Sandbox gateway", "api": "openai-completions",
                "baseURL": "js:process.env.OPENAI_BASE_URL", "apiKeyEnv": "OPENAI_API_KEY",
                "models": [{"id": "coder", "contextWindow": CHAT_CONTEXT, "maxTokens": CHAT_OUTPUT_LIMIT}]}}},
            "agent-default-model": {"provider": "sandbox", "model": "coder"},
            "compaction-basic": {"auto": False},
        })
        self.assertEqual(disabled, {"agent-instructions", "session-title-llm", "tool-web", "llm-deepseek",
                                    "llm-deepseek-account", "session-log-deepseek",
                                    "plugin-package-inventory-deepseek", "session-telemetry-otel"})
        script = (directory / "run.sh").read_text()
        self.assertIn("DSH_HOME=$(mktemp -d /tmp/", script)
        self.assertIn("--patch /opt/sandbox/harnesses/deepseek/sandbox.cordis.yml", script)
        self.assertIn("--permission-mode danger-full-access --approval-policy never -- \"$@\"", script)

    def test_wrappers_refuse_workspace_configuration_before_launch(self):
        for hid, name, error in (("deepseek", ".env", "workspace_dotenv"),
                                 ("qwen-code", ".env", "workspace_config"),
                                 ("qwen-code", ".sandbox-no-context", "workspace_config"),
                                 ("qwen-code", ".qwen", "workspace_config"),
                                 ("antigravity", ".agents", "workspace_config"),
                                 ("antigravity", ".agent", "workspace_config"),
                                 ("antigravity", "_agents", "workspace_config"),
                                 ("antigravity", "_agent", "workspace_config"),
                                 ("antigravity", ".gemini", "workspace_config"),
                                 ("antigravity", "AGENTS.md", "workspace_config"),
                                 ("antigravity", "GEMINI.md", "workspace_config")):
            script = (HARNESSES_DIR / hid / "run.sh").read_text()
            roots = ("/workspace", "/input") if hid == "antigravity" else ("/workspace",)
            for target_root in roots:
                with tempfile.TemporaryDirectory() as tmp:
                    ws_dir, in_dir = Path(tmp, "ws"), Path(tmp, "inp")
                    ws_dir.mkdir()
                    in_dir.mkdir()
                    base = ws_dir if target_root == "/workspace" else in_dir
                    path, copy = base / name, Path(tmp, "run.sh")
                    rewritten = script.replace("/workspace", str(ws_dir)).replace("/input", str(in_dir))
                    copy.write_text(rewritten)
                    for kind, make in (("file", lambda: path.write_text("A=1\n")), ("directory", path.mkdir),
                                       ("dangling-symlink", lambda: path.symlink_to("missing"))):
                        with self.subTest(harness=hid, root=target_root, name=name, kind=kind):
                            make()
                            proc = subprocess.run(["sh", str(copy), "task"], capture_output=True, text=True,
                                                  env={"PATH": os.environ["PATH"]}, timeout=10)
                            report = json.loads(proc.stdout)
                            self.assertEqual((proc.returncode, proc.stderr), (launcher.EXIT_WORKSPACE, ""))
                            self.assertEqual(report["error_type"], error)
                            self.assertEqual({k: report[k] for k in ("schema", "trust", "diagnostic_only", "harness", "ok")},
                                             {"schema": launcher.SCHEMA, "trust": "self-reported", "diagnostic_only": True,
                                              "harness": hid, "ok": False})
                        path.rmdir() if kind == "directory" else path.unlink()

    def test_vibe_uses_per_run_home_and_env_key_indirection(self):
        directory = HARNESSES_DIR / "vibe"
        image = (directory / "Dockerfile").read_text()
        # Offline wheelhouse: no package index at build time (D18, D53).
        self.assertIn("--no-index --find-links=", image)
        self.assertIn('test "$VIBE_VERSION" = "3.2.7"', image)
        self.assertIn("8a6d449520651c1719827c6ba73ef3c2577587e4cd943480ce981cbabf191321", image)
        run_sh = (directory / "run.sh").read_text()
        self.assertIn("VIBE_HOME=$(mktemp -d /tmp/", run_sh)
        self.assertIn('api_key_env_var = "OPENAI_API_KEY"', run_sh)
        self.assertIn("enable_telemetry = false", run_sh)
        self.assertIn("enable_update_checks = false", run_sh)
        self.assertIn(f"agent_max_output_tokens = {CHAT_OUTPUT_LIMIT}", run_sh)
        # Run the real generator: a string match cannot see a value Vibe refuses.
        with tempfile.TemporaryDirectory() as home:
            script = run_sh.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
            subprocess.run([sys.executable, "-B", "-c", script], check=True,
                           env={"VIBE_HOME": home, "OPENAI_BASE_URL": "http://10.0.0.5:8080/v1/"})
            config = tomllib.loads((Path(home) / "config.toml").read_text())
        self.assertEqual(config["providers"][0]["api_base"], "http://10.0.0.5:8080/v1")
        self.assertEqual(config["agent_max_output_tokens"], CHAT_OUTPUT_LIMIT)
        self.assertEqual(config["compaction_max_output_tokens"], CHAT_OUTPUT_LIMIT)
        # One declared context for every Chat client (owner decision 2026-12-19). Vibe 3.2.7 always
        # summarizes at some point and sends at most window - summary start as max_tokens
        # (_completion.py, _request_config), so the start must leave room for the common limit.
        model = config["models"][0]
        self.assertEqual((model["max_context_length"], model["auto_compact_threshold"]), (CHAT_CONTEXT, CHAT_CONTEXT - CHAT_OUTPUT_LIMIT))
        self.assertTrue(config["strict_config"])
        self.assertFalse(config["enable_subagents"] or config["enable_background_processes"])
        # The key name is referenced, never assigned (I1).
        self.assertNotIn("OPENAI_API_KEY=", run_sh)

    def test_cline_uses_per_run_provider_settings_and_caps(self):
        directory = HARNESSES_DIR / "cline"
        image = (directory / "Dockerfile").read_text()
        # Offline platform tarball: no package index, Node or Bun at build time (D18, D53).
        self.assertIn('test "$CLINE_VERSION" = "3.0.77"', image)
        self.assertIn("6f9f6e3f7aae2b1a68a1fdfddcfa59c1326931e9ca8dfd80e8ef0cc7a60e43f2", image)
        self.assertIn("CLINE_TRUST_WORKSPACE=1", image)
        self.assertIn("CLINE_LOG_ENABLED=0", image)
        run_sh = (directory / "run.sh").read_text()
        self.assertIn("CLINE_DIR=$(mktemp -d /tmp/", run_sh)
        self.assertIn("CLINE_PROVIDER_SETTINGS_PATH=", run_sh)
        self.assertIn("CLINE_GLOBAL_SETTINGS_PATH=", run_sh)
        # Run the real generator: a string match cannot see a value the CLI refuses.
        with tempfile.TemporaryDirectory() as home:
            script = run_sh.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
            subprocess.run([sys.executable, "-B", "-c", script], check=True,
                           env={"CLINE_DIR": home, "OPENAI_API_KEY": TEST_KEY,
                                "OPENAI_BASE_URL": "http://10.0.0.5:8080/v1/"})
            providers = json.loads((Path(home) / "settings" / "providers.json").read_text())
            settings = json.loads((Path(home) / "settings" / "global-settings.json").read_text())
        entry = providers["providers"]["openai-compatible"]["settings"]
        self.assertEqual(entry["provider"], "openai-compatible")
        self.assertEqual(entry["model"], "coder")
        self.assertEqual(entry["baseUrl"], "http://10.0.0.5:8080/v1")
        # Owner decision 2026-12-19: gateway/profile cap raised to 32,000 so
        # Cline's flat client-default output budget is admissible; the
        # declarative field now matches the wire value (3.0.77 ignores it).
        self.assertEqual((entry["maxTokens"], entry["contextWindow"]), (CHAT_OUTPUT_LIMIT, CHAT_CONTEXT))
        self.assertEqual(entry["apiKey"], TEST_KEY)
        self.assertEqual(providers["lastUsedProvider"], "openai-compatible")
        self.assertEqual(settings, {"telemetryOptOut": True, "autoUpdateEnabled": False,
                                    "compactionStrategy": "off"})
        # The key name is referenced, never assigned (I1).
        self.assertNotIn("OPENAI_API_KEY=", run_sh)

    def test_codex_pins_the_responses_provider_and_noninteractive_policy(self):
        """M3.7: Codex 0.179 speaks only the Responses wire, so the per-run
        config must pin the gateway provider and a scripted-run policy."""
        directory = HARNESSES_DIR / "codex"
        run_sh = (directory / "run.sh").read_text()
        self.assertIn("CODEX_HOME=$(mktemp -d /tmp/codex.", run_sh)
        self.assertIn('wire_api = "responses"', run_sh)
        self.assertIn('env_key = "OPENAI_API_KEY"', run_sh)
        # Run the real generator: a string match cannot see a key the CLI refuses.
        script = run_sh.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
        with tempfile.TemporaryDirectory() as home:
            subprocess.run([sys.executable, "-B", "-c", script], check=True,
                           env={"CODEX_HOME": home, "OPENAI_BASE_URL": "http://10.0.0.5:8080/v1/"},
                           timeout=10)
            config = tomllib.loads((Path(home) / "config.toml").read_text())
        # The URL is interpolated into a TOML basic string, so a value that would
        # end or escape it fails closed before anything is written (I5, D10).
        for hostile in ("", 'http://10.0.0.5:8080/v1"x', "http://10.0.0.5:8080/v1\\y",
                        "http://10.0.0.5:8080/v1\n", "http://10.0.0.5:8080/v1\x7f"):
            with self.subTest(base_url=hostile), tempfile.TemporaryDirectory() as home:
                proc = subprocess.run([sys.executable, "-B", "-c", script], check=False, capture_output=True,
                                      text=True, env={"CODEX_HOME": home, "OPENAI_BASE_URL": hostile}, timeout=10)
                self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (2, "", ""))
                self.assertEqual(list(Path(home).iterdir()), [])
        self.assertEqual(config["model_provider"], "sandbox")
        self.assertEqual(config["model"], "coder")
        provider = config["model_providers"]["sandbox"]
        # Codex appends its own /responses to base_url, so the /v1 prefix stays.
        self.assertEqual(provider["base_url"], "http://10.0.0.5:8080/v1")
        self.assertEqual(provider["wire_api"], "responses")
        self.assertEqual(provider["env_key"], "OPENAI_API_KEY")
        self.assertNotIn("apiKey", provider)  # the key is read from the environment, never written (I1)
        self.assertEqual(config["approval_policy"], "never")
        self.assertEqual(config["sandbox_mode"], "danger-full-access")
        self.assertEqual(config["web_search"], "disabled")
        self.assertFalse(config["check_for_update_on_startup"])
        self.assertFalse(config["analytics"]["enabled"] or config["feedback"]["enabled"])
        self.assertEqual(config["history"]["persistence"], "none")
        # C1: the tool surface a scripted benchmark run may offer. Multi-agent
        # collaboration, persisted goals with automatic continuation, the remote
        # plugin catalog, app connectors and lifecycle hooks would each add
        # dispatches or egress the measurement must not have.
        features = config["features"]
        for flag in ("multi_agent", "goals", "remote_plugin", "apps", "hooks", "view_image"):
            self.assertIs(features[flag], False, flag)
        self.assertEqual(set(features), {"multi_agent", "goals", "remote_plugin", "apps", "hooks", "view_image"})
        # One declared context for every client (owner decision 2026-12-19). Codex 0.179 has
        # no per-call output-token key, so the gateway pins it from the shared limits.
        self.assertEqual(config["model_context_window"], CHAT_CONTEXT)
        self.assertEqual(config["model_auto_compact_token_limit"], CHAT_CONTEXT - CHAT_OUTPUT_LIMIT)
        # The key name is referenced, never assigned (I1).
        self.assertNotIn("OPENAI_API_KEY=", run_sh)
        # Registry side: non-interactive invocation and the Responses route (I2, no approver).
        self.assertEqual(registry.HARNESS_TASK_ARGS["codex"][:3], ("exec", "--skip-git-repo-check", "--ephemeral"))
        self.assertEqual(registry.HARNESS_PROTOCOLS["codex"], "responses")

    def test_claude_code_limits_and_switches(self):
        """M3.9: the common limits, and every documented switch that keeps a request within what the gateway takes."""
        image = (HARNESSES_DIR / "claude-code" / "Dockerfile").read_text()
        env = dict(re.findall(r"([A-Z][A-Z0-9_]+)=(\S+)", image.split("ENV ", 1)[1].split("WORKDIR", 1)[0]))
        self.assertEqual((int(env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"]), int(env["CLAUDE_CODE_MAX_CONTEXT_TOKENS"])),
                         (CHAT_OUTPUT_LIMIT, CHAT_CONTEXT))
        self.assertEqual({k: env.get(k) for k in (
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "DISABLE_UPDATES", "DISABLE_AUTO_COMPACT", "DISABLE_PROMPT_CACHING",
            "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS", "CLAUDE_CODE_DISABLE_NONSTREAMING_FALLBACK",
            "CLAUDE_CODE_ATTRIBUTION_HEADER", "CLAUDE_CODE_EFFORT_LEVEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL")}, {
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_UPDATES": "1", "DISABLE_AUTO_COMPACT": "1",
            "DISABLE_PROMPT_CACHING": "1", "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1",
            "CLAUDE_CODE_DISABLE_NONSTREAMING_FALLBACK": "1", "CLAUDE_CODE_ATTRIBUTION_HEADER": "0",
            "CLAUDE_CODE_EFFORT_LEVEL": "auto", "ANTHROPIC_DEFAULT_HAIKU_MODEL": "coder"})
        self.assertEqual(env["CLAUDE_CODE_MAX_RETRIES"], "2")  # a refusal lasts for the whole run, so do not go on asking
        # The host ends a silent reply after 300 s and the gateway after 330 s. The client must not give up earlier.
        self.assertGreater(int(env["CLAUDE_STREAM_IDLE_TIMEOUT_MS"]), 330_000)
        # Two checksums: the npm archive, and the program as Anthropic's signed manifest names it. No Node, no installer.
        self.assertEqual(len(re.findall(r'echo "[0-9a-f]{64}  /tmp/\S+" \| sha256sum -c -', image)), 2)
        self.assertNotRegex(image, r"RUN[^#]*\b(npm|node|apt-get)\b")

    def test_claude_code_modes_differ_only_in_mode_and_write_tool(self):
        """ADR-0008: both modes leave out the workspace's own settings, which could run commands or redirect the client."""
        bare, normal = (registry.HARNESS_TASK_ARGS[h] for h in ("claude-bare", "claude-normal"))
        self.assertEqual(bare[:4], ("--bare", "--tools", "Bash,Read,Edit", "--model"))
        self.assertEqual(normal[:3], ("--tools", "Bash,Read,Edit,Write", "--model"))
        self.assertEqual(bare[3:], normal[2:])
        self.assertEqual(normal[normal.index("--setting-sources") + 1], "user")
        self.assertIn("--no-session-persistence", normal)
        self.assertEqual(normal[-2:], ("-p", registry.DEFAULT_TASK_PROMPT))
        self.assertEqual({t for args in (bare, normal) for t in args[args.index("--tools") + 1].split(",")},
                         set(registry.CLAUDE_CODE_TOOL_NAMES))

    def test_claude_code_wrapper_translates_the_platform_variables(self):
        """Claude Code appends /v1/messages itself. The key stays in the environment (I1), state in a folder of this run."""
        script = (HARNESSES_DIR / "claude-code" / "run.sh").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            stub, copy = Path(tmp, "python3"), Path(tmp, "run.sh")
            stub.write_text('#!/bin/sh\nprintf "%s\\n" "$ANTHROPIC_BASE_URL" "$ANTHROPIC_AUTH_TOKEN" "$CLAUDE_CONFIG_DIR" "$@"\n')
            stub.chmod(0o755)
            copy.write_text(script.replace("/tmp/claude-config", tmp + "/claude-config"))

            def launch(url):
                return subprocess.run(["sh", str(copy), "--bare", "a b"], capture_output=True, text=True, timeout=10,
                                      env={"PATH": tmp + ":" + os.environ["PATH"], "OPENAI_BASE_URL": url, "OPENAI_API_KEY": TEST_KEY})
            for url in ("http://10.0.0.5:8080/v1", "http://10.0.0.5:8080/v1/"):
                base, token, config, *args = launch(url).stdout.splitlines()
                self.assertEqual((base, token), ("http://10.0.0.5:8080", TEST_KEY))
                # Normal mode tells the model this path. A name that changes would change every prompt.
                self.assertEqual(config, tmp + "/claude-config")
                self.assertEqual((Path(config).stat().st_mode & 0o777, list(Path(config).iterdir())), (0o700, []))
                self.assertEqual(args, ["-B", "/opt/sandbox/harnesses/launcher.py", "--harness", "claude-code", "--binary",
                                        "/usr/local/bin/claude", "--workspace", "/workspace", "--", "--bare", "a b"])
                refused = launch(url)  # the folder of an earlier run, or one that somebody planted
                self.assertEqual((refused.returncode != 0, refused.stdout), (True, ""))
                Path(config).rmdir()

    def test_antigravity_limits_checksums_and_wrapper(self):
        """ADR-0010: dual SHA-512/SHA-256 verification, documented switches, and key-free settings.json."""
        image = (HARNESSES_DIR / "antigravity" / "Dockerfile").read_text()
        self.assertIn("sha512sum -c -", image)
        self.assertEqual(len(re.findall(r'echo "[0-9a-f]{64}  /tmp/\S+" \| sha256sum -c -', image)), 2)
        self.assertNotRegex(image, r"RUN[^#]*\b(npm|node|apt-get)\b")
        for flag in ("AGY_CLI_DISABLE_AUTO_UPDATE=true", "AGY_CLI_GRAPHICS=off", "AGY_CLI_OSC94=off",
                     "AGY_CLI_AUTO_COMPACT_OVERRIDE=198144"):
            self.assertIn(flag, image)
        script = (HARNESSES_DIR / "antigravity" / "run.sh").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp, "ws")
            ws.mkdir()
            stub, copy = Path(tmp, "stub-launcher"), Path(tmp, "run.sh")
            stub.write_text('#!/bin/sh\nprintf "%s\\n" "$GOOGLE_GEMINI_BASE_URL" "$GEMINI_API_KEY" "$AGY_CONFIG_DIR" "$@"\n')
            stub.chmod(0o755)
            copy.write_text(
                script.replace("/workspace", str(ws))
                .replace("/tmp/agy-config", tmp + "/agy-config")
                .replace("/tmp/sandbox-home", tmp + "/sandbox-home")
                .replace("exec python3 -B /opt/sandbox/harnesses/launcher.py", f"exec {stub}")
            )
            res = subprocess.run(["sh", str(copy), "--model", "coder"], capture_output=True, text=True, timeout=10,
                                 env={"PATH": os.environ["PATH"], "OPENAI_BASE_URL": "http://10.0.0.5:8080/v1/",
                                      "OPENAI_API_KEY": TEST_KEY})
            self.assertEqual(res.returncode, 0, res.stderr)
            base, key, cfg_dir, *args = res.stdout.splitlines()
            self.assertEqual((base, key, cfg_dir), ("http://10.0.0.5:8080", TEST_KEY, tmp + "/agy-config"))
            self.assertEqual(args, ["--harness", "antigravity", "--binary", "/usr/local/bin/agy",
                                    "--workspace", str(ws), "--", "--model", "coder"])
            settings_raw = Path(cfg_dir, "settings.json").read_text(encoding="utf-8")
            self.assertNotIn(TEST_KEY, settings_raw)
            settings = json.loads(settings_raw)
            self.assertEqual(settings["modelProvider"], "gemini")
            self.assertEqual(settings["customModelsConfig"]["customModels"]["coder"]["modelName"], "gemini-api://coder")
            self.assertEqual(settings["customModelsConfig"]["customModels"]["coder"]["maxTokens"], CHAT_CONTEXT)
            self.assertFalse(settings["enableTerminalSandbox"])
            self.assertEqual(settings["permissions"]["deny"], ["read_url(*)", "execute_url(*)", "mcp(*)"])
            # Second run into existing config dir fails closed.
            refused = subprocess.run(["sh", str(copy)], capture_output=True, text=True, timeout=10,
                                     env={"PATH": os.environ["PATH"], "OPENAI_BASE_URL": "http://10.0.0.5:8080/v1",
                                          "OPENAI_API_KEY": TEST_KEY})
            self.assertNotEqual(refused.returncode, 0)

    def test_grok_build_pins_unpacking_and_wrapper(self):
        """ADR-0011: pins owned by root, a runtime checked against the vendor's list, and a configuration without the key."""
        directory = HARNESSES_DIR / "grok-build"
        image = (directory / "Dockerfile").read_text()
        for part in ("sha256sum --quiet -c SHA256SUMS", "setpriv --reuid=10001 --regid=10001 --clear-groups grok agent-host --help",
                     "chown -R root:root /opt/grok-runtime", "chmod 0444 /etc/grok/requirements.toml", "UV_THREADPOOL_SIZE=1",
                     "TOKIO_WORKER_THREADS=1", "MALLOC_ARENA_MAX=1", "MALLOC_CONF=narenas:1,dirty_decay_ms:0,muzzy_decay_ms:0"):
            self.assertIn(part, image)
        pins = tomllib.loads((directory / "requirements.toml").read_text())
        self.assertEqual((pins.pop("fail_closed"), pins.pop("allow_hosted_models"), pins.pop("disable_web_search")), (True, False, True))
        self.assertEqual((pins["sandbox"].pop("profile"), pins["harness"].pop("disable_workspace_teleport")), ("off", True))
        compat = pins.pop("compat")
        self.assertEqual({k: set(v) for k, v in compat.items()}, {
            "cursor": {"agents", "hooks", "mcps", "rules", "skills"}, "claude": {"agents", "hooks", "mcps", "rules", "skills"},
            "codex": {"hooks", "skills"}})
        self.assertLessEqual({"telemetry", "remote_fetch", "managed_config", "cloud_agents", "codebase_indexing", "web_fetch",
                              "writeback", "cursor_hook_entries", "cursor_project_policy"}, set(pins["features"]))
        self.assertLessEqual({"cli", "telemetry", "diagnostics", "subagents", "session"}, set(pins))
        self.assertEqual({value for table in (*pins.values(), *compat.values()) for value in table.values()}, {False})
        self.assertNotIn("--trust", registry.HARNESS_TASK_ARGS["grok-build"])  # it lets the hooks of a repository in
        script = (directory / "run.sh").read_text()
        self.assertNotIn("--trust", script.replace("# Never pass --trust:", ""))
        with tempfile.TemporaryDirectory() as tmp:
            stub, copy, home = Path(tmp, "stub-launcher"), Path(tmp, "run.sh"), Path(tmp, "home")
            stub.write_text('#!/bin/sh\nprintf "%s\\n" "$HOME" "$@"\n')
            stub.chmod(0o755)
            copy.write_text(script.replace("/tmp/sandbox-home", str(home))
                            .replace("exec python3 -B /opt/sandbox/harnesses/launcher.py", f"exec {stub}"))

            def launch(url):
                return subprocess.run(["sh", str(copy), *registry.HARNESS_TASK_ARGS["grok-build"]], capture_output=True, text=True,
                                      timeout=10, env={"PATH": os.environ["PATH"], "OPENAI_BASE_URL": url, "OPENAI_API_KEY": TEST_KEY})
            self.assertEqual(launch("http://10.0.0.5:8080/v1/").stdout.splitlines(), [
                str(home), "--harness", "grok-build", "--binary", "/usr/local/bin/grok", "--workspace", "/workspace", "--",
                "-p", registry.DEFAULT_TASK_PROMPT, "-m", "coder", "--always-approve", "--disallowed-tools",
                "AskQuestion,SwitchMode,CreateGoal,UpdateGoal,GetMcpTools,CallMcpTool,ListMcpResources,FetchMcpResource",
                "--background-shell-timeout", "60"])
            text = (home / ".grok/config.toml").read_text()
            self.assertNotIn(TEST_KEY, text)
            self.assertEqual(tomllib.loads(text), {
                "models": {"default": "coder"}, "session": {"auto_compact_threshold_percent": 100},
                "model": {"coder": {"model": "coder", "base_url": "http://10.0.0.5:8080/v1", "env_key": "OPENAI_API_KEY",
                                    "api_backend": "responses", "supports_reasoning_text_replay": True, "context_window": CHAT_CONTEXT,
                                    "max_completion_tokens": CHAT_OUTPUT_LIMIT, "max_retries": 3}}})
            for bad in ("", "file:///etc/passwd", "http://user:pass@10.0.0.5/v1", "http://10.0.0.5/v1\n[models]"):
                with self.subTest(url=bad):
                    self.assertEqual((launch(bad).returncode, launch(bad).stdout), (2, ""))

    def test_lint_ignores_commented_out_directives(self):
        # WRP-5: comments can neither satisfy nor spoof directive checks.
        base = f"FROM {registry.BASE_IMAGE}\n"
        problems = lint_dockerfile(base + "# USER 10001:10001\n", "aimo")
        self.assertIn("user-missing", problems)
        # A commented :latest mention is still flagged (full-text scan).
        self.assertIn("latest-tag",
                      lint_dockerfile(base + "USER 10001:10001\n# image :latest\n", "aimo"))

    def test_launcher_scripts_pass_the_security_lint(self):
        for harness_id in IMAGE_NAMES:
            path = HARNESSES_DIR / harness_id / "run.sh"
            self.assertTrue(path.is_file(), f"missing {path}")
            problems = lint_run_sh(path.read_text(encoding="utf-8"), harness_id)
            self.assertEqual(problems, [], f"{harness_id}: {problems}")

    def test_launcher_lint_rejects_adversarial_scripts(self):
        good = ("#!/bin/sh\nset -eu\nexec python3 -B /opt/sandbox/harnesses/launcher.py "
                f"--harness aimo --binary {registry.HARNESS_BINARIES['aimo']} -- \"$@\"\n")
        self.assertEqual(lint_run_sh(good, "aimo"), [])
        hostile = {
            "no-shebang": good.replace("#!/bin/sh\n", ""),
            "no-strict-mode": good.replace("set -eu\n", ""),
            "wrong-harness": good.replace("--harness aimo", "--harness codex"),
            "no-arg-separator": good.replace('-- "$@"', '"$@"'),
            "transfer-tool": good + "wget https://example.invalid\n",
        }
        for name, text in hostile.items():
            with self.subTest(hostile=name):
                self.assertNotEqual(lint_run_sh(text, "aimo"), [])


class RegistrySpecTests(unittest.TestCase):
    """Deterministic, deep-copied, honest launch specs (I5, I8, I10)."""

    def test_every_harness_has_a_complete_deterministic_spec(self):
        for harness_id in HARNESS_IDS:
            with self.subTest(harness=harness_id):
                spec = registry.get(harness_id)
                self.assertEqual(spec["harness"], harness_id)
                image_name = "claude-code" if harness_id.startswith("claude-") else harness_id
                self.assertEqual(spec["image"], f"agent-sandbox/harness-{image_name}:dev")
                self.assertEqual(spec["base_image"], "agent-sandbox/base:dev")
                self.assertEqual(spec["entrypoint"],
                                 [f"/opt/sandbox/harnesses/{image_name}/run.sh"])
                self.assertEqual(spec["binary"], registry.HARNESS_BINARIES[harness_id])
                self.assertEqual(tuple(spec["env_required"]),
                                 ("OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL"))
                self.assertEqual(spec["env_defaults"], {"OPENAI_MODEL": "coder"})
                self.assertEqual(spec["protocol"], {"codex": "responses", "grok-build": "responses", "claude-code": "messages", "antigravity": "gemini"}.get(image_name, "chat"))
                self.assertIs(spec["runtime_verified"], False)

    def test_all_specs_are_ordered_deep_copies_and_isolated(self):
        specs = registry.all_specs()
        self.assertEqual([s["harness"] for s in specs], list(HARNESS_IDS))
        self.assertEqual(registry.all_specs(), specs)
        specs[0]["env"]["DO_NOT_TRACK"] = "0"
        specs[0]["entrypoint"].append("/bin/sh")
        fresh = registry.get("aimo")
        self.assertEqual(fresh["env"]["DO_NOT_TRACK"], "1")
        self.assertEqual(fresh["entrypoint"], ["/opt/sandbox/harnesses/aimo/run.sh"])
        mutated = registry.get("hermes")
        mutated["image"] = "evil:latest"
        self.assertEqual(registry.get("hermes")["image"],
                         "agent-sandbox/harness-hermes:dev")

    def test_spec_paths_are_safe_and_exist_on_disk(self):
        for harness_id in HARNESS_IDS:
            spec = registry.get(harness_id)
            for field in ("build_context", "dockerfile", "launcher_script"):
                value = spec[field]
                self.assertFalse(value.startswith("/"), value)
                self.assertNotIn("..", value.split("/"))
                self.assertNotIn("\x00", value)
            image_name = spec["image"].removeprefix("agent-sandbox/harness-").removesuffix(":dev")
            self.assertEqual(spec["dockerfile"], f"images/harnesses/{image_name}/Dockerfile")
            self.assertEqual(spec["launcher_script"], f"images/harnesses/{image_name}/run.sh")
            self.assertTrue((ROOT / spec["dockerfile"]).is_file())
            self.assertTrue((ROOT / spec["launcher_script"]).is_file())

    def test_runtime_verified_is_never_true_in_any_serialized_spec(self):
        payload = json.loads(json.dumps(list(registry.all_specs()), sort_keys=True))
        found = []

        def walk(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    if key == "runtime_verified":
                        found.append(value)
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(payload)
        self.assertEqual(len(found), len(HARNESS_IDS))
        self.assertTrue(all(value is False for value in found))

    def test_unknown_and_malformed_harness_ids_are_rejected(self):
        for bad in (None, 1, True, 3.5, b"aimo", "", "AIMO", "aimo ", " aimo",
                    "aimo\n", "../aimo", "aimo/../codex", "codex\x00", "hermes/",
                    [], {}, "root"):
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(ValueError):
                    registry.get(bad)
                with self.assertRaises(ValueError):
                    registry.build_runtime_env(bad, base_url="http://h/v1",
                                               api_key=TEST_KEY)

    def test_build_runtime_env_merges_static_and_validated_inference_env(self):
        env = registry.build_runtime_env("pi", base_url="http://llm-gateway:8080/v1/",
                                         api_key=TEST_KEY)
        self.assertEqual(env["OPENAI_BASE_URL"], "http://llm-gateway:8080/v1")
        self.assertEqual(env["OPENAI_API_KEY"], TEST_KEY)
        self.assertEqual(env["OPENAI_MODEL"], "coder")
        self.assertEqual(env["DO_NOT_TRACK"], "1")
        self.assertEqual(env["PI_TELEMETRY_DISABLED"], "1")
        self.assertEqual(env["PI_AUTO_UPDATE_DISABLED"], "1")
        env["OPENAI_MODEL"] = "gpt-4"
        self.assertEqual(registry.get("pi")["env_defaults"]["OPENAI_MODEL"], "coder")


class RegistryValidationTests(unittest.TestCase):
    """Fail-closed I5 validation of the runtime inference env."""

    BAD_URLS = (None, "", "   ", 5, True, "file:///etc/passwd", "ftp://h/v1",
                "http://user:pass@h/v1", "http://h/v1?x=1", "http://h/v1#frag",
                "http:///v1", "http://h:99999/v1", "not-a-url",
                # WRP-2: control characters, whitespace, empty markers, port 0.
                "http://h/v1\r\nX-Inject: 1", "http://h/v1\n", "http://h/v\x001",
                "http://h/v\x7f1", "http://h /v1", " http://h/v1", "http://h/v1 ",
                "http://h/\tv1", "http://h:0/v1", "http://h/v1?", "http://h/v1#")

    def test_malformed_base_urls_are_rejected_without_leaking_the_key(self):
        for bad in self.BAD_URLS:
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(ValueError) as ctx:
                    registry.build_runtime_env("aimo", base_url=bad, api_key=TEST_KEY)
                self.assertNotIn(TEST_KEY, str(ctx.exception))

    def test_non_virtual_or_malformed_api_keys_are_rejected_without_leaking(self):
        bad_keys = (None, "", 5, True, "sk-sbx-short", "sk-sbx-" + "a" * 20 + "\n",
                    TEST_KEY + "\r\nX-Inject: 1", "sk-ant-" + "a" * 20,
                    "sk-proj-" + "b" * 20, "AKIAIOSFODNN7EXAMPLE")
        for bad in bad_keys:
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(ValueError) as ctx:
                    registry.build_runtime_env("aimo", base_url="http://h/v1", api_key=bad)
                if type(bad) is str and bad:
                    self.assertNotIn(bad, str(ctx.exception))

    def test_model_override_is_rejected(self):
        for bad in ("gpt-4", "coder\n", " coder", "", None, True, 1, "CODER"):
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(ValueError):
                    registry.build_runtime_env("aimo", base_url="http://h/v1",
                                               api_key=TEST_KEY, model=bad)

    def test_redaction_scrubs_keys_and_platform_tokens(self):
        secret = TEST_KEY
        text = f"auth {secret} and bare sk-sbx-{'z' * 24} end"
        redacted = registry.redact_text(text, secret)
        self.assertNotIn(secret, redacted)
        self.assertNotIn("sk-sbx-zzzz", redacted)
        self.assertIn("[REDACTED]", redacted)
        nested = registry.redact_obj({"a": [secret, {"b": secret}]}, secret)
        self.assertNotIn(secret, json.dumps(nested))
        self.assertEqual(nested, {"a": ["[REDACTED]", {"b": "[REDACTED]"}]})
        self.assertEqual(registry.redact_obj(7), 7)


class LauncherFunctionalTests(unittest.TestCase):
    """Tier-1 preflight runs of the shared launcher (I1, I2, I5, I8).

    Fail-closed validation paths run in-process through ``launcher.main(argv)``
    (no subprocess needed: every validation failure exits via SystemExit before
    execve). The end-to-end ``execve`` path stays covered by real subprocess
    spawns (success env inheritance, ``--`` flag forwarding, URL normalization).
    """

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.home = self.root / "sub" / "home"

    def _run(self, args, *, key=TEST_KEY, model="coder",
             base_url="http://127.0.0.1:9/v1", home=None):
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(home) if home is not None else str(self.home),
            "OPENAI_BASE_URL": base_url,
            "OPENAI_API_KEY": key,
        }
        if model is not None:
            env["OPENAI_MODEL"] = model
        return subprocess.run(
            [sys.executable, "-B", str(LAUNCHER), *args],
            env=env, capture_output=True, text=True, timeout=15.0, check=False)

    def _run_in_process(self, args, *, key=TEST_KEY, model="coder",
                        base_url="http://127.0.0.1:9/v1", home=None):
        """Run a fail-closed validation path in-process via launcher.main().

        Mirrors _run()'s controlled environment exactly (same keys, same
        defaults). The execve guard turns any validation regression that would
        reach exec into a loud in-process failure; such regressions must instead
        fail closed with a tagged diagnostic before exec, as asserted below.
        """
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(home) if home is not None else str(self.home),
            "OPENAI_BASE_URL": base_url,
            "OPENAI_API_KEY": key,
        }
        if model is not None:
            env["OPENAI_MODEL"] = model
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(os, "execve",
                                  side_effect=AssertionError("execve reached in-process")):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = launcher.main(list(args))
                except SystemExit as exc:
                    code = exc.code if isinstance(exc.code, int) else 1
        return SimpleNamespace(returncode=0 if code is None else code,
                               stdout=out.getvalue(), stderr=err.getvalue())

    def _fake_binary(self, name="fake-harness"):
        binary = self.root / name
        # Arg-aware stand-in: dumps env next to the --dump path and records
        # argv verbatim in "<dump>.args" so forwarding can be asserted (WRP-1).
        binary.write_text(
            "#!/bin/sh\n"
            'out=""; prev=""\n'
            'for a in "$@"; do\n'
            '  if [ "$prev" = "--dump" ]; then out="$a"; fi\n'
            '  prev="$a"\n'
            "done\n"
            '{ printenv OPENAI_MODEL; printenv OPENAI_BASE_URL; } > "$out"\n'
            "printf '%s\\n' \"$@\" > \"$out.args\"\n"
            "exit 0\n",
            encoding="utf-8")
        binary.chmod(0o755)
        return binary

    def _assert_tagged(self, proc, error_type):
        self.assertNotEqual(proc.returncode, 0)
        report = json.loads(proc.stdout)
        self.assertEqual(report["schema"], "sandbox.harness_wrapper.v1")
        self.assertEqual(report["trust"], "self-reported")
        self.assertIs(report["diagnostic_only"], True)
        self.assertIs(report["ok"], False)
        self.assertEqual(report["error_type"], error_type)
        self.assertNotIn(TEST_KEY, proc.stdout + proc.stderr)
        self.assertNotIn("sk-sbx-", proc.stdout)
        return report

    def test_missing_binary_fails_closed_with_tagged_diagnostic(self):
        proc = self._run_in_process(["--harness", "aimo", "--binary", "/nonexistent/xyz",
                                     "--workspace", str(self.workspace)])
        self.assertEqual(proc.returncode, 3)
        self._assert_tagged(proc, "invalid_binary")

    def test_invalid_model_missing_key_and_bad_base_url_fail_closed(self):
        proc = self._run_in_process(["--harness", "pi", "--binary", str(self._fake_binary()),
                                     "--workspace", str(self.workspace)], model="gpt-4")
        self.assertEqual(proc.returncode, 2)
        self._assert_tagged(proc, "invalid_model")

        proc = self._run_in_process(["--harness", "pi", "--binary", str(self._fake_binary()),
                                     "--workspace", str(self.workspace)], key="")
        self.assertEqual(proc.returncode, 2)
        self._assert_tagged(proc, "missing_api_key")

        proc = self._run_in_process(["--harness", "pi", "--binary", str(self._fake_binary()),
                                     "--workspace", str(self.workspace)],
                                    base_url="file:///etc/passwd")
        self.assertEqual(proc.returncode, 2)
        self._assert_tagged(proc, "invalid_base_url")

    def test_unknown_harness_id_is_rejected_before_any_exec(self):
        proc = self._run_in_process(["--harness", "../aimo", "--binary", "/nonexistent/x",
                                     "--workspace", str(self.workspace)])
        self.assertEqual(proc.returncode, 2)
        # WRP-3: usage errors route through the tagged, redacted channel.
        self._assert_tagged(proc, "usage_error")

    def test_missing_and_symlinked_workspace_are_rejected(self):
        binary = str(self._fake_binary())
        proc = self._run_in_process(["--harness", "codex", "--binary", binary,
                                     "--workspace", str(self.root / "nope")])
        self.assertEqual(proc.returncode, 4)
        self._assert_tagged(proc, "invalid_workspace")

        link = self.root / "ws-link"
        os.symlink(str(self.workspace), str(link))
        proc = self._run_in_process(["--harness", "codex", "--binary", binary,
                                     "--workspace", str(link)])
        self.assertEqual(proc.returncode, 4)
        self._assert_tagged(proc, "invalid_workspace")

    def test_binary_symlink_and_relative_paths_are_rejected(self):
        real = self._fake_binary()
        link = self.root / "fake-link"
        os.symlink(str(real), str(link))
        proc = self._run_in_process(["--harness", "hermes", "--binary", str(link),
                                     "--workspace", str(self.workspace)])
        self.assertEqual(proc.returncode, 3)
        self._assert_tagged(proc, "invalid_binary")

        proc = self._run_in_process(["--harness", "hermes", "--binary", "fake-harness",
                                     "--workspace", str(self.workspace)])
        self.assertEqual(proc.returncode, 3)
        self._assert_tagged(proc, "invalid_binary")

        proc = self._run_in_process(["--harness", "hermes", "--binary", str(self.root) + "//fake-harness",
                                     "--workspace", str(self.workspace)])
        self.assertEqual(proc.returncode, 3)
        self._assert_tagged(proc, "invalid_binary")

    def test_success_execs_harness_with_validated_env_and_creates_home(self):
        binary = self._fake_binary()
        dump = self.root / "env-dump.txt"
        proc = self._run(["--harness", "aimo", "--binary", str(binary),
                          "--workspace", str(self.workspace), "--", "--dump", str(dump)])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertEqual(dump.read_text(encoding="utf-8").splitlines(),
                         ["coder", "http://127.0.0.1:9/v1"])
        self.assertTrue(self.home.is_dir())
        self.assertEqual(os.stat(self.home).st_mode & 0o007, 0)

        # Unset OPENAI_MODEL defaults to the logical alias coder (I5).
        dump2 = self.root / "env-dump2.txt"
        proc2 = self._run(["--harness", "aimo", "--binary", str(binary),
                           "--workspace", str(self.workspace), "--", "--dump", str(dump2)],
                          model=None)
        self.assertEqual(proc2.returncode, 0, proc2.stdout + proc2.stderr)
        self.assertEqual(dump2.read_text(encoding="utf-8").splitlines()[0], "coder")

    def test_duplicate_pinned_options_fail_closed(self):
        # WRP-1: a later duplicate must never overwrite the pinned options.
        binary = str(self._fake_binary())
        ws2 = self.root / "workspace2"
        ws2.mkdir()
        cases = (
            ["--harness", "aimo", "--harness", "codex", "--binary", binary,
             "--workspace", str(self.workspace)],
            ["--harness", "pi", "--binary", "/nonexistent/a", "--binary", binary,
             "--workspace", str(self.workspace)],
            ["--harness", "pi", "--binary", binary,
             "--workspace", str(self.workspace), "--workspace", str(ws2)],
        )
        for args in cases:
            with self.subTest(args=" ".join(args)):
                proc = self._run_in_process(args)
                self.assertEqual(proc.returncode, 2)
                self._assert_tagged(proc, "usage_error")

    def test_harness_flags_after_separator_are_forwarded_verbatim(self):
        # WRP-1: harness flags ride past the launcher untouched via -- "$@".
        binary = self._fake_binary()
        dump = self.root / "fwd-dump.txt"
        proc = self._run(["--harness", "aimo", "--binary", str(binary),
                          "--workspace", str(self.workspace), "--",
                          "--approval-mode", "full-auto", "--dump", str(dump)])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(dump.read_text(encoding="utf-8").splitlines(),
                         ["coder", "http://127.0.0.1:9/v1"])
        self.assertEqual(
            (self.root / (dump.name + ".args")).read_text(encoding="utf-8").splitlines(),
            ["--approval-mode", "full-auto", "--dump", str(dump)])

    def test_control_char_and_malformed_base_urls_are_rejected_at_preflight(self):
        # WRP-2 (NUL cannot cross a subprocess env; registry tests cover it).
        binary = str(self._fake_binary())
        bad_urls = ("http://127.0.0.1:9/v1\r\nX-Inject: 1", "http://127.0.0.1:9/v1\n",
                    "http://127.0.0.1:9 /v1", "http://127.0.0.1:9\t/v1",
                    "http://127.0.0.1:9\x7f/v1", "http://127.0.0.1:0/v1",
                    "http://127.0.0.1:9/v1?", "http://127.0.0.1:9/v1#frag")
        for bad in bad_urls:
            with self.subTest(bad=repr(bad)):
                proc = self._run_in_process(["--harness", "pi", "--binary", binary,
                                             "--workspace", str(self.workspace)], base_url=bad)
                self.assertEqual(proc.returncode, 2)
                self._assert_tagged(proc, "invalid_base_url")

    def test_base_url_is_normalized_before_execve(self):
        # WRP-2: the validated, normalized URL is what the harness inherits.
        binary = self._fake_binary()
        dump = self.root / "norm-dump.txt"
        proc = self._run(["--harness", "hermes", "--binary", str(binary),
                          "--workspace", str(self.workspace), "--",
                          "--dump", str(dump)], base_url="http://127.0.0.1:9/v1//")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(dump.read_text(encoding="utf-8").splitlines(),
                         ["coder", "http://127.0.0.1:9/v1"])

    def test_workspace_traversal_and_ambiguous_paths_are_rejected(self):
        # WRP-3: strict absolute-path segment validation.
        binary = str(self._fake_binary())
        for ws in (str(self.workspace) + "/", "//" + str(self.workspace),
                   str(self.root) + "/sub/../workspace",
                   str(self.root) + "/./workspace"):
            with self.subTest(ws=ws):
                proc = self._run_in_process(["--harness", "pi", "--binary", binary,
                                             "--workspace", ws])
                self.assertEqual(proc.returncode, 4)
                self._assert_tagged(proc, "invalid_workspace")

    def test_symlinked_or_traversed_home_is_refused_before_exec(self):
        # WRP-3 (I8): dirfd-pinned O_NOFOLLOW walk refuses symlink/.. HOME.
        binary = str(self._fake_binary())
        outside = self.root / "outside-home"
        outside.mkdir()
        link = self.root / "home-link"
        os.symlink(str(outside), str(link))
        proc = self._run_in_process(["--harness", "aimo", "--binary", binary,
                                     "--workspace", str(self.workspace), "--", "--dump",
                                     str(self.root / "never.txt")], home=str(link / "home"))
        self.assertEqual(proc.returncode, 5)
        self._assert_tagged(proc, "invalid_home")
        self.assertEqual(os.listdir(outside), [])

        proc = self._run_in_process(["--harness", "aimo", "--binary", binary,
                                     "--workspace", str(self.workspace)],
                                    home=str(self.root / "sub" / ".." / "evil-home"))
        self.assertEqual(proc.returncode, 5)
        self._assert_tagged(proc, "invalid_home")
        self.assertFalse((self.root / "evil-home").exists())

    def test_usage_errors_route_through_tagged_redacted_channel(self):
        # WRP-3: CLI/usage errors must not leak raw argv (sk-sbx-*) anywhere.
        proc = self._run_in_process(["--harness", "aimo", "--binary", "/nonexistent/x",
                                     "--workspace", str(self.workspace),
                                     "--extra-flag", TEST_KEY])
        self.assertEqual(proc.returncode, 2)
        self._assert_tagged(proc, "usage_error")
        self.assertNotIn(TEST_KEY, proc.stdout + proc.stderr)
        self.assertNotIn("sk-sbx-", proc.stdout + proc.stderr)


class WrapperHygieneTests(unittest.TestCase):
    """Zero baked secrets, zero DLP hits, zero forbidden tools (I1, D52)."""

    def test_no_gateway_dlp_pattern_hits_any_wrapper_file(self):
        files = wrapper_files()
        self.assertGreaterEqual(len(files), 12)  # __init__ + registry + launcher + README + 4x2
        for path in files:
            text = path.read_text(encoding="utf-8")
            for name, rx in DLP_PATTERNS:
                with self.subTest(path=str(path.relative_to(ROOT)), rule=name):
                    self.assertIsNone(rx.search(text),
                                  f"{path} hits gateway DLP rule {name}")

    def test_no_forbidden_tools_in_any_wrapper_file(self):
        for path in wrapper_files():
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertIsNone(FORBIDDEN_TOOLS.search(path.read_text(encoding="utf-8")),
                                  f"{path} contains a forbidden transfer/privilege tool")

    def test_no_secret_literals_in_dockerfiles_or_launcher_scripts(self):
        paths = [HARNESSES_DIR / h / f for h in IMAGE_NAMES
                 for f in ("Dockerfile", "run.sh")]
        for path in paths:
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertIsNone(SECRET_TOKENS.search(text),
                                  f"{path} embeds a secret-shaped token")

    def test_readme_documents_the_wrapper_contract(self):
        readme = (HARNESSES_DIR / "README.md").read_text(encoding="utf-8")
        for needle in ("Hermes", "Pi", "Codex", "Claude Code", "OpenCode", "Goose", "DeepSeek Harness", "Qwen Code",
                       "OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL=coder",
                       "agent-sandbox/base:dev", "USER 10001:10001",
                       "self-reported", "diagnostic_only", "runtime_verified=False",
                       "D18", "D53", "I10"):
            self.assertIn(needle, readme)

    def test_all_wrapper_files_end_with_a_trailing_newline(self):
        # WRP-5: every committed file ends with a newline (POSIX hygiene).
        for path in wrapper_files() + [Path(__file__).resolve()]:
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertTrue(text.endswith("\n"), f"{path} missing trailing newline")
