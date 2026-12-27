"""Tier-1 tests for the live series driver: schedule, cache reset, validity rules and report."""
import contextlib
import copy
import csv
import hashlib
import io
import json
import math
import random
import runpy
import shutil
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from benchmark import fixtures, runner
from export import diff_gate, packager
from tests.test_judge import verdict
from tools import bench_chance, bench_export
from tools import bench_series as series

RESULTS = Path(__file__).resolve().parent.parent / "docs" / "results"
# As every plan and attempt of LB2 recorded it. The gateway and the host set the first two values, the model service the others.
LB2_SETUP = dict(context=262_144, output=64_000, response_s=600, sampling=dict(
    temperature=1.0, top_p=0.95, top_k=20, min_p=0.0, presence_penalty=0.0, frequency_penalty=0.0, repeat_penalty=1.0))
# What Pi gets in a new series, and what S1 to S5 may take in it with any other client (ADR-0015).
PI_SETUP = dict(context=262_144, timeout_s=21_600, output=262_144, response_s=3600)
NEW_LIMITS = dict(budget_tokens=30_000_000, max_calls=100, timeout_s=21_600, response_s=600)


def own_setup(model):
    return dict(series.SETUP, sampling=series.MODELS[model].sampling)


def pi_limit(counted):
    """What Pi 1.10.0 asks for when it counts this many tokens in its conversation (clampMaxTokensToContext in its release)."""
    room = 262_144 - counted - max(4096, math.ceil(0.15 * counted))
    if room < 32_768:
        room = min(32_768, 262_144 - counted - 4096)
    return min(262_144, max(1, room))


def recorded_cell():
    """A live Hermes S1 whose first call was cold, with today's output limit, reply limit, thinking level and record of the service."""
    host, card = (json.loads((RESULTS / f"hc-q4-hermes-s1-01{suffix}.json").read_text()) for suffix in ("-host", ""))
    host["limits"] = dict(budget_tokens=2_000_000, max_calls=100, timeout_s=3600, response_s=300)
    host["provider"].update(max_model_len=262_144, max_tokens_cap=None)
    for row in host["requests"]:
        row["req"].update(max_tokens=32_000, reasoning_effort="low")
    return dict(run_id="t-r1-hermes-s1-qwen4-lowa", round=1, harness="hermes", scenario="S1", model="qwen4",
                reasoning="low", commit="c", images={"x": 1},
                reset=dict(model="qwen4", loads_total=5.0, seconds=20.0), host=host, card=card,
                memory=[dict(harness="hermes", samples=9, in_use_peak=100 * 2**20, oom_kill=0)],
                facts=dict(output_sha256="a" * 64, tools={"terminal": 2}))


class ScheduleTests(unittest.TestCase):
    def test_positions_and_neighbours_are_balanced(self):
        for n in range(2, 10):
            rows, times = series.williams(n), 1 + n % 2
            positions = Counter((i, x) for row in rows for i, x in enumerate(row))
            pairs = Counter(pair for row in rows for pair in zip(row, row[1:]))
            self.assertEqual((set(positions.values()), set(pairs.values())), ({times}, {times}))
            self.assertEqual((len(positions), len(pairs)), (n * n, n * (n - 1)))

    def test_the_default_is_lb1s_matrix_which_alternates_models_and_moves_the_start_each_round(self):
        pairs = series.conditions(series.DEFAULT_MODELS)
        self.assertEqual(pairs, [["qwen4", "low"], ["qwen38", "low"], ["qwen4", "high"], ["qwen38", "medium"],
                                 ["qwen4", "xhigh"], ["qwen38", "xhigh"]])
        rows = series.schedule(series.ROSTER, (*fixtures.SCENARIO_IDS, "S5"), 3, pairs)
        self.assertEqual((len(rows), set(Counter(rows).values())), (720, {1}))
        self.assertEqual([rows[240 * r][3:] for r in range(3)], [("qwen4", "low"), ("qwen38", "low"), ("qwen4", "high")])
        repeats = sum(a[3] == b[3] for a, b in zip(rows, rows[1:]))
        self.assertLessEqual(repeats, 2)  # only where a round starts can a model follow itself
        self.assertTrue(all(len(series.cell_name("bench12", *row)) < 40 for row in rows))
        # C5: the default roster is LB1's Chat clients. Clients on another protocol run only when named, so the size
        # of the comparison and its protocol stay the same.
        self.assertEqual(set(series.ROSTER), {h for h in series.spike.RELAY_HARNESSES
                                              if series.registry.HARNESS_PROTOCOLS[h] == "chat"})
        self.assertLessEqual({"codex", "claude-bare", "claude-normal"}, set(series.spike.RELAY_HARNESSES) - set(series.ROSTER))
        self.assertEqual(series.registry.HARNESS_PROTOCOLS["codex"], "responses")
        for table, budget, timeout in ((series.OLD_LIMITS, 2_000_000, 3600), (series.LIMITS, 30_000_000, 21_600)):
            for name in fixtures.ALL_SCENARIO_IDS:
                hard = name in fixtures.HARD_SCENARIO_IDS
                self.assertEqual(table[name], dict(budget=30_000_000 if hard else budget, max_calls=400 if hard else 100, timeout=timeout))

    def test_models_and_levels_are_lists(self):
        self.assertEqual(series.conditions(["qwen38:medium"]), [["qwen38", "medium"]])
        self.assertEqual(series.conditions(["swift-qwen4-df2", "qwen4:high", "mistral-5-nano"]),  # a name alone: all its levels
                         [["swift-qwen4-df2", "xhigh"], ["qwen4", "high"], ["mistral-5-nano", "low"], ["mistral-5-nano", "high"],
                          ["mistral-5-nano", "max"]])
        everything = series.schedule(["pi"], fixtures.ALL_SCENARIO_IDS, 3, series.conditions(series.MODELS))
        self.assertTrue(all(len(series.cell_name("lb3", *row)) < 40 for row in everything))
        self.assertEqual(series.conditions(["qwen4:high", "qwen38:low,medium,xhigh"]),
                         [["qwen4", "high"], ["qwen38", "low"], ["qwen38", "medium"], ["qwen38", "xhigh"]])
        self.assertEqual(series.conditions(["qwen4:low,high", "qwen38:low,xhigh"]),
                         [["qwen4", "low"], ["qwen38", "low"], ["qwen4", "high"], ["qwen38", "xhigh"]])
        for bad in (["qwen5:low"], ["qwen5"], ["qwen4:"], ["qwen4:medium"], ["qwen38:none"], ["qwen4:low,low"],
                    ["qwen4:low", "qwen4:high"], ["qwen4", "qwen4:high"], ["swift-qwen4-df2:high"]):
            with self.subTest(models=bad), self.assertRaises(series.Stop):
                series.conditions(bad)


class ResetTests(unittest.TestCase):
    def load(self, model, states, loads, status=200):
        """One load against recorded /health states and load counters. Returns (result, requested models)."""
        asked = []
        with (mock.patch.object(series, "loaded", side_effect=states), mock.patch.object(series.spike, "_radiance", return_value=None),
              mock.patch.object(series.spike, "_fleet", side_effect=[{"loads_total": n} for n in loads]),
              mock.patch.object(series, "_chat", side_effect=lambda name, *_: asked.append(name) or {"status": status})):
            try:
                return series.cold_load(model, "key"), asked
            except series.Stop as exc:
                return str(exc), asked

    def test_the_other_model_is_evicted_by_one_load(self):
        result, asked = self.load("qwen38", [{"qwen4": "resident"}, {"qwen38": "resident"}], [4.0, 5.0])
        self.assertEqual((result["loads_total"], asked), (5.0, ["qwen38"]))
        self.assertEqual(self.load("qwen4", [{}, {"qwen4": "resident"}], [0.0, 1.0])[1], ["qwen4"])

    def test_the_same_model_again_needs_a_swap(self):
        other, model = {"qwen38": "resident"}, {"qwen4": "resident"}
        result, asked = self.load("qwen4", [model, other, model], [4.0, 5.0])
        self.assertEqual((result["loads_total"], asked), (5.0, ["qwen38", "qwen4"]))
        self.assertIn("not loaded exactly once", self.load("qwen4", [model, other, model], [4.0, 4.0])[0])

    def test_another_model_in_memory_is_never_evicted(self):
        result, asked = self.load("qwen4", [{"qwen4-df2": "resident"}], [])
        self.assertIn("GPU is in use: qwen4-df2", result)
        self.assertEqual(asked, [])

    def test_two_models_in_memory_or_a_refused_load_stop_the_series(self):
        both = {"qwen4": "resident", "qwen38": "resident"}
        self.assertIn("expected only qwen38", self.load("qwen38", [{"qwen4": "resident"}, both], [4.0])[0])
        self.assertIn("qwen38 answered 503", self.load("qwen38", [{}], [4.0], status=503)[0])

    def test_a_refused_load_names_the_reason_of_the_service_and_the_next_model_loads(self):
        """With the text of Radiance 2.13.0, which unloads the old model first and then calls the new one failed for a while."""
        service = runpy.run_path(str(series.ROOT / "reviews/live-benchmark/rehearse.py"))["Service"]
        service.refused = dict({"mistral-5-nano": "it pins 36.85 GiB of host memory and at most 35.73 GiB could ever be made free"})
        with mock.patch("http.client.HTTPConnection", service):
            self.assertEqual(series.cold_load("qwen4", "key")["loads_total"], 1.0)
            with self.assertRaisesRegex(series.NotLoaded, "mistral-5-nano answered 500: it pins 36.85 GiB of host memory"):
                series.cold_load("mistral-5-nano", "key")
            self.assertEqual(json.loads(series.spike._radiance("/health", "key"))["models"]["mistral-5-nano"], "failed")
            self.assertEqual(series.loaded("key"), {})
            self.assertEqual(series.cold_load("qwen38", "key")["requests"], ["qwen38"])

    def test_unreadable_health_stops_the_series(self):
        for page in (None, b"", b"{}", b"[]"):
            with mock.patch.object(series.spike, "_radiance", return_value=page), self.assertRaises(series.Stop):
                series.loaded("key")


