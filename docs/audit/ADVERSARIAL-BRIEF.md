# External architecture review before Wave 3

**The runtime choice is open. The project has set minimum acceptance criteria.** Tell Tatu whether the proposed measurements can decide D1 and which corporate claims would still lack evidence after a successful spike. Give separate verdicts for the runtime, the single-node rehearsal and the intended corporate topology.

Source anchors refer to `8e5a4e9`. The decisions below define requirements. The code and tests show what can be checked locally. The final checklist proposes corporate vetoes for independent review. This brief grants no runtime or deployment approval.

## What is already decided

- **D1 and D4.** Require external observations of visible and silent natural `EROFS` denials, refusal to launch without the receiver, compatible tools and **zero sink drops** under realistic load. Failure to establish coverage or compatibility calls for a Kata or per-task VM comparison with its own sensor. No automatic fallback to runc. See `docs/decisions.md:11`, `docs/decisions.md:14` and `docs/testing.md:75`–`81`. The pin is blank at `sensor/gvisor/pinned.json:3`. Even a successful metadata check leaves runtime and distribution verification open (`tools/runsc_preflight.py:298`, `tools/runsc_preflight.py:390`).
- **D6.** The experiment targets p99 **under 250 ms** for local acknowledgement that access was blocked and **under 30 s** for acknowledgement by the alert system (`docs/decisions.md:16`, `policy/sandbox.json:14`). Measure source delay, decision, local acknowledgement, verified isolation and alert receipt separately. Neither target defines a maximum for complete containment or bytes remaining in flight.
- **D17.** Start with one owner, synthetic inputs and four workspaces behind one model slot (`docs/decisions.md:32`). The template limits both Pods and Jobs to four (`k8s/00-access.yaml:22`). Require rejection of the fifth, teardown, quota return and a clean replacement (`k8s/README.md:99`–`104`). Cross-tenant isolation and multi-node placement each require separate evidence.

**Evidence rule.** For each claim return **supported**, **contradicted** or **unknown**, the deciding observation and a named risk owner. Use disposable infrastructure and redacted synthetic data. For denial claims, bracket the observation with successful authorized controls at the same receiver. If an early stop prevents later checks, mark them unrun. Report attempts, observed outcomes and missing evidence separately (`docs/validation.md:7`–`18`). Unknown blocks reliance on that claim.

## Try to break these first — ten claims requiring independent proof

### 1. One request belongs to exactly one live attempt · I1, I4, I9

The harness can use a local relay. Credential custody and request attribution are separate guarantees. Trace the relay (`gateway/auth_sidecar.py:87`), peer lookup and authentication (`gateway/stage2.py:130`, `gateway/stage2.py:270`), and fresh review (`gateway/token_review.py:58`). Match the reservation transaction (`gateway/postgres_store.py:98`) to independently recorded evidence (`observe/collector.py:102`).

D33 requires exclusive execution even with `backoffLimit: 0` (`docs/decisions.md:53`, `k8s/attempt/job.yaml:41`). Across Pod replacement and token rotation, join the controller's run and attempt to Pod UID, peer, review result, call ID, reservation and collector record. Require exclusive workspace and budget rights for the active attempt and separate publication authority. Reject an ambiguous join or any agent-visible projected credential. Verify effective mounts and permissions under the shared group (`k8s/README.md:91`–`97`). Record identifiers without token values.

### 2. Network identity survives the actual deployment · I1, I3, I6

The two containers in `k8s/attempt/job.yaml:73` and `k8s/attempt/job.yaml:104` share a Pod network namespace. The sandbox rule and host policy appear at `k8s/10-network.yaml:16` and `k8s/10-network.yaml:41`. The Service maps 443 to 8443 at `k8s/30-gateway.yaml:7`.

Require an observed connectivity matrix for normal operation and quarantine. Include loopback ownership, TCP and UDP DNS, kubelet, API, node, sibling workloads and gateway. Registration expects IPv4 (`gateway/stage2.py:116`). Measure the allowed IPv4 path and prohibited traffic in both families separately. A blocked IPv6 path cannot qualify IPv6 service. Compare the controller's Pod IP to the gateway peer. Fail on unapproved flows or unexplained translation. Record unavailable legitimate paths separately.

The M4.3 plan uses one node (`docs/ROADMAP.md:77`). Reserve cross-node identity, gateway spreading and real pool separation for a multi-node lab (`k8s/README.md:14`). Mark those claims unknown after a single-node pass.

