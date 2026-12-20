# Live `D1` Empirical gVisor + `seccheck` Spike Report — 2026-12-16 (`M2.1`–`M2.3`)

- **Branch / Base Commit:** `feat/d1-final-test` (branched from `master @ 47ddd33`)
- **Decision Outcome:** **GO `gVisor (runsc release-20261207.4) + seccheck remote sink`** inside the LAN-isolated offline Incus KVM VM — see [ADR-0001](../adr/0001-runtime-d1-decision.md).
- **Environment:** Ubuntu host with Incus `6.0.5` KVM (`agent-sandbox-lab`, `images:ubuntu/24.04`, 4 vCPU, 6 GiB RAM, 24 GiB disk, `P0.1` ACLs `agent-sandbox-offline`/`online`) · Guest: Docker `29.1.3`, `runc 1.3.4`, Python `3.12.3`, `gcc 13.3.0`, upstream **`runsc release-20261207.4`** (OCI spec `1.2.1`, platform `systrap`).
- **Clean Snapshots Preserved on `agent-sandbox-lab`:**
  - `clean-base` — Ubuntu 24.04 + Docker + Python + git + make (`offline`)
  - `docker-ready` — + `agent-sandbox/{base,verifier}:dev` images built (`offline`)
  - `pre-runsc` — clean pre-gVisor checkpoint taken before `M2.1` (`offline`)
  - **`runsc-ready`** — clean post-install checkpoint (`runsc release-20261207.4` + `containerd-shim-runsc-v1` + `gvisor-bin/` + `gcc`/`libc6-dev`/`zstd` + Docker `runsc` runtime registered, **taken in `offline` mode BEFORE any test runs**)
- **Honest `I10` Scope:** Proves `M2.1`–`M2.3` (`D1` runtime & external `seccheck` sensor gate) live inside the offline KVM VM against unarmed `canary.c` and `git` + `pytest` workloads. Full-stack `runtime_verified` remained `False` here. *Update 2026-12-18:* P1, P2.1 and the [live round](live-round-2026-12-18.md) have since run Pi against real local models. `runtime_verified` is still `False` by design: the runner never sets it, and the verifier, sensor coverage and producer-side fence limits remain open.

---

## 1. `M2.1` — Pinned Upstream `runsc` Install & Live Preflight (`PASS`)

- **Archive downloaded (while briefly `online`):** `https://storage.googleapis.com/gvisor/releases/release/latest/x86_64/gvisor.tar.zstd` + `gvisor.tar.zstd.sha512` → `sha512sum -c gvisor.tar.zstd.sha512` → **`gvisor.tar.zstd: OK`**
- **Extracted regular binary:** `/usr/local/bin/runsc` (`-rwxr-xr-x`, `19,670,454` bytes) + `containerd-shim-runsc-v1` + `gvisor-bin/`
- **Pinned in [sensor/gvisor/pinned.json](../../sensor/gvisor/pinned.json):**
  - `version`: `"release-20261207.4"`
  - `runsc_sha256`: `"22d81b723a1be7c99c40fb0a569f981f85159d6d4e57d1d41bca8e5206d9a8c4"`
  - `release_ref`: `"https://github.com/google/gvisor/releases/tag/release-20261207.4"`
- **Live preflight command (run in `offline` mode):**
  ```bash
  python3 -B -m tools.runsc_preflight --runsc /usr/local/bin/runsc --expected-sha256 22d81b723a1be7c99c40fb0a569f981f85159d6d4e57d1d41bca8e5206d9a8c4
  ```
- **Verified output (`2026-12-16T08:18:59Z`):**
  - `"status": "metadata_verified"`, `"metadata_verified": true`, `"runtime_verified": false`
  - `"observed_version": "release-20261207.4"`, `"spec_version": "1.2.1"`
  - `"missing": {}` (0 missing points/fields), `"reasons": []`
  - `"metadata_sha256": "b40a3100f8a70fecb4d75a29c0803303c8f8e6a5779bfc19b74e6ce138a658a0"`
  - `"profile_sha256": "6596aaf984352d560093acc81b882b8a1eccabec0fa30f044abf9ad2e7fbab0e"`

---

## 2. `M2.2` — Live `seccheck` Remote-Sink Receiver & `canary.c` (`PASS`)

Executed inside offline `agent-sandbox-lab` via `python3 -B tools/m2_d1_spike.py m22` using [seccheck_receiver.py](../../sensor/gvisor/seccheck_receiver.py) (`SOCK_SEQPACKET` + protobuf `Handshake v1` + [wire.py](../../lab/vm0/wire.py) decoder) and static [canary.c](../../lab/vm0/canary.c) (deterministic `read(0)` EOF sync replacing brittle `nanosleep(3)`):