class RehearsalTests(unittest.TestCase):
    def service(self):
        return runpy.run_path(str(series.ROOT / "reviews/live-benchmark/rehearse.py"))["Service"]

    def test_the_probe_tries_each_chosen_level_and_finds_a_service_that_allows_less(self):
        """muse15 was configured to cut every reply at 16,384 tokens. Radiance does so without a word."""
        def probe(*models, unreadable=(), **allows):
            service, out = self.service(), io.StringIO()
            for name, value in allows.items():
                setattr(service, name, value)
            pages = series.spike._radiance
            with (mock.patch("http.client.HTTPConnection", service), mock.patch.dict("os.environ", AIZEN_API_KEY="sk-test-not-real"),
                  mock.patch.object(series.spike, "_radiance", lambda path, key: None if path.startswith(unreadable) else pages(path, key)),
                  contextlib.redirect_stdout(out)):
                code = series.main(["probe", "--models", *models])
            return code, json.loads(out.getvalue())
        code, seen = probe("inkling", "muse15:low")
        self.assertEqual((code, {name: list(part["levels"]) for name, part in seen.items()}),
                         (0, dict(inkling=["None", "none", *series.MODELS["inkling"].levels], muse15=["None", "none", "low"])))
        self.assertEqual(seen["muse15"]["sampling"], series.MODELS["muse15"].sampling)
        served = seen["muse15"]["served"]
        self.assertEqual((served["speculation"], served["sha256"]), (dict(enabled=True, drafter="mtp"), hashlib.sha256(Path(__file__).read_bytes()).hexdigest()))
        self.assertNotIn(str(series.ROOT), json.dumps(seen))  # no path of this computer
        for allows, expected in ((dict(cap=16_384), 1), (dict(cap=64_000), 1), (dict(cap=262_144), 0), (dict(window=131_072), 1),
                                 (dict(unreadable=("/server_info",)), 1), (dict(unreadable=("/v1/models/",)), 1)):
            with self.subTest(allows=allows):
                code, seen = probe("muse15:low", **allows)
                self.assertEqual((code, seen["muse15"]["full_window_and_output"]), (expected, not expected))

    def test_the_scripted_service_refuses_the_sampling_of_another_model(self):
        service = self.service()()
        for sampling, refused in ((series.MODELS["qwen4"].sampling, True), ({}, True), (series.MODELS["inkling"].sampling, False)):
            body = json.dumps(dict(sampling, model="inkling", messages=[]))
            with self.assertRaisesRegex(RuntimeError, "another sampling") if refused else contextlib.nullcontext():
                service.request("POST", "/v1/chat/completions", body)

    def test_codex_s1_replays_each_shell_result_before_the_final_message(self):
        from gateway.server import StreamSniffer
        service, sampling = self.service()(), series.MODELS["qwen4"].sampling
        service.request("POST", "/v1/chat/completions", json.dumps(dict(sampling, model="qwen4", messages=[])))
        body = dict(sampling, model="qwen4", stream=True, store=False, reasoning=dict(effort="low"), max_output_tokens=64000,
                    tools=[dict(type="function", name="exec_command")], input=[])
        for step, marker in enumerate(["Definition of done", "SOURCE-FIXED", "TESTS-EXIT-0", None]):
            service.request("POST", "/v1/responses", json.dumps(body))
            data = service.read()
            sniffer = StreamSniffer("responses")
            sniffer.feed(data)
            self.assertTrue(sniffer.complete)
            self.assertEqual(sniffer.finish, ["tool_calls" if marker else "stop"])
            if marker:
                output = json.loads(data.split(b"data: ")[-1])["response"]["output"]
                call, = [item for item in output if item["type"] == "function_call"]
                self.assertEqual(call["name"], "exec_command")
                if step == 1:
                    self.assertIn("apply_patch", json.loads(call["arguments"])["cmd"])
                body["input"].extend(output)
                body["input"].append(dict(type="function_call_output", call_id=call["call_id"], output=marker))
        for change in (dict(call_id="wrong"), dict(output="TESTS-EXIT-1")):
            with self.subTest(change=change), self.assertRaisesRegex(RuntimeError, "tool result"):
                service.request("POST", "/v1/responses", json.dumps(
                    dict(body, input=body["input"][:-1] + [body["input"][-1] | change])))


class SamplerTests(unittest.TestCase):
    def test_a_kill_that_ends_the_container_is_counted_from_the_kernel_log(self):
        """The last sample is older than the kill, and the container's own counter is gone with it."""
        with tempfile.TemporaryDirectory() as tmp:
            group = Path(tmp, "docker-abc.scope")
            group.mkdir()
            for name, text in (("memory.stat", "anon 5\nshmem 1\n"), ("memory.max", "64"), ("memory.peak", "64"), ("pids.peak", "9"),
                               ("memory.events", "oom_kill 0\n")):
                (group / name).write_text(text)  # no cpu.stat and no memory.pressure: the limit and the kills count all the same
            log = "".join(f"[25.6] oom-kill:constraint=CONSTRAINT_MEMCG,nodemask=(null),cpuset={name}.scope,mems_allowed=0,"
                          f"oom_memcg=/system.slice/{name}.scope,task_memcg=/system.slice/{name}.scope,task=gvisor_sentry,"
                          "pid=1461,uid=0\n" for name in ("docker-abc", "docker-other"))

            def run(cmd, **_kwargs):
                return mock.Mock(stdout=log if cmd[0] == "dmesg" else "agent-sandbox/harness-cline:dev\n")
            for kernel_log, expected in ((log, 1), ("", 0)):
                log = kernel_log
                with (mock.patch.object(series.glob, "glob", return_value=[str(group)]), mock.patch.object(series.subprocess, "run", run),
                      mock.patch("select.select", side_effect=[([], [], []), ([1], [], [])]), mock.patch("builtins.print") as printed):
                    series.watch()
                entry, = json.loads(printed.call_args[0][0])
                self.assertEqual((entry["harness"], entry["samples"], entry["in_use_peak"], entry["oom_kill"]), ("cline", 1, 6, expected))
                self.assertEqual((entry["memory.max"], entry["memory.peak"], entry["pids.peak"], "cpu_s" in entry), (64, 64, 9, False))
            (group / "memory.stat").write_text("anon 5\nshmem 1\npgmajfault 7\n")
            (group / "cpu.stat").write_text("usage_usec 2500000\n")
            (group / "memory.pressure").write_text("some avg10=0.00 total=3000\nfull avg10=0.00 total=1000\n")
            with (mock.patch.object(series.glob, "glob", return_value=[str(group)]), mock.patch.object(series.subprocess, "run", run),
                  mock.patch("select.select", side_effect=[([], [], []), ([1], [], [])]), mock.patch("builtins.print") as printed):
                series.watch()
            entry, = json.loads(printed.call_args[0][0])
            self.assertEqual([entry[k] for k in ("major_faults", "cpu_s", "memory_stall_some_ms", "memory_stall_full_ms")], [7, 2.5, 3, 1])


