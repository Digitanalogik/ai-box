"""Tier-1 tests for the M3.1 pluggable harness wrappers (D10, D18, D52).

Covers static Dockerfile/launcher security linting, fail-closed registry
validation (I5, I8), redaction of wrapper diagnostics (I1), trust tagging of
diagnostics (I2), zero baked secrets / zero DLP hits, and the honest
``runtime_verified=False`` claim (I10). Live ``docker build`` and container
runs remain Wave 2B (``make test-docker``); nothing here may open a release
gate.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gateway.server import DLP_PATTERNS

ROOT = Path(__file__).resolve().parent.parent
HARNESSES_DIR = ROOT / "images" / "harnesses"
LAUNCHER = HARNESSES_DIR / "launcher.py"
HARNESS_IDS = ("aimo", "hermes", "pi", "codex")
PIP_PACKAGES = {"aimo": "aimo-orchestrator", "hermes": "hermes-agent",
                "pi": "pi-agent"}
TEST_KEY = "sk-sbx-testephemeralkey9876543210abcdef"

FORBIDDEN_TOOLS = re.compile(r"\b(sudo|curl|wget|nc|ncat|netcat|ssh|scp|dnsutils)\b", re.I)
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


def lint_dockerfile(text, harness_id):
    """Return a list of security-contract violations for one wrapper Dockerfile."""
    problems = []
    upper = harness_id.upper()
    lines = [ln.strip() for ln in text.splitlines()]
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
    if f"ARG {upper}_VERSION" not in text:
        problems.append("version-arg-missing")
    if f'test -n "${{{upper}_VERSION}}"' not in text:
        problems.append("version-guard-missing")
    pkg = PIP_PACKAGES.get(harness_id)
    if pkg is not None:
        if f'"{pkg}==${{{upper}_VERSION}}"' not in text:
            problems.append("pin-missing")
        if "--no-cache-dir" not in text:
            problems.append("pip-cache")
    elif f'"@openai/codex@${{{upper}_VERSION}}"' not in text:
        problems.append("pin-missing")
    if harness_id == "codex" and "--ignore-scripts" not in text:
        problems.append("npm-scripts")
    for key, value in registry.get(harness_id)["env"].items():
        if f"{key}={value}" not in text:
            problems.append(f"env-missing:{key}")
    if "WORKDIR /workspace" not in text:
        problems.append("workdir")
    if f'ENTRYPOINT ["/opt/sandbox/harnesses/{harness_id}/run.sh"]' not in text:
        problems.append("entrypoint")
    if "CMD []" not in text:
        problems.append("cmd")
    if "chmod 0555" not in text:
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
    if f"--binary {registry.HARNESS_BINARIES[harness_id]}" not in text:
        problems.append("binary-path")
    if "exec python3 -B /opt/sandbox/harnesses/launcher.py" not in text:
        problems.append("exec-launcher")
    if FORBIDDEN_TOOLS.search(text):
        problems.append("forbidden-tools")
    if SECRET_TOKENS.search(text):
        problems.append("secret-token")
    return problems


def wrapper_files():
    """Every committed file under images/harnesses/."""
    return sorted(p for p in HARNESSES_DIR.rglob("*") if p.is_file())


class DockerfileSecurityTests(unittest.TestCase):
    """Static linting of the four wrapper Dockerfiles and launchers (I1, D10, D18, D52)."""

    def test_all_wrapper_dockerfiles_pass_the_security_lint(self):
        for harness_id in HARNESS_IDS:
            path = HARNESSES_DIR / harness_id / "Dockerfile"
            self.assertTrue(path.is_file(), f"missing {path}")
            problems = lint_dockerfile(path.read_text(encoding="utf-8"), harness_id)
            self.assertEqual(problems, [], f"{harness_id}: {problems}")

    def test_dockerfiles_derive_from_the_hardened_base_and_end_non_root(self):
        for harness_id in HARNESS_IDS:
            text = (HARNESSES_DIR / harness_id / "Dockerfile").read_text(encoding="utf-8")
            self.assertIn(f"FROM {registry.BASE_IMAGE}", text)
            user_lines = [ln.strip() for ln in text.splitlines()
                          if ln.strip().startswith("USER ")]
            self.assertEqual(user_lines[-1], "USER 10001:10001")
            # root is only transient, for the pinned install step (D18).
            self.assertLess(text.index("USER root"), text.rindex("USER 10001:10001"))

    def test_dockerfiles_disable_telemetry_auto_update_and_web_fetch(self):
        for harness_id in HARNESS_IDS:
            spec = registry.get(harness_id)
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

    def test_launcher_scripts_pass_the_security_lint(self):
        for harness_id in HARNESS_IDS:
            path = HARNESSES_DIR / harness_id / "run.sh"
            self.assertTrue(path.is_file(), f"missing {path}")
            problems = lint_run_sh(path.read_text(encoding="utf-8"), harness_id)
            self.assertEqual(problems, [], f"{harness_id}: {problems}")

    def test_launcher_lint_rejects_adversarial_scripts(self):
        good = ("#!/bin/sh\nset -eu\nexec python3 -B /opt/sandbox/harnesses/launcher.py "
                f"--harness aimo --binary {registry.HARNESS_BINARIES['aimo']} \"$@\"\n")
        self.assertEqual(lint_run_sh(good, "aimo"), [])
        hostile = {
            "no-shebang": good.replace("#!/bin/sh\n", ""),
            "no-strict-mode": good.replace("set -eu\n", ""),
            "wrong-harness": good.replace("--harness aimo", "--harness codex"),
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
                self.assertEqual(spec["image"], f"agent-sandbox/harness-{harness_id}:dev")
                self.assertEqual(spec["base_image"], "agent-sandbox/base:dev")
                self.assertEqual(spec["entrypoint"],
                                 [f"/opt/sandbox/harnesses/{harness_id}/run.sh"])
                self.assertEqual(spec["binary"], registry.HARNESS_BINARIES[harness_id])
                self.assertEqual(tuple(spec["env_required"]),
                                 ("OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL"))
                self.assertEqual(spec["env_defaults"], {"OPENAI_MODEL": "coder"})
                self.assertIs(spec["requires_responses_api"], harness_id == "codex")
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
            self.assertEqual(spec["dockerfile"], f"images/harnesses/{harness_id}/Dockerfile")
            self.assertEqual(spec["launcher_script"], f"images/harnesses/{harness_id}/run.sh")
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
                "http:///v1", "http://h:99999/v1", "not-a-url")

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
    """Tier-1 preflight runs of the shared launcher (I1, I2, I5, I8)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.home = self.root / "sub" / "home"

    def _run(self, args, *, key=TEST_KEY, model="coder",
             base_url="http://127.0.0.1:9/v1"):
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.home),
            "OPENAI_BASE_URL": base_url,
            "OPENAI_API_KEY": key,
        }
        if model is not None:
            env["OPENAI_MODEL"] = model
        return subprocess.run(
            [sys.executable, "-B", str(LAUNCHER), *args],
            env=env, capture_output=True, text=True, timeout=15.0, check=False)

    def _fake_binary(self, name="fake-harness"):
        binary = self.root / name
        binary.write_text(
            "#!/bin/sh\nout=\"$2\"\n"
            "{ printenv OPENAI_MODEL; printenv OPENAI_BASE_URL; } > \"$out\"\nexit 0\n",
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
        proc = self._run(["--harness", "aimo", "--binary", "/nonexistent/xyz",
                          "--workspace", str(self.workspace)])
        self.assertEqual(proc.returncode, 3)
        self._assert_tagged(proc, "invalid_binary")

    def test_invalid_model_missing_key_and_bad_base_url_fail_closed(self):
        proc = self._run(["--harness", "pi", "--binary", str(self._fake_binary()),
                          "--workspace", str(self.workspace)], model="gpt-4")
        self.assertEqual(proc.returncode, 2)
        self._assert_tagged(proc, "invalid_model")

        proc = self._run(["--harness", "pi", "--binary", str(self._fake_binary()),
                          "--workspace", str(self.workspace)], key="")
        self.assertEqual(proc.returncode, 2)
        self._assert_tagged(proc, "missing_api_key")

        proc = self._run(["--harness", "pi", "--binary", str(self._fake_binary()),
                          "--workspace", str(self.workspace)],
                         base_url="file:///etc/passwd")
        self.assertEqual(proc.returncode, 2)
        self._assert_tagged(proc, "invalid_base_url")

    def test_unknown_harness_id_is_rejected_before_any_exec(self):
        proc = self._run(["--harness", "../aimo", "--binary", "/nonexistent/x",
                          "--workspace", str(self.workspace)])
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn(TEST_KEY, proc.stdout + proc.stderr)

    def test_missing_and_symlinked_workspace_are_rejected(self):
        binary = str(self._fake_binary())
        proc = self._run(["--harness", "codex", "--binary", binary,
                          "--workspace", str(self.root / "nope")])
        self.assertEqual(proc.returncode, 4)
        self._assert_tagged(proc, "invalid_workspace")

        link = self.root / "ws-link"
        os.symlink(str(self.workspace), str(link))
        proc = self._run(["--harness", "codex", "--binary", binary,
                          "--workspace", str(link)])
        self.assertEqual(proc.returncode, 4)
        self._assert_tagged(proc, "invalid_workspace")

    def test_binary_symlink_and_relative_paths_are_rejected(self):
        real = self._fake_binary()
        link = self.root / "fake-link"
        os.symlink(str(real), str(link))
        proc = self._run(["--harness", "hermes", "--binary", str(link),
                          "--workspace", str(self.workspace)])
        self.assertEqual(proc.returncode, 3)
        self._assert_tagged(proc, "invalid_binary")

        proc = self._run(["--harness", "hermes", "--binary", "fake-harness",
                          "--workspace", str(self.workspace)])
        self.assertEqual(proc.returncode, 3)
        self._assert_tagged(proc, "invalid_binary")

        proc = self._run(["--harness", "hermes", "--binary", str(self.root) + "//fake-harness",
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
        paths = [HARNESSES_DIR / h / f for h in HARNESS_IDS
                 for f in ("Dockerfile", "run.sh")]
        for path in paths:
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertIsNone(SECRET_TOKENS.search(text),
                                  f"{path} embeds a secret-shaped token")

    def test_readme_documents_the_wrapper_contract(self):
        readme = (HARNESSES_DIR / "README.md").read_text(encoding="utf-8")
        for needle in ("AIMO-Orchestrator", "Hermes", "Pi", "Codex",
                       "OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL=coder",
                       "agent-sandbox/base:dev", "USER 10001:10001",
                       "self-reported", "diagnostic_only", "runtime_verified=False",
                       "D18", "D53", "I10"):
            self.assertIn(needle, readme)