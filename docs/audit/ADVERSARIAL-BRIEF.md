# External architecture review before Wave 3

**Decision requested from the architect** — Which guarantees justify spending money on D1, and which would still block corporate deployment even if the spike succeeds?

Source anchors refer to `8e5a4e9`. These are defensive acceptance claims and proposed vetoes. No exploit, target deployment or runtime result is asserted. For each claim return **supported**, **contradicted** or **unknown**, the smallest independent observation that decides it, and the owner of any residual risk. Unknown blocks reliance on that claim. Use disposable infrastructure, synthetic data and redacted evidence.

## Try to break these first — ten claims requiring independent proof

### 1. One request belongs to exactly one live attempt · I1, I4, I9

The harness can use a local relay. Credential custody and request attribution are separate guarantees. Trace `gateway/auth_sidecar.py:87`, `gateway/token_review.py:58`, `gateway/stage2.py:130` and `gateway/stage2.py:270` through the database transaction at `gateway/postgres_store.py:98` and evidence at `observe/collector.py:102`.

Require a lifecycle trace spanning normal Pod replacement and token rotation. Join controller run, attempt, Pod UID, observed peer, review result, reservation and evidence by independently recorded IDs. Reject any accepted call with an ambiguous join, or any agent-visible projected credential. Record identifiers without token values.

### 2. Network identity survives the actual deployment · I1, I3, I6

The two containers in `k8s/attempt/job.yaml:73` and `k8s/attempt/job.yaml:104` share a Pod network namespace. The sandbox rule and host policy appear at `k8s/10-network.yaml:16` and `k8s/10-network.yaml:41`. The Service maps 443 to 8443 at `k8s/30-gateway.yaml:7`.

Require an observed connectivity matrix for same-node and cross-node placement, both address families and quarantine. Include loopback ownership, DNS, kubelet, API, node, other tenants and gateway. Compare controller Pod IP with the peer recorded by the gateway. Fail on any unapproved flow or unexplained identity translation. A denied legitimate request is an availability failure worth recording separately.

### 3. Evidence precedes disclosure · I4

A model client can receive JSON or SSE through buffering intermediaries. Compare request time at `gateway/server.py:1072`, barrier handling at `gateway/stage2.py:378`, the watcher at `gateway/server.py:935` and watermark advancement at `observe/collector.py:90`.

Demand a timeline from source coverage through gateway write, proxy flush and client receipt. Require zero upstream content before clearance and a 503 for unavailable evidence before release. For active streams, report bytes already buffered separately from new writes after revocation. Reject an unbounded interval. A client timestamp alone cannot establish when the gateway authorized release.

### 4. A healthy sensor means complete coverage · I4, I9, I10

A busy workload produces concurrent events. Heartbeat, ingestion, sealing and durable replay have different meanings at `observe/receiver.py:576`, `observe/receiver.py:467`, `observe/receiver.py:581` and `observe/queue.py:344`. Deployment intent starts at `k8s/50-seccheck.yaml:11`.

Use an independent ledger of expected operations for a known workload on pinned runsc. Reconcile event classes, sequence ranges, drop counters, durable acknowledgements and final seals per attempt. Require every missing required observation to invalidate coverage before release. Report unsupported event classes separately from transport loss.

### 5. A durable stop results in containment · I7, I9, AS-100

Concurrent attempts share observation infrastructure. Compare `policy/sandbox.json:13` and `policy/sandbox.json:39` with `observe/collector.py:145`, `observe/decision.py:119`, `observe/wal.py:92` and `enforcer/enforcer.py:25`.

Reconcile three distinct high families within 120 seconds against repeated observations of one family and unrelated attempts. Require correct attribution, STOP precedence through recovery, and independent confirmation of each action. Validate records separately against `contracts/audit_event.schema.json:3`, `contracts/decision.schema.json:3` and `contracts/action_receipt.schema.json:3`. A receipt alone cannot establish that traffic ceased.

### 6. Admitted work stays within budget during recovery · I5, I9

Four clients may have outstanding calls. Compare reservation, settlement and reconciliation at `gateway/store.py:330`, `gateway/store.py:368` and `gateway/store.py:387` with connection and transaction handling at `gateway/postgres_store.py:68` and `gateway/postgres_store.py:98`.

Reconcile a provider-side usage ledger against reservations and terminal states across a planned database switchover. Count uncertain outcomes explicitly. Fail if committed use plus outstanding liability exceeds the cap, if an ambiguous charge silently frees capacity, or if recovery loses a committed revocation.

### 7. The measured process is the workload being authorized · I3, I10

The runtime controls which process and mount view the external verifier sees. Inspect `orchestrator/docker_driver.py:891`, `orchestrator/docker_driver.py:913`, `orchestrator/attest.py:219`, `orchestrator/attest.py:295` and `orchestrator/attest.py:382`.