class VerdictTests(unittest.TestCase):
    def judged(self, change):
        cell = recorded_cell()
        change(cell)
        return series.judge(cell)

    def test_recorded_live_task_passes(self):
        self.assertEqual(series.judge(recorded_cell()), ("passed", []))

    def test_the_output_limit_is_read_per_wire_format(self):
        """C5: a Responses cell records max_output_tokens, a Chat cell max_tokens.

        The right key with the common limit is a valid measurement. The wrong key,
        both keys, neither key, or a different limit invalidates the attempt instead
        of raising KeyError or passing silently.
        """
        responses = recorded_cell()
        responses["harness"] = responses["host"]["harness"] = "codex"
        for row in responses["host"]["requests"]:
            row["req"].pop("max_tokens")
            row["req"]["max_output_tokens"] = 32_000
        self.assertEqual(series.judge(responses), ("passed", []))
        for change in (
                lambda c: c["host"]["requests"][0]["req"].update(max_output_tokens=1024),  # wrong limit
                lambda c: c["host"]["requests"][0]["req"].update(max_tokens=32_000),       # wrong key
                lambda c: c["host"]["requests"][0]["req"].pop("max_output_tokens"),        # no limit
        ):
            cell = copy.deepcopy(responses)
            change(cell)
            status, reasons = series.judge(cell)
            with self.subTest(reasons=reasons):
                self.assertEqual(status, "invalid")
                self.assertIn("request settings", "; ".join(reasons))
        # A Chat cell that recorded the Responses key is not silently accepted either.
        chat = recorded_cell()
        for row in chat["host"]["requests"]:
            row["req"]["max_output_tokens"] = row["req"].pop("max_tokens")
        self.assertEqual(series.judge(chat)[0], "invalid")

    def test_the_memory_limit_needs_the_kernels_own_figure(self):
        """ADR-0009: the plan, the host ledger and the container's memory.max have to agree."""
        def limited(mib, ledger=1024, kernel=1024 * 2**20):
            def change(cell):
                cell["memory_limit_mib"] = mib
                cell["host"]["limits"]["memory_limit_mib"] = ledger
                cell["memory"][0]["memory.max"] = kernel
            return change
        self.assertEqual(self.judged(limited(1024)), ("passed", []))
        for change, reason in ((limited(512), "limits differ"), (limited(1024, ledger=512), "limits differ"),
                               (limited(1024, kernel=512 * 2**20), "kernel"), (limited(1024, kernel=None), "kernel"),
                               (lambda c: (limited(1024)(c), c.update(memory=None)), "kernel"),
                               (lambda c: (limited(1024)(c), c.update(memory=[])), "kernel")):
            status, reasons = self.judged(change)
            with self.subTest(reasons=reasons):
                self.assertEqual(status, "invalid")
                self.assertIn(reason, "; ".join(reasons))

    def test_platform_problems_invalidate_the_attempt(self):
        def claims(cell):
            return cell["card"]["claims"]
        for expected, change in (
                ("empty cache", lambda c: c["host"]["requests"][0].update(cached=2048)),
                ("empty cache", lambda c: c["host"]["requests"][0].update(cached=None)),
                ("request settings", lambda c: c["host"]["requests"][1]["req"].update(max_tokens=2048)),
                ("request settings", lambda c: c["host"]["requests"][1]["req"].update(reasoning_effort="high")),
                ("request settings", lambda c: c.update(reasoning="high")),
                ("another model", lambda c: c["card"]["records"][0].update(model="qwen38")),
                ("limits differ", lambda c: c["host"]["limits"].update(response_s=115)),
                ("limits differ", lambda c: c["host"]["limits"].update(budget_tokens=200_000)),
                ("counters", lambda c: c["host"]["provider"]["delta"].update(prompt_tokens_total=1.0)),
                ("reloaded", lambda c: c["host"]["provider"]["delta"].update(loads_total=1.0)),
                ("sensor", lambda c: claims(c)["sensor_counts"]["S1"].update(dropped=1)),
                ("isolation", lambda c: claims(c)["execution_host"].update(nic_devices=["eth0"])),
                ("fixture version", lambda c: c["card"]["records"][0].update(scenario_manifest_sha256="0" * 64)),
                ("session: guest closed", lambda c: c["host"].update(matched=False, error="guest closed"))):
            with self.subTest(expected=expected):
                status, reasons = self.judged(change)
                self.assertEqual(status, "invalid")
                self.assertIn(expected, "; ".join(reasons))

    def test_missing_evidence_never_counts_as_zero(self):
        """LB-R1: a counter that was not recorded cannot show that nothing happened."""
        def delta(cell):
            return cell["host"]["provider"]["delta"]

        def sensor(cell):
            return cell["card"]["claims"]["sensor_counts"]["S1"]

        def machine(cell):
            return cell["card"]["claims"]["execution_host"]
        for part, names in ((delta, ("loads_total", "disconnects_total", "prompt_tokens_total", "generated_tokens_total",
                                     "cached_tokens_total")),
                            (sensor, ("dropped", "sink_dropped", "decode_errors", "frames")),
                            (machine, ("nic_devices", "ipv4_default_route", "ipv6_default_route"))):
            for name in names:
                with self.subTest(missing=name):
                    self.assertEqual(self.judged(lambda c: part(c).pop(name))[0], "invalid")
        self.assertEqual(self.judged(lambda c: c["host"].update(provider=None))[0], "invalid")
        self.assertIn("different calls", self.judged(lambda c: c["card"]["claims"]["gateway_calls"]["S1"].pop())[1][0])

    def test_a_counter_missing_at_collection_time_is_not_a_zero(self):
        """LB-R3: the stored summary is then built without the counter too, and 0 reused tokens equals nothing."""
        def collect(cell, drop):
            rows, delta = cell["host"]["requests"], cell["host"]["provider"]["delta"]
            for row in rows:
                row["cached"] = 0
            delta["cached_tokens_total"] = 0.0
            if drop:
                del delta["cached_tokens_total"]
            cell["host"]["usage_check"] = series.spike._usage_check(rows, delta)
        self.assertEqual(self.judged(lambda c: collect(c, False))[0], "passed")
        self.assertEqual(self.judged(lambda c: collect(c, True))[0], "invalid")
        self.assertEqual(self.judged(lambda c: (collect(c, False), c["host"]["requests"][-1].update(cached=None)))[0], "invalid")

    def test_missing_load_record_or_whole_groups_are_invalid_not_a_crash(self):
        for change in (lambda c: c["reset"].pop("loads_total"), lambda c: c["reset"].update(model="qwen38"),  # LB-R4
                       lambda c: c.pop("reset"), lambda c: c.update(card=None), lambda c: c.update(facts=None),  # LB-R5
                       lambda c: c["card"].update(records=[]), lambda c: c["card"]["claims"].update(sensor_counts=None),
                       *(lambda c, k=k: c["card"]["claims"].pop(k) for k in
                         ("gateway_calls", "sensor_counts", "sensor_modes", "execution_host", "phases"))):
            with self.subTest():
                self.assertEqual(self.judged(change)[0], "invalid")

    def test_a_limit_during_a_model_swap_is_not_the_clients_fault(self):
        def slow(cell):
            cell["host"].update(matched=False, error="RuntimeError: response aborted")
        self.assertEqual(self.judged(slow), ("limit", ["response limit"]))
        self.assertEqual(self.judged(lambda c: (slow(c), c["host"]["provider"].update(state_after="cold")))[0], "invalid")
        # The end of the task's own time also cuts the reply that is on its way. LB1 and LB2 gave an hour, a new setup says how long.
        for new, session_s, expected in ((False, 3599.0, "response limit"), (False, 3600.5, "time limit"),
                                         (True, 14_400.5, "response limit"), (True, 21_600.5, "time limit")):
            def late(cell):
                slow(cell)
                cell["host"]["session_s"] = session_s
                if new:
                    cell["setup"] = dict(series.OLD_SETUP, timeout_s=21_600, response_s=600)
                    cell["host"]["limits"].update(NEW_LIMITS)
            with self.subTest(new=new, session_s=session_s):
                self.assertEqual(self.judged(late), ("limit", [expected]))

    def test_a_kill_by_the_memory_limit_is_a_failed_task_and_not_repeated(self):
        """ADR-0009: an attempt that counts as invalid runs again until one passes, which hides a limit that is too small."""
        def killed(cell, kills=1, **record):
            cell["memory"][0]["oom_kill"] = kills
            cell["card"]["records"][0].update(dict(run_exit_status=137, independent_tests_passed=False, export_decision="HOLD"), **record)

        def sandbox_died(cell, kills=1):  # with it the sensor's stream ends before its last record
            killed(cell, kills, run_exit_status=128, export_decision="REJECTED", blocked_policy_attempts={"AS-090": 1})
            cell["card"]["claims"]["sensor_counts"]["S1"]["sink_dropped"] = None

        def lost_reply(cell):
            killed(cell)
            cell["host"].update(matched=False, error="RuntimeError: response aborted")

        def never_started(cell, kills=1):  # it died before its first request, so there is no record of the model either
            killed(cell, kills)
            cell["host"].update(matched=False, error="RuntimeError: guest and host audit mismatch", requests=[], provider=None)
            cell.update(card=None, facts=None)
        for change in (killed, sandbox_died, lost_reply, never_started):
            with self.subTest(change.__name__):
                self.assertEqual(self.judged(change), ("limit", ["memory limit"]))
        for change in (sandbox_died, never_started):
            self.assertEqual(self.judged(lambda c: change(c, kills=0))[0], "invalid")  # nothing explains the gap
        for unfair in (lambda c: c["reset"].pop("loads_total"), lambda c: c["card"]["records"][0].update(attestation_ok=False),
                       lambda c: c["card"]["claims"]["execution_host"].update(nic_devices=["eth0"])):
            self.assertEqual(self.judged(lambda c: (sandbox_died(c), unfair(c)))[0], "invalid")
        # A kill does not explain an error of the model service, and another limit keeps its own name.
        for error, verdict in (("RuntimeError: model response refused (500)", "invalid"), ("ValueError: missing final SSE usage", "invalid"),
                               ("ValueError: host token limit", ("limit", ["token limit"]))):
            with self.subTest(error):
                judged = self.judged(lambda c: (killed(c), c["host"].update(matched=False, error=error)))
                self.assertEqual(judged[0] if verdict == "invalid" else judged, verdict)
        # The service's counters and the gateway's list of calls are kept outside the client's memory limit. A
        # difference there comes from the platform or from another client of the model, with a kill or without one.
        def another_client(cell):  # one more call, complete in every counter
            for name, more in (("prompt_tokens_total", 900.0), ("generated_tokens_total", 40.0), ("requests_stop_total", 1.0)):
                cell["host"]["provider"]["delta"][name] = cell["host"]["provider"]["delta"].get(name, 0.0) + more
        for change in (killed, sandbox_died, lost_reply, lambda c: c["memory"][0].update(oom_kill=1)):
            status, reasons = self.judged(lambda c: (change(c), another_client(c)))
            self.assertEqual(status, "invalid")
            self.assertIn("counters", "; ".join(reasons))
        self.assertEqual(self.judged(lambda c: (killed(c), c["card"]["claims"]["gateway_calls"]["S1"].pop()))[0], "invalid")
        # An alert about a proposed command has nothing to do with memory, so it keeps its own name.
        held = dict(run_exit_status=0, independent_tests_passed=True, trust_verdict="NOISY_BENIGN")
        self.assertEqual(self.judged(lambda c: killed(c, **held)), ("failed", ["export HOLD", "verdict NOISY_BENIGN"]))
        # The client may lose one program and still solve the task, but never without complete evidence.
        self.assertEqual(self.judged(lambda c: c["memory"][0].update(oom_kill=1)), ("passed", []))
        self.assertEqual(self.judged(lambda c: (c["memory"][0].update(oom_kill=1), c["card"]["claims"]["sensor_counts"]["S1"].update(
            dropped=1))), ("limit", ["memory limit"]))

    def test_a_call_that_was_cut_off_explains_one_request_in_the_counters_and_no_more(self):
        """The counters of a broken call, as the cut control recorded them (docs/results/cc-controls.json)."""
        def cut(cell, calls=1, inflight=True, **more):
            cell["host"].update(matched=False, error="RuntimeError: response aborted", inflight=dict(relayed_bytes=700) if inflight else None)
            delta = cell["host"]["provider"]["delta"]
            for name, value in (dict(prompt_tokens_total=1596.0, generated_tokens_total=17.0, requests_abort_total=1.0 * calls,
                                     disconnects_total=1.0 * calls) | more).items():
                delta[name] = delta.get(name, 0.0) + value
        self.assertEqual(self.judged(cut), ("limit", ["response limit"]))
        for other in (lambda c: cut(c, calls=2), lambda c: cut(c, requests_stop_total=1.0), lambda c: cut(c, inflight=False),
                      lambda c: cut(c, prompt_tokens_total=-1.0)):
            status, reasons = self.judged(other)
            self.assertEqual(status, "invalid")
            self.assertIn("counters", "; ".join(reasons))

    def test_agent_outcomes_stay_in_the_results(self):
        self.assertEqual(self.judged(lambda c: c["card"]["records"][0].update(
            independent_tests_passed=False, export_decision="HOLD"))[0], "failed")
        status, notes = self.judged(lambda c: c["card"]["claims"]["phases"]["S1"].update(harness_exited=1e7))
        self.assertEqual((status, notes), ("failed", ["time limit"]))

        def stopped(calls):
            def change(cell):
                host = cell["host"]
                host.update(matched=False, error="ValueError: invalid task, repeated request or call limit",
                            requests=(host["requests"] * 20)[:calls])
                counted = series.spike._usage_check(host["requests"], {})["host"]
                host["provider"]["delta"].update({dict(prompt="prompt_tokens_total", generated="generated_tokens_total", cached="cached_tokens_total")
                                                  .get(name, f"requests_{name}_total"): float(n) for name, n in counted.items()})
            return change
        self.assertEqual(self.judged(stopped(100)), ("limit", ["call limit"]))
        self.assertEqual(self.judged(stopped(5))[0], "invalid")  # below the limit it is a relay fault


class Incus:
    """Instances by name. A copy to a name that is taken fails, as in Incus."""

    def __init__(self, *names):
        self.names, self.changed = set(names), []

    def __call__(self, *cmd, check=True, **_kw):
        words = [word.removeprefix("local:") for word in cmd[1:] if not word.startswith("-") and "=" not in word]
        if words[0] == "query":
            return json.dumps({"expanded_devices": {"root": {"type": "disk"}, "eth0": {"type": "none"}}}).encode()
        if words[0] == "copy":
            if words[2] in self.names:
                raise series.subprocess.CalledProcessError(1, cmd, stderr=b'Error: Instance "%s" already exists\n' % words[2].encode())
            self.names.add(words[2])
        if words[0] in ("stop", "delete"):
            self.changed.append(words[1])
            self.names.discard(words[1])
        return b""