### 3. Evidence precedes disclosure · I4

A model client can receive JSON or SSE through buffering intermediaries. Trace the request timestamp (`gateway/server.py:1072`), collector watermark (`observe/collector.py:90`), Stage 2 barrier (`gateway/stage2.py:378`), SSE headers (`gateway/server.py:1201`–`1210`) and JSON delivery (`gateway/server.py:1266`, `gateway/server.py:1298`). I4 governs the response to the client. Count upstream requests separately for DLP and budget denials.

Demand a timeline from source coverage through gateway write, sidecar relay, proxy flush and client receipt. Require zero model response bytes before clearance. Before commitment, distinguish 503 for unavailable monitoring from 403 for confirmed revocation or quarantine (`gateway/stage2.py:386`–`406`). After SSE headers, assess stream termination and audit evidence (`gateway/stage2.py:434`, `gateway/server.py:935`). Measure bytes already buffered separately from new writes after revocation. Reject an unbounded interval.

### 4. Every required operation has independent coverage · I4, I9, I10

A busy workload produces concurrent events. Heartbeat, ingestion, sealing and durable replay have different meanings at `observe/receiver.py:576`, `observe/receiver.py:467`, `observe/receiver.py:581` and `observe/queue.py:344`. Deployment intent starts at `k8s/50-seccheck.yaml:11`.

Use an independent ledger of expected operations on pinned runsc. Reconcile event classes, sequence ranges, drop counters, durable acknowledgements and final seals per attempt. Zero reported drops cannot establish that the sensor covers every required class. Report unsupported classes separately from transport loss. Distinguish readiness for one request (`observe/collector.py:116`) from sealed evidence for review (`observe/collector.py:127`).

D14 and D54 require accounting for a missing final event even after heartbeats resume (`docs/decisions.md:29`, `docs/decisions.md:84`). Demand the affected run set, admission hold, disposition of each result and independent permission to reopen. Compare local host drain at `observe/receiver.py:299` with the actual scheduler's admission record.

### 5. A durable stop results in containment · I7, I9, AS-100

Concurrent attempts share observation infrastructure. Compare `policy/sandbox.json:13` and `policy/sandbox.json:39` with `observe/collector.py:145`, `observe/decision.py:119`, `observe/wal.py:92` and `enforcer/enforcer.py:25`.

AS-100 requires three distinct eligible high families within 120 seconds in one attempt. Repetitions count once. Both decision paths exclude coverage gaps from that count (`observe/collector.py:211`, `observe/decision.py:109`). Compare the local distinctness and window checks at `tests/test_observe_wal.py:71` and `tests/test_observe_wal.py:84` with an independent, attempt-scoped event history.

Validate `contracts/audit_event.schema.json:3`, `contracts/decision.schema.json:3` and `contracts/action_receipt.schema.json:3` separately. For each of the four actions in `enforcer/enforcer.py:12`, require an external effect and proof reference. The emergency dispatch test counts calls and checks readiness (`tests/test_enforcer.py:56`). The emergency path omits normal receipt writes (`enforcer/enforcer.py:65`). Require independent evidence of containment and explicit reconciliation of uncertain effects before reopening. Never count a requested action as verified.

### 6. Admitted work stays within budget during recovery · I5, I9

Four clients may have outstanding calls. Compare reservation, settlement and reconciliation at `gateway/store.py:330`, `gateway/store.py:368` and `gateway/store.py:387` with connection and transaction handling at `gateway/postgres_store.py:68` and `gateway/postgres_store.py:98`.

Reconstruct each admission using `used + open + proposed ≤ budget` (`gateway/store.py:360`). The charged total includes settled actuals, ambiguous reservations and cancelled calls at actual usage if known, otherwise the reservation (`gateway/store.py:60`). Count open reservations once. Compare to the provider ledger before and after restore. Fail if uncertainty frees capacity, reconciliation credits twice, or recovery loses a committed revocation.

Two gateway replicas share **one PostgreSQL primary** (`k8s/30-gateway.yaml:36`, `k8s/20-postgres.yaml:30`, `k8s/README.md:48`). The optional PostgreSQL test creates two store clients on one DSN (`tests/test_postgres_store.py:107`). Require restore evidence for this topology. Qualify failover separately on the proposed replicated database before claiming high availability.

### 7. The measured process is the workload being authorized · I3, I10