For Docker and gVisor separately, require a process and namespace map tied to the held workload, with external evidence of UID, capabilities, no-new-privileges, seccomp, proc masks, mounts and dual-stack routes before authorization. Mark each field by provenance. An unexplained host versus guest difference blocks equivalence.

### 8. The approved bytes are the delivered bytes · I8, I9

The workspace writer controls file contents and names. Follow freeze at `orchestrator/docker_driver.py:891`, manifest at `export/diff_gate.py:69`, pinned reads at `export/packager.py:142`, approval at `export/approval.py:229` and publication at `orchestrator/docker_driver.py:2006`. Operator entry is `orchestrator/cli.py:124`.

Require a writer inventory covering all mounts, a continuous quiescence interval and an independent destination digest. Reconcile approval, delivery journal (`orchestrator/docker_driver.py:1714`) and destination after storage recovery. Reject changed bytes, duplicate publication or a success report with no durable artifact. Record how an uncertain delivery is held for inspection.

### 9. Untrusted instructions cannot grant data movement authority · I2, I5, I6

Repository text and model replies can influence tool choices. The controls inspect different objects at `gateway/server.py:41`, `gateway/server.py:513`, `egress/egress_proxy.py:276` and `export/diff_gate.py:92`. A clean diff says little about prior inference traffic.

Require a data-flow inventory for inference, tools, diagnostics, telemetry and artifacts. Use unique synthetic labels per sink and compare observed recipients with an independently approved disclosure policy. Require blocking of covered secret classes and zero unauthorized recipients. Identify sensitive classes outside pattern coverage and require an independent restriction on destinations.

### 10. A successful benchmark means the intended client actually ran · I2, I6, I10

The client controls its own output. Compare `images/harnesses/launcher.py:182`, `images/harnesses/registry.py:162`, `images/harnesses/README.md:24`, `gateway/server.py:1074`, `benchmark/fixtures.py:378` and `benchmark/scorecard.py:197`.

Require image digest, actual API route, local backend identity, fixture digest and independent verifier result for every claimed pass. Codex requires Responses support. Chat completions and Messages routing alone cannot qualify `/v1/responses`. Keep unsupported combinations explicitly unverified even when the wrapper exits successfully.

## Architectural bets that need real infrastructure

Treat these as evidence requests. Ask for existing measurements first. Unit tests can establish branch behavior without establishing any of the following operating bounds.

| Bet | Evidence that would change the decision |
|---|---|
| Gateway and collector timestamps are comparable | Document clock source, epoch, node placement, restart semantics and worst measured uncertainty. Show that the lower bound of certified coverage exceeds the upper bound of request time, or supply a causal acknowledgement independent of clocks. |
| D1 can trade throughput for visibility | On identical pinned hosts compare baseline and instrumented git and test workloads. Publish event recall by class, peak backlog, CPU, RSS, p50/p99 latency and recovery time at one and four tenants. Reject silent loss regardless of speed. |
| SQLite WAL recovery predicts PostgreSQL behavior | Measure local flush and replay separately from replica durability. The adapter sets 5 s lock and 15 s statement timeouts and locks both tables (`gateway/postgres_store.py:82`, `gateway/postgres_store.py:101`). Plot connection peaks, lock waits, cancellation and revocation latency through reconnect storms. Require evidence for the actual replication mode. |
| Cilium and the Service preserve attribution | Record HostFirewall enforcement on each node, kube-proxy or replacement mode, SNAT configuration and observed peer distribution for `Bindings.lookup`. Requalify after networking upgrades. |
| Four sandboxes have independent failure budgets | Compare each tenant with its solo baseline under simultaneous CPU, disk, telemetry and GPU demand. Measure the slowest tenant’s containment latency and verify no shared context, cache disclosure or accounting crossover. |
| Local inference remains local | Match the configured model at `k8s/30-gateway.yaml:17` to loaded weights and observed backend traffic. Record real tool schemas, streaming usage, cancellation, GPU saturation and outage behavior. Require explicit failure without cloud traffic. |
| D53 extends through deployment | Compare build provenance at `images/harnesses/README.md:68` with tag references at `k8s/20-postgres.yaml:48`, `k8s/30-gateway.yaml:63`, `k8s/40-otel.yaml:102`, `k8s/50-seccheck.yaml:34` and both Job images. Require admitted and running digests, including dependencies and rollback images. |

## Where four AI reviewers can agree and still be wrong

Gemini, Claude, Codex and Qwen share the same repository vocabulary, examples and acceptance criteria. Model diversity alone gives no estimate of independent error probability. These are review risks, not claims about individual reviewers.