| Test Case | Exit Code | `pause/list/resume` | Frames (Decoded / Errors) | Header `dropped` | `runsc trace list` | Classification / Gate |
|---|---|---|---|---|---|---|
| **`outage_refusal`** (`ignore_setup_error: false`, no socket) | **`128`** | N/A (boot refused) | N/A | N/A | N/A | **PASS** — `cannot init config: connect(.../seccheck.sock): no such file or directory` |
| **`idle` canary** (`O_RDONLY` × 2 on `/ro/canary`) | **`0`** | `[0, 0, 0]` | **`9` / `0` errors** (`CONTAINER_START:1`, `OPEN:4`, `CLOSE:4`) | **`0`** | `SESSIONS (1) / "Default" / Sink: "remote", dropped: 0` | **PASS** — `IDLE_PATTERN_ONLY` |
| **`erofs` canary** (`O_RDONLY`, `O_WRONLY` on `0666` file in `ro` bind mount, `O_RDONLY`) | **`30` (`EROFS`)** | `[0, 0, 0]` | **`11` / `0` errors** (`CONTAINER_START:1`, `OPEN:6`, `CLOSE:4`) | **`0`** | `SESSIONS (1) / "Default" / Sink: "remote", dropped: 0` | **PASS** — `EROFS_OBSERVED` (`pathname="/ro/canary"`, `flags=1`, `errorno=30`, `result=0`) |

**Key empirical proof & case coverage:** [lab/vm0/wire.py](../../lab/vm0/wire.py) and [lab/vm0/evidence.py](../../lab/vm0/evidence.py) decoded real upstream gVisor `release-20261207.4` wire frames with **zero decode errors**, confirmed `result: 0, errorno: 30` on gVisor's VFS `EROFS` path, and verified deterministic `pause` → `trace list` → `resume` with `0` observed drops.
- **Exercised vs. unmeasured M2.2 cases:** `canary.c` is intentionally **silent** (writes nothing to stdout/stderr, proving external `seccheck` observation independent of agent output per `I2`). M2.2 exercised `outage_refusal`, `idle`, and silent `erofs`; a separate stdout-printing ("visible") `EROFS` variant and `truncate`/`ftruncate` denial probes were not separately run.

---

## 3. `M2.3` — Realistic `git` + `pytest` Workload Overhead & Drop Benchmark (`PASS`)

Executed inside offline `agent-sandbox-lab` via `python3 -B tools/m2_d1_spike.py m23` using the real `agent-sandbox/base:dev` image rootfs (non-root UID `10001:10001`, RO rootfs, writable `/workspace` & `/tmp` tmpfs, zero capabilities, `noNewPrivileges`, `--network=none`). Each iteration ran `git init`, `git config`, file creation, 2× `git add`/`git commit`, `git status`, `git log`, and `python3 -B -m pytest -q` (24 parametrized tests).

### Docker `--runtime=runsc` Compatibility Smoke Check
- Command: `docker run --rm --runtime=runsc --network=none --entrypoint /bin/sh agent-sandbox/base:dev -c "git --version && pytest --version && python3 -c 'print(42)'"`
- Result: **`ok: true` (`rc=0`)** — `git version 2.39.5`, `pytest 8.3.5`, `42`.

### OCI Runtime & `seccheck` Benchmark Results (5 Repeats + Dedicated `trace list` Audit)

| Runtime Mode | p50 (ms) | p95 (ms) | Samples (ms) | Ratio vs `runc` (p50 / p95) | Frames / Run | Decode Errors | Max Dropped |
|---|---|---|---|---|---|---|---|
| **`runc` (baseline)** | **291.7** | **301.9** | `288.9, 284.3, 301.9, 301.0, 291.7` | `1.00× / 1.00×` | — | — | — |
| **`runsc` plain (`systrap`)** | **486.2** | **511.1** | `511.1, 486.2, 499.3, 464.9, 476.4` | **`1.67×`** / `1.69×` | — | — | — |
| **`runsc + seccheck`** (full Python protobuf decode) | **510.4** | **520.3** | `520.3, 518.1, 510.4, 509.6, 505.0` | **`1.75×` / `1.72×`** | **`3,759`** (exact in all 5 runs) | **`0`** | **`0`** |
| **Dedicated `trace list` audit run** | — | — | paused before exit (`[0, 0, 0]`) | — | **`3,783`** | **`0`** | **`0`** (`Sink: "remote", dropped: 0`) |

- **Frame breakdown per benchmark iteration (exact across all 5 runs):** `CONTAINER_START: 1`, `SYSCALL_OPEN: 1834`, `SYSCALL_CLOSE: 1434`, `SYSCALL_RAW: 296`, `SYSCALL_WRITE: 194` (`3,759` frames in ~510 ms ≈ **7,360 frames/s** decoded in pure Python!).
- **Drop-observation scopes (22,578 total frames, `0` observed drops, `0` truncated, `0` decode errors):**
  - *Five timed `runsc + seccheck` runs (`5 × 3,759 = 18,795` frames):* observed **`0` wire-header drops** (`max_header_dropped: 0`, `dropped_decreases: 0`); `runsc trace list` is not invoked during timed runs so pause overhead does not distort wall-clock latency.
  - *Dedicated 6th paused audit run (`3,783` frames):* observed **`0` wire-header drops** AND **`0` sink drops** in `runsc trace list` (`Sink: "remote", dropped: 0`, `pause/list/resume = [0, 0, 0]`).