The runtime controls which process and mount view the external verifier sees. Inspect `orchestrator/docker_driver.py:891`, `orchestrator/docker_driver.py:913`, `orchestrator/attest.py:219`, `orchestrator/attest.py:295` and `orchestrator/attest.py:382`.

For Docker and gVisor separately, require a process and namespace map tied to the held workload, with external evidence of UID, capabilities, no-new-privileges, seccomp, proc masks, mounts and dual-stack routes before authorization. D19 and D43 require the admitted Pod, actual runtime, cluster, node boot, container and process start identity (`docs/decisions.md:34`, `docs/decisions.md:68`). Attach the approved task digest and the observed mounted digest (`k8s/README.md:82`). An unexplained host versus guest difference blocks equivalence.

### 8. The approved bytes are the delivered bytes · I8, I9

The workspace writer controls file contents and names. Follow freeze at `orchestrator/docker_driver.py:891`, manifest at `export/diff_gate.py:69`, pinned reads at `export/packager.py:142`, approval at `export/approval.py:229` and publication at `orchestrator/docker_driver.py:2006`. Operator entry is `orchestrator/cli.py:124`.

Require an inventory of writers across mounts and proof that they stayed frozen until an immutable copy existed. Only `none` and `risk_change` are approvable categories (`export/approval.py:31`). Missing telemetry requires a clean attempt (`docs/architecture.md:40`, `tests/test_export_gate.py:390`).

**What does a release prove?** The CLI destination is optional (`orchestrator/cli.py:76`). Even when requested, the local test explicitly observes `RELEASED` with no destination after a simulated publication failure (`tests/test_orchestrator_driver.py:725`). Reconcile approval, delivery journal and destination independently (`orchestrator/docker_driver.py:1856`–`1885`). For corporate Git (`docs/k8s-deployment.md:20`), demand a mapping from reviewed artifact to repository, base commit, resulting tree and one server-confirmed publication. A tar digest alone cannot identify that Git tree.

### 9. Untrusted instructions cannot grant data movement authority · I2, I5, I6

Repository text and model replies can influence tool choices. Distinguish tool proposal, authorization and observed execution (`docs/operations.md:41`). The controls inspect different objects at `gateway/server.py:41`, `gateway/server.py:513`, `egress/egress_proxy.py:276` and `export/diff_gate.py:92`. D8 excludes a general agent proxy from the first profile (`docs/decisions.md:18`). A clean diff says little about prior inference traffic.

Require a data-flow inventory for inference, tools, diagnostics, telemetry and artifacts. Use unique synthetic labels per data class and compare observed recipients with an independently approved disclosure policy. Require blocking of covered secret classes and zero unauthorized recipients. Identify classes outside pattern coverage and require an independent restriction on destinations. The synthetic prompt-injection test expects `HOLD` and manual review (`tests/test_e2e_docker.py:510`). Ask who decides whether the proposed change is safe in the destination environment.

### 10. Every live compatibility claim has a real client trace · I2, I6, I10

The client controls its own output. Compare `images/harnesses/launcher.py:182`, `images/harnesses/registry.py:162`, `images/harnesses/README.md:24`, `gateway/server.py:1074`, `benchmark/fixtures.py:378` and `benchmark/scorecard.py:197`.

The scorecard can count `verified_passes` while declaring synthetic inputs, `runtime_verified=False` and `release_gate_opened=False` (`benchmark/scorecard.py:227`–`244`). Require image digest, actual API route, local backend identity, fixture digest and independent verifier result for each live claim. Codex requires `/v1/responses`. The sidecar and Stage 2 POST allowlists both omit it (`gateway/auth_sidecar.py:16`, `gateway/stage2.py:413`). Keep that combination unqualified.

## Architectural bets that need real infrastructure

**Read the tests at their actual scope.** The Stage 2 HTTPS fixture uses a real listener and collector socket with SQLite in place of PostgreSQL, fixed clocks, a simulated sensor and a substituted TokenReview result (`tests/test_stage2_gateway.py:160`–`191`). The JSON/SSE test supplies a mock upstream and checks attempt matching (`tests/test_stage2_gateway.py:386`–`409`). The roadmap records a separate live Docker run (`docs/ROADMAP.md:69`). Its barrier scenario uses a mock model (`tests/test_e2e_docker.py:414`). None of these results establishes the following operating bounds.

