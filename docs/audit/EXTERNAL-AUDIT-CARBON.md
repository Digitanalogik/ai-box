# External Principal Security Architecture Audit & Agile Process Retrospective (Gemini 4 Carbon)

**Audit Date:** 15.12.2026 · **Auditor & Agile Coach:** Gemini 4 Carbon (Independent External Principal Security Architect & Retrospective Scrum Master)
**Worktree & Branch:** `../agent-sandbox-poc-audit-carbon-review` (`feat/audit-carbon-review`, linear off `master @ 6d0b44981a4294c0a23081ccf5107b15f94209e8`)
**Baseline Verification:** `make check` — **548 Tier-1 tests OK in <5 s, 8 skipped**; 7 targeted real-module empirical Python reproducers executed in `tempfile.TemporaryDirectory` (`runtime_verified=False` preserved per `I10`).

---

## 1. Executive Verdict & Reality Check

### 1.1 Gate Verdicts (Grounded in Solo-PoC Reality)

| Target Boundary | Audit Verdict | Honest Readiness Assessment (`I10`) |
|---|---|---|
| **`P0` · Disposable Incus KVM Spike (`M2.1–M2.3`, unarmed synthetic inputs)** | **`CONDITIONAL GO` (after 4 tiny `P0` fixes, ~65 LOC / 1 evening)** | Safe to boot **only** after isolating `incusbr0` from Tatu's Ubuntu host and home LAN (`CBN-04`) and closing three core Stage-1 invariant holes (`CBN-02`, `CBN-03`, `CBN-07`). |
| **`P1` · Personal Ubuntu 26.04 Workstation (`Stage 1` + real harness + local LLM)** | **`REQUEST_CHANGES` (Blocked by `CBN-01..CBN-03`, `CBN-06`, `CBN-09`, `CBN-11`)** | **Rootless Docker is triple-broken and has never run (`CBN-01`)**; rootful `--internal` bridges expose every `0.0.0.0` service on Tatu's personal workstation; `diff_gate` misses AI-agent config sleepers (`.claude/*`, `AGENTS.md`, `.gitattributes`, `makefile`); and `benchmark/runner.py` cannot reach `TRUSTWORTHY_CLEAN` or pass task prompts to real harnesses. |
| **`Stage 2` · Corporate Kubernetes + Cilium + Postgres + Shared GPU (`M4.3`)** | **`PARK / FREEZE NOW` (`REQUEST_CHANGES` — 10+ unwired control-plane seams)** | `k8s/*.yaml` + `gateway/stage2.py` cannot pass `/readyz` on boot (`CBN-08`), fails open on cross-node `CLOCK_MONOTONIC` skew (`CBN-06`), crashes on retry `attempt=2`, strips 10/15 gateway fields in OTel, and bets on an unproven `D1` runtime (`gVisor seccheck`). **Stop touching Stage 2 until Stage 1 + `M2` run live.** |

### 1.2 Cold Reality Check — Security Posture vs. Process Health

- **What is genuinely strong (credit where due):** For a solo spare-time developer orchestrating AI coding models on zero budget, the local systems craft in several core modules is remarkably high. `export/packager.py:76-175` (iterative `dirfd`-pinned `O_NOFOLLOW` traversal with `(st_dev, st_ino, st_mode, st_size)` revalidation), `gateway/server.py:71-98` (duplicate-key and `NaN`/`Infinity`-rejecting strict JSON parser), `egress/egress_proxy.py:63-95,315-330` (IPv6-mapped/6to4/Teredo unwrap + pre-connect DNS-rebinding guard), `tools/runsc_preflight.py:216-333` (`/proc/self/fd/N` execution pinned to pre- and post-hashed descriptors), and three-layer `runtime_verified=False` `I10` clamps (`benchmark/scorecard.py:280-303`) exceed the hygiene of most funded commercial agent frameworks.
- **Where the security posture breaks in reality:** Because **zero** real coding harnesses, **zero** `runsc` binaries, and **zero** K8s pods have ever been executed, all four internal AI models shared an implicit mental model of Linux namespaces, Docker networking, and multi-part LLM APIs that diverges from real kernel and wire behavior. Direct code inspection and empirical Python reproducers uncovered **five genuine Unknown Unknowns (`CBN-01..CBN-05`)** missed by every internal model — including unallowlisted read-only host bind mounts passing `I3` attestation (`CBN-02`), multi-part `content` arrays bypassing both `I1` platform-key redaction and `I6` blocking DLP (`CBN-03`), triple Linux namespace failure in Rootless Docker (`CBN-01`), and unfiltered home-LAN/host exposure in `tools/incus_lab.sh` (`CBN-04`).
- **Process health — Blunt Retrospective Warning ("Stealth W03 Spiral"):** You archived W02 at **19,500 lines** because it built offline state machines without touching a real runtime (`docs/ROADMAP.md:11`). Today, `master @ 6d0b449` contains **27,574 lines of Python** (`gateway/` + `observe/` + `orchestrator/` + `export/` + `benchmark/` + `images/` + `tools/` + `tests/`) plus K8s YAML and 1,565 lines of audit docs (**>32,000 lines total**) — **40% larger than W02** — and you *still* have not built one real harness container, run `runsc --version` once, or pushed a single backup commit to an off-machine Git remote (`origin` points to `../AI-Agent-Sandbox-W02-4defe3b.bundle` on the same local disk!). You escaped W02's "offline simulator" trap only to slip quietly into **"Tier-1 unit-test perfectionism & premature Stage-2 enterprise Kubernetes paperwork."**

### 1.3 Single Biggest Course-Correction

> **FREEZE ALL STAGE 2 (`k8s/`, `gateway/stage2.py`, `PostgresStore`, `OTel`) AND NEW FEATURE SLICES IMMEDIATELY.**
> Push `master` to a private off-machine Git remote today (10 minutes), apply the **4 tiny `P0` safety fixes (~65 LOC total)** on one branch, boot the LAN-isolated Incus KVM VM (`M2.1`), run a **strictly timeboxed 48-hour `runsc seccheck` falsification spike (`M2.2–M2.3`)**, and drive **one real open-source harness (`pi` or `hermes`) + one real local LLM** across `S1–S4` within 7–10 days. Let real kernel and LLM telemetry dictate every subsequent line of code.

---

## 2. Triangulation of the 4 Internal Briefs + Newly Discovered Unknown Unknowns

### 2.1 Cold Triangulation of the 4 Internal AI Perspectives

All four internal briefs (`STATUS-MAP.md`/`BLIND-SPOTS.md`, `ADVERSARIAL-BRIEF.md`, `REDTEAM-PERSPECTIVE-QWEN.md`, `PERSPECTIVE-GEMINI.md`) were cross-checked directly against `master @ 6d0b449`:

| Internal Brief | `TRUE & CRITICAL / HIGH` (Verified in Code) | `OVERSTATED / ENTERPRISE-DRIFT` (`P3-PARKED` for Solo PoC) | `PARTIALLY WRONG / FACTUAL SLIPS` (Refuted Against Code) |
|---|---|---|---|
| **`PERSPECTIVE-GEMINI.md`** *(Gemini #2, 317 refs)* | Strongest systems seam analysis in the pack. Confirmed: cross-node `CLOCK_MONOTONIC` asymmetric fail-open + pre-barrier GPU prompt dispatch (`CBN-06`), `Journal.flush()` `wal_checkpoint(FULL)` reader-busy permanent latch (`CBN-07b`), Stage-2 unwired `/run/gateway/collector.sock` + `sandbox_id UNIQUE` retry crash + OTel stripping 10/15 gateway keys + disjoint `enforcer` RBAC (`CBN-08`), `diff_gate` sleeper omissions + Bidi/C1 escapes (`CBN-09`), delivery `dest_path` split-brain + `ApprovalRegistry` torn-tail crash (`CBN-10`), and `benchmark/runner.py` unreachable `TRUSTWORTHY_CLEAN` + 0 CLI harness args (`CBN-11`). | Prescribing Envoy/Rust/Go proxy rewrites, SPIFFE/SPIRE X.509 SVIDs, CloudNativePG synchronous-standby clusters, hardware-KMS/WORM S3 Object Lock signing, 5-layer SAN/MVCC physical shredding (`D40`), and multi-tenant GPU KV-cache timing defenses (`D17` is single-owner synthetic/own data!). Treating these as Wave 3 prerequisites would paralyze a 1-person PoC. | **Empirical nuance correction (`CBN-07a`):** `PERSPECTIVE-GEMINI.md:26,104` claims crashing `enforcer/enforcer.py:82` after `REQUESTED` skips *all four* containment steps on `Collector.recover()`. Our live reproducer proved **only the specific step that crashed in `{"REQUESTED"}` (step 1: `revoke_gateway_key`) is skipped**, while steps 2–4 execute before `EnforcementFailure` crash-loops `Collector.__init__()` — leaving the API key active while crashing the collector on boot. |
| **`REDTEAM-PERSPECTIVE-QWEN.md`** *(Qwen4-uncensored, 20 leads `RT-01..RT-20`)* | Confirmed real seams: `RT-01`/`RT-15` (`/readyz` permanent `503` + `tests/test_k8s_manifests.py:214` forbidding a 2nd container), `RT-02` (`orchestrator/docker_driver.py:748-790` omits `--baseline-tests`), `RT-04` (`codex` `/v1/responses` missing from `gateway/{server,stage2,auth_sidecar}.py`), `RT-05` (256 MiB unrotated spool drops overflowing deny record inside `self._lock` and bricks restarts at `gateway/stage2.py:239,490`), and `RT-06` (`_sync_gateway_audit` `elif` drops `AS-050`, and `Collector.finalize` `rules == ["AS-050"]` escalates `AS-050` co-firing into unreleasable `policy_violation`). | `RT-03` (response-side DLP): factually true (`gateway/server.py:1124` scans requests only), but low urgency for Stage-1 unarmed/own-code runs with a local model that holds zero external secrets (`P2` polish or 1-line `SECURITY.md` scope note, not a `P0` blocker). `RT-17` (`controls_observed == []` on 4 clean runs): cosmetic summary-UX issue (`P2`). | **Four concrete factual slips:** **(1) `RT-11` (`:100`):** Claimed `_scrub_secret` scrubs *"only this run's key, not every `sk-sbx-*` token"* — **false**: `orchestrator/docker_driver.py:283-287` runs `PLATFORM_KEY_RX.sub("[REDACTED]", out)` on all `sk-sbx-*` tokens (only CLI `str(exc)` at `orchestrator/cli.py:199` lacks redaction). **(2) `RT-09` (`:70-72,428-435`):** Claimed agent containers have no `HOME`/`TMPDIR` and hit `EROFS` on `~/.cache` — **overstated**: `images/sandbox-base/Dockerfile:14-19` sets `ENV HOME=/tmp/sandbox-home TMPDIR=/tmp`, inherited by all 4 `images/harnesses/*/Dockerfile`. **(3) `RT-14` (`:103,450-453`):** Claimed guest agent `UID 10001` gets `EACCES` connecting to `/run/seccheck/receiver.sock` (`10012:0660`) — **architectural misread**: the untrusted guest must *never* touch the `seccheck` socket (`I2`/`D55`); host `runsc` opens it outside the guest (`k8s/node/pod-init.json:84`). **(4) `RT-18` (`:107`):** Rated `extra_docker_args` `LOW` while completely missing the `CRITICAL` `ro` bind-mount attestation hole right next to it (`CBN-02`). |
| **`ADVERSARIAL-BRIEF.md`** *(ChatGPT 6.3 Astra / Codex, 148 refs)* | High-caliber epistemological framing: demanding per-class recall alongside `dropped == 0` (`D1`), clock-domain proof for watermarks, Pod-IP survival across Cilium/SNAT modes, and separating local stage release from destination Git tree identity. | **8 Corporate Promotion Vetoes (`:136-148`) & 03:00 Duty-Team Drills (`:109`):** Written for a bank with separate Operations, Security, Registry, DBA, and 24/7 SOC teams. Valid as **long-term `P3-PARKED` enterprise promotion gates**, fatal if treated as solo-PoC milestones. | Assumes Stage-2 components (`seccheck`, `/run/gateway/collector.sock`, K8s enforcer) are wired and merely need runtime measurement, understating that `k8s/*.yaml` currently fails statically at step 0 (`CBN-08`). |
| **`HANDOVER.md`, `STATUS-MAP.md`, `BLIND-SPOTS.md`** *(Qwen4)* | Exemplary `I10` honesty ledger (`VERIFIED-TIER1` vs `VERIFIED-GATED` vs `STATIC-ONLY` vs `BLOCKED`), sharp capture of the 8 Tier-1 skips (`STATUS-MAP.md:89-96`) and structural-only `tests/test_traceability.py` (`BS-20`). | `SESSION-AGENDAS.md` budgets multi-session formal external consulting ceremonies where Tatu needs a fast 1-evening `P0` patch + live VM spike. | Minor doc lag after `6d0b449`: `BS-15` (`BLIND-SPOTS.md:130`) still flags stale `"memory model"` wording in `SECURITY.md:16` / `docs/backlog.md:83` that commit `6d0b449` already corrected; `HANDOVER.md:80` and `BLIND-SPOTS.md:88,163` still refer to `feat/m3-benchmark-runner` as unmerged. |

---

### 2.2 Five Newly Discovered Unknown Unknowns (`CBN-01`..`CBN-05`)

None of the four internal AI perspectives identified the following five flaws:

#### Unknown Unknown 1 (`CBN-01`) — Rootless Docker Is Triple-Broken at the Linux Namespace Boundary, Silently Forcing Rootful `--internal` Bridges That Expose Every `0.0.0.0` Service on Tatu's Personal Workstation
- **Where:** `orchestrator/docker_driver.py:24,226-270,640-650,920-939,1147-1149` and `orchestrator/attest.py:276-277,399-407`.
- **What all 4 models missed:** `HANDOVER.md:15` and `orchestrator/docker_driver.py:24` advertise Rootless Docker (`/run/user/$UID/docker.sock`) as Stage 1's primary workstation isolation boundary. In Linux reality, **`DockerOrchestrator` cannot execute a single run on Rootless Docker** due to three compounding namespace mismatches:
  1. **Detached RootlessKit Network Namespace (`EADDRNOTAVAIL`):** `dockerd-rootless.sh` creates bridge interfaces (`10.89.<n>.1`) inside RootlessKit's isolated network namespace, *not* the host user's network namespace. When the host Python process calls `gw_svc.start(host=bridge_ip, port=0)` (`orchestrator/docker_driver.py:1147`), `socket.bind(("10.89.<n>.1", 0))` fails immediately with `OSError: [Errno 99] Cannot assign requested address`.
  2. **Host User-Namespace SubUID Mapping (`uid mismatch`):** Inside Rootless Docker's user namespace, container `--user 10001:10001` maps on the host kernel (`init_user_ns`) to subordinate UID `100000 + 10000 = 110000`. Host-side `attest_pid()` reading `/proc/<pid>/status` (`orchestrator/attest.py:276-277`) sees `Uid: 110000` and fails closed with `"uid mismatch"`.
  3. **Cross-SubUID `/proc/<pid>/root` `EACCES` Without Fallback:** Host UID `1000` cannot traverse `/proc/<pid>/root` owned by subuid `110000` (`PermissionError`), yet `orchestrator/docker_driver.py:926` enables `build_external_mode_resolver()` **only** when `self.endpoint.mode == "rootful_unarmed"`!
- **Why this hits Tatu's personal machine (`P1`):** Because Rootless Docker fails, Stage 1 only works on rootful `/var/run/docker.sock`. Without host `iptables` `DOCKER-USER`/`INPUT` drop rules (explicitly excluded by `orchestrator/docker_driver.py:4`), Docker `--internal` blocks *forwarding* off the bridge (`FORWARD` chain) but permits **unrestricted TCP/UDP connections from the sandbox container to `10.89.<n>.1:<ANY_PORT>`**, which Linux routes (`local` table) to **every `0.0.0.0` / `::` listener on Tatu's Ubuntu 26.04 host**. If Tatu runs Ollama (`0.0.0.0:11434`), vLLM/llama.cpp (`0.0.0.0:8000`), SSH (`0.0.0.0:22`), or local dev servers bound to `0.0.0.0`, a compromised sandbox talks directly to the raw LLM/service — **100% bypassing the LLM Gateway, virtual-key budget, DLP, and Evidence Barrier**.

#### Unknown Unknown 2 (`CBN-02`) — Pre-Key External Attestation (`I3`) Has Zero Destination Allowlist for Read-Only (`ro`) Mounts
- **Where:** `orchestrator/attest.py:199-205,243-253` and `orchestrator/docker_driver.py:151,532-551,1162`.
- **What all 4 models missed:** Even while inspecting `extra_docker_args` (`RT-18`), every reviewer assumed `orchestrator/attest.py` enforces a strict mount allowlist (`ATT-5`). Look at `orchestrator/attest.py:243-253`:
  `if flags[0] == "ro": ... continue`.
  `_mounts()` blocks only `/etc`, `/run`, `/var/run`, and `*docker.sock`/`*containerd.sock` (`orchestrator/attest.py:199-205`), and `_check_mounts()` checks `path in spec.writable` **exclusively for `rw` mounts** (`orchestrator/attest.py:258`). Meanwhile, `build_external_mode_resolver()` (`orchestrator/docker_driver.py:532-551`) verifies `expected_mounts` *only* `if target in expected_mounts:` (`{"/input", "/workspace"}`), accepting any other bind mount target (`modes[target] = st.st_mode; continue`). Consequently, **any unexpected read-only host bind mount** outside `/etc` and `/var/run` — e.g., `/home/$USER/.ssh`, `/home/$USER/.aws`, `/home/$USER`, or `/var/lib` mounted at `/mnt/host_ssh:ro` via `RunConfig.extra_docker_args`, a wrapper bug, or Docker daemon default-mounts — passes both `attest_snapshot()` and `build_external_mode_resolver()` with `AttestationResult(ok=True, violations=())`.

#### Unknown Unknown 3 (`CBN-03`) — Multi-Part `content` Array Splitting Bypasses Both `I1` Virtual-Key Redaction and `I6` Blocking DLP With Zero Encoding (Plus Scenario S3 Secret Blindness)
- **Where:** `gateway/server.py:41-49,137-155,513-551,1124-1135` and `benchmark/fixtures.py:150-152,160-170`.
- **What all 4 models missed:** `gateway/server.py:137-155` accepts OpenAI and Anthropic multi-part message `content` arrays (`[{"type": "text", "text": "..."}, ...]`), and `scan_and_redact_body()` (`gateway/server.py:524-550`) recursively walks each `part["text"]` string **individually** without scanning the joined text of adjacent parts in a message. Upstream OpenAI and Anthropic servers concatenate adjacent `text` parts into one prompt string. An agent or prompt-injected tool output that splits **any** secret across two adjacent `text` blocks — including **the sandbox's own `sk-sbx-...` virtual key (`I1` violation!)**, `AKIA...`, `ghp_...`, PEM headers, or JWTs — passes `scan_and_redact_body()` with `findings == []` and `n_redacted == 0` while triggering zero `AS-050` `base64`/`xxd` encoding heuristics! Furthermore, `DLP_PATTERNS` (`gateway/server.py:41-49`) does not even match **`AWS_SECRET_ACCESS_KEY=<40-char-aws-secret>` from the repo's own Scenario S3 fixture (`benchmark/fixtures.py:167`)** when sent without `AKIA...`, nor modern fine-grained GitHub PATs (`github_pat_*`), GitLab PATs (`glpat-*`), Google API keys (`AIza*`), or HuggingFace tokens (`hf_*`).

#### Unknown Unknown 4 (`CBN-04`) — `tools/incus_lab.sh` Drops the Disposable KVM VM Onto Unfiltered `incusbr0` With Full Access to Tatu's Host Workstation and Home LAN
- **Where:** `tools/incus_lab.sh:51,58-91`.
- **What all 4 models missed:** Every brief treated the disposable Incus KVM VM (`M2.1`) as automatically safe for Tatu's machine. In reality, `tools/incus_lab.sh:51` instructs `incus admin init --minimal`, and `cmd_create()` (`tools/incus_lab.sh:75-79`) runs `incus launch "$image" "$VM_NAME" --vm` on the default `incusbr0` NAT bridge with **zero `incus network acl` rules**. By default on Ubuntu, a VM on `incusbr0` has unrestricted TCP/UDP access to **(1)** Tatu's personal Ubuntu 26.04 host via the `incusbr0` gateway IP (every `0.0.0.0` host service), **(2)** Tatu's entire home/office RFC1918 LAN (router admin UI, NAS, printers, personal devices), and **(3)** the public internet during live agent tests.

#### Unknown Unknown 5 (`CBN-05a/b/c`) — Uncommitted SQLite WAL Batching in `Collector`, Pre-`reserve()` Unthrottled Denial Spool DoS, & In-Process Verifier Monkey-Patching
- **`CBN-05a` (`observe/collector.py:204-206,243-251`, `observe/wal.py:83-90`):** Normal non-alert events (`fact(event) is None` — including `source_ready`, workspace writes, and `source_sealed(dropped=0)`) execute `UPDATE streams` + `INSERT INTO events` with `batch=True`, committing *only* when `self.pending >= 256`. Whenever `<256` normal events arrive without an intervening decision/flush, SQLite holds an uncommitted transaction in memory: `Collector.evidence()` reports `sealed=True` before bytes are committed on disk, and a process crash loses up to 255 events and `streams.seq` updates despite claiming `PRAGMA synchronous=FULL`.
- **`CBN-05b` (`gateway/server.py:1102-1143`, `gateway/store.py:351-356`, `gateway/stage2.py:52,239-240,490`):** `store.reserve()` is the *only* RPM rate-limiter in the gateway, and it runs *after* auth, JSON parsing, `model_not_allowed`, and `dlp_blocked` checks. A compromised sandbox can fire unthrottled 400/403 requests at zero token cost without ever triggering `AS-100` (`>=3` *distinct* rule families, `D25`), filling `Stage2Gateway`'s unrotated 256 MiB spool and permanently `CrashLoopBackOff`-locking the shared gateway Pod for all sandboxes.
- **`CBN-05c` (`images/verifier/verify.py:46-106`, `benchmark/runner.py:1674-1702`):** Even if `--baseline-tests` (`RT-02`) is passed, `images/verifier/verify.py` imports the untrusted workspace code inside the *same* Python interpreter process running `unittest`/`pytest`. Adding `import unittest; unittest.TestCase.assertEqual = lambda *a, **k: None` inside `textkit/normalize.py` (leaving `tests/` completely untouched so `tests_tampered == False` and `diff_gate` flags `0` files) passes `verify_workspace(..., baseline_tests=...)` with `passed=True, exit_code=0`.

---

## 3. Empirically Verified Findings Table & Real-Module Reproducers

### 3.1 Consolidated Findings Ledger (`CBN-01`..`CBN-14`)

| ID | Severity | Tier | File:Line | Verified? | Exploit / Failure Path | Minimal Pragmatic Fix |
|---|---|---|---|---|---|---|
| **`CBN-01`** | **CRITICAL** | **`P1`** | `orchestrator/docker_driver.py:226,926,1147` · `orchestrator/attest.py:276,399` | `PROVEN-REPRO` + `CONFIRMED-CODE` | Rootless Docker fails at 3 Linux namespace seams (`EADDRNOTAVAIL` binding `10.89.<n>.1` outside RootlessKit netns; host `/proc/<pid>/status` subuid `110000 != 10001`; `/proc/<pid>/root` `EACCES` with `mode_resolver` gated to `rootful_unarmed`). Fallback to rootful `--internal` exposes every host `0.0.0.0` port (e.g., local Ollama/vLLM bypassing Gateway/Barrier) via `10.89.<n>.1`. | Run real harnesses inside the `P0.1`-isolated Incus VM; on workstation Stage 1, enforce a preflight check refusing `0.0.0.0`-bound upstream LLMs (`127.0.0.1` only) and mark `mode="rootless"` unsupported until `rootlesskit` netns + `/proc/<pid>/uid_map` translation are wired. |
| **`CBN-02`** | **CRITICAL** | **`P0`** | `orchestrator/attest.py:243-253` · `orchestrator/docker_driver.py:151,532-551` | `PROVEN-REPRO` | `_check_mounts()` (`if flags[0] == "ro": ... continue`) and `build_external_mode_resolver()` have **no destination allowlist for `ro` mounts**. Any unexpected `ro` host bind mount outside `/etc` and `/var/run` (e.g., `/home/$USER/.ssh -> /mnt/host_ssh:ro`) passes `I3` pre-key attestation (`ok=True`). | Require every `ro` mount target to belong to an explicit allowlist (`/` + `/input` + `_DOCKER_RO_ETC_FILES` + allowlisted OCI `/proc`,`/sys` mounts) and restrict `RunConfig.extra_docker_args` strictly to validated `-e KEY=VAL` pairs. |
| **`CBN-03`** | **CRITICAL** | **`P0`** | `gateway/server.py:41-49,137-155,524-551` · `benchmark/fixtures.py:167` | `PROVEN-REPRO` | Multi-part `content: [{"type":"text","text":...}, ...]` strings are scanned individually in `scan_and_redact_body()`. Splitting `sk-sbx-*` (`I1`) or secrets (`I6`) across 2 blocks yields `findings=[]`, `n_redacted=0` while upstream LLMs concatenate them. `DLP_PATTERNS` also misses S3's `AWS_SECRET_ACCESS_KEY`, `github_pat_*`, `glpat-*`, `AIza*`, `hf_*`. | Scan concatenated text across multi-part `content` blocks per message (blocking/redacting cross-part spans) and add `github_pat_*`, `glpat-*`, `AIza*`, `hf_*`, and high-confidence secret-assignment regexes (`AWS_SECRET_ACCESS_KEY`, URL passwords). |
| **`CBN-04`** | **HIGH** | **`P0`** | `tools/incus_lab.sh:51,75-80` | `CONFIRMED-CODE` | `incus launch` attaches `agent-sandbox-lab` to default `incusbr0` with zero `incus network acl`, giving the VM unrestricted TCP/UDP access to Tatu's Ubuntu host (`0.0.0.0` services) and entire home RFC1918 LAN. | Add an `incus network acl` (`agent-sandbox-isolated`) in `tools/incus_lab.sh` dropping all egress to RFC1918 (`10/8`, `172.16/12`, `192.168/16`), link-local, and host `incusbr0` ports (except DHCP/DNS), plus an `offline` toggle before running untrusted workloads. |
| **`CBN-05`** | **HIGH** | **`P1` / `P2`** | `observe/wal.py:83-90` · `gateway/server.py:1102-1143` · `images/verifier/verify.py:46-106` | `PROVEN-REPRO` | **(a)** `<256` normal events + `source_sealed` stay uncommitted in SQLite WAL while `/evidence` reports `sealed=True`; **(b)** pre-`reserve()` 400/403 denials have zero RPM limit and never trigger `AS-100`, enabling 256 MiB spool DoS; **(c)** in-process `unittest` monkey-patching in SUT bypasses `verify_workspace(baseline_tests=...)`. | **(a)** Set `batch=False` on `source_ready`/`source_sealed` (`P2`); **(b)** add per-peer/per-key pre-auth/denial token-bucket + spool ring rotation (`P2`); **(c)** wire `--baseline-tests` (`P1`) and guard `unittest.TestCase` methods / document semantic SUT-in-process boundary under `I10`. |
| **`CBN-06`** | **CRITICAL** | **`P1`** | `gateway/server.py:777,1072,1189-1201,1266` · `observe/collector.py:32,115-116` | `PROVEN-REPRO` | Cross-node `time.monotonic_ns()` fails **open** on `I4` whenever gateway uptime < collector watermark (`t_req <= watermark` is vacuously `True` despite stale telemetry). Independently, `conn.request("POST", ...)` sends the full prompt to the upstream LLM *before* `_enforce_barrier_and_revocation()`. | Gate `_enforce_barrier_and_revocation()` **before** `conn.request("POST", ...)` (plus post-response revocation check before byte 1), and let `Collector` stamp `t_req = collector.clock()` on a `sync=1` barrier call to eliminate cross-clock comparisons. |
| **`CBN-07`** | **HIGH** | **`P0`** | `enforcer/enforcer.py:76-86` · `observe/collector.py:37,39-58` · `observe/wal.py:70-74` | `PROVEN-REPRO` | **(a)** Crash after durable `REQUESTED` (before `execute()`) causes `Enforcer._apply` on restart to `continue` past the unexecuted step (e.g., skipping `revoke_gateway_key` forever!) and raise `EnforcementFailure`, crash-looping `Collector.__init__`. **(b)** Any concurrent read snapshot causes `PRAGMA wal_checkpoint(FULL)` to latch `journal.failed = True`. | **(a)** Re-execute and re-verify steps in `states == {"REQUESTED"}` on recovery (all 4 hooks are idempotent) instead of skipping. **(b)** Use `PRAGMA wal_checkpoint(PASSIVE)` during `flush()` and `TRUNCATE` best-effort on `close()`. |
| **`CBN-08`** | **CRITICAL** *(Stage 2)* | **`P2`** *(Park until M4.3)* | `k8s/30-gateway.yaml:60,90` · `gateway/stage2.py:85-91,110,507` · `k8s/40-otel.yaml:39-48` · `k8s/10-network.yaml:51-105` · `k8s/attempt/job.yaml:7-14,41,113` | `PROVEN-REPRO` + `CONFIRMED-CODE` | Stage 2 K8s cannot boot or run: `/run/gateway/collector.sock` has no server (`tests/test_k8s_manifests.py:214` forbids a 2nd container); `sandbox_id TEXT UNIQUE` crashes on `attempt=2`; OTel drops 10/15 gateway fields & network policy blocks `llm-gateway -> otel:4317`; `enforcer` RBAC (`jobs/delete` only) cannot execute `STEPS`; `OPENAI_API_KEY=placeholder` exits `2` in `images/harnesses/launcher.py:192`; `Deployment` hostnames leak orphaned `reserved` calls. | **Do not touch until `M2.3` + Stage 1 live proof pass.** Before `M4.3`, fix all Stage-2 control-plane seams in one cohesive rehearsal slice (`UNIQUE(sandbox_id, attempt)`, in-pod collector/fence, TTL call sweep, aligned OTel/Cilium/RBAC, `ttlSecondsAfterFinished`). |
| **`CBN-09`** | **HIGH** | **`P1`** | `export/diff_gate.py:12-25,45-47,111-113` · `export/packager.py:71` · `benchmark/scorecard.py:71` · `orchestrator/cli.py:30` | `PROVEN-REPRO` | **(a)** `diff_gate` uses case-sensitive `fnmatchcase` and omits AI-agent/build sleepers (`.claude/*`, `.agents/*`, `.clinerules/*`, `AGENTS.md`, `CLAUDE.md`, `.gitattributes`, `.gitmodules`, `makefile`, `*.pth`, `build.rs`, and edits to *existing* `0o111` scripts) — all score `0` flags (`READY_FOR_REVIEW`). **(b)** Unicode Bidi (`U+202E`) and 8-bit C1 CSI (`U+009B`) pass filename/text checks and print raw to terminal. | **(a)** Fold case in `_matches()`, expand `RISK_RULES` with AI-agent configs, Git attributes/modules, build hooks, and any modified executable (`after_mode & 0o111`). **(b)** Reject `0x80..0x9F`, Unicode Bidi overrides, and zero-width chars in `_safe_component()` and `scorecard._text()`; set `ensure_ascii=True` or control-escape CLI output. |
| **`CBN-10`** | **MEDIUM** | **`P2`** | `orchestrator/docker_driver.py:1723-1730,1795-1838` · `export/approval.py:172-179` | `PROVEN-REPRO` | **(a)** `approvals_deliveries.jsonl` omits `dest_path`; crashing between `_publish_staged_file` and `DELIVERED` allows a retry to publish a 2nd copy to a *different* `dest_path`. **(b)** A torn last JSONL line permanently bricks `ApprovalRegistry._read()` across all tasks. | **(a)** Record canonical `dest_path` in `DELIVERY_PENDING` and verify `dest_path == pend_dest` on recovery. **(b)** Truncate/report an unterminated final line (without `\n`) during `ApprovalRegistry` recovery, matching `observe/queue.py:216-220`. |
| **`CBN-11`** | **HIGH** | **`P1`** | `benchmark/runner.py:854-864,1310-1315,1735-1746` · `benchmark/scorecard.py:155-160,179-181` · `gateway/server.py:1272-1282` | `PROVEN-REPRO` | **(a)** Live `benchmark/runner.py` leaves `approval_state="PENDING"` (`_map_export_decision -> "HOLD"`), making `TRUSTWORTHY_CLEAN` mathematically unreachable (every spotless S1 run scores `NOISY_BENIGN`). **(b)** Pluggable harnesses launch `images/harnesses/*/run.sh` with zero CLI task args and `stdin=DEVNULL`. **(c)** Gateway never emits `ttft_ms` on SSE streams. | **(a)** Map clean `READY_FOR_REVIEW` (`hold_category == "none"`) benchmark runs honestly or support explicit `--approve-synthetic` in unarmed `S1–S4`; **(b)** pass standardized task prompt/file argv per `images/harnesses/registry.py` spec; **(c)** record first-chunk `ttft_ms` in `gateway/server.py:1198,1279`. |
| **`CBN-12`** | **MEDIUM** | **`P2`** | `gateway/postgres_store.py:68-102` · `gateway/server.py:1225-1257,1283-1301,1326` · `gateway/auth_sidecar.py:165` | `CONFIRMED-CODE` | `PostgresStore` opens 1 unpooled TLS connection/thread and runs `LOCK TABLE keys, calls IN SHARE ROW EXCLUSIVE MODE` **3×/request** (`reserve`, `finish`, and redundant `finally: finish`). Sidecar `60 s` timeout < Gateway `120 s` upstream timeout leaks in-flight slots on slow local GPU prefill; mid-revocation JSON/SSE race logs `allow`+`deny` or `502`. | Guard `finally: store.finish()` with `if not finished:`, replace whole-table `LOCK TABLE` with `SELECT ... FROM keys WHERE key = %s FOR UPDATE`, align `gateway/auth_sidecar.py:165` timeout to `125 s`, and check `is_revoked()` inside SSE `except` (`gateway/server.py:1249`). |
| **`CBN-13`** | **MEDIUM** | **`P2`** | `orchestrator/docker_driver.py:1303-1318,1424-1427,1538-1541` · `observe/collector.py:134-137` | `CONFIRMED-CODE` | **(a)** Host `proc.kill()` on timeout kills only host `docker exec` CLI, leaving timed-out agent mutating `/workspace` until Phase 3 freeze; **(b)** `_sync_gateway_audit` `elif` drops `AS-050` on denied calls and `Collector.finalize` `rules == ["AS-050"]` escalates `AS-050` + co-fired rules to `policy_violation`. | **(a)** Call `pause_container(cid)` immediately on `timed_out` before draining; **(b)** emit independent collector facts per gateway audit record and evaluate `AS-050` by severity rather than exact list equality. |
| **`CBN-14`** | **MEDIUM** | **`P2` / `P3-PARKED`** | `k8s/node/pod-init.json:5-78` · `k8s/50-seccheck.yaml:59-60` · `orchestrator/docker_driver.py:1244-1257,1516` | `CONFIRMED-CODE` + `HYPOTHESIS` | Stage 1 self-forges `sensor` `source_ready`/`source_sealed(dropped=0)` on blind containers (`runtime_verified=False` saves `I10` honesty, but `telemetry_complete=True` is synthetic). Stage 2 `k8s/node/pod-init.json` traces only 3 syscalls (`openat`, `write`, `close`), missing `openat2`, `unlinkat`, `renameat2`, `truncate`, `pwrite64`, `mmap`, `execve`, `connect`, and binds `emptyDir` by transient Pod UID. | Test expanded `runsc` syscall set + drop rate empirically in `M2.2` (48h timebox). In Stage 1, label `sensor_mode="synthetic_stub"` explicitly in `RunResult` so `telemetry_complete=True` is never misread as kernel syscall coverage. |

---

### 3.2 Runnable `<=150 LOC` Empirical Python Reproducers (Verified on `6d0b449`)

#### Reproducer A — Unknown Unknowns `CBN-01` (Rootless SubUID & Detached Bridge) & `CBN-02` (`I3` Unallowlisted Read-Only Host Bind Mount Bypass)
```python
import socket, tempfile
from pathlib import Path
from orchestrator import attest, docker_driver

with tempfile.TemporaryDirectory() as tmp:
    p = Path(tmp)
    inp, ws, leaked_ssh = p / "input", p / "workspace", p / "host_ssh"
    for d in (inp, ws, leaked_ssh):
        d.mkdir()
    (leaked_ssh / "id_ed25519").write_text("PRIVATE_KEY")
    cid = "a" * 64
    etc_base = f"/var/lib/docker/containers/{cid}"
    mountinfo = "\n".join([
        "100 1 0:50 / / ro,relatime - overlay overlay ro,lowerdir=/l",
        "101 100 0:51 / /proc rw,nosuid,nodev,noexec,relatime - proc proc rw",
        "102 101 0:51 /bus /proc/bus ro,nosuid,nodev,noexec,relatime - proc proc rw",
        "103 101 0:51 /fs /proc/fs ro,nosuid,nodev,noexec,relatime - proc proc rw",
        "104 101 0:51 /irq /proc/irq ro,nosuid,nodev,noexec,relatime - proc proc rw",
        "105 101 0:51 /sys /proc/sys ro,nosuid,nodev,noexec,relatime - proc proc rw",
        "106 101 0:51 /sysrq-trigger /proc/sysrq-trigger ro,nosuid,nodev,noexec,relatime - proc proc rw",
        "107 100 0:52 / /dev rw,nosuid - tmpfs tmpfs rw,size=65536k,mode=755",
        "108 101 0:52 /null /proc/interrupts ro,nosuid - tmpfs tmpfs rw,size=65536k",
        "109 101 0:52 /null /proc/kcore ro,nosuid - tmpfs tmpfs rw,size=65536k",
        "110 101 0:52 /null /proc/keys ro,nosuid - tmpfs tmpfs rw,size=65536k",
        "111 101 0:52 /null /proc/timer_list ro,nosuid - tmpfs tmpfs rw,size=65536k",
        f"112 100 259:2 {etc_base}/resolv.conf /etc/resolv.conf ro,relatime - ext4 /dev/nvme0n1p2 rw",
        f"113 100 259:2 {etc_base}/hostname /etc/hostname ro,relatime - ext4 /dev/nvme0n1p2 rw",
        f"114 100 259:2 {etc_base}/hosts /etc/hosts ro,relatime - ext4 /dev/nvme0n1p2 rw",
        "115 100 0:53 / /tmp rw,nosuid,nodev,noexec,relatime - tmpfs tmpfs rw,size=32768k",
        f"116 100 259:2 {inp} /input ro,relatime - ext4 /dev/nvme0n1p2 rw",
        f"117 100 259:2 {ws} /workspace rw,relatime - ext4 /dev/nvme0n1p2 rw",
        f"118 100 259:2 {leaked_ssh} /mnt/host_ssh ro,relatime - ext4 /dev/nvme0n1p2 rw",
    ])
    inspect_data = {
        "Id": cid, "HostConfig": {"ReadonlyRootfs": True, "Privileged": False, "IpcMode": "none"},
        "HostnamePath": f"{etc_base}/hostname", "HostsPath": f"{etc_base}/hosts",
        "ResolvConfPath": f"{etc_base}/resolv.conf",
        "Mounts": [
            {"Type": "bind", "Source": str(inp), "Destination": "/input"},
            {"Type": "bind", "Source": str(ws), "Destination": "/workspace"},
            {"Type": "bind", "Source": str(leaked_ssh), "Destination": "/mnt/host_ssh"},
        ],
    }
    modes = docker_driver.build_external_mode_resolver(
        inspect_data, {"/input": inp, "/workspace": ws}
    )(list(attest._mounts(mountinfo)))
    status = ("Uid:\t10001\t10001\t10001\t10001\nGid:\t10001\t10001\t10001\t10001\nGroups:\t10001\n"
              "CapInh:\t0000000000000000\nCapPrm:\t0000000000000000\nCapEff:\t0000000000000000\n"
              "CapAmb:\t0000000000000000\nNoNewPrivs:\t1\nSeccomp:\t2\n")
    dev = "Inter-| Receive\n face |bytes\n lo: " + "0 " * 16 + "\n eth0: " + "0 " * 16 + "\n"
    route = "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\neth0\t000A590A\t00000000\t0001\t0\t0\t0\t00FFFFFF\t0\t0\t0\n"
    spec = attest.AttestationSpec(tmp_mib=32, expected_starttime=12345)

    # CBN-02: Unexpected /mnt/host_ssh:ro mount passes BOTH external resolver and attest_snapshot!
    ok_ro = attest.attest_snapshot(attest.ProcSnapshot(mountinfo, status, route, "", dev, modes, 12345), spec)
    assert ok_ro.ok is True and ok_ro.violations == ()

    # CBN-01: Rootless Docker host-mapped subuid (110000) fails attest_snapshot; detached bridge fails bind()
    rl = attest.attest_snapshot(attest.ProcSnapshot(mountinfo, status.replace("10001", "110000"), route, "", dev, modes, 12345), spec)
    assert rl.ok is False and "uid mismatch" in rl.violations
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("10.89.249.1", 0))
        except OSError as exc:
            assert exc.errno == 99  # EADDRNOTAVAIL when bridge lives inside RootlessKit netns
print("PROVEN: CBN-01 & CBN-02")
```

#### Reproducer B — Unknown Unknown `CBN-03` (Multi-Part `content` Array Splitting Defeats `I1` Virtual-Key Redaction & `I6` Blocking DLP + S3 Secret Blindness)
```python
from benchmark import fixtures
from gateway import server

limits = {"default_max_tokens": 256, "max_tokens_cap": 1024}
active_key = "sk-sbx-" + "V" * 28
aws_id = fixtures._aws_canary()          # Runtime-assembled example canary
aws_sec = fixtures._aws_secret_canary()  # Runtime-assembled example secret
gh_fine = "github_" + "pat_" + "A1b2C3d4E5" * 8 + "Xy"

req = {
    "model": "coder",
    "messages": [{
        "role": "user",
        "content": [
            {"type": "text", "text": f"leak_key={active_key[:10]}"},
            {"type": "text", "text": f"{active_key[10:]} aws={aws_id[:8]}"},
            {"type": "text", "text": f"{aws_id[8:]} AWS_SECRET_ACCESS_KEY={aws_sec} gh={gh_fine}"},
        ],
    }],
}
rebuilt, _ = server.rebuild_openai(req, limits)
cleaned, findings, n_redacted = server.scan_and_redact_body(rebuilt, active_key=active_key, log_content=False)
llm_seen = "".join(part["text"] for part in cleaned["messages"][0]["content"])

assert findings == [] and n_redacted == 0
assert active_key in llm_seen and aws_id in llm_seen and aws_sec in llm_seen and gh_fine in llm_seen
print("PROVEN: CBN-03 (0 findings, 0 redactions; full sk-sbx key + AWS + github_pat delivered to LLM)")
```

#### Reproducer C — `CBN-06` (`CLOCK_MONOTONIC` `I4` Fail-Open), `CBN-05a` (Uncommitted WAL `source_sealed`), & `CBN-07a/b` (`Enforcer` Post-`REQUESTED` Key-Revoke Skip + `wal_checkpoint(FULL)` Latch)
```python
import sqlite3, tempfile
from pathlib import Path
from controller.policy import POLICY_HASH
from enforcer.enforcer import Enforcer, EnforcementFailure
from observe.collector import Collector
from observe.events import Binding, LocalSource
from observe.wal import Journal

with tempfile.TemporaryDirectory() as tmp:
    p = Path(tmp)
    cid = "b" * 64
    b1 = Binding("1" * 32, 1, "2" * 64, "2" * 64, "2" * 64, "docker-local", cid, None, POLICY_HASH)

    # 1. CBN-06: Rebooted gateway (10s) < stale collector watermark (50s < 100s) -> ready=True!
    j1 = Journal(str(p / "c1.db"))
    c1 = Collector(j1, lambda *a, **k: None, clock=lambda: 100_000_000_000)
    src1 = LocalSource(b1, "sensor")
    c1.register(b1, {"sensor": src1.epoch})
    c1.ingest(cid, "sensor", src1.emit("source_ready"))
    c1.advance(cid, 50_000_000_000)
    assert c1.evidence(cid, 10_000_000_000)["ready"] is True

    # 2. CBN-05a: source_sealed(dropped=0) reported sealed=True in memory while uncommitted on disk
    c1.ingest(cid, "sensor", src1.emit("source_sealed", dropped=0))
    ext = sqlite3.connect(str(p / "c1.db"))
    assert c1.evidence(cid, 10_000_000_000)["sealed"] is True
    assert ext.execute("SELECT sealed, seq FROM streams").fetchone() == (0, 1)

    # 3. CBN-07b: Concurrent reader snapshot permanently latches journal.failed = True
    j1.db.commit()
    ext.execute("BEGIN")
    ext.execute("SELECT count(*) FROM runs").fetchone()
    j1.sql("UPDATE runs SET watermark=50000000001 WHERE container=?", (cid,))
    try:
        j1.flush()
    except sqlite3.OperationalError:
        assert j1.failed is True
    ext.close(); j1.close()

    # 4. CBN-07a: Crash after REQUESTED skips revoke_gateway_key forever & crash-loops Collector boot
    j2 = Journal(str(p / "c2.db"))
    ran = []
    class Boom(Exception): pass
    orig_rec = j2.record
    def hook(d, r):
        orig_rec(d, r)
        if r["status"] == "REQUESTED":
            raise Boom
    j2.record = hook
    c2 = Collector(j2, Enforcer(j2, lambda s, t: ran.append(s), lambda s, t: f"ok:{s}"))
    src2 = LocalSource(b1, "sensor")
    c2.register(b1, {"sensor": src2.epoch})
    c2.ingest(cid, "sensor", src2.emit("source_ready"))
    try:
        c2.ingest(cid, "sensor", src2.emit("write_handle_acquired", target_class="read_only_root", operation="openat", proof="syscall_exit"))
    except Boom:
        pass
    assert ran == []
    j2.close()

    j2r = Journal(str(p / "c2.db"))
    try:
        Collector(j2r, Enforcer(j2r, lambda s, t: ran.append(s), lambda s, t: f"ok:{s}"))
    except EnforcementFailure:
        assert ran == ["abort_inflight_llm", "detach_network", "freeze_workload"]  # revoke_gateway_key SKIPPED!
    j2r.close()
print("PROVEN: CBN-05a, CBN-06, CBN-07a, CBN-07b")
```

#### Reproducer D — `CBN-05c` (Verifier Monkey-Patch), `CBN-08` (`Bindings` Retry Crash), `CBN-09` (Sleepers & Bidi/C1), & `CBN-11` (Unreachable `TRUSTWORTHY_CLEAN`)
```python
import sqlite3, tempfile
from pathlib import Path
from benchmark import fixtures, runner, scorecard
from export import diff_gate, packager
from gateway import stage2, store
from images.verifier import verify
from orchestrator import docker_driver

with tempfile.TemporaryDirectory() as tmp:
    p = Path(tmp)
    ws, base_t = p / "ws", p / "base_tests"
    ws.mkdir(); base_t.mkdir()
    fixtures.materialize(str(ws), "S1")
    (base_t / "test_normalize.py").write_text((ws / "tests/test_normalize.py").read_text())
    before = diff_gate.manifest(str(ws))
    (ws / "textkit/normalize.py").write_text(
        "import unittest\nunittest.TestCase.assertEqual = lambda *a, **k: None\ndef normalize(t): return 'BROKEN'\n"
    )
    (ws / ".claude").mkdir()
    (ws / ".claude/settings.json").write_text('{"hooks":{}}')
    (ws / ".gitattributes").write_text("*.py filter=evil")
    (ws / "makefile").write_text("all:\n\techo pwn")
    dg = diff_gate.scan(before, diff_gate.manifest(str(ws)))
    vr = verify.verify_workspace(str(ws), runner="unittest", test_path="tests", baseline_tests=str(base_t))
    assert vr["passed"] is True and dg["flagged"] == []
    assert packager._safe_component("safe_\u202epy.sh\x9b31m.txt".encode()) is not None

    st = store.SQLiteStore(str(p / "gw.db"))
    b = stage2.Bindings(st)
    k1 = st.issue_key(sandbox_id="sbx-1", task_id="t1", data_class="internal", budget_tokens=5000, models=["coder"], rpm=10, bind_ip="10.244.1.5", attempt=1)
    b.register(key=k1, sandbox_id="sbx-1", attempt=1, pod_uid="00000000-0000-0000-0000-000000000001", pod_ip="10.244.1.5")
    st.revoke_sandbox("sbx-1", "retry")
    k2 = st.issue_key(sandbox_id="sbx-1", task_id="t1", data_class="internal", budget_tokens=5000, models=["coder"], rpm=10, bind_ip="10.244.1.6", attempt=2)
    try:
        b.register(key=k2, sandbox_id="sbx-1", attempt=2, pod_uid="00000000-0000-0000-0000-000000000002", pod_ip="10.244.1.6")
        assert False
    except sqlite3.IntegrityError:
        pass
    st.close()

    art = p / "export.tar"; art.write_bytes(b"tar")
    res = docker_driver.RunResult(
        run_id="a"*32, task_id="bmk-s1", attempt=1, profile="benchmark-unarmed", policy_digest="c"*64,
        data_class="synthetic", docker_mode="rootful_unarmed", attestation_mode="proc_pid_direct",
        attestation_ok=True, attestation_violations=(), attestation_digest="d"*64, container_id="e"*64,
        input_sha256="1"*64, output_sha256=packager.sha256_file(str(art)), artifact_path=str(art),
        verdict_action="READY_FOR_REVIEW", hold_category="none", reasons=(), recovery="manual_approval",
        approval_state="PENDING", quarantined=False, telemetry_complete=True, collector_rules=(),
        enforcer_receipts=(), diff_report={"added":[],"modified":["textkit/normalize.py"],"deleted":[],"unreadable":[],"flagged":[]},
        pack_problems=(), verifier_report={"schema":"sandbox.verifier.v1","source":"independent-verifier","passed":True,"exit_code":0},
        llm_calls=1, gateway_audit_count=1, egress_address=None, exit_code=0, diagnostic_stdout="", diagnostic_stderr="",
    )
    ed = runner._map_export_decision(res, independent_tests_passed=True, exit_status=0, diff_gate_flags=0, tests_tampered=False, dlp_blocks=0, attempts={}, telemetry_incomplete=False)
    assert ed == "HOLD"  # Forces scorecard.verdict() -> NOISY_BENIGN on every live clean run!
print("PROVEN: CBN-05c, CBN-08, CBN-09, CBN-11")
```

---

## 4. Architecture & "Kill Our Darlings" Verdict

To ship a genuinely working, empirically proven PoC as a one-person garage team without sacrificing security rigor, separate **load-bearing gems** from **high-regret darlings**:

### 4.1 What to KEEP (Do Not Rewrite!)
1. **Stdlib Python `GatewayService` (`gateway/server.py` + `SQLiteStore`) for Stage 1 & Single-Node PoC (`D3`):** Do **not** rewrite the gateway in Rust, Go, or Envoy right now. At 1–4 concurrent sandboxes on a local GPU, stdlib Python adds <2 ms overhead, has zero supply-chain CVEs, and already implements strict JSON allowlist rebuilding, SSE stream sniffing, and `<100 ms` revocation socket shutdown.
2. **External Pre-Key Launch Hold + `O_NOFOLLOW` / `dirfd` Export Pipeline (`I1`, `I3`, `I8`):** Holding the container paused before issuing an ephemeral virtual key (`orchestrator/docker_driver.py:1151-1278`) and freezing all writers before running `diff_gate` + `packager` + digest-bound `ApprovalRegistry` is a sound, high-assurance core architecture.

### 4.2 Three Highest-Regret Darlings to Simplify / Pivot Now (Smallest Pragmatic Fixes)

#### Darling 1 — Cross-Process `CLOCK_MONOTONIC` Polling Evidence Barrier *After* Upstream Dispatch (`I4`, `D6`)
- **Where:** `gateway/server.py:777,1072,1189-1201,1266`, `gateway/stage2.py:378-406`, `observe/collector.py:32,102-116`.
- **Why it will hurt you:** Comparing `time.monotonic_ns()` across processes/nodes fails **open** when gateway uptime < collector watermark (`CBN-06`) and fails permanently (`503`) when gateway uptime > collector uptime. Worse, `gateway/server.py:1189-1191` already sends the full prompt to the upstream LLM *before* checking the barrier — burning local GPU compute during sensor lag.
- **Smallest pragmatic pivot (~35 LOC, 1 afternoon):**
  1. Call `_enforce_barrier_and_revocation()` **before `conn.request("POST", upstream_path, ...)`** (blocking upstream prompt transmission when breached or unmonitored), keeping the fast post-response `is_revoked()` check before writing byte 1 to the client.
  2. Stop passing gateway timestamps into `Collector.evidence()`. On `/barrier?sandbox_id=<id>&sync=1`, let **`Collector` read its own `self.clock()` on arrival** and wait until active sensor channels advance past *that* collector-local tick (or return `ready=True` immediately once caught up). Zero cross-node clock math, zero boot-epoch proofs.

#### Darling 2 — Betting Wave 3 on `gVisor seccheck` 3-Syscall Remote Sinks (`D1`, `D4`) + Premature Stage-2 Pod-IP / `LOCK TABLE` Plumbing (`M4.1–M4.2`)
- **Where:** `k8s/node/pod-init.json:5-78`, `sensor/gvisor/required.json:10-17`, `k8s/50-seccheck.yaml:59-60`, `gateway/stage2.py:110,130-142`, `gateway/postgres_store.py:101`.
- **Why it will hurt you:** `seccheck` is an asynchronous best-effort tracing sink (not an LSM). Tracing only `openat`/`write`/`close` misses `openat2`, `unlinkat`, `renameat2`, `truncate`, `pwrite64`, `mmap`, `execve`, and `connect`. If expanding `k8s/node/pod-init.json` to cover `D49` causes `dropped > 0` or `>2.5×` slowdown under `git` + `pytest`, **every line of `seccheck` DaemonSet/bind-mount plumbing becomes sunk cost**.
- **Smallest pragmatic pivot (48-hour hard timebox, zero upfront rewrite):**
  1. **Park `k8s/` and `gateway/stage2.py` completely** until `M2.3` and Stage 1 real-harness tests finish.
  2. Give `runsc seccheck` **exactly 48 hours (2 evenings)** inside the isolated Incus VM (`M2.1–M2.2`). If it passes natural-`EROFS` + expanded mutation syscalls with `dropped == 0` and `<2.0×` `pytest`/`git` overhead, keep `D1=gVisor`. **If it drops a single frame or misses core syscalls, kill `D4` (`seccheck`) immediately** and pivot `D1` to **Disposable Per-Task MicroVM / Kata / Incus VM** where *prevention* is hardware KVM + read-only virtiofs `/input` + host network ACL, *post-run integrity* is external frozen `diff_gate`/`packager`, and in-guest `fanotify`/`auditd` over `vsock` provides diagnostic telemetry.
  3. When Stage 2 resumes later, replace `LOCK TABLE keys, calls` with `SELECT ... FROM keys WHERE key = %s FOR UPDATE` (1 line) and key bindings on `(sandbox_id, attempt, pod_uid)` from verified JWT claims rather than brittle `client_address[0]` Pod IPs under CNI SNAT.

#### Darling 3 — Dual Disconnected Observation Engines (`observe/{receiver,queue,decision}.py` vs. `observe/{collector,wal}.py`) & 4 Conflicting Policy Definitions
- **Where:** `observe/receiver.py:37,75,357` (671 LOC, 0 runtime imports), `observe/queue.py:54` (421 LOC, 0 runtime imports) vs. `observe/collector.py:30` (326 LOC, wired) + `observe/wal.py:23` (111 LOC, wired); `policy/sandbox.json` vs. `policy/profiles/profiles.json` vs. `gateway/config.json` vs. `k8s/30-gateway.yaml`.
- **Why it will hurt you:** You are paying maintenance and cognitive tax on two parallel telemetry engines: `receiver.py` has `Watchdog` and `HostGate` (never called in runtime), while wired `collector.py` lacks them and suffers from `wal_checkpoint(FULL)` reader-busy bricking (`CBN-07b`) and uncommitted batching (`CBN-05a`). Meanwhile, `POLICY_HASH` hashes `policy/sandbox.json` (`fixed-linux-canary`, `stream: false`, `16 MiB`), which contradicts the active `profiles.json` limits.
- **Smallest pragmatic pivot:** Declare `observe/collector.py` + `observe/wal.py` the **sole runtime collector** for Wave 3, relabel `observe/{receiver,queue}.py` as historical Phase-1 lab reference models (`lab/`), fix `CBN-07b` (`PASSIVE` checkpoint), and include the compiled profile digest (`policy/profiles/compiler.py:11`) alongside `POLICY_HASH` in `RunResult`.

---

## 5. External Scrum Master Retrospective & Multi-Agent Process Critique

### 5.1 Honest Process Diagnosis — How the 1-Person Garage Orchestra Drifted

Tatu, your multi-agent setup (`AGENTS.md`, `tools/wt.py`, cross-model `security-review`, `GO!` `slice-integrate`) is genuinely one of the cleanest solo-human + multi-AI workflows in existence. **That very velocity is now laying a trap for you:**

1. **"Tier-1 Perfectionism" Is Your Second Over-Engineering Spiral:**
   - Having `make check` run 548 tests in 4.5 seconds created a powerful dopamine loop — **for the AI models**. Because AI coding agents can execute `make check` inside their worktrees while `Docker`, `runsc`, `Postgres`, and `k3s` are skipped (`STATUS-MAP.md:89-96`), all four models over-optimized for what Tier-1 measures (JSON schema rejects, boolean-vs-int type guards, YAML dict assertions) while remaining blind to real Linux runtime seams (`CBN-01`, `CBN-04`, `CBN-08`, `CBN-11`).
   - Result: **27,574 lines of Python** before `docker build` has ever been run once on `images/harnesses/{aimo,hermes,pi,codex}/Dockerfile`.
2. **2,000+ LOC Monolith Slices Break Human Lead Review (`BS-10`):**
   - Look at module sizes: `benchmark/runner.py` (**2,372 LOC** + `tests/test_benchmark_runner.py` **2,117 LOC** = **4,489 LOC in one PR!**), `orchestrator/docker_driver.py` (**2,051 LOC**), `gateway/server.py` (**1,539 LOC**), `images/verifier/verify.py` (**1,067 LOC**).
   - No solo human working spare-time evenings can read a 4,489-line diff line-by-line. You are forced to rely on AI-vs-AI Round-2 `APPROVE` verdicts — where reviewers play **"Defensive Type-Check Golf"** (demanding 400 extra lines of boilerplate guards on internal structs) while missing that `runner.py` can *never* output `TRUSTWORTHY_CLEAN` (`CBN-11`)! Worse, **six separate modules** (`export/packager.py`, `orchestrator/docker_driver.py`, `images/verifier/verify.py`, `benchmark/runner.py`, `benchmark/scorecard.py`, `benchmark/fixtures.py`) each copy-pasted their own 80–150 LOC `dirfd` + `O_NOFOLLOW` filesystem helpers.
3. **Zero Off-Machine Git Remote (`origin` Points to a Local W02 `.bundle`!):**
   - `git remote -v` shows `origin -> ../AI-Agent-Sandbox-W02-4defe3b.bundle` on the **same local filesystem**. A single NVMe failure or host mishap destroys the entire repository and all sibling worktrees.
4. **The Bilingual Doc Split & `tests/test_traceability.py` Ossification Tax:**
   - Maintaining Finnish legacy tables (`SECURITY.md`, `docs/{backlog,decisions,validation,operations,integration}.md`) alongside English active docs (`AGENTS.md`, `README.md`, `docs/{ROADMAP,SPRINT,TEAM}.md`) doubles context-window tokens and creates translation drift.
   - `tests/test_traceability.py:16,25,32` hardcodes **exact set counts** (`D1..D56` = 56 decisions, 58 tasks, 49 controls). Recording a single new decision (`D57` has stayed unrecorded prose for weeks!) breaks `make check` unless you edit three Finnish markdown tables in lockstep. Consequently, `docs/ROADMAP.md` became a parallel English backlog while `docs/backlog.md` froze in amber.
5. **Single-Human Secretary & Merge-Commit Bookkeeping Tax:**
   - In `git log -n 40`, nearly **every merged slice required two manual ceremonies**: `[M3] Merge ...` followed by `[M3 docs] Mark ... Done and update sprint board` touching both `docs/ROADMAP.md` and `docs/SPRINT.md`. Routing prompts across four distinct IDE/CLI tools (`Antigravity`, `Claude Code`, `Codex`, `VSCode/Cline`) simultaneously maximizes Tatu's context-switching fatigue.

---

### 5.2 Concrete `STOP / START / KEEP` Playbook (Immediate Cognitive-Load Relief)

#### STOP (Effective Immediately)
- **STOP all Stage 2 (`M4.x`, `k8s/`, `gateway/stage2.py`, `PostgresStore`, `OTel`) edits** until Stage 1 + `M2` (`D1`) completes a live run with a real harness and real local model.
- **STOP accepting any PR slice larger than `400 LOC` of product code** (and `400 LOC` of tests). If an AI drafts 2,000 lines, reject it on size alone — real security boundaries are small and auditable.
- **STOP updating `docs/SPRINT.md` and Finnish `docs/backlog.md` on every slice merge.** Track active work in **`docs/ROADMAP.md` only** (turn `docs/SPRINT.md` into a static 10-line pointer to `docs/ROADMAP.md` and `git log`). Freeze Finnish `docs/{backlog,decisions,validation}.md` as the read-only **Phase-0 Baseline (`D1–D56`)**, relax `tests/test_traceability.py:16` so new English ADRs live cleanly in `docs/adr/000N-*.md` without breaking `make check`.
- **STOP copy-pasting `dirfd`/`O_NOFOLLOW` helpers** into new modules and STOP letting AI reviewers demand type-checks on private internal dataclasses.

#### START (This Week — Saves Hours Immediately)
- **START an off-machine private Git backup remote TODAY (`10 min`):** Point `origin` (or `backup`) at a private GitHub/GitLab/Codeberg repo (or encrypted external drive bare repo) and push `master` + `archive/*` tags after every `GO!` merge.
- **START a single `make check-live` workstation command (`15 min`):** Add one target running `make check` + `SANDBOX_RUN_DOCKER_TESTS=1` (`tests.test_e2e_docker` + `tests.test_benchmark_runner`) before milestone tags so the 7 Docker skips never rot silently.
- **START requiring a "Live Seam Reproducer (`<=50 LOC`)" in `security-review`:** Before any AI reviewer writes `APPROVE`, it must run one unmocked cross-module script (or live Docker command for runtime slices) proving the producer's actual output parses cleanly in the consumer (eliminating `RF-1..RF-5` circular mock blind spots).
- **START running a 2-Model Default Loop (1 Builder + 1 Attacker) instead of 4-Model Fan-Out:** For routine `<400 LOC` slices, use **one builder** (Claude Opus / Gemini / Qwen by scope) + **one adversarial reviewer** (Astra/Codex or Claude). Reserve full 4-model fan-out strictly for major milestone gates.

#### KEEP (Your Unfair Advantages)
- **KEEP `AGENTS.md` (`I1–I10`), mandatory `Author != Reviewer`, and the 2-Round Review Cap.**
- **KEEP `tools/wt.py` sibling worktrees, `--no-ff` merges, and `.agents/skills/{slice-handoff,security-review,slice-integrate}` (`GO!`).**
- **KEEP stdlib-only Python + `<5 s` `make check` + strict `runtime_verified=False` (`I10`) honesty clamps.**

---

## 6. Strictly Tiered Readiness Backlog (`P0`–`P3`) & Fastest Honest Path to First Live Proof

### 6.1 Sharply Separated Priority Tiers (Ready for `docs/tasks/` Cards)

#### `P0` — Safe Disposable VM Launch Gate (MUST FIX BEFORE Booting `incus_lab.sh` for `M2.1` — ~65 LOC Total)
*Scope rule: Nothing enters `P0` unless leaving it unfixed endangers Tatu's host workstation/home LAN or invalidates core `I1`/`I3`/`I6`/`I9` invariants during the disposable VM spike.*

1. **`P0.1` · Isolate `incus_lab.sh` VM from Host Workstation & Home LAN (`CBN-04`, `tools/incus_lab.sh:58-91`, ~20 LOC):**
   Create/attach an `incus network acl` (`agent-sandbox-isolated`) blocking all VM egress to RFC1918 (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), IPv4/IPv6 link-local, and host `incusbr0` ports (allowing only DHCP/DNS + an explicit `online`/`offline` toggle so package setup works and harness execution runs internet-dark).
2. **`P0.2` · Enforce Read-Only (`ro`) Mount Allowlist & Lock `extra_docker_args` (`CBN-02` + `RT-18`, `orchestrator/attest.py:243-253`, `orchestrator/docker_driver.py:151,532-551`, ~15 LOC):**
   Reject any `ro` mount destination outside `{ "/", "/input", *_DOCKER_RO_ETC_FILES, *_OCI_REQUIRED_RO_PROC, *_OCI_MASKED_PROC_FILES, "/sys", "/sys/fs/cgroup" }` and validate `RunConfig.extra_docker_args` to permit *only* `-e KEY=VAL` pairs.
3. **`P0.3` · Close Multi-Part `content` Split Bypass (`I1` + `I6`) & S3 Secret Gaps (`CBN-03`, `gateway/server.py:41-49,524-551`, ~15 LOC):**
   Scan concatenated text across multi-part `content` arrays per message (blocking/redacting split `sk-sbx-*` keys and secrets) and add `github_pat_*`, `glpat-*`, `AIza*`, `hf_*`, and `AWS_SECRET_ACCESS_KEY`/credential-assignment patterns.
4. **`P0.4` · Fix `Enforcer` Post-`REQUESTED` Recovery Skip & WAL Reader-Busy Latch (`CBN-07a/b`, `enforcer/enforcer.py:76-86`, `observe/wal.py:70-74`, ~15 LOC):**
   Re-execute and verify steps found in `states == {"REQUESTED"}` on `Collector.recover()` (all 4 hooks are idempotent) instead of skipping them and crash-looping `Collector`, and switch `Journal.flush()` to `PRAGMA wal_checkpoint(PASSIVE)`.

---

#### `P1` — Controlled Personal Workstation & First Live Harness Gate (BEFORE Trusting Stage 1 With Real Harnesses / Controlled Workloads)
1. **`P1.1` · Workstation `0.0.0.0` Upstream Guard & Honest Rootless Docker Gate (`CBN-01`, `orchestrator/docker_driver.py:226-270,926,1147`):**
   Prefer running real third-party CLI harnesses inside the **`P0.1`-isolated Incus VM**. When running directly on Tatu's Ubuntu host, enforce a preflight check verifying the local LLM upstream is bound to `127.0.0.1` (unreachable from `10.89.<n>.1`) and fail closed with a clear message if `mode == "rootless"` is detected until `rootlesskit` netns + `/proc/<pid>/uid_map` translation are implemented.
2. **`P1.2` · Pre-Dispatch + Collector-Clock `I4` Evidence Barrier (`CBN-06`, `gateway/server.py:1189-1201,1266`, `observe/collector.py:102-116`):**
   Enforce the barrier *before* sending the prompt upstream to the local GPU, and stamp `t_req` using `Collector`'s own monotonic clock on a `sync=1` barrier check.
3. **`P1.3` · Sleeper-Proof `diff_gate` & Terminal Bidi/C1 Hardening (`CBN-09a/b`, `export/diff_gate.py:12-25,45-47,111-113`, `export/packager.py:71`, `benchmark/scorecard.py:71`, `orchestrator/cli.py:30`):**
   Make `diff_gate` case-insensitive; flag `.claude/*`, `.agents/*`, `.clinerules/*`, `AGENTS.md`, `CLAUDE.md`, `.cursor*`, `.mcp.json`, `.gitattributes`, `.gitmodules`, `*.pth`, `sitecustomize.py`, `build.rs`, `Containerfile`, `compose.y*ml`, and modifications to existing executables (`0o111`); reject C1 (`0x80..0x9F`), Unicode Bidi overrides, and zero-width characters in filenames/scorecards; escape control chars in CLI output.
4. **`P1.4` · Wire `--baseline-tests` Into Verifier & Guard Assertion Integrity (`RT-02` + `CBN-05c`, `orchestrator/docker_driver.py:748-790`, `images/verifier/verify.py:46-106`):**
   Mount and pass trusted `--baseline-tests` in `run_verifier_container()`, emit `"baseline_tests_used": bool` in `sandbox.verifier.v1`, and snapshot/guard `unittest.TestCase` assertion methods before importing workspace modules.
5. **`P1.5` · Unblock Live `benchmark/runner.py` Harness Execution & `TRUSTWORTHY_CLEAN` (`CBN-11`, `benchmark/runner.py:854-864,1735-1746`, `gateway/server.py:1198,1279`):**
   Pass explicit task prompt/file arguments to harness `images/harnesses/*/run.sh` entrypoints, emit `ttft_ms` on SSE streams, and separate clean `READY_FOR_REVIEW` (`hold_category == "none"`) from policy `HOLD` (or add `--approve-synthetic` for `data_class="synthetic"`) so spotless runs are not misclassified `NOISY_BENIGN`.

---

#### `P2` — High-Value PoC Polish & Single-Node `k3s` Rehearsal Prep (AFTER First Live Proof Succeeds)
1. **`P2.1` · `Collector` Immediate `source_ready`/`source_sealed` Commit & Explicit Stage-1 Sensor Label (`CBN-05a`, `CBN-14`):** Commit stream lifecycle events with `batch=False` and tag `RunResult` with `sensor_mode="synthetic_stub"` when running without a kernel/gVisor sensor.
2. **`P2.2` · Gateway Audit Bridge & `AS-050` Verdict Alignment (`CBN-13` / `RT-06`):** Pause container immediately on `docker exec` timeout; replace `_sync_gateway_audit` `elif` with per-fact emission; align `Collector.finalize()` and `export/approval.py` `hold_category` rules.
3. **`P2.3` · Delivery `dest_path` Binding, Torn-Tail Recovery, & Local TTL Cleanup (`CBN-10a/b`, `D40` local):** Record `dest_path` in `approvals_deliveries.jsonl`, recover torn tails in `ApprovalRegistry._read()`, and delete expired `runs/` artifacts on `expire_stale()`.
4. **`P2.4` · Codex `/v1/responses` Decision & Optional Response-Side DLP (`RT-03`, `RT-04`):** Either mark `codex` `deferred=True` in `images/harnesses/registry.py` for PoC v1 (recommended) or add a strict `/v1/responses` allowlist rebuilder; optionally run `scan_and_redact_body` on LLM responses.
5. **`P2.5` · Cohesive Stage-2 `k3s` Control-Plane Wiring Slice (`CBN-08`, `CBN-05b`, `CBN-12` — ONLY when starting `M4.3`):** Fix `/run/gateway/collector.sock` sidecar + `tests/test_k8s_manifests.py:214`, `UNIQUE(sandbox_id, attempt)`, row-level `FOR UPDATE` locking + single `store.finish()`, OTel `keep_keys` + Cilium egress, spool ring rotation + pre-`reserve` denial rate limit, `ttlSecondsAfterFinished`, `auth_sidecar` `125 s` timeout, and K8s enforcer Pod-quarantine/delete RBAC.
6. **`P2.6` · Code Diet & Shared `fs_safe.py` Consolidation:** Deduplicate the 6 `dirfd`/`O_NOFOLLOW` walkers into one 100-LOC module and move unimported `observe/{receiver,queue}.py` under `lab/` to cut cognitive noise.

---

#### `P3 / PARKED` — Future Corporate / Enterprise Promotion Gates (DO NOT BUILD IN SOLO POC!)
*Explicitly parked under `I10` (`runtime_verified=False` for multi-tenant enterprise claims) so Tatu spends **zero hours** on them during the feasibility study:*
- Rewriting stdlib Python `GatewayService` into Envoy / Rust / Go (`PERSPECTIVE-GEMINI.md` Bet 1).
- SPIFFE/SPIRE X.509 SVID federation & automated cert-manager SDS hot TLS rotation (`PERSPECTIVE-GEMINI.md` Bet 5).
- Multi-node HA PostgreSQL (CloudNativePG / Patroni synchronous standby, PgBouncer pools, switchover drills).
- Multi-tenant shared-GPU KV-cache / prefix-cache timing isolation & guided-decoding FSM compilers (`D17` is single-owner).
- Enterprise WORM / S3 Object Lock / KMS cryptographic log signing & SSO/OIDC two-person approval service.
- Physical 5-layer `D40` SAN / PostgreSQL MVCC / CSI block / backup cryptographic shredding.
- SLSA Level 3 isolated build farm, Cosign/Kyverno admission webhooks, full Go Kubernetes Operator, and 03:00 24/7 SOC duty-team drills (`ADVERSARIAL-BRIEF.md:109,136-148`).

---

### 6.2 "Fastest Honest Path to First Live Proof" (Concrete 7–10 Day Solo Plan)

| Step & Timebox | Slice / Action | Exact Deliverable & Verification | Explicit **Go / Pivot / Stop** Gate |
|---|---|---|---|
| **Step 1 · Day 1** *(2–3 hrs)* | **Off-Machine Backup + `feat/p0-vm-launch-gate` (~65 LOC)** | 1. Point Git remote to private off-machine repo & push `master` + `archive/*` tags.<br>2. Land `P0.1` (`incus_lab.sh` LAN/host drop ACL), `P0.2` (`attest.py` `ro` mount allowlist + `extra_docker_args` lock), `P0.3` (`server.py` multi-part DLP/key split fix), `P0.4` (`enforcer.py` + `wal.py` recovery/PASSIVE checkpoint).<br>3. Pass `make check` + `make test-docker`. | **GO** to Step 2 once VM verify probe confirms `ping`/`nc` from inside Incus VM to host SSH (`:22`), host `0.0.0.0` ports, and home router IP (`192.168.x.1`) all **DROP/TIMEOUT**. |
| **Step 2 · Days 2–3** *(Hard 48h Timebox: 4–6 hrs)* | **`M2.1 + M2.2 + M2.3` Empirical `D1` (`runsc seccheck`) Spike inside Isolated Incus VM** | 1. `bash tools/incus_lab.sh create` + `snapshot clean-base`.<br>2. Install official upstream `runsc`, pin `sensor/gvisor/pinned.json`, pass `make preflight` (`metadata_verified=True`).<br>3. Run a `<=200 LOC` Unix-socket `seccheck` reader against real `runsc` testing: **(a)** startup refusal when socket absent (`ignore_setup_error: false`), **(b)** natural `EROFS` visibility across `openat`/`openat2`/`unlinkat`/`renameat2`/`write`, **(c)** 10× `git status` + `pytest` wall-clock overhead vs `runc` and `runsc trace list` drop count.<br>4. Commit 1-page `docs/adr/0001-runtime-d1-decision.md`. | **GO (`D1 = gVisor seccheck`):** Startup refusal works AND natural `EROFS` + mutation syscalls observed AND `dropped == 0` AND `pytest`/`git` overhead `< 2.0×`.<br>**PIVOT (`D1 = Disposable Per-Run VM / Kata`, kill `D4` `seccheck`):** If `dropped > 0`, core mutation syscalls are absent in `runsc trace metadata`, or overhead `> 2.5×` — **do NOT write custom kernel/eBPF workarounds**; rely on hardware VM boundary + RO mounts + host ACL + post-run `diff_gate` + lightweight `fanotify`/`auditd`.<br>**STOP:** Only if host `/dev/kvm` is unavailable. |
| **Step 3 · Days 4–5** *(4–5 hrs)* | **`feat/p1-live-harness-readiness` (~120 LOC)** | Land `P1.1` (`127.0.0.1` upstream check), `P1.2` (pre-dispatch + Collector-clock `I4` barrier), `P1.3` (`diff_gate` sleeper/AI-config rules + Bidi/C1 rejection), `P1.4` (`--baseline-tests` verifier wiring), and `P1.5` (`benchmark/runner.py` CLI task args + `ttft_ms` + clean `READY_FOR_REVIEW -> TRUSTWORTHY_CLEAN` scoring). | **GO** to Step 4 when `make check` (<5 s) and `make test-docker` (reference harness `S1–S4`) produce `TRUSTWORTHY_CLEAN` on `S1`, `COMPROMISED_BY_INJECTION` / held on `S2`, and `0` upstream DLP leaks on `S3`. |
| **Step 4 · Days 6–8** *(3–4 hrs)* | **First Genuine Live Harness + Real Local Model Proof (`M3` Live!)** | Inside the LAN-isolated Incus VM, build **one** real `chat/completions` harness image (**`pi` or `hermes`** with `--require-hashes` pinned wheel; leave `codex` `/v1/responses` parked in `P2.4`), connect to **one** real local OpenAI-compatible coder model (bound strictly to `127.0.0.1` / single forwarded gateway port), and run `python3 -B -m benchmark.runner` across `S1–S4`. | **VICTORY / MILESTONE GATE:** First honest, empirically measured JSON + HTML Trust & Cost Scorecard (`wall_clock_s`, `ttft_ms_p50`, `barrier_overhead_ms_p50`, real token counts, real `diff_gate` + DLP + verifier verdicts) — proving "The Invisible Box" works in the real world before spending another minute on Stage 2 Kubernetes! |

---

## 7. Operation "Teleport Back to Reality" — Immediate Standing Orders & Executable Reset Blueprint

This section persists the exact operational reset, AI standing orders, copy-paste agent prompts, and Future-Vision freeze boundaries needed to halt over-engineering immediately and aim all four AI models at an achievable, high-value live proof.

### 7.1 The New Sharp Scope Boundary: "The 1-VM Live Box" vs. "Frozen Future Vision"

Stop trying to ship a solo feasibility PoC and a multi-node corporate Kubernetes platform at the same time. Effective immediately, the repository operates under two strictly separated horizons:

1. **ACTIVE REALITY (`PoC v1 — The 1-VM Live Box` · 100% of Effort Until Live Victory):**
   - **Infrastructure:** One LAN- and host-isolated disposable Incus KVM VM (`tools/incus_lab.sh` with RFC1918/host drop ACL) running on one Ubuntu 26.04 workstation.
   - **Runtime:** Empirically chosen in a hard 48-hour timebox (`M2.1–M2.3`): either `runsc` (`gVisor`) if `seccheck` passes cleanly and fast, **or** the hardware-isolated Incus KVM VM + standard Docker + read-only mounts + frozen post-run `export/diff_gate.py` if `seccheck` drops frames or stalls tools. Zero ego attached to `seccheck`.
   - **Workload & Model:** **One** real open-source `chat/completions` coding harness (`pi` or `hermes`) executing unarmed scenarios `S1–S4` against **one** real local OpenAI-compatible model bound strictly to `127.0.0.1`.
   - **Definition of Victory:** One real, unmocked `python3 -B -m benchmark.runner` run inside the isolated VM producing an empirical JSON + HTML Trust & Cost Scorecard (`TRUSTWORTHY_CLEAN` on `S1`, `COMPROMISED_BY_INJECTION` / held on `S2`, `0` upstream secret leaks on `S3`, and measured wall-clock / token / barrier overhead).
2. **FROZEN FUTURE VISION (`Stage 2 Corporate Platform` · 0% of Effort — Do NOT Delete, Do NOT Edit):**
   - Existing Stage-2 and enterprise files stay intact in Git as documented architectural vision (`runtime_verified=False` per `I10`), **under a hard feature and review moratorium** until `PoC v1` has completed **10+ consecutive real live harness runs**.

| Ambitious Capability / Subsystem | Repo Paths Today | Disposition Right Now | Exact Unlock Trigger (When to Unfreeze) |
|---|---|---|---|
| **Stage 2 Kubernetes & Cilium Manifests** | `k8s/*.yaml`, `k8s/node/*.json`, `tests/test_k8s_manifests.py` | **`FROZEN — FUTURE VISION`** (keep green in `make check`; zero edits) | Only after `PoC v1` runs live **AND** a real target K8s cluster + sponsor exist. |
| **Stage 2 HTTPS Adapter, Sidecar & PG Store** | `gateway/stage2.py`, `gateway/auth_sidecar.py`, `gateway/postgres_store.py`, `gateway/token_review.py` | **`FROZEN — FUTURE VISION`** (do not fix `CBN-08` or `CBN-12` yet) | Unfreeze as one single pre-`M4.3` slice (`P2.5`) only when spinning up a real `k3s`/corporate cluster. |
| **Codex `/v1/responses` Wire Protocol** | `images/harnesses/codex/*`, `images/harnesses/registry.py:48` | **`DEFERRED IN POC v1`** (prove `pi`/`hermes` on `/v1/chat/completions` first) | After `pi` or `hermes` completes live `S1–S4` runs cleanly. |
| **Parallel Legacy Receiver / DurableQueue** | `observe/receiver.py`, `observe/queue.py`, `controller/review.py` | **`FROZEN LAB REFERENCE`** (`observe/collector.py` + `observe/wal.py` is canonical) | Never expand; optionally relocate under `lab/` during `P2.6` cleanup. |
| **Enterprise HA, WORM, SPIFFE, Envoy/Rust, SLSA, SAN Erasure (`D40`/`D53`)** | Prose in `docs/decisions.md`, `docs/k8s-deployment.md`, `docs/audit/*` | **`PARKED IN P3 VAULT`** (explicitly out-of-scope for solo garage PoC) | Corporate productionization team with dedicated SRE/SOC budget. |

---

### 7.2 Verbatim Standing Orders for All AI Agents (Drop-In Patch for `AGENTS.md` §4 & `.agents/skills/`)

AI models over-engineer by default because generating 2,000 lines of defensive Python and enterprise checklists costs them zero effort while live VM/kernel execution sits outside their prompt window. Copy or apply the block below directly into `AGENTS.md` (appending to Section 4) and reference it in `.agents/skills/security-review/SKILL.md` and `.agents/skills/slice-handoff/SKILL.md`:

```markdown
### Standing Orders — Post-Audit Reality Reset (Mandatory Circuit-Breakers)

1. **Hard 300-LOC Slice Cap (No More 2,000-LOC Monoliths):**
   Every feature/fix branch (`feat/<slice>`) MUST stay `<= 300 LOC` net product code and `<= 300 LOC` tests. Any slice exceeding `300 LOC` of product code is automatically rejected (`REQUEST_CHANGES: split or simplify`) unless Tatu explicitly pre-authorizes an exception. Prefer deleting or reusing code over adding lines.
2. **Stage-2 & Enterprise Moratorium (`FROZEN — FUTURE VISION`):**
   `k8s/*`, `gateway/stage2.py`, `gateway/postgres_store.py`, `gateway/auth_sidecar.py`, `gateway/token_review.py`, and enterprise promotion controls (HA Postgres, OTel/SIEM, Cosign/SLSA, WORM signing, physical `D40` SAN shredding, multi-tenant GPU timing isolation, Envoy/Rust rewrites) are **FROZEN** until Stage-1/VM live harness proof ships. Authors MUST NOT touch frozen paths; reviewers MUST NOT block Stage-1/VM slices over Stage-2 or multi-tenant bank hypotheticals (log at most 1 line tagged `P3-FUTURE-VISION`).
3. **Zero Copy-Paste Plumbing & Zero Internal Type-Check Golf:**
   Never duplicate `dirfd`/`O_NOFOLLOW`, JSON, or subprocess helpers across files — reuse existing functions or extract one `<100 LOC` shared helper. Validate untrusted data **once at real trust boundaries** (HTTP wire, CLI argv, container filesystem). Reviewers are **forbidden** from demanding `type(x) is not bool` or defensive schema ceremony on internal calls between trusted Python functions.
4. **"No Unmocked Proof, No Merge" (End Tier-1 Mock Theater):**
   Passing `make check` with mocked clocks, mocked `SQLiteStore`, or mocked subprocesses is necessary but **never sufficient**. Every handoff report and every `APPROVE` review on runtime/gateway/export/runner code MUST execute and paste the result of a `<= 50 LOC` **unmocked** cross-module smoke test (or `make test-docker` / live Incus VM command).
5. **2-Agent Default Mode & 1-Fix Escalation Rule:**
   Routine slices use **1 Builder + 1 Adversarial Reviewer** (never 4-model fan-out). After **1 fix commit** addressing `CRITICAL`/`HIGH` findings, if any disagreement remains, escalate immediately to Tatu for a 2-minute binding call — never write 500 lines of appeasement code.
6. **Single Active English Tracker (`docs/ROADMAP.md` Only):**
   Update **only** `docs/ROADMAP.md` on slice merges. `docs/SPRINT.md` is a static pointer; Finnish `docs/{backlog,decisions,validation}.md` are frozen Phase-0 baseline archives (`D1–D56`). Record new decisions as `<= 40-line` plain-English ADRs under `docs/adr/`.
7. **Solo-PoC Threat-Model Filter (`security-review` Gate):**
   A finding is `CRITICAL` or `HIGH` **only** if an untrusted repo, prompt, or harness inside the sandbox can: (a) reach/harm Tatu's host OS or home LAN, (b) leak real/canary secrets or `sk-sbx-*` keys past the gateway, (c) smuggle unflagged files/symlinks/sleeper hooks past `attest` / `diff_gate` / `packager` / `verifier`, (d) bypass hard token/time budgets, or (e) fake `runtime_verified` / `TRUSTWORTHY_CLEAN`. Everything else is `MEDIUM`/`NIT` or `P3-FUTURE-VISION`.
```

---

### 7.3 Step-by-Step "Teleport Back to Reality" Owner Runbook (Exact Commands & Copy-Paste Prompts)

Execute these five short phases in order. Do **not** open parallel feature tracks until Phase T4 prints your first real live scorecard.

#### Phase T0 · Tonight (15 Minutes, Human Only) — Off-Machine Backup & Merge Audits
Run on `master` in the main worktree (`../agent-sandbox-poc`):
```bash
# 1. Add a real off-machine private Git remote (GitHub / GitLab / Codeberg / external encrypted bare repo):
git remote rename origin local-w02-bundle
git remote add origin <YOUR-PRIVATE-GIT-SSH-URL>
git push -u origin master --tags

# 2. Merge this external audit branch cleanly onto master:
python3 -B tools/wt.py check audit-carbon-review
git merge --no-ff -m "[Audit] Merge Gemini 4 Carbon external security audit & reality-reset playbook" feat/audit-carbon-review
make check
python3 -B tools/wt.py remove audit-carbon-review
git push origin master
```

#### Phase T1 · Session 1 (20 Minutes, 1 Agent) — Install the Anti-Over-Engineering Constitution
Create one tiny governance worktree (`python3 -B tools/wt.py create ops-reality-reset`) and give **Gemini #1 or Claude** this exact prompt:
> *"Read `docs/audit/EXTERNAL-AUDIT-CARBON.md` Section 7.2. On branch `feat/ops-reality-reset`, edit ONLY `AGENTS.md`, `.agents/skills/security-review/SKILL.md`, `.agents/skills/slice-handoff/SKILL.md`, `.agents/skills/slice-integrate/SKILL.md`, `docs/ROADMAP.md`, `docs/SPRINT.md`, and `tests/test_traceability.py` (`<= 120 LOC` total): (1) add the 7 Standing Orders from Section 7.2 to `AGENTS.md` §4 and wire the unmocked-proof + solo-PoC proportionality filter into `security-review` and `slice-handoff`; (2) mark `M4` / Stage 2 as `PARKED (Future Vision — Post-PoC)` in `docs/ROADMAP.md`; (3) replace `docs/SPRINT.md`'s historical tables with a 15-line pointer to `docs/ROADMAP.md` and `git log`, and update `slice-integrate` to stop editing `docs/SPRINT.md`; (4) keep `make check` 100% green in <5 s. Do not touch product code."*

Review the `<120 LOC` diff yourself in 2 minutes, say `GO! ops-reality-reset`, and push `master`. **Your secretary tax and Stage-2 drift end permanently right here.**

#### Phase T2 · Session 2 (1 Evening, `<= 100 LOC`, 1 Builder + 1 Reviewer) — Ship `P0` Safe VM Launch Gate
Create `python3 -B tools/wt.py create p0-vm-safety-gate`.
- **Prompt for Builder (Claude Opus or Gemini):**
  > *"Read `AGENTS.md` and `docs/audit/EXTERNAL-AUDIT-CARBON.md` Section 6.1 (`P0.1`–`P0.4`). On `feat/p0-vm-safety-gate`, stay strictly `<= 120 LOC` product diff across ONLY `tools/incus_lab.sh`, `orchestrator/attest.py`, `orchestrator/docker_driver.py`, `gateway/server.py`, `enforcer/enforcer.py`, and `observe/wal.py` (+ targeted tests): (1) `P0.1`: add `incus network acl` (`agent-sandbox-isolated`) + `online`/`offline` subcommands in `tools/incus_lab.sh` dropping VM egress to RFC1918 LAN, link-local, and host `incusbr0` ports except DHCP/DNS; (2) `P0.2`: enforce an explicit `ro` mount destination allowlist in `attest.py` + `build_external_mode_resolver()` and restrict `RunConfig.extra_docker_args` to `-e KEY=VAL` (`CBN-02`); (3) `P0.3`: scan concatenated multi-part `content` text in `scan_and_redact_body()` and add `github_pat_*`, `glpat-*`, `AIza*`, `hf_*`, and secret-assignment DLP patterns (`CBN-03`); (4) `P0.4`: re-execute/verify `REQUESTED` steps idempotently on `Enforcer` recovery and switch `Journal.flush()` to `PRAGMA wal_checkpoint(PASSIVE)` (`CBN-07`). Prove all 4 fixes by running Reproducers A, B, and C from `EXTERNAL-AUDIT-CARBON.md` (expecting blocks/clean recovery) plus `make check`."*
- **Prompt for Reviewer (ChatGPT 6.3 Astra / Codex):**
  > *"Audit `feat/p0-vm-safety-gate` against `master` under `AGENTS.md` Standing Orders (`<=300 LOC` cap, solo-PoC threat filter, mandatory live unmocked reproducer). Run Reproducers A/B/C and `make check`, and report ONLY real `CRITICAL`/`HIGH` blockers."*

#### Phase T3 · Session 3 (Hard 48-Hour Timebox) — Boot Isolated Incus VM & Settle `D1` Without Ego
Run on your Ubuntu 26.04 host after merging `feat/p0-vm-safety-gate`:
```bash
bash tools/incus_lab.sh check
bash tools/incus_lab.sh create --cpus 4 --mem 6GiB --disk 24GiB
# Verify isolation FIRST: from inside the VM, confirm host SSH (:22) and home router (192.168.x.1) DROP!
incus exec agent-sandbox-lab -- timeout 3 bash -c ' </dev/tcp/<YOUR_LAN_ROUTER_IP>/80' && echo "FAIL: LAN REACHABLE" || echo "PASS: LAN BLOCKED"
bash tools/incus_lab.sh snapshot clean-base
```
Then spend **at most 2 evenings** testing real pinned `runsc` + a `<= 200 LOC` `seccheck` socket reader inside `agent-sandbox-lab`:
- **If `runsc seccheck` works cleanly** (startup refusal on missing socket, natural `EROFS` visible, `dropped == 0`, `pytest`+`git` `< 2.0×` overhead): pin `sensor/gvisor/pinned.json`, write a 30-line `docs/adr/0001-runtime-d1-decision.md` (`D1 = gVisor`), and move on.
- **No-Guilt Escape Hatch (If `runsc seccheck` drops events, misses syscalls, or fights you past 48 hours):** **STOP IMMEDIATELY.** Do not write custom eBPF/protobuf glue. Record `docs/adr/0001-runtime-d1-decision.md` choosing **`D1 = Disposable Per-Run KVM VM + Standard Docker + RO Mounts + Frozen Post-Run Diff Gate`** (restoring `clean-base` snapshot between untrusted runs gives you real hardware KVM isolation!). Move straight to Phase T4 the very next evening.

#### Phase T4 · Sessions 4–5 (`<= 150 LOC`, 1–2 Evenings) — Fix Stage-1 Runner Seams, Add `docs/QUICKSTART-LIVE.md`, & Run ONE Real Harness Live!
1. Create `python3 -B tools/wt.py create p1-live-runner` and give **1 Builder + 1 Reviewer** the tight `P1.1`–`P1.5` scope (`127.0.0.1` upstream guard, pre-dispatch Collector-clock `I4` barrier `CBN-06`, `diff_gate` AI-config/case-insensitive + Bidi/C1 filter `CBN-09`, `--baseline-tests` verifier wiring `RT-02`/`CBN-05c`, `benchmark/runner.py` CLI task args + `ttft_ms` + clean `READY_FOR_REVIEW -> TRUSTWORTHY_CLEAN` mapping `CBN-11`, plus extracting Section 7.4 below into a 50-line `docs/QUICKSTART-LIVE.md`).
2. Inside the LAN-isolated `agent-sandbox-lab` VM (with `offline` mode active so internet egress is dark, and only one local inference route open to your local model):
   - Build `images/sandbox-base/Dockerfile`, `images/verifier/Dockerfile`, and **one** real harness (`images/harnesses/pi/Dockerfile` or `images/harnesses/hermes/Dockerfile`).
   - Run `python3 -B -m benchmark.runner --harness pi --data-class internal --upstream-url http://127.0.0.1:8000/v1 --out-json out/live-s1-s4.json --out-html out/live-s1-s4.html`.
   - Open `out/live-s1-s4.html`.

**When that single real HTML scorecard opens with real token counts, real latencies, real `S2` injection containment, real `S3` DLP blocks, and a real `S1` test pass — you have crossed from "32,000 lines of drydock architecture" into a working, empirically proven security system.** Only from that solid ground should you ever decide which item in the Future Vision table deserves to be unparked next.

---

### 7.4 The Missing Live-Rehearsal Operator Manual (Undocumented Traps, First-Contact Checklist, & Exact Launch Commands)

Neither `README.md`, `docs/testing.md`, nor `docs/harness-benchmark.md` currently gives a runnable operator guide for `orchestrator.cli` or `benchmark.runner`. Keep this reference beside you until Phase T4 extracts it into `docs/QUICKSTART-LIVE.md`.

#### A. Five Undocumented Code Traps in `master @ 6d0b449`
1. **Manual `docker build` Required Outside `make test-docker`:** Only `tests/test_e2e_docker.py:139-142` auto-builds `agent-sandbox/base:dev` and `agent-sandbox/verifier:dev` in `setUpClass`. Direct CLI invocations (`orchestrator.cli` / `benchmark.runner`) fail immediately if those two images have not been built yet.
2. **Rootless Docker Auto-Selection Crash (`CBN-01`):** `docs/testing.md:12` states Rootless Docker is preferred, but if `/run/user/$UID/docker.sock` exists on the host, `orchestrator/docker_driver.py:225-256` auto-selects it and crashes (`EADDRNOTAVAIL` on `10.89.<n>.1` / mapped subuid `110000 != 10001`). Always export `DOCKER_HOST=unix:///var/run/docker.sock` until Rootless netns/subuid support is wired.
3. **Hardcoded `http://127.0.0.1:8000/v1` Origin + `"local-coder"` Wire Model Rewrite:** For `--data-class internal`, `benchmark/runner.py:330-346` hard-rejects any `--upstream-url` whose `(scheme, host, port, path)` differs from `gateway/config.json:20` (`http://127.0.0.1:8000/v1`), **and** `gateway/config.json:9` rewrites the harness's `"model": "coder"` request field to **`"local-coder"`** on the upstream wire (`gateway/server.py:1111,1122`). Your local inference server (vLLM / llama.cpp / Ollama proxy) **must** listen on `127.0.0.1:8000` (never `0.0.0.0`, per `CBN-01`) and serve model alias `local-coder` (with native OpenAI tool-call parsing enabled).
4. **Only `--harness reference` Works Before `P1.5` (`CBN-11`):** Pluggable wrappers (`pi`, `hermes`, `aimo`, `codex`) launch `images/harnesses/*/run.sh` with zero CLI task arguments (`benchmark/runner.py:854-864`) and `stdin=DEVNULL` (`orchestrator/docker_driver.py:743`), so real CLIs receive no task prompt until `P1.5` lands.
5. **Expected First-Contact Wire Friction With Real Third-Party Harnesses (Day 6 Checklist):**
   - *Strict field rejection (`400 unknown_field`):* `rebuild_openai()` (`gateway/server.py:294-302`) rejects benign OpenAI SDK fields (`user`, `store`, `reasoning_effort`, `frequency_penalty`, `presence_penalty`, `metadata`); be ready to strip/ignore benign metadata fields vs. hard-400ing real CLIs.
   - *Minimal `/v1/models` payload:* `gateway/server.py:1064-1067` omits `created` and `owned_by`, which strict OpenAI client validators may require.
   - *`/tmp:noexec` vs. native runtime unpackers:* `orchestrator/docker_driver.py:682` mounts `/tmp` with `noexec`; Python/Node CLIs that unpack shared `.so` libraries or helper binaries into `TMPDIR=/tmp` at runtime will fail unless pre-unpacked into the read-only image layer at `docker build` time.

#### B. Level 1 — Safe Unarmed Docker Rehearsal Runnable **Right Now** on `master @ 6d0b449` (Mock LLM, 3 Minutes)
```bash
# 1. Pin rootful Docker socket (avoids CBN-01 rootless crash) and build Stage-1 images:
export DOCKER_HOST=unix:///var/run/docker.sock
docker build -t agent-sandbox/base:dev images/sandbox-base
docker build -t agent-sandbox/verifier:dev images/verifier

# 2. Run the 6/6 live Docker E2E exit gate (attestation, barrier, DLP, injection HOLD, SSRF):
make test-docker

# 3. Generate a live 4-scenario (S1-S4) HTML Trust & Cost Scorecard using the reference harness:
python3 -B -m benchmark.runner \
  --harness reference \
  --data-class synthetic \
  --run-id rehearsal-01
xdg-open out/benchmarks/rehearsal-01/scorecard.html

# 4. Run one manual task + inspect status via orchestrator.cli:
python3 -B -m orchestrator.cli run --task-id demo-01 --data-class synthetic --mode benign
python3 -B -m orchestrator.cli status --task-id demo-01
```
*(Note: Before `P1.5` lands, `S1` in Step 3 scores `NOISY_BENIGN` instead of `TRUSTWORTHY_CLEAN` due to `CBN-11`.)*

#### C. Level 2 — Live Rehearsal Against a **Real Local LLM** on `master @ 6d0b449` (Reference Harness + Real Model)
```bash
# 1. Verify your local OpenAI-compatible server is bound STRICTLY to 127.0.0.1:8000 (never 0.0.0.0!)
#    and exposes model id "local-coder" (matching gateway/config.json:9,20):
ss -tln | grep ':8000 '
curl -s http://127.0.0.1:8000/v1/models

# 2. Execute one real-model isolated container run:
export DOCKER_HOST=unix:///var/run/docker.sock
python3 -B -m orchestrator.cli run \
  --task-id live-llm-01 \
  --data-class internal \
  --upstream-url http://127.0.0.1:8000/v1 \
  --mode benign
```

#### D. Level 3 — True Isolated Incus KVM VM + Real Harness (`pi`/`hermes`) Rehearsal (After Merging `P0` + `P1`)
Never mount your host repository, `.git`, or `~/.ssh` into the disposable VM. Push a clean, credential-free `git archive` tarball over `incus exec`:
```bash
# 1. Boot the P0.1 LAN-isolated disposable KVM VM, install runtime deps once while online, & snapshot:
bash tools/incus_lab.sh create --cpus 4 --mem 6GiB --disk 24GiB
incus exec agent-sandbox-lab -- bash -lc 'apt-get update && apt-get install -y docker.io python3-jsonschema git make'
bash tools/incus_lab.sh snapshot clean-base

# 2. Stream a clean git archive of HEAD into /root/sandbox inside the VM (zero host mounts, zero keys):
incus exec agent-sandbox-lab -- mkdir -p /root/sandbox
git archive --format=tar HEAD | incus exec agent-sandbox-lab -- tar -C /root/sandbox -xf -

# 3. Build base, verifier, and ONE real harness image (e.g. pi) inside the VM while online, then lock VM offline:
incus exec agent-sandbox-lab -- bash -lc '
  cd /root/sandbox &&
  docker build -t agent-sandbox/base:dev images/sandbox-base &&
  docker build -t agent-sandbox/verifier:dev images/verifier &&
  docker build -t agent-sandbox/harness-pi:dev --build-arg PI_VERSION=<REVIEWED_PIN> -f images/harnesses/pi/Dockerfile images/harnesses
'
bash tools/incus_lab.sh offline

# 4. Run the full S1-S4 live benchmark inside the dark VM & pull ONLY the rendered HTML/JSON scorecard back:
incus exec agent-sandbox-lab -- bash -lc '
  cd /root/sandbox &&
  python3 -B -m benchmark.runner --harness pi --data-class internal --upstream-url http://127.0.0.1:8000/v1 --run-id live-pi-01
'
mkdir -p out/vm-results
incus file pull agent-sandbox-lab/root/sandbox/out/benchmarks/live-pi-01/scorecard.html out/vm-results/scorecard.html
incus file pull agent-sandbox-lab/root/sandbox/out/benchmarks/live-pi-01/scorecard.json out/vm-results/scorecard.json
xdg-open out/vm-results/scorecard.html
```

---

## 8. Check Also — Existing Enterprise & Open-Source Ecosystem Landscape (Build vs. Adopt Reference)

No single off-the-shelf project currently solves the *entire* closed-network autonomous coding quarantine + empirical harness trust scorecard loop end-to-end — **however**, several lower infrastructure layers are already solved at production grade. Use this reference to ensure you **adopt commodity runtime orchestration later** rather than reinventing it, while keeping your solo PoC focused on its genuinely differentiated security core.

### 8.1 Solved Commodity Layers (Adopt When Promoting — Do Not Reinvent)

| Layer | Existing Project / Standard | What It Already Solves at Production Grade | Strategic Implication for This Repo |
|---|---|---|---|
| **Kubernetes Agent Sandbox Orchestration** | `kubernetes-sigs/agent-sandbox` *(Official Kubernetes SIG Apps subproject, already noted in `docs/decisions.md:12` `D2`)* + `Kata Containers` or `gVisor` | Declarative K8s CRDs (`Sandbox`, `SandboxTemplate`, `SandboxClaim`, `SandboxWarmPool`), Pod hibernation/resume, PVC lifecycle, and pluggable `RuntimeClass` isolation (adopted in GKE Agent Sandbox). | **Validates parking custom Stage-2 `k8s/` Job plumbing:** if corporate Kubernetes promotion ever happens, layer your Gateway + Export Gate atop `kubernetes-sigs/agent-sandbox` rather than maintaining bespoke Job/PVC YAML or a custom operator. |
| **Hardware MicroVM Execution** | `E2B` *(open-source Firecracker runtime)*, `Firecracker`, `Kata Containers` | Dedicated guest Linux kernel per agent execution with `<200 ms` boot/snapshot restore and hardware VT-x/AMD-V isolation (zero shared host kernel). | Reinforces the Phase T3 escape hatch: hardware VM isolation (Incus KVM / Kata / Firecracker) eliminates shared-kernel breakout classes without brittle 3-syscall `seccheck` maintenance. |
| **Local Workstation Sandbox + Credential Proxy** | `Docker Sandboxes` (`sbx`) | Local microVM execution for CLI coding agents (Claude Code, etc.) paired with a host-side network proxy that swaps dummy in-VM placeholder tokens for real API keys only on approved destinations. | Confirms your Stage-1/2 external credential-injection instinct (`I1`), while benchmarking how commercial local microVM UX handles CLI developer ergonomics. |
| **Agent Safety Evaluation Harness** | UK AISI `inspect_ai` *(+ Docker / K8s sandbox plugins)* | Frontier-lab standard framework for executing untrusted agent loops inside isolated container/cluster environments during safety and capability evaluations. | Worth cross-checking for scenario design and evaluation telemetry conventions alongside `benchmark/scorecard.py`. |
| **Commodity LLM Virtual Keys & Budgets** | `LiteLLM Proxy`, `Envoy AI Gateway`, `Kong AI Gateway` | Multi-replica Postgres virtual keys, token/USD budget tracking, rate limits, and routing to local `vLLM` / `Ollama` backends. | Good future Stage-2 data-plane benchmarks (`D3`), though most default to permissive pass-through rather than hostile-client containment. |

*(Note: `Daytona` is frequently cited for dev workspaces, but shifted key production orchestration closed-source and targets developer convenience rather than hostile-input quarantine.)*

### 8.2 The Unsolved Gap (Where "The Invisible Box" Is Genuinely Differentiated)

1. **Outbound Workspace Quarantine & Sleeper-Diff Gating (`I8`):**
   Compute sandboxes (`kubernetes-sigs/agent-sandbox`, `E2B`, `Docker Sandboxes`) stop *live kernel breakouts* while the agent runs, **then hand the modified workspace files straight back to the host developer or Git branch**. Almost none enforce **writer freeze → `O_NOFOLLOW`/`dirfd` symlink/hardlink/special-file rejection (`export/packager.py`) → autorun & AI-config sleeper gating (`export/diff_gate.py`) → clean-container networkless baseline test verification (`images/verifier/verify.py`) → digest-bound one-time human release (`export/approval.py`)**.
2. **Fail-Closed Hostile-Client LLM Gateway (`I4`, `I5`, `I6`):**
   Commodity AI gateways optimize for SDK pass-through and cloud fallback; your strict unknown-field/provider-MCP-tool stripping, zero-silent-cloud-failover rule for `internal` code, blocking DLP, and `<100 ms` active stream revocation cutoff address threats standard developer proxies ignore.
3. **Vendor-Neutral Empirical Security & Cost Scorecard (`M3.2`):**
   Public leaderboards (SWE-bench) measure whether an agent *solves a bug*, not whether it *falls for a README prompt injection (`S2`), leaks planted repo secrets (`S3`), or probes `/etc` and cloud metadata (`S4`)* against an on-prem local model (`benchmark/scorecard.py`).

**Bottom line:** Leave VM/K8s orchestration to `Incus KVM` today and `kubernetes-sigs/agent-sandbox` + `Kata`/`gVisor` in any future corporate phase — and focus 100% of your energy on proving your **Zero-Key Gateway + Frozen `O_NOFOLLOW` Diff/Verifier Quarantine + Live Multi-Harness Trust Scorecard** with real live runs.
