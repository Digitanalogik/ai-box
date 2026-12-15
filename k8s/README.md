# Stage 2 deployment templates · M4.2

**runtime_verified=False** until the M4.3 k3s + Cilium rehearsal. These files
address F12 at the manifest level. No release gate is open. Start in the
[disposable lab](../docs/k8s-deployment.md). Never apply this directory recursively.
The attempt template launches a workload and the node files are inputs to other tools.

## Prepare the lab

1. Use Linux Kubernetes 1.34+, a default CSI class supporting ReadWriteOncePod
   and fsGroup, Node authorizer and NodeRestriction. Reserve a sandbox pool
   with the protected label and NoSchedule taint in `50-seccheck.yaml`. Set and
   measure kubelet PID limits. On a single node plan platform placement before
   tainting. Test real pool separation and gateway replica spreading on multiple nodes.
2. Disable Flannel and k3s network policy. Merge `node/hubble-values.json` into
   reviewed, pinned Cilium Helm values. Start the [host firewall](https://docs.cilium.io/en/stable/security/host-firewall/)
   in audit mode before loading policy. Check host access and recovery, then
   enforce before admitting attempts. Require L7 DNS proxy, active policy
   enforcement, and Hubble. The DNS rejection setting permits search suffix
   resolution of `kubernetes.default.svc` with an exact query allowlist.
3. Render site inputs together. Reserve gateway ClusterIP `10.43.0.80` in the
   Service CIDR and match the Job host alias. Keep sandbox DNS blocked.
   Replace GPU `10.80.0.20` and SIEM `10.80.0.21` with private, non-node
   addresses in both configs and policies. Verify certificate IP SANs,
   cluster.local names, CoreDNS labels, and API server identity and ports.
   Mirror all images internally and pin reviewed digests. The .invalid images
   are required build inputs. No application images are published by this slice.
4. Create namespaces and access rules from `00-access.yaml`, then install
   `10-network.yaml` before workloads. Check all existing additive grants
   and policies, including group bindings. Keep the controller as the sole
   Job creator and reject admission mutations outside the reviewed Pod spec.
   Use server-side dry-run with the pinned CRDs and compare the admitted Pods.

## Platform inputs

Provision these outside Git in agent-platform unless specified otherwise.

| Input | Required contents |
|---|---|
| Secret postgres-admin | `password` for initialization only |
| Secret gateway-db | Matching `password` and `DATABASE_URL` for the limited gateway role on database gateway, host `postgres.agent-platform.svc.cluster.local`, port 5432, verify-full TLS with `/etc/corp/ca.crt`. Forbid DSN overrides of trust, routing and TLS settings. |
| Secrets postgres-tls and gateway-tls | `tls.crt` and `tls.key` for their respective Service FQDNs |
| ConfigMaps corporate-ca and gateway-ca | `ca.crt` for database and GPU trust, and gateway-only trust respectively. Create gateway-ca in agent-sandboxes. |
| Secrets otel-receiver-tls, seccheck-client-tls and siem-client-tls | Separate `tls.crt`, `tls.key` and `ca.crt` sets for OTLP server, sender and SIEM client. Restrict receiver client trust to approved metadata senders. |

Deploy the numbered platform files after their dependencies are ready.

* **PostgreSQL** runs a single primary on a persistent claim. The init SQL
  creates a dedicated role and schema only on a fresh volume. Reconcile
  passwords in the database on rotation. Test restore before promotion.
* **Gateway** requires a Stage 2 image providing `/usr/local/bin/stage2-gateway`.
  The repository's Stage 1 `gateway.server` CLI uses SQLite and virtual keys.
  It cannot consume this deployment contract on its own. The adapter must
  construct `PostgresStore(DATABASE_URL)` with psycopg 3, serve HTTPS,
  call `gateway.token_review.verify_token` for every request using controller
  bindings for Pod UID and active attempt, and provide the local barrier
  socket and HTTPS readiness check. Fail closed on missing evidence or state.
  Emit sanitized structured metadata to stdout alongside the bounded audit
  spool. Drain before eviction. The spool is temporary.
* **OTel** accepts mTLS log records on 4317. Use a trusted platform collector
  under the unbound collector account for gateway metadata and the
  [Hubble drop stream](https://docs.cilium.io/en/stable/observability/hubble/configuration/export/).
  That node log integration is a site prerequisite. Exclude agent stdout.
  Validate each record against its own schema before OTLP submission. Send
  the fields as top-level log attributes, preserving arrays and using literal
  dotted keys for Hubble attribution. OTel strips bodies and limits attributes before
  its [persistent queue](https://opentelemetry.io/docs/collector/resiliency/).
  Validate the config with the pinned Collector. Test queue replay, saturation,
  disk failure and external receipt. Never use SIEM delivery as a barrier.
* **gVisor** requires M2 validation of the receiver image and runsc handler.
  Configure [runsc pod-init-config](https://github.com/google/gvisor/blob/master/pkg/sentry/seccheck/README.md)
  from `node/pod-init.json`. Trusted node provisioning must bind the current
  receiver Pod's socket emptyDir at `/run/seccheck` for runsc, rechecking
  node, Pod UID and ownership on replacement. No Pod gets hostPath access.
  Refuse launches without the listener. Exercise loss, restarts, drop counters
  and evidence gaps. Host eBPF does not cover Sentry syscalls.

## Attempt lifecycle

Render a fresh, never reused `attempt-001` substitution throughout
`attempt/job.yaml`. Replace the TASK.md placeholder in the immutable input
ConfigMap before creation. Require the SHA-256 of the mounted `/input/TASK.md`
to match the approved task digest before release. Bind the enforcer only for
that attempt. Require Job UID
preconditions for deletion. Only the trusted controller sets
`sandbox.agent/quarantined=true` on the **Pod** and verifies
[Cilium deny precedence](https://docs.cilium.io/en/stable/security/policy/deny/).
Also revoke access and stop the Job. Test existing streams separately.

The [native sidecar](https://kubernetes.io/docs/concepts/workloads/pods/sidecar-containers/)
starts before the harness. Only it mounts the rotating token. With mixed UIDs
the [projection](https://kubernetes.io/docs/concepts/storage/projected-volumes/)
requests 0400 and fsGroup supplies read access. Kubelet can add group read
permission. Both containers belong to that group, so private mount and PID
namespaces are essential. Verify effective modes, rotation, sidecar access
and absence from the agent. Pod network policy cannot distinguish their UIDs.
Reject direct unauthenticated gateway requests.

Before releasing the harness, externally attest the final Pod and bind its
real runtime identity. Rehearse four concurrent Jobs, rejection of a fifth,
IPv4/IPv6 isolation, sensor loss, TokenReview rejection and local GPU outage.
Freeze writers and preserve evidence and workspace snapshots before teardown.
Remove completed Jobs to return quota, retire bindings and identities, then
dispose of claims under the retention policy. Record results for M4.3.