| Bet | Evidence that would change the decision |
|---|---|
| The watermark covers the request | Gateway and collector default to `monotonic_ns` (`gateway/server.py:777`, `observe/collector.py:32`). Identify the process serving each replica's local barrier socket (`k8s/30-gateway.yaml:90`) and the source of each watermark. Prove a common clock domain and boot epoch, or show a causal acknowledgement that survives distinct clocks and restarts. Wall-clock synchronization alone cannot establish that ordering. |
| D1 coverage is affordable | Pair baseline and instrumented git and pytest runs. Publish sample size, p50/p95 overhead, per-class recall, peak backlog and source drops (`docs/ROADMAP.md:72`). Report missing observations even when the drop counter is zero. |
| Recovery meets the service deadline | Separate SQLite WAL flush and replay (`observe/wal.py:37`) from PostgreSQL restore. The adapter sets 5 s lock and 15 s statement timeouts and locks both tables (`gateway/postgres_store.py:82`, `gateway/postgres_store.py:101`). Plot connection peaks, lock waits, cancellation and revocation latency through reconnect storms. |
| Cilium and the Service preserve attribution | Record HostFirewall enforcement on each node, kube-proxy or replacement mode, SNAT configuration and observed peer distribution for `Bindings.lookup`. Require evidence with enforcement active (`k8s/README.md:16`–`19`). Requalify after networking upgrades. |
| Four jobs can share one inference slot | Compare each job with its solo baseline under simultaneous CPU, disk, telemetry and GPU demand. Record queue wait separately from inference, the slowest containment time, and whether state or charges cross job boundaries. Repeat across principals if multi-tenant use is proposed. |
| Local inference remains local | Match the configured alias and backend at `k8s/30-gateway.yaml:18`–`20` to loaded weights and observed traffic. Record real tool schemas, streaming usage, cancellation, GPU saturation and outage behavior. Require explicit failure without cloud traffic. |
| Telemetry survives handoff | Reconcile sanitized gateway records (`gateway/stage2.py:224`), schema validation, OTel transformation and queue (`k8s/40-otel.yaml:39`, `k8s/40-otel.yaml:56`) with independent SIEM receipts. The YAML test at `tests/test_k8s_manifests.py:372` checks configuration. Count replays, duplicates and missing IDs. D39 requires blocking export and new assignments on loss, storage failure or a full queue (`docs/decisions.md:64`). Keep SIEM delivery separate from the response barrier (`k8s/README.md:69`). |
| D53 extends through deployment | Trace locked inputs, isolated build, SBOM, Cosign signer and provenance (`docs/decisions.md:83`) to admitted, running and rollback digests. Account for the Job images and tags at `k8s/20-postgres.yaml:48`, `k8s/30-gateway.yaml:63`, `k8s/40-otel.yaml:102` and `k8s/50-seccheck.yaml:34`. |

## Where four AI reviewers can agree and still be wrong

Gemini, Claude, Codex and Qwen share the same repository vocabulary, examples and acceptance criteria. Model diversity alone gives no estimate of independent error probability. Treat these as review risks across all four models.

- **Circular specifications.** A fixture, implementation and scorecard can encode the same mistaken definition of success. Have an outsider write expected outcomes from the business loss scenario before seeing the fixtures.
- **Profile confusion.** The fixed canary disables streaming (`policy/sandbox.json:3`, `policy/sandbox.json:16`). A Stage 2 gateway test exercises SSE (`tests/test_stage2_gateway.py:389`). Have the owner identify the permitted routes and modes for each deployed profile. A tested mode still needs explicit authorization.
- **Shared systems intuitions.** Reviewers may equate a Python flush with stable storage, a successful socket write with receipt, a PID with a workload or a Pod policy with process isolation. Require storage, kernel and packet evidence from separate observers.
- **Operational omissions.** A green restart test rarely names the on-call person who can classify an uncertain delivery at 03:00. Have the duty team recover from a redacted incident record without author assistance. Time the decision and record any privilege escalation.
- **Implicit trusted actors.** Ask who can alter build inputs, controller bindings, runtime configuration, model weights, telemetry or approval records. Include registry operators, node administrators, GPU operators, reviewers and backup restorers. For each excluded actor record the business owner accepting that trust and the independent record available after an incident.

## Grill us

Return a verdict and one deciding artifact for each answer. For a rejection, identify the smallest design change that would reverse it.