- **Circular specifications.** A fixture, implementation and scorecard can encode the same mistaken definition of success. Have an outsider write expected outcomes from the business loss scenario before seeing the fixtures.
- **Shared systems intuitions.** Reviewers may equate a Python flush with stable storage, a successful socket write with receipt, a PID with a workload or a Pod policy with process isolation. Require storage, kernel and packet evidence from separate observers.
- **Operational omissions.** A green restart test rarely names the on-call person who can classify an uncertain delivery at 03:00. Have the duty team recover from a redacted incident record without author assistance. Time the decision and record any privilege escalation.
- **Implicit trusted actors.** Ask who can alter build inputs, controller bindings, runtime configuration, model weights, telemetry or approval records. Include registry operators, node administrators, GPU operators, reviewers and backup restorers. For each excluded actor record the business owner accepting that trust and the independent record available after an incident.

## Grill us

Return a verdict and one deciding artifact for each answer. For a rejection, identify the smallest design change that would reverse it.

1. Which independently maintained identifier binds every call to its attempt after replacement? Show one complete join and state the ambiguity rule.
2. Which deployed network modes preserve peer identity? Name the configuration you would refuse to support and the measured reason.
3. Which timestamp comparison remains valid across hosts and reboot? Give a numerical uncertainty bound or specify the replacement protocol.
4. Where exactly does revocation become effective? Quantify allowable residual bytes and time at each buffering layer.
5. Which required event has the weakest measured coverage? Give its denominator and the D1 rejection threshold.
6. Which proc observations describe the guest workload? Mark every unobservable field and decide whether a substitute is acceptable.
7. What independent signal proves containment when the evidence store is unavailable? Give the maximum time to observe it.
8. Who owns an indeterminate provider charge after failover? Show the reconciliation equation and the condition for readmission.
9. What prevents a single busy tenant from consuming the entire revocation deadline? Supply the worst four-tenant trace.
10. Which record decides whether publication already happened after restart? Give the operator action when journal and destination disagree.
11. Which data classes may reach the local model but must never reach telemetry? Show the enforcement owner for each sink.
12. Which exact client and model combinations can ship today? Produce a real route trace and independent verdict for each.
13. Which principal could both change a control and erase its evidence? Specify a separation of duties or veto that trust assignment.
14. Which observed result would make you abandon the proposed runtime even if every existing test passed? Commit to that threshold before the spike.

### Do NOT waste billable hours here

`docs/ROADMAP.md:70`–`72` and `docs/ROADMAP.md:89` already assign the disposable Incus lab, pinned runsc spike, D1 workload comparison and k3s/Cilium rehearsal. Skip installation walkthroughs, recounting tests, rediscovering the Responses dependency and cataloguing placeholder tags. Spend review time deciding what those exercises must prove and which results would invalidate the design.

## Non-negotiable corporate promotion vetoes

Proposed minimum gates for the closed Kubernetes and local GPU environment. The architect should tighten them where necessary. Before measurement, have operations and security sign numerical limits for containment, stream cutoff, clock uncertainty, recovery and tenant degradation. Missing limits, missing records or a failed row mean **no promotion**.

- [ ] **Identity and isolation** — Every admitted attempt has matching external pre-key evidence and one binding. Zero credential exposures and zero unauthorized flows in the full placement matrix.
- [ ] **Evidence and release** — Every required event accounted for or release blocked. Zero premature upstream bytes for JSON and SSE. Every unavailable pre-release evidence case returns 503. All cutoff measurements meet signed limits.
- [ ] **Containment** — Every critical decision survives recovery and has independently confirmed action outcomes within deadline. No unrelated tenant affected. Effective RBAC shows zero kill rights for collector and SIEM. Check `k8s/00-access.yaml:61` and `k8s/attempt/job.yaml:8` against live grants.
- [ ] **Accounting and recovery** — Zero lost stops, revocations or unexplained liabilities after restore and switchover. Four concurrent tenants remain within signed limits. Recovery succeeds without manual deletion of evidence.
- [ ] **Data custody** — Zero unapproved synthetic label disclosures, cloud fallback calls or cross-tenant GPU disclosures. Every published digest matches a valid approval and a single durable delivery outcome.
- [ ] **Supply chain and compatibility** — Every running image and model matches approved immutable provenance. Admission rejects unapproved builds. Every enabled harness has a real local inference and independent verification record.
- [ ] **Incident readiness** — An independent operator demonstrates isolation, evidence preservation, credential rotation and clean restoration within the signed recovery objective. Preserve a redacted, independently retained evidence bundle tied to commit, infrastructure versions, policy digest and reviewer identity.

Tatu retains release authority. Record the external verdict separately from the owner’s decision. Reopen affected gates whenever the measured runtime, network, storage, model or trust boundary changes.