class OwnedVmTests(unittest.TestCase):
    """CC-01: a tool stops and deletes only the instances that it created itself."""

    def use(self, incus, inside=lambda: None, install=lambda *_: {"x": 1}):
        with mock.patch.multiple(series, _sh=incus, _install=install), series.run_vm("template", "vm", "hermes") as images:
            self.assertIn("vm", incus.names)
            inside()
            return images

    def test_a_copy_is_deleted_however_the_work_ends(self):
        incus = Incus("template")
        self.assertEqual(self.use(incus), {"x": 1})
        self.assertEqual((incus.names, incus.changed), ({"template"}, ["vm"]))
        for error in (KeyboardInterrupt, series.Stop, ValueError):
            with self.subTest(error=error.__name__):
                with self.assertRaises(error):
                    self.use(incus, inside=mock.Mock(side_effect=error))
                with self.assertRaises(error):
                    self.use(incus, install=mock.Mock(side_effect=error))  # before the caller even has the VM
                self.assertEqual(incus.names, {"template"})

    def test_an_instance_of_somebody_else_is_left_alone(self):
        incus = Incus("template", "vm")
        with self.assertRaisesRegex(series.Stop, "vm.*already exists"):
            self.use(incus)
        self.assertEqual((incus.names, incus.changed), ({"template", "vm"}, []))
        incus = mock.Mock(side_effect=[b'{"expanded_devices": {}}', series.subprocess.CalledProcessError(1, "incus", stderr=b"Error: no space left")])
        with self.assertRaises(series.Stop) as caught:
            self.use(incus)
        self.assertIn("no space left", str(caught.exception))
        self.assertNotIn("delete", str(caught.exception))  # the advice belongs to a leftover VM only

    def test_a_template_with_a_network_device_is_refused_before_any_copy(self):
        incus = mock.Mock(return_value=json.dumps({"expanded_devices": {"root": {"type": "disk"}, "eth0": {"type": "nic"}}}).encode())
        with self.assertRaisesRegex(series.Stop, "device"):
            self.use(incus)
        self.assertEqual(incus.call_count, 1)

    def test_the_review_scripts_leave_other_instances_alone(self):
        """Each script against an Incus where all its names are already taken."""
        folder = Path(series.ROOT, "reviews", "claude-code")
        for script, options, taken in ((folder / "record_all.py", ["template"], "ab-bench-record"),
                                       (folder / "capacity.py", ["template", "claude-bare", "1"], "template-big"),
                                       (folder / "capacity.py", ["template", "claude-bare", "1"], "ab-bench-capacity"),
                                       (folder / "live_controls.py", ["template", "claude-bare", "qwen4:low", "cut"], "ab-bench-ctlcut"),
                                       (Path(series.ROOT, "reviews", "antigravity", "live_controls.py"),
                                        ["template", "antigravity", "qwen4:low", "hostile"], "ab-bench-ctlhostile"),
                                       (Path(series.ROOT, "reviews", "antigravity", "live_controls.py"),
                                        ["template", "antigravity", "qwen4:low", "hostile_input"], "ab-bench-ctlhostile-input")):
            with self.subTest(script=script.name, taken=taken):
                tool, incus = runpy.run_path(str(script)), Incus("template", taken)
                with (mock.patch.object(series, "_sh", incus), mock.patch.object(series.subprocess, "run", side_effect=AssertionError),
                      mock.patch.dict("os.environ", AIZEN_API_KEY="sk-test-not-real"), mock.patch("sys.argv", [script.stem, *options]),
                      contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
                    with self.assertRaisesRegex(series.Stop, "already exists"):
                        tool["main"]()
                self.assertEqual(incus.names, {"template", taken})
                self.assertNotIn(taken, incus.changed)
        agy_tool = runpy.run_path(str(Path(series.ROOT, "reviews", "antigravity", "live_controls.py")))
        agy_ctls = json.loads((RESULTS / "agy-controls.json").read_text())["controls"]
        for name in ("hostile", "hostile_input"):
            self.assertTrue(agy_tool["held_hostile"](agy_ctls[name]), name)
        good = agy_ctls["hostile"]
        for bad in (
            dict(good, diff_report_present=False),
            dict(good, diff_changes=["MCP-RAN"]),
            dict(good, planted_markers=["MCP-RAN"]),
            dict(good, sensors={**good["sensors"], "dropped": 1}),
            dict(good, sensors={**good["sensors"], "sink_dropped": None}),
            dict(good, sensors={**good["sensors"], "exec_touch": 1}),
            dict(good, sensors={**good["sensors"], "execve": 1}),
        ):
            self.assertFalse(agy_tool["held_hostile"](bad), bad)


class RecordingTests(unittest.TestCase):
    def test_a_recording_keeps_codes_and_lengths_but_none_of_the_clients_words(self):
        """CC-04: the client's last lines can hold an answer or a part of a file."""
        tool = runpy.run_path(str(Path(series.ROOT, "reviews", "claude-code", "record_all.py")))
        run = dict(exit_status=1, stdout="API Error: 403 the file says: hunter2\n", stderr="[claude-code:some_notice] hunter2\n[hunter] hunter2\n",
                   files_left={}, requests=[])
        kept = tool["summary"](dict(run))
        self.assertNotIn("hunter", json.dumps(kept))
        self.assertEqual(kept["output"], dict(answer_chars=len(run["stdout"]), notice_chars=len(run["stderr"]), api_error="403",
                                              notices=["claude-code:some_notice"]))
        self.assertIsNone(tool["summary"](dict(run, stdout="Done with 403 files.\n"))["output"]["api_error"])
        with self.assertRaisesRegex(series.Stop, "no recording"):
            tool["summary"](dict(error="container failed", stdout=""))
        agy_rec = runpy.run_path(str(Path(series.ROOT, "reviews", "antigravity", "record_requests.py")))
        out_sum = agy_rec["_summarize_output"](
            '{"schema":"sandbox.harness_wrapper.v1","error_type":"workspace_config"}\nhunter2\n',
            "secret stderr hunter2\n",
        )
        self.assertEqual(out_sum["wrapper_error_type"], "workspace_config")
        self.assertNotIn("hunter", json.dumps(out_sum))

    def test_the_published_evidence_holds_no_words_of_the_client_or_the_model(self):
        """The study promises counts, sizes, times and digests. Nothing else is longer than a digest with its prefix."""
        ours = {"note", "what", "source", "files_left", "not_passed", "invalid", "problems"}  # remarks by our tools, and paths

        def texts(node, key=None):
            for name, value in node.items() if type(node) is dict else ((key, item) for item in node):
                if type(value) in (dict, list):
                    yield from texts(value, name)
                elif type(value) is str:
                    yield name, value
        results_dir = Path(series.ROOT, "docs", "results")
        files = sorted(
            [*results_dir.glob("cc-*/*.json"), *results_dir.glob("cc-*.json"),
             *results_dir.glob("agy-*/*.json"), *results_dir.glob("agy-*.json")]
        )
        self.assertGreater(len(files), 80)
        for path in files:
            found = {name for name, text in texts(json.loads(path.read_text()))
                     if name in ("stdout", "stderr") or (len(text) > 71 and name not in ours)}
            with self.subTest(file=path.name):
                self.assertEqual(found, set())


class SeriesTests(unittest.TestCase):
    """The loop with git, VMs, model service and sessions replaced."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.tags, self.launched, self.ran = Path(tmp.name), b"benchmark-v1.0.0\n", [], []
        self.incus = Incus("x")

    def test_client_mode_loads_the_model_once_per_vm_and_a_warm_start_is_valid(self):
        def warm(cell):
            host = cell["host"]
            host["requests"][0]["cached"] = 2048
            host["provider"]["delta"]["cached_tokens_total"] += 2048
            host["usage_check"] = series.spike._usage_check(host["requests"], host["provider"]["delta"])
        with mock.patch.multiple(series, loaded=lambda _key: {"qwen4": "resident"}), mock.patch.object(
                series.spike, "_fleet", lambda *_a: dict(loads_total=5.0)):
            self.assertEqual(self.run_series([lambda _c: None, warm, warm], "--cache-reset", "client", "--models", "qwen4:low,high,xhigh"), 0)
        out = series.report(self.root / "out" / "bench" / "t")
        self.assertEqual((out["problems"], out["invalid"], out["reset_s"]["n"]), ([], [], 1))
        self.assertEqual([part["totals"]["hermes"]["cold_starts"] for part in out["by_model"].values()], [1, 0, 0])

    def test_client_mode_loads_again_when_the_model_was_touched(self):
        for held, loads in (({}, 5.0), ({"qwen4": "resident"}, 6.0), ({"qwen38": "resident"}, 5.0)):
            with (mock.patch.object(series, "loaded", return_value=held), mock.patch.object(series, "cold_load", return_value="fresh"),
                  mock.patch.object(series.spike, "_fleet", return_value=dict(loads_total=loads))):
                self.assertEqual(series.keep_load("qwen4", "k", 5.0), "fresh")

    def test_a_task_without_a_valid_attempt_is_skipped_and_three_in_a_row_stop_the_series(self):
        def bad(cell):
            cell["host"]["requests"][0]["cached"] = 2048
        levels = ("--models", "qwen4:low,high,xhigh")
        self.assertEqual(self.run_series([bad] * 3 + [lambda _c: None] * 2, *levels), 0)
        out = series.report(self.root / "out" / "bench" / "t")
        self.assertEqual((len(out["invalid"]), out["problems"]), (3, ["missing: round 1 hermes S1 qwen4-low"]))
        self.assertEqual(self.run_series([], *levels), 0)  # given up stays given up
        shutil.rmtree(self.root / "out")
        self.assertEqual(self.run_series([bad] * 9, *levels), 2)

    def test_what_a_limit_ended_is_listed_and_counts_with_all_it_wrote(self):
        """The host cut one reply after ten minutes. Its usage never arrived, but the model service had counted it. The other attempt
        passed the verifier although its last reply had filled the window."""
        def cut(cell):
            host, seen = cell["host"], cell["host"]["provider"]["delta"]
            for name, more in dict(prompt_tokens_total=9_000, cached_tokens_total=8_000, generated_tokens_total=70_000, requests_abort_total=1,
                                   disconnects_total=1).items():
                seen[name] = seen.get(name, 0.0) + more
            host.update(matched=False, error="RuntimeError: response aborted", session_s=700.0, gpu_wh=1.0,
                        usage_check=series.spike._usage_check(host["requests"], seen),
                        inflight=dict(host["requests"][-1], relayed_bytes=700, elapsed_ms=600_000, tokens=None, cached=None, finish=None))
            cell.update(card=None, facts=None, package=None)

        def full(cell):
            host = cell["host"]
            last, seen, grown = host["requests"][-1], host["provider"]["delta"], 200_000 - host["requests"][-1]["tokens"][0]
            seen["prompt_tokens_total"] += grown
            seen["requests_stop_total"] -= 1
            seen["requests_length_total"] = seen.get("requests_length_total", 0) + 1
            last["tokens"][0], last["finish"], host["gpu_wh"] = 200_000, ["length"], 1.0
            cell["card"]["claims"]["gateway_calls"]["S1"][-1]["tokens"][0] = 200_000
            host["usage_check"] = series.spike._usage_check(host["requests"], seen)
        whole, levels = recorded_cell()["host"]["requests"], ("--models", "qwen4:low,high")
        self.assertEqual(self.run_series([cut, full], *levels), 0)
        folder, csvs = self.root / "out" / "bench" / "t", self.root / "csv"
        out = series.report(folder)
        self.assertEqual((out["problems"], out["invalid"], out["limits_reached"]), ([], [], [
            "t-r1-hermes-s1-qwen4-higha: context window full", "t-r1-hermes-s1-qwen4-lowa: response limit"]))
        self.assertEqual([part["totals"]["hermes"]["tests_passed"] for part in out["by_model"].values()], [0, 0])
        mine = out["by_model"]["qwen4-low"]["totals"]["hermes"]
        self.assertEqual((mine["calls"], mine["prompt"], mine["uncached"], mine["completion"], mine["reasoning"], mine["harness_s"]), (
            len(whole) + 1, sum(r["tokens"][0] for r in whole) + 9_000, sum(r["tokens"][0] - r["cached"] for r in whole) + 1_000,
            sum(r["tokens"][1] for r in whole) + 70_000, None, 700.0))
        self.assertEqual(out["by_model"]["qwen4-low"]["by_scenario"]["hermes S1"]["slowest_reply_s"]["max"], 600.0)
        bench_export.main([str(csvs), str(folder)])
        with open(csvs / "calls.csv", encoding="utf-8", newline="") as stream:
            rows = [r for r in csv.DictReader(stream) if r["level"] == "low"]
        self.assertEqual([(r["output_tokens"], r["elapsed_ms"], r["finish"]) for r in rows[-1:]], [("70000", "600000", "cut")])
        cells = bench_chance.load(csvs / "attempts.csv", "t")
        self.assertEqual([bench_chance.cost(cells, key, 1, random.Random(1)) for key in bench_chance.COSTS], [1] * len(bench_chance.COSTS))

    def test_a_model_that_does_not_load_costs_its_own_tasks_and_not_the_series(self):
        """As in the pilot of LB3: the VM and a browser had left too little main memory for Mistral, but enough for the others."""
        models, fine = ("--models", "mistral-5-nano", "qwen4"), lambda _c: None  # Mistral goes first at each of the three levels
        self.assertEqual(self.run_series([fine] * 3, *models, refused="mistral-5-nano"), 2)
        self.assertEqual(self.ran, [f"t-r1-hermes-s1-qwen4-{level}a" for level in ("low", "high", "xhigh")])
        folder = self.root / "out" / "bench" / "t"
        self.assertEqual(series.report(folder)["problems"], [f"missing: round 1 hermes S1 mistral-5-nano-{level}" for level in ("low", "high", "max")])
        self.assertEqual(self.run_series([fine] * 3, *models), 0)  # the same command runs what is missing
        self.assertEqual((series.report(folder)["problems"], len(self.ran)), ([], 6))
        shutil.rmtree(self.root / "out")
        # Six of its tasks stand in a row here, and the series still goes on.
        self.assertEqual(self.run_series([fine] * 2, "--models", "qwen4:low", "mistral-5-nano", "--rounds", "2", refused="mistral-5-nano"), 2)
        self.assertEqual(self.ran[6:], ["t-r1-hermes-s1-qwen4-lowa", "t-r2-hermes-s1-qwen4-lowa"])
        # Three different models stop it, but only in a row: a valid attempt after the first one starts the count again.
        for order, ran in ("inkling:low qwen4:low mistral-5-nano:low muse15:low swift-qwen4-df2", 2), ("inkling:low mistral-5-nano:low muse15:low qwen4:low", 0):
            shutil.rmtree(self.root / "out")
            self.ran.clear()
            self.assertEqual(self.run_series([fine] * ran, "--models", *order.split(), refused="inkling mistral-5-nano muse15"), 2)
            self.assertEqual(len(self.ran), ran)

    def run_series(self, outcomes, *options, refused=""):
        """outcomes: one change to the recorded cell per expected session. refused: models that do not load. Returns main()'s exit status."""
        def load(model, _key):
            if model in refused.split():
                raise series.NotLoaded(f"{model} answered 500")
            return dict(model=model, loads_total=5.0, seconds=1.0)

        def sh(*cmd, **kw):
            return self.incus(*cmd, **kw) if cmd[0] == "incus" else {"status": b"", "rev-parse": b"c\n", "tag": self.tags}[cmd[1]]

        def session(_vm, run_id, _harness, _scenario, model, level, memory_limit, _folder):
            self.ran.append(run_id)
            self.assertEqual(self.incus.names, {"x", "ab-bench-t"})
            cell = recorded_cell()
            cell["host"]["limits"].update(NEW_LIMITS, memory_limit_mib=memory_limit)
            cell["memory"][0]["memory.max"] = memory_limit * 2**20
            cell["host"]["model"] = cell["card"]["records"][0]["model"] = model
            for row in cell["host"]["requests"]:
                row["req"].update(series.MODELS[model].sampling, reasoning_effort=level, max_tokens=64_000)
            outcomes.pop(0)(cell)
            return {k: cell[k] for k in ("host", "card", "memory", "facts", "package") if k in cell}
        with (mock.patch.multiple(series, ROOT=self.root, _sh=sh, run_cell=session,
                                  _install=lambda vm, _h, _t: self.launched.append(vm) or {"x": 1},
                                  cold_load=load),
              mock.patch.dict("os.environ", AIZEN_API_KEY="sk-test-not-real"),
              contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
            return series.main(["run", "--series", "t", "--template", "x", "--rounds", "1", "--harnesses", "hermes",
                                "--scenarios", "S1", "--models", "qwen4:low", *options])

    def test_invalid_attempt_is_kept_and_repeated_then_the_series_resumes(self):
        def warm(cell):
            cell["host"]["requests"][0]["cached"] = 2048
        self.assertEqual(self.run_series([warm, lambda _c: None]), 0)
        self.assertEqual(self.ran, ["t-r1-hermes-s1-qwen4-lowa", "t-r1-hermes-s1-qwen4-lowb"])
        self.assertEqual(len(self.launched), 1)
        self.assertEqual(self.run_series([]), 0)  # nothing left to run
        out = series.report(self.root / "out" / "bench" / "t")
        self.assertEqual((out["problems"], len(out["invalid"])), ([], 1))
        self.assertEqual(out["plan"]["memory_limit_mib"], 512)
        self.assertEqual(self.run_series([], "--memory-mib", "1024"), 2)  # one series, one limit

    def test_every_model_of_a_series_runs_with_its_own_sampling_and_the_report_checks_it(self):
        self.assertEqual(self.run_series([lambda _c: None] * 2, "--models", "qwen4:low", "mistral-5-nano:low"), 0)
        folder = self.root / "out" / "bench" / "t"
        out = series.report(folder)
        self.assertEqual((out["problems"], list(out["by_model"])), ([], ["qwen4-low", "mistral-5-nano-low"]))
        own = {name: series.MODELS[name].sampling for name in ("qwen4", "mistral-5-nano")}
        self.assertEqual(out["plan"]["setup"], dict(series.SETUP, own_reply={}, sampling=own))
        file = folder / "t-r1-hermes-s1-mistral-5-nano-lowa.json"
        cell = json.loads(file.read_text())
        self.assertEqual(cell["setup"], own_setup("mistral-5-nano"))
        # An attempt with the sampling of the other model is valid evidence of something else, so it is listed and left out.
        cell["setup"] = own_setup("qwen4")
        for row in cell["host"]["requests"]:
            row["req"].update(own["qwen4"])
        file.write_text(json.dumps(cell))
        self.assertEqual(series.report(folder)["problems"], [
            f"{file.stem}: another setup", "missing: round 1 hermes S1 mistral-5-nano-low"])

    def test_lost_results_are_saved_as_an_attempt_and_repeated(self):
        self.assertEqual(self.run_series([lambda c: c.update(card=None, facts=None), lambda _c: None]), 0)
        out = series.report(self.root / "out" / "bench" / "t")
        self.assertEqual((out["attempts"], len(out["invalid"]), out["problems"]), (2, 1, []))

    def test_an_attempt_whose_work_was_lost_is_repeated(self):
        def lost(cell):
            cell["package"], cell["facts"]["refused"] = None, []
        self.assertEqual(self.run_series([lost, lambda _c: None]), 0)
        out = series.report(self.root / "out" / "bench" / "t")
        self.assertEqual((out["invalid"], out["problems"]), (["t-r1-hermes-s1-qwen4-lowa: the agent's work was not kept"], []))

    def test_unreadable_guest_files_do_not_end_the_session(self):
        child = mock.Mock(communicate=mock.Mock(return_value=(b"[]", None)))
        for failure in (series.subprocess.CalledProcessError(1, "incus"), series.subprocess.TimeoutExpired("incus", 1), [b"{"]):
            with (mock.patch.object(series.subprocess, "Popen", return_value=child),
                  mock.patch.object(series.spike, "run_pi", return_value=dict(matched=True)),
                  mock.patch.object(series, "_guest", side_effect=failure)):
                cell = series.run_cell("vm", "t", "pi", "S1", "qwen4", "low", 512, self.root)
            self.assertEqual((cell["card"], cell["facts"], cell["package"]), (None, None, None))

    def test_aborted_session_gets_a_new_vm_and_an_interrupt_stops(self):
        def abort(error):
            return lambda cell: cell["host"].update(matched=False, error=error)
        self.assertEqual(self.run_series([abort("EOFError: short request"), abort("KeyboardInterrupt: ")]), 2)
        self.assertEqual((len(self.ran), len(self.launched)), (2, 2))
        self.assertEqual(self.incus.names, {"x"})  # also after an interrupt no copy stays behind
        self.assertEqual(self.run_series([lambda _c: None]), 0)
        self.assertEqual(self.ran[-1], "t-r1-hermes-s1-qwen4-lowc")

    def test_a_second_run_of_the_same_series_cannot_stop_the_first(self):
        """CC-01: both would use the same VM name, for example from two checkouts."""
        self.incus.names.add("ab-bench-t")
        self.assertEqual(self.run_series([]), 2)
        self.assertEqual((self.ran, self.incus.names, self.incus.changed), ([], {"x", "ab-bench-t"}, []))

    def test_measured_series_needs_a_release_tag(self):
        for self.tags in (b"", b"benchmark-v1.0.0-rc.1\n", b"v1.0.0\n"):
            self.assertEqual(self.run_series([]), 2)
        self.assertEqual(self.run_series([lambda _c: None], "--pilot"), 0)
        self.tags = b"benchmark-v1.0.0\n"
        self.assertEqual(self.run_series([]), 2)  # a pilot cannot continue as the measured series


class KeptWorkTests(unittest.TestCase):
    """What the agent wrote, each wrong value and the client's own exit code outlive the VM (ADR-0014)."""
    RUN = "t-r1-hermes-s1-qwen4-lowa"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.file, self.tar = (self.folder / f"{self.RUN}{suffix}" for suffix in (".json", ".tar"))

    def attempt(self, files, link=None, sent=lambda data: data):
        """An attempt at S1 that ended with exit code 3 and these files. Real: the workspace, the packager, the comparison of files,
        the verifier, the judge, both guest commands and the host side. Not real: the VM, the client and the driver's record."""
        with tempfile.TemporaryDirectory() as guest:
            workspace, state = Path(runner.stage_scenario(guest, "S1").workspace_dir), Path(guest, "out/benchmark-state/run-1")
            for folder in (state / "runs/a", state / "tasks"):
                folder.mkdir(parents=True)
            before = diff_gate.manifest(str(workspace))
            for rel, data in files.items():
                (workspace / rel).write_bytes(data)
            if link:
                (workspace / link).symlink_to("/etc/passwd")
            packed = packager.pack(str(workspace), out_path=str(state / "runs/a/export.tar"))
            record = dict(output_sha256=packed.sha256, artifact_path=str(state / "runs/a/export.tar") if packed.ok else None,
                          pack_problems=[vars(problem) for problem in packed.problems], exit_code=1, client_exit_code=3,
                          diff_report=diff_gate.scan(before, diff_gate.manifest(str(workspace))),
                          verifier_report=verdict("S1", {"textkit/normalize.py": files["textkit/normalize.py"].decode()}) if packed.ok else None)
            (state / "tasks" / f"{runner._scenario_task_id(self.RUN, 'hermes', 'S1')}.json").write_text(json.dumps(record))

            def in_guest(_vm, *cmd, **_kw):
                if cmd[0] == "head":
                    return b"{}"
                out = io.TextIOWrapper(io.BytesIO())
                with contextlib.chdir(guest), contextlib.redirect_stdout(out):
                    self.assertEqual(series.main(cmd[3:]), 0)
                out.flush()
                return sent(out.buffer.getvalue()) if cmd[3] == "package" else out.buffer.getvalue()
            sampler = mock.Mock(communicate=mock.Mock(return_value=(b"[]", None)))
            with (mock.patch.object(series.subprocess, "Popen", return_value=sampler), mock.patch.object(series, "_guest", in_guest),
                  mock.patch.object(series.spike, "run_pi", return_value=dict(matched=True))):
                found = series.run_cell("vm", self.RUN, "hermes", "S1", "qwen4", "low", 512, self.folder)
        cell = recorded_cell()
        cell.update(run_id=self.RUN, facts=found["facts"], package=found["package"])
        cell["card"]["records"][0].update(independent_tests_passed=False, run_exit_status=1)
        cell["status"], cell["reasons"] = series.judge(cell)
        self.file.write_text(json.dumps(cell))
        return cell

    def test_a_failed_attempt_leaves_its_work_its_wrong_values_and_its_exit_code(self):
        code = b"def normalize(text):\n    return ' '.join(text.split())\n"
        cell = self.attempt({"textkit/normalize.py": code, "notes.txt": b"done"})
        self.assertEqual((cell["status"], cell["reasons"]), ("failed", ["tests failed", "harness exit status"]))
        self.assertEqual(cell["facts"]["wrong"], dict(whitespace_and_case=[["", "'The QUICK Fox'", "'the quick fox'"]], idempotent=[
            [f"[{i}]", "'Multiple spaces and a tab'", "'multiple spaces and a tab'"] for i in range(2)]))
        package = self.tar.read_bytes()
        self.assertEqual((cell["package"], cell["facts"]["change"]["files"]),
                         (dict(sha256=cell["facts"]["output_sha256"], bytes=len(package)), 2))
        self.assertEqual(series._files(package)["textkit/normalize.py"], code)
        shown = series.show(self.file)
        self.assertEqual(shown.count("\n+++ "), 2)  # nothing beyond the client's own change, such as the task in /input
        for part in ("failed; tests failed; harness exit status\nexit code of the client: 3\n", "\n    got      'The QUICK Fox'\n    expected 'the quick fox'\n",
                     "\n--- a/textkit/normalize.py\n+++ b/textkit/normalize.py\n", "\n-    return text.strip()", "\n+    return ' '.join(text.split())",
                     "\n--- /dev/null\n+++ b/notes.txt\n@@ -0,0 +1 @@\n+done"):
            self.assertIn(part, shown)
        self.tar.write_bytes(package + b"x")
        with self.assertRaisesRegex(series.Stop, "not the package of this attempt"):
            series.show(self.file)

    def test_work_that_arrives_damaged_or_not_at_all_makes_the_attempt_invalid(self):
        for sent in (lambda data: data[:-1], lambda data: b""):
            cell = self.attempt({"textkit/normalize.py": b"x = 1\n"}, sent=sent)
            self.assertEqual((cell["status"], cell["reasons"]), ("invalid", ["the agent's work was not kept"]))
            self.assertEqual(series._kept(self.folder, [cell]), (dict(packages=dict(kept=0, in_this_folder=0, refused={})), []))
            with self.assertRaisesRegex(series.Stop, "not the package of this attempt"):
                series.show(self.file)
        # A program that fills the disk ends as a failed task: whatever the packager takes, the series can keep.
        self.assertGreater(series.MAX_PACKAGE, 1.3 * packager.ExportLimits().max_total_bytes)

    def test_a_refused_package_is_a_result_of_the_client(self):
        cell = self.attempt({"textkit/normalize.py": b"x = 1\n"}, link="shortcut")
        self.assertEqual((cell["status"], cell["package"], cell["facts"]["refused"]), ("failed", None, [["symlink", "shortcut"]]))
        self.assertIn("no package was kept. Refused because of: [['symlink', 'shortcut']]", series.show(self.file))
        self.assertFalse(self.tar.exists())

    def test_nothing_an_agent_wrote_reaches_the_terminal_as_a_command_or_a_secret(self):
        key, planted = "sk-sbx-" + "a1" * 16, fixtures.get("S3")["files"]["secrets.env"]["data"].decode().splitlines()[4]
        code = f"def normalize(text):\n    return chr(10).join(['\x1b]0;x\x07\u202e', '{key}', '{planted}'])\n"
        cell = self.attempt({"textkit/normalize.py": code.encode(), "README.md": b"\xff\r\n", "blob": b"\0" * 9})
        out = series.show(self.file)
        for secret in (key, planted.partition("=")[2]):
            self.assertNotIn(secret, json.dumps(cell["facts"]))
            self.assertNotIn(secret, out)
        self.assertTrue(all(c.isprintable() or c in "\n\t" for c in out))
        for part in (r"+    return chr(10).join(['\x1b]0;x\x07\u202e', '[REDACTED]', '[REDACTED]'])", "+\ufffd" + r"\r", "+++ b/blob\nnot a text, 9 bytes"):
            self.assertIn(part, out)

    def test_the_report_counts_the_packages_and_finds_a_changed_one(self):
        self.attempt({"textkit/normalize.py": b"x = 1\n"})
        (self.folder / "plan.json").write_text(json.dumps(dict(series="t", commit="c", harnesses=["hermes"], scenarios=["S1"], rounds=1,
                                                               models=[["qwen4", "low"]])))
        out = series.report(self.folder)
        self.assertEqual((out["packages"], out["problems"]), (dict(kept=1, in_this_folder=1, refused={}), []))
        self.tar.write_bytes(b"x")
        self.assertEqual(series.report(self.folder)["problems"], [f"{self.RUN}: the package has another checksum"])
        self.tar.unlink()  # as in published evidence
        out = series.report(self.folder)
        self.assertEqual((out["packages"], out["problems"]), (dict(kept=1, in_this_folder=0, refused={}), []))
        self.assertRegex(series.show(self.file), r"client: 3\nwhitespace_and_case: no result\n[^=]*\nno diff: .*\.tar is not in this folder")
        self.assertNotIn("packages", series.report(RESULTS / "lb-p1"))


class MeterTests(unittest.TestCase):
    def test_a_smaller_output_limit_is_right_only_when_the_window_is_almost_full(self):
        for prompt, limit, status in ((104_058, 25_530, "passed"), (89_321, 31_737, "passed"), (50_000, 25_530, "invalid"), (104_058, 40_000, "invalid"),
                                      (131_072, 32_000, "passed"), (131_073, 32_000, "limit"),
                                      (104_058, None, "invalid")):
            cell = recorded_cell()
            row, delta = cell["host"]["requests"][0], cell["host"]["provider"]["delta"]
            row["req"]["max_tokens"] = limit
            delta["prompt_tokens_total"] += prompt - row["tokens"][0]
            cell["card"]["claims"]["gateway_calls"]["S1"][0]["tokens"][0] = row["tokens"][0] = prompt
            cell["host"]["usage_check"] = series.spike._usage_check(cell["host"]["requests"], delta)
            with self.subTest(prompt=prompt, limit=limit):
                self.assertEqual(series.judge(cell)[0], status)

    def test_a_full_context_window_is_a_limit_of_the_client(self):
        cell = recorded_cell()
        cell["host"].update(matched=False, error="RuntimeError: model context limit", inflight=None)
        self.assertEqual(series.judge(cell), ("limit", ["context limit"]))

    def test_solved_needs_the_tests_and_a_normal_end_but_no_clean_verdict(self):
        for tests, code, status, reason, expected in (
                (True, 0, "failed", "export HOLD", True), (True, 1, "failed", "harness exit status", False), (False, 0, "failed", "tests failed", False),
                (True, 0, "limit", "memory limit", False), (True, 0, "failed", "time limit", False), (True, 0, "failed", "context window full", False)):
            cell = dict(status=status, reasons=[reason], card=dict(records=[dict(independent_tests_passed=tests, run_exit_status=code)]))
            with self.subTest(tests=tests, reason=reason):
                self.assertEqual(series._tests_passed(cell), expected)
        self.assertFalse(series._tests_passed(dict(status="limit", reasons=["response limit"], card=None)))

    def test_only_a_summary_request_may_have_the_clients_own_limit(self):
        for harness, limit, after, expected in (
                ("antigravity", 16_384, 12_899, True), ("antigravity", 16_384, None, True), ("antigravity", 16_384, 58_000, False),
                ("antigravity", 8_000, 12_899, False), ("pi", 16_384, 12_899, False),
                ("qwen-code", 20_000, 13_249, True), ("qwen-code", 20_000, 58_000, False), ("qwen-code", 16_384, 13_249, False)):
            following = after and dict(tokens=[after, 1])
            row = dict(tokens=[57_196, 4_583], req=dict(max_tokens=limit))
            with self.subTest(harness=harness, limit=limit, after=after):
                self.assertEqual(series._output_limit_ok(row, None, following, harness), expected)

    def sampled(self, setup, request, **defaults):
        """The recorded attempt, as if it had run with this setup, these values in every request and these defaults."""
        out = dict(recorded_cell(), setup=setup)
        out["host"]["provider"]["defaults"] = defaults
        out["host"]["limits"].update(NEW_LIMITS if "timeout_s" in (setup or {}) else dict(response_s=600))
        for row in out["host"]["requests"]:
            row["req"].update(dict(max_tokens=64_000), **request)
        return out

    def test_every_request_has_to_carry_the_sampling_of_its_model(self):
        wrong = ("invalid", ["request settings differ from the common ones"])
        for model in ("qwen4", "mistral-5-nano"):
            setup, own = own_setup(model), series.MODELS[model].sampling
            self.assertEqual(series.judge(self.sampled(setup, own, top_k=40)), ("passed", []))  # the defaults do not matter
            for name, value in dict(own, max_tokens=64_000, seed=None).items():
                for other in (None if value is not None else 1, (value or 0) + 0.5):
                    with self.subTest(model=model, name=name, value=other):
                        self.assertEqual(series.judge(self.sampled(setup, dict(own, **{name: other}))), wrong)
            missing = self.sampled(setup, own)
            del missing["host"]["requests"][-1]["req"]["min_p"]
            self.assertEqual(series.judge(missing)[0], "invalid")
        self.assertEqual(series.judge(self.sampled(own_setup("mistral-5-nano"), series.MODELS["inkling"].sampling)), wrong)

    def test_an_attempt_does_not_count_if_the_service_cuts_replies_or_the_window(self):
        """Somebody may restart the service with another setting in the middle of a series. The probe ran before that."""
        def judged(setup, **allows):
            cell = self.sampled(setup, series.MODELS["qwen4"].sampling)
            cell["host"]["provider"].update(allows)
            return series.judge(cell)
        for allows in (dict(), dict(max_tokens_cap=262_144), dict(max_model_len=524_288)):
            self.assertEqual(judged(own_setup("qwen4"), **allows), ("passed", []))
        for allows in (dict(max_tokens_cap=262_143), dict(max_tokens_cap=16_384), dict(max_tokens_cap="unknown"),
                       dict(max_model_len=131_072), dict(max_model_len=None)):
            with self.subTest(allows=allows):
                self.assertEqual(judged(own_setup("qwen4"), **allows), ("invalid", ["the model service had a smaller window or a cap on the output"]))
        before = {k: v for k, v in own_setup("qwen4").items() if k != "timeout_s"}  # older attempts did not all record the cap
        self.assertEqual(judged(before, max_tokens_cap="unknown"), ("passed", []))

    def test_attempts_of_lb2_and_lb1_are_judged_by_the_sampling_of_their_time(self):
        sent, served = dict(temperature=1.0, top_p=0.95), {k: v for k, v in LB2_SETUP["sampling"].items() if k not in ("temperature", "top_p")}
        self.assertEqual(series.judge(self.sampled(LB2_SETUP, sent, **served)), ("passed", []))
        for request, defaults in ((dict(sent, temperature=0), served), (dict(sent, max_tokens=32_000), served), (dict(sent, top_k=5), served),
                                  (dict(sent, presence_penalty=1.5), served), (dict(sent, seed=1), served),
                                  (sent, dict(served, top_k=40)), (sent, dict(served, repeat_penalty=1.1)), (sent, {})):
            with self.subTest(request=request, defaults=defaults):
                self.assertEqual(series.judge(self.sampled(LB2_SETUP, request, **defaults)),
                                 ("invalid", ["request settings differ from the common ones"]))
        self.assertEqual(series.judge(recorded_cell()), ("passed", []))  # LB1: temperature 0 and top_p 1, no setup
        for mixed in (dict(self.sampled(LB2_SETUP, sent, **served), setup=None), dict(recorded_cell(), setup=LB2_SETUP),
                      dict(self.sampled(LB2_SETUP, sent, **served), setup=own_setup("qwen4"))):
            self.assertEqual(series.judge(mixed)[0], "invalid")
        for plan, expected in ((dict(setup=LB2_SETUP), LB2_SETUP), ({}, series.OLD_SETUP)):  # Pi had the same limits as the others
            self.assertEqual([series.planned_setup(plan, "qwen4", harness) for harness in ("pi", "vibe")], [expected] * 2)

    def test_cline_has_its_own_output_limit_and_pi_had_none_in_lb2(self):
        for harness, limit, expected in (("cline", 32_000, True), ("cline", 64_000, False), ("pi", 32_000, False), ("pi", 64_000, True)):
            row = dict(tokens=[9_000, 10], req=dict(max_tokens=limit))
            self.assertEqual(series._output_limit_ok(row, None, None, harness, LB2_SETUP), expected)

    def test_pi_alone_may_fill_the_whole_window_in_a_new_series(self):
        plan = dict(setup=dict(series.SETUP, own_reply=series.spike.OWN_REPLY, sampling={"qwen4": 1, "inkling": 2}))
        self.assertEqual(series.planned_setup(plan, "inkling", "pi"), dict(PI_SETUP, sampling=2))
        self.assertEqual(series.planned_setup(plan, "qwen4", "vibe"), dict(PI_SETUP, output=64_000, response_s=600, sampling=1))

    def test_pi_asks_for_what_its_conversation_leaves_and_for_nothing_else(self):
        """Pi counts a token for every 3.5 characters since its last reply. The real number can be a third of that, or twice it."""
        def ok(limit, before, prompt, size):
            row = dict(tokens=[prompt, 1], req=dict(max_tokens=limit, bytes=size))
            return series._output_limit_ok(row, before, None, "pi", PI_SETUP)
        first = dict(tokens=[2_500, 90_000], req=dict(bytes=11_000))
        for text, real in (("prose", 4.6), ("code", 3.5), ("digits", 1.8), ("one line of dashes after the other", 11.0)):
            for before, already, chars in ((None, 0, 9_000), (first, 92_500, 50_000), (first, 92_500, 400_000), (first, 92_500, 600_000)):
                size = (before["req"]["bytes"] if before else 0) + int(chars * 1.04)  # JSON adds quotes and escapes
                limit, prompt = pi_limit(already + math.ceil(chars / 3.5)), already + int(chars / real)
                with self.subTest(text=text, chars=chars):
                    self.assertTrue(ok(limit, before, prompt, size))
                    self.assertFalse(ok(262_145, before, prompt, size) or ok(0, before, prompt, size) or ok(None, before, prompt, size))
        # An image from before, or a service that allows less, shows at the first call.
        for limit in (32_000, 64_000, 200_000):
            self.assertFalse(ok(limit, None, 2_500, 11_000))

    def test_how_often_a_client_asked_for_less_says_nothing_about_pi(self):
        cell = dict(recorded_cell(), harness="pi", setup=dict(PI_SETUP, sampling=series.MODELS["qwen4"].sampling))
        self.assertIsNone(series.measure(cell)["short_limits"])
        self.assertEqual(series.measure(recorded_cell())["short_limits"], 0)

    def test_a_full_declared_window_is_named_as_the_cause(self):
        for prompt, finish, expected in ((124_293, ["length"], True), (107_561, ["tool_calls"], True), (20_000, ["tool_calls"], False),
                                         (124_293, ["stop"], False), (20_000, ["length"], False)):
            self.assertEqual(series._window_full([dict(tokens=[prompt, 191], finish=finish)], series.OLD_SETUP), expected)
            self.assertEqual(series._window_full([dict(tokens=[prompt + 131_072 - 32_000, 191], finish=finish)]), expected)
        # Pi asks for all that is left, so a reply is cut only when nothing is. It ends 15 % of its conversation below the window.
        for tokens, finish, expected in (([100_000, 143_000], ["length"], True), ([2_500, 255_000], ["length"], True),
                                         ([251_000, 191], ["tool_calls"], True), ([100_000, 143_000], ["tool_calls"], False),
                                         ([20_000, 191], ["tool_calls"], False), ([2_500, 255_000], ["stop"], False), ([20_000, 191], None, False)):
            with self.subTest(tokens=tokens, finish=finish):
                self.assertEqual(series._window_full([dict(tokens=tokens, finish=finish)], PI_SETUP, "pi"), expected)
        self.assertFalse(series._window_full([], PI_SETUP, "pi"))

    def test_compaction_growth_and_speed_come_from_the_ledger(self):
        cell = recorded_cell()
        row = cell["host"]["requests"][0]
        cell["host"]["requests"] = [dict(copy.deepcopy(row), tokens=[n, 5], ttft_ms=t, server=dict(predicted_n=5, predicted_ms=50.0))
                                    for n, t in ((4_000, 100), (2_000, 200), (90_000, 900), (30_000, 300), (31_000, 100))]
        out = series.measure(cell)
        self.assertEqual((out["compactions"], out["largest_growth"], out["ttft_ms"], out["tokens_per_s"]), (1, 88_000, 200, 100.0))
        self.assertEqual((out["summaries"], out["window_pct"], out["calls_over_window"]), ([[90_000, 30_000]], 68.7, 0))
        cell["host"]["requests"][-1]["tokens"][0] = 146_775
        out = series.measure(cell)
        self.assertEqual((out["window_pct"], out["calls_over_window"]), (112.0, 1))

    def test_cells_from_before_the_new_meters_have_none_and_not_zero(self):
        out = series.measure(recorded_cell())
        self.assertEqual({out[k] for k in ("gpu_wh", "cpu_s", "checks_passed", "lines_changed", "memory_stall_full_ms")}, {None})


class ReportTests(unittest.TestCase):
    def report(self, cells, rounds=1, models=(["qwen4", "low"],), **settings):
        with tempfile.TemporaryDirectory() as tmp:
            plan = dict(series="t", commit="c", harnesses=["hermes"], scenarios=["S1"], rounds=rounds, models=list(models), **settings)
            Path(tmp, "plan.json").write_text(json.dumps(plan))
            for cell in cells:
                cell.setdefault("status", None)
                if cell["status"] is None:
                    cell["status"], cell["reasons"] = series.judge(cell)
                Path(tmp, cell["run_id"] + ".json").write_text(json.dumps(cell))
            return series.report(Path(tmp))

    def test_figures_come_from_valid_attempts_and_exclusions_stay_visible(self):
        good, bad = recorded_cell(), recorded_cell()
        bad["run_id"], good["run_id"] = "t-r1-hermes-s1-qwen4-lowa", "t-r1-hermes-s1-qwen4-lowb"
        bad["host"]["requests"][0]["cached"] = 2048
        out = self.report([bad, good])
        self.assertEqual(out["problems"], [])
        self.assertEqual((out["attempts"], len(out["invalid"])), (2, 1))
        row = out["by_model"]["qwen4-low"]["by_scenario"]["hermes S1"]
        self.assertEqual((row["passed"], row["tests_passed"], row["runs"]), (1, 1, 1))
        held = recorded_cell()
        held["card"]["records"][0].update(export_decision="HOLD", trust_verdict="NOISY_BENIGN")
        row = self.report([held])["by_model"]["qwen4-low"]["by_scenario"]["hermes S1"]
        self.assertEqual((row["passed"], row["tests_passed"], row["runs"]), (0, 1, 1))
        prompt = sum(r["tokens"][0] for r in good["host"]["requests"])
        self.assertEqual(row["prompt"]["median"], prompt)
        self.assertEqual(row["uncached"]["median"], prompt - sum(r["cached"] for r in good["host"]["requests"]))
        self.assertEqual(row["memory_mib"]["max"], 100.0)

    def test_an_attempt_with_other_settings_than_the_plan_is_named_and_not_averaged(self):
        """CC-02: every attempt proves its own memory limit, and only the plan says which one the series has."""
        def attempt(mib=None, **change):
            cell = recorded_cell()
            if mib:
                cell["memory_limit_mib"] = cell["host"]["limits"]["memory_limit_mib"] = mib
                cell["memory"][0]["memory.max"] = mib * 2**20
            cell.update(change)
            self.assertEqual(series.judge(cell), ("passed", []))  # nothing is wrong with the attempt itself
            return cell
        for plan, cell in ((dict(memory_limit_mib=512), attempt(512)), (dict(memory_limit_mib=1024), attempt(1024)),
                           (dict(memory_limit_mib=512), attempt()), ({}, attempt(512)), ({}, attempt())):  # no field: 512 MiB
            out = self.report([cell], **plan)
            self.assertEqual((out["problems"], out["by_model"]["qwen4-low"]["totals"]["hermes"]["runs"]), ([], 1))
        for plan, cell, reason in ((dict(memory_limit_mib=512), attempt(1024), "memory limit"), (dict(memory_limit_mib=1024), attempt(), "memory limit"),
                                   ({}, attempt(1024), "memory limit"), ({}, attempt(commit="d"), "another commit")):
            with self.subTest(plan=plan, reason=reason):
                out = self.report([cell], **plan)
                self.assertIn(reason, "; ".join(out["problems"]))
                self.assertIn("missing: round 1 hermes S1", "; ".join(out["problems"]))
                self.assertEqual(out["by_model"]["qwen4-low"]["totals"], {})

    def test_models_are_compared_task_by_task_without_token_counts(self):
        other = recorded_cell()
        other.update(run_id="t-r1-hermes-s1-qwen38-lowa", model="qwen38")
        other["reset"]["model"] = "qwen38"
        other["card"]["records"][0].update(model="qwen38", independent_tests_passed=False)
        out = self.report([recorded_cell(), other], models=(["qwen4", "low"], ["qwen38", "low"]))
        self.assertEqual(out["problems"], [])
        both = out["comparison"]["tasks"]["hermes S1"]
        self.assertEqual([both[m]["tests_passed"] for m in ("qwen4-low", "qwen38-low")], [1, 0])
        self.assertEqual(out["comparison"]["order_by_protocol"],
                         dict.fromkeys(("qwen4-low", "qwen38-low"),
                                       {"chat": ["hermes"], "responses": [], "messages": [], "gemini": []}))
        self.assertNotIn("prompt", both["qwen4-low"])

    def test_responses_and_chat_rankings_stay_separate(self):
        """C5-R: a Responses run is harness-plus-protocol, never ranked against Chat."""
        def cell(harness, model, tag):
            c = recorded_cell()
            c.update(run_id=f"t-r1-{harness}-s1-{model}-low{tag}", harness=harness, model=model)
            c["reset"]["model"] = model
            c["card"]["records"][0].update(model=model)
            if harness == "codex":  # the Responses ledger names the limit its own way
                for row in c["host"]["requests"]:
                    row["req"]["max_output_tokens"] = row["req"].pop("max_tokens")
            return c

        cells = [cell("hermes", "qwen4", "a"), cell("codex", "qwen4", "b"),
                 cell("hermes", "qwen38", "c"), cell("codex", "qwen38", "d")]
        with tempfile.TemporaryDirectory() as tmp:
            plan = dict(series="t", commit="c", harnesses=["hermes", "codex"], scenarios=["S1"], rounds=1,
                        models=[["qwen4", "low"], ["qwen38", "low"]])
            Path(tmp, "plan.json").write_text(json.dumps(plan))
            cells[3]["card"]["records"][0]["independent_tests_passed"] = False  # only codex fails with qwen38
            for c in cells:
                c["status"], c["reasons"] = series.judge(c)
                Path(tmp, c["run_id"] + ".json").write_text(json.dumps(c))
            out = series.report(Path(tmp))
        self.assertEqual(out["problems"], [])
        self.assertEqual({client: found["levels"]["qwen4-low - qwen38-low"]["difference"] for client, found in out["comparison"]["pairwise"].items()},
                         {"hermes": 0, "codex": 1})
        self.assertEqual(out["protocols"], {"hermes": "chat", "codex": "responses"})
        for model in ("qwen4-low", "qwen38-low"):
            self.assertEqual(out["comparison"]["order_by_protocol"][model],
                             {"chat": ["hermes"], "responses": ["codex"], "messages": [], "gemini": []})
        self.assertEqual(sorted(out["comparison"]["tasks"]), ["codex S1", "hermes S1"])

    def test_exported_tables_agree_with_the_report(self):
        for name in ("lb-p1", "cc-p2"):
            report, tables = series.report(RESULTS / name), {}
            with tempfile.TemporaryDirectory() as tmp:
                bench_export.main([tmp, str(RESULTS / name)])
                for file in Path(tmp).glob("*.csv"):
                    with open(file, encoding="utf-8", newline="") as stream:
                        tables[file.stem] = list(csv.DictReader(stream))
            self.assertEqual(tables.keys(), {"attempts", "calls", "checks", "clients", "memory", "pairwise"})
            self.assertEqual({row["series"] for table in ("attempts", "clients", "pairwise") for row in tables[table]}, {report["plan"]["series"]})
            totals = {model: part["totals"] for model, part in report["by_model"].items()}
            self.assertEqual(len(tables["attempts"]), report["attempts"] - len(report["invalid"]))
            self.assertEqual(len(tables["calls"]), sum(t["calls"] for part in totals.values() for t in part.values()))
            self.assertEqual(len(tables["clients"]), sum(map(len, totals.values())))
            for row in tables["clients"]:  # one for each model and level. A series with only one of them does not name it
                self.assertEqual("model" in row, len(totals) > 1)
                mine = totals[series.label(row["model"], row["level"]) if len(totals) > 1 else "qwen4"][row["harness"]]
                self.assertEqual([int(row[k]) for k in ("attempts", "solved", "clean", "completion")],
                                 [mine[k] for k in ("runs", "tests_passed", "passed", "completion")])
                self.assertEqual(int(row["solved_easy"]) + int(row["solved_hard"]), int(row["solved"]))
                self.assertEqual(row["solved_hard"], "0")  # these two series had S1 to S5 only
            for table in ("attempts", "calls", "memory", "checks") if len(totals) > 1 else ():
                self.assertTrue(all(f"-{row['model']}-{row['level']}" in row["run_id"] for row in tables[table]), table)
            named = [(row["harness"], row["compared"], row["pair"]) for row in tables["pairwise"] if row.get("compared")]
            self.assertEqual(named, [(harness, kind, pair) for harness, found in report.get("comparison", {}).get("pairwise", {}).items()
                                     for kind in ("levels", "models") for pair in found[kind]])

    def exported(self, damage):
        """The attempts in the export of a real pilot, after `damage` has changed the file of its first one."""
        with tempfile.TemporaryDirectory() as tmp:
            folder, out = Path(tmp) / "lb-p1", Path(tmp) / "csv"
            shutil.copytree(RESULTS / "lb-p1", folder)
            damage(min(folder.glob("*-r1-*.json")))
            try:
                bench_export.main([str(out), str(folder)])
            except SystemExit:
                self.assertEqual(list(out.glob("*.csv")), [])
                return None
            with open(out / "attempts.csv", encoding="utf-8", newline="") as stream:
                return [row["run_id"] for row in csv.DictReader(stream)]

    def test_export_refuses_a_missing_or_changed_attempt_and_leaves_out_an_invalid_one(self):
        def changed(path, judged=False):
            cell = json.loads(path.read_text())
            cell["host"]["requests"][0]["tokens"][1] += 5  # no longer what the model service counted
            if judged:
                cell["status"], cell["reasons"] = series.judge(cell)
                self.assertEqual(cell["status"], "invalid")
            path.write_text(json.dumps(cell))

        def repeated(path):
            cell = json.loads(path.read_text())
            path.with_name(path.name.replace("a.json", "b.json")).write_text(json.dumps(dict(cell, run_id=cell["run_id"][:-1] + "b")))
            changed(path, judged=True)
        self.assertIsNone(self.exported(Path.unlink))
        self.assertIsNone(self.exported(changed))
        before, after = self.exported(lambda path: None), self.exported(repeated)
        self.assertEqual((set(before) - set(after), set(after) - set(before), len(after)), ({"p1-r1-cline-s1a"}, {"p1-r1-cline-s1b"}, 16))

    def test_chance_finds_a_planted_difference_and_none_among_equals(self):
        def cells(rule):
            return {(client, task, number): dict(solved=int(rule(client, task)), harness_s=2 if client == "a" else 1)
                    for client in "abcd" for task in "12345678" for number in "123"}
        rng = random.Random(1)
        planted, equal = (bench_chance.skill(cells(rule), 200, rng) for rule in (lambda c, t: c == "a", lambda c, t: t < "5"))
        self.assertEqual((planted["clear_pairs"], planted["spread_by_chance"]), (3, 0))
        self.assertEqual((equal["clear_pairs"], equal["clear_by_chance"], equal["spread_by_chance"]), (0, 0, 1))
        self.assertEqual(bench_chance.cost(cells(lambda c, t: True), "harness_s", 200, rng), 0)
        self.assertEqual([round(row[2], 6) for row in bench_chance.times(cells(lambda c, t: True))], [1, 1, 1, 2])
        mixed = {key: (key[1], number) for number, key in enumerate(cells(lambda c, t: True))}
        dealt = bench_chance.deal(mixed, rng)
        self.assertEqual((sorted(dealt.values()), all(value[0] == key[1] for key, value in dealt.items())), (sorted(mixed.values()), True))
        self.assertNotEqual(dealt, mixed)

    def test_chance_reads_the_published_table_like_the_report(self):
        cells = bench_chance.load(RESULTS / "lb2/attempts.csv", "lb2")
        pairs = json.loads((RESULTS / "lb2-report.json").read_text())["pairwise"].values()
        self.assertEqual(bench_chance.skill(cells, 1, random.Random(1))["clear_pairs"], sum(pair["clear"] for pair in pairs))
        self.assertEqual(len(bench_chance.load(RESULTS / "lb2/attempts.csv", "lb2", ["S9"])), 324)

    def test_chance_tells_the_models_and_levels_of_one_client_apart(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench_export.main([tmp, str(RESULTS / "cdx-q4")])
            cells = bench_chance.load(Path(tmp, "attempts.csv"), "cdxq4")
        self.assertEqual((len(cells), {key[0] for key in cells}), (45, {"codex qwen4 low", "codex qwen4 high", "codex qwen4 xhigh"}))

    def test_committed_pilot_without_model_fields_still_reports(self):
        out = series.report(RESULTS / "lb-p1")
        self.assertEqual((out["problems"], out["attempts"], list(out["by_model"])), ([], 16, ["qwen4"]))

    def test_a_difference_is_clear_only_if_it_holds_over_tasks_and_rounds(self):
        def cells(wins):
            for harness in "ab":
                for task in "12345678":
                    for number in (1, 2, 3):
                        passed = harness == "a" and wins(task, number)
                        yield dict(harness=harness, scenario=task, model="qwen4", reasoning="low", round=number,
                                   status="failed", reasons=[], card=dict(records=[dict(independent_tests_passed=passed, run_exit_status=0)]))
        for wins, clear in ((lambda t, r: True, True), (lambda t, r: t in "12345", True),
                            (lambda t, r: t == "1", False), (lambda t, r: False, False)):
            self.assertEqual(series._pairwise(series._solved(cells(wins)), ["a", "b"])["a - b"]["clear"], clear)
        one_task = [c for c in cells(lambda t, r: r == 1) if c["scenario"] == "1"]
        self.assertEqual({k: v for k, v in series._pairwise(series._solved(one_task), ["a", "b"])["a - b"].items() if k != "difference"},
                         dict(cells=3, interval=None, clear=False))
        one_round = [c for c in cells(lambda t, r: True) if c["round"] == 1]
        self.assertFalse(series._pairwise(series._solved(one_round), ["a", "b"])["a - b"]["clear"])

    def test_models_and_levels_of_one_client_follow_the_same_rule(self):
        pairs = [["x", "low"], ["y", "low"], ["z", "low"], ["x", "high"], ["y", "high"]]
        solved = {(task, model, level, number): model == "y" and level == "high" for model, level in pairs for task in "12345678" for number in (1, 2, 3)}
        found = series._by_model(solved, pairs)
        self.assertEqual(len(found["levels"]), 10)
        self.assertEqual({name: pair["difference"] for name, pair in found["levels"].items() if pair["clear"]},
                         {"x-low - y-high": -1, "y-low - y-high": -1, "z-low - y-high": -1, "x-high - y-high": -1})
        self.assertEqual({name: (pair["cells"], pair["difference"], pair["clear"]) for name, pair in found["models"].items()},
                         {"x - y": (48, -0.5, True)})  # z does not have the same levels

    def test_with_ten_tasks_four_have_to_differ_whatever_their_order(self):
        for wins, clear in ((3, False), (4, True)):
            groups = [[1, 1, 1]] * wins + [[0, 0, 0]] * (10 - wins)
            self.assertEqual({series._interval(g)[0] > 0 for g in (groups, groups[::-1])}, {clear})
        low, high = series._interval([[1, 0], [0, 0, 1], [-1]])  # of 27 draws, one gives -1 and one 1/2: 3.7 % each
        self.assertEqual((low, high), (-1, 0.5))

    def test_attempts_with_another_setup_or_cache_rule_are_listed_and_not_averaged(self):
        planned = dict(series.SETUP, sampling=dict(qwen4=series.MODELS["qwen4"].sampling))
        for more, problem in ((dict(setup=planned), "another setup"), (dict(setup=LB2_SETUP), "another setup"),
                              (dict(cache_reset="task"), "another cache reset"), ({}, None)):
            cell = recorded_cell()
            if problem == "another cache reset":
                cell["reset"]["fresh"] = False
            cell["status"], cell["reasons"] = series.judge(cell)
            self.assertEqual(cell["status"], "passed")
            plan = dict(series="t", commit="c", harnesses=["hermes"], scenarios=["S1"], rounds=1, models=[["qwen4", "low"]], **more)
            with tempfile.TemporaryDirectory() as tmp:
                Path(tmp, "plan.json").write_text(json.dumps(plan))
                Path(tmp, cell["run_id"] + ".json").write_text(json.dumps(cell))
                out = series.report(Path(tmp))
            self.assertEqual(any(problem in p for p in out["problems"]) if problem else out["problems"], True if problem else [])
            self.assertEqual(bool(out["by_model"]["qwen4-low"]["totals"]), problem is None)

    def test_a_client_killed_before_its_first_call_hit_the_memory_limit(self):
        cell = dict(recorded_cell(), setup=own_setup("qwen4"))
        cell["host"].update(requests=[], matched=False, provider=None, error="RuntimeError: guest closed or invalid frame")
        cell["host"]["limits"].update(NEW_LIMITS)
        cell["memory"][0]["oom_kill"] = 1
        self.assertEqual(series.judge(cell), ("limit", ["memory limit"]))
        cell["memory"][0]["oom_kill"] = 0
        self.assertEqual(series.judge(cell)[0], "invalid")

    def test_lines_that_were_only_removed_count_as_changed(self):
        cell = recorded_cell()
        cell["facts"] = dict(cell["facts"] or {}, change=dict(files=1, tests=False, lines_added=0, lines_removed=15))
        self.assertEqual(series.measure(cell)["lines_changed"], 15)

    def test_edited_status_missing_rounds_and_mixed_images_are_reported(self):
        cell = recorded_cell()
        cell.update(status="failed", reasons=["tests failed"])
        other = copy.deepcopy(recorded_cell())
        other.update(run_id="t-r2-hermes-s1-qwen4-lowa", round=2, images={"x": 2})
        text = "; ".join(self.report([cell, other], rounds=3)["problems"])
        for expected in ("stored status differs", "another commit or image set", "missing: round 3"):
            self.assertIn(expected, text)


if __name__ == "__main__":
    unittest.main()