- **Statistical & methodology limits (`I10`):** Preliminary `D1` comparison with `n = 5` samples per mode in fixed execution order (`runc` → `runsc` plain → `runsc + seccheck`); reported `p95` is the maximum of the 5 samples (`idx = round(0.95 * (n - 1)) = 4`), and fixed ordering may warm page cache slightly for later modes.
- **Incremental cost of `seccheck` over plain `runsc`:** **`+24.2 ms` (`+5.0%`)**.
- **Verdict against `D1` gate (`0` observed drops and `< 2–3×`):** **CLEAR GO (`1.75×` p50, `0` observed drops, `0` errors).**

---

## 4. Operational Lessons Learned Live (Baked Into Updated Runbooks)

Every friction point encountered during this live session is documented here and fixed in [testing.md](../testing.md) and [QUICKSTART-LIVE.md](../fi/QUICKSTART-LIVE.md) so future operators never repeat them:

1. **Stopped VM startup:** `tools/incus_lab.sh` does not auto-start a `STOPPED` VM; run `incus start agent-sandbox-lab` first (and after a host reboot, re-apply the two `DOCKER-USER` `iptables` rules if Docker is installed on the host so `online` egress can traverse `incusbr0`).
2. **gVisor upstream packaging change (404 on old standalone URLs):** Upstream `storage.googleapis.com/gvisor/releases/release/latest/<arch>/runsc` now returns **HTTP 404**. gVisor distributes a single zstd archive instead: **`gvisor.tar.zstd` + `gvisor.tar.zstd.sha512`**, extracted directly into `/usr/local/bin` (`tar --zstd -xf gvisor.tar.zstd -C /usr/local/bin`), which unpacks `runsc`, `containerd-shim-runsc-v1`, and the required sibling `gvisor-bin/` directory.
3. **`/usr/local/bin/runsc install` info log:** Prints `Runtime runsc not found: adding` followed by `Successfully updated config.` — this is normal first-time registration in `/etc/docker/daemon.json` (`runc` remains the default runtime; verify with `docker info --format "{{json .Runtimes}}"`).
4. **Take `runsc-ready` snapshot BEFORE any test runs:** Register `runsc` with Docker, re-lock `offline`, and immediately run `bash tools/incus_lab.sh snapshot runsc-ready`. Always restore `runsc-ready` after experiments so the VM stays spotless.
5. **Avoid `\` line-continuations and >75-char commands in terminal copy-paste:** Terminal wrapping or trailing spaces after `\` split multi-line commands in bash. Use short (`<= 75` char) single-line commands (`VM=agent-sandbox-lab`, `incus exec --cwd /root/sandbox $VM -- ...`) and self-contained Python CLI scripts.
6. **`runsc --network=none` persistent `--root` (`null-netns` `EBUSY`):** gVisor bind-mounts `<root>/null-netns` inside its `--root` state directory; calling `rmtree` on a per-container temp `--root` fails with `OSError: [Errno 16] Device or resource busy: 'null-netns'`. Always use a shared persistent `--root` (e.g., `/tmp/m2-runsc-state`) and clean up individual containers with `runsc --root <state> delete --force <cid>`.
7. **gVisor `openat` VFS error payload:** On `EROFS`, gVisor emits `exit.result = 0` and `exit.errorno = 30` (NOT `result = -1`), and `fd_path = null` when `fd = -100` (`AT_FDCWD`) while `pathname` holds the full path (`/ro/canary`).
8. **Exact `runsc trace list` format:** Outputs `SESSIONS (1)\n"Default"\n\tSink: "remote", dropped: 0` (session name is quoted on its own line, not `Name: Default`).
9. **Test-harness details fixed during live run:** Python 3.12 `Popen.communicate()` raises `ValueError: I/O operation on closed file` if `proc.stdin.close()` was called without also setting `proc.stdin = None`; inside `agent-sandbox/base:dev`, invoke `python3 -B -m pytest -q` (not bare `pytest -q`) so the repository root `.` is on `sys.path`.

---

## 5. Next Step

Restore clean `runsc-ready` snapshot (`bash tools/incus_lab.sh restore runsc-ready`), complete cross-model security review + owner merge of `feat/d1-final-test`, and proceed to **Step 3 (`feat/p1-live-runner`: `P1.1`–`P1.5`)** to run the first real coding harness (`pi` or `hermes`) against a real local LLM inside `agent-sandbox-lab`.