1. Which independently maintained identifier binds every call to its attempt after replacement? Show one complete join and state the ambiguity rule.
2. Which deployed network modes preserve peer identity? Name the configuration you would refuse to support and the measured reason.
3. Which process certifies coverage for each gateway replica? Show the clock and epoch proof across node replacement or specify a clock-independent protocol.
4. Where exactly does revocation become effective? Quantify allowable residual bytes and time at each buffering layer independently of D6.
5. Which required event has the weakest measured coverage? Give the expected and observed counts and explain how you classified missing observations with zero sink drops.
6. Which proc observations describe the guest workload? Mark every unobservable field and decide whether a substitute is acceptable.
7. What independent signal proves containment when the evidence store is unavailable? Give the maximum time to observe it.
8. Who owns an indeterminate provider charge after restore? Reconstruct one decision from the provider and store ledgers and state the condition for readmission.
9. Can the slowest of four jobs still meet the revocation deadline under one model slot? Supply the worst trace and the fifth-job decision.
10. Which destination record decides whether publication already happened after restart? Give the operator action when the journal and destination disagree.
11. Which data classes may reach the local model but must never reach telemetry? Show the enforcement owner for each sink.
12. Which exact client and model combinations can ship today? Produce a real route trace and independent verdict for each.
13. Which principal could both change a control and erase its evidence? Specify a separation of duties or veto that trust assignment.
14. Beyond the existing D1 criteria, which measured overhead or coverage uncertainty would justify a different runtime? Commit to the workload, sample size and veto threshold before the spike.
15. After a restore, which independent record proves that authorization, revocations and retention deadlines are current? Identify who can reopen admissions when records disagree, or veto reopening.

### Do NOT waste billable hours here

`docs/ROADMAP.md:70`–`72` and `docs/ROADMAP.md:89` already assign the disposable Incus lab, pinned runsc spike, D1 workload comparison and k3s/Cilium rehearsal. Skip installation walkthroughs, recounting tests, rediscovering the Responses dependency and cataloguing placeholder tags. Spend review time deciding what those exercises must prove and which results would invalidate the design.

## Non-negotiable corporate promotion vetoes

These are proposed minimum gates for the closed Kubernetes and local GPU environment. Before measurement, have operations and security sign the deployment scope, sample sizes and limits for containment, stream cutoff, timing uncertainty, recovery and workload degradation. Apply D6 separately. Missing limits, missing required evidence or a failed gate mean **no promotion**.

- [ ] **Identity and isolation** — Every admitted attempt has matching external pre-key evidence and one binding. Zero credential exposures and zero unauthorized flows in the full placement matrix.
- [ ] **Evidence and release** — The selected sensor meets the D1 criteria. Missing evidence blocks release. Zero premature model response bytes for JSON and SSE. Monitoring outage before commitment returns 503 at the gateway. Active streams meet signed cutoff limits.
- [ ] **Containment** — Every critical decision has independently confirmed effects within deadline, including during journal failure. Meet both D6 targets. Zero stops against the wrong attempt. Effective RBAC shows zero kill rights for collector and SIEM. Verify live grants, the enforcer's Job scope and UID precondition (`k8s/00-access.yaml:61`, `k8s/attempt/job.yaml:8`, `k8s/README.md:84`–`88`).
- [ ] **Accounting and recovery** — Zero lost stops, revocations or unexplained liabilities after restore and any supported switchover. Four concurrent jobs meet signed limits. A multi-tenant deployment also requires independent cross-principal results.
- [ ] **Data custody** — Zero unauthorized synthetic label disclosures, cloud fallback calls or cross-workload GPU disclosures. Every publication maps to valid human approval and one confirmed destination outcome.
- [ ] **Retention and freshness** — Demonstrate D40 for synthetic material. Keep metadata for 30 days and no transcripts. Delete review copies by the earlier of seven days from creation or 24 hours after closure, including replicas, subject to recorded investigation exceptions (`docs/decisions.md:65`, `policy/sandbox.json:15`). Verify deletion independently of approval expiry (`export/approval.py:196`). A restore must preserve expiry and revocation. Require an external freshness record for local state (`SECURITY.md:33`) and a separately approved schedule for corporate data.
- [ ] **Supply chain and compatibility** — Every running image and model matches approved immutable provenance. Admission rejects unapproved builds. Every enabled harness has a real local inference and independent verification record.
- [ ] **Incident readiness** — An independent operator demonstrates isolation, evidence preservation, credential rotation and clean restoration within the signed recovery objective. Preserve a redacted, independently retained evidence bundle tied to commit, infrastructure versions, policy digest and reviewer identity.

Tatu retains release authority. Record the external verdict separately from the owner’s decision. Reopen affected gates whenever the measured runtime, network, storage, model or trust boundary changes.
