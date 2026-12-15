"""M4.2 static deployment contracts. No cluster or runtime evidence."""
import json
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
K8S = ROOT / "k8s"
PLATFORM = "agent-platform"
SANDBOXES = "agent-sandboxes"
GATEWAY = "llm-gateway"
OTEL = "otel-collector"
SA = "io.cilium.k8s.policy.serviceaccount"
NS = "k8s:io.kubernetes.pod.namespace"
RBAC = "rbac.authorization.k8s.io"
DNS = {NS: "kube-system", "k8s:k8s-app": "kube-dns"}


def documents(data):
    # safe_load_all alone silently discards earlier duplicate fields.
    def check(node):
        if isinstance(node, yaml.MappingNode):
            keys = [key.value for key, _ in node.value]
            if len(keys) != len(set(keys)) or "<<" in keys:
                raise ValueError(f"ambiguous mapping at {node.start_mark}")
            for _, value in node.value:
                check(value)
        elif isinstance(node, yaml.SequenceNode):
            for child in node.value:
                check(child)

    for node in yaml.compose_all(data, Loader=yaml.SafeLoader):
        check(node)
    return yaml.safe_load_all(data)


def named(entries):
    result = {e["name"]: e for e in entries}
    if len(result) != len(entries):
        raise ValueError("duplicate name")
    return result


def mounts(container):
    return {m["mountPath"]: m["name"] for m in container["volumeMounts"]}


def env(container):
    return {k: v.get("value", v.get("valueFrom")) for k, v in named(container["env"]).items()}


def tcp(port, **peer):
    return {**peer, "toPorts": [{"ports": [{"port": str(port), "protocol": "TCP"}]}]}


def dns(*names):
    return {"toEndpoints": [{"matchLabels": DNS}], "toPorts": [{
        "ports": [{"port": "53", "protocol": p} for p in ("UDP", "TCP")],
        "rules": {"dns": [{"matchName": name} for name in names]}}]}


class ManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.objects = {}
        for path in sorted(K8S.rglob("*.y*ml")):
            for obj in documents(path.read_text()):
                meta = obj["metadata"]
                key = obj["kind"], meta.get("namespace"), meta["name"]
                if key in cls.objects:
                    raise ValueError(f"duplicate object {key}")
                cls.objects[key] = obj

    def get(self, kind, name, ns=PLATFORM):
        return self.objects[kind, ns, name]

    def pod(self, kind, name, ns=PLATFORM):
        return self.get(kind, name, ns)["spec"]["template"]["spec"]

    def test_restricted_and_quota(self):
        for ns in (PLATFORM, SANDBOXES):
            labels = self.get("Namespace", ns, None)["metadata"]["labels"]
            self.assertEqual(labels["pod-security.kubernetes.io/enforce"], "restricted")
        quota = self.get("ResourceQuota", "concurrent-attempts", SANDBOXES)["spec"]["hard"]
        for limit in ("pods", "count/jobs.batch"):
            self.assertEqual(quota[limit], "4")
        workloads = set()
        for (kind, ns, name), obj in self.objects.items():
            self.assertNotIn(kind, ("Secret", "Pod", "CronJob", "ReplicaSet", "List"))
            if kind == "ServiceAccount":
                self.assertIs(obj["automountServiceAccountToken"], False)
            if kind == "Service":
                self.assertEqual(obj["spec"].get("type", "ClusterIP"), "ClusterIP")
                self.assertEqual(obj["spec"]["selector"], {"app": name})
            if kind not in ("Deployment", "StatefulSet", "DaemonSet", "Job"):
                continue
            workloads.add((kind, ns, name))
            template = obj["spec"]["template"]
            app = "sandbox" if kind == "Job" else name
            self.assertEqual(template["metadata"]["labels"]["app"], app)
            pod = template["spec"]
            self.assertEqual(pod["serviceAccountName"], app)
            self.get("ServiceAccount", app, ns)
            self.assertIs(pod["automountServiceAccountToken"], False)
            self.assertIs(pod["enableServiceLinks"], False)
            for key in ("hostNetwork", "hostPID", "hostIPC", "shareProcessNamespace", "ephemeralContainers"):
                self.assertFalse(pod.get(key))
            sc = pod["securityContext"]
            self.assertIs(sc["runAsNonRoot"], True)
            self.assertEqual(sc["seccompProfile"], {"type": "RuntimeDefault"})
            self.assertNotIn("sysctls", sc)
            for v in pod["volumes"]:
                self.assertLessEqual(set(v), {"name", "emptyDir", "persistentVolumeClaim",
                                              "configMap", "projected", "secret"})
            containers = pod["containers"] + pod.get("initContainers", [])
            self.assertEqual(set(named(containers)), {"agent", "llm-auth-sidecar"} if kind == "Job" else {app})
            for c in containers:
                ctx = c["securityContext"]
                self.assertGreater(ctx.get("runAsUser", sc.get("runAsUser", 0)), 0)
                self.assertIs(ctx.get("runAsNonRoot", True), True)
                self.assertIs(ctx["allowPrivilegeEscalation"], False)
                self.assertIs(ctx["readOnlyRootFilesystem"], True)
                self.assertEqual(ctx["capabilities"], {"drop": ["ALL"]})
                self.assertFalse(ctx.get("privileged"))
                self.assertNotIn("seccompProfile", ctx)
                self.assertNotIn("procMount", ctx)
                self.assertFalse(any(p.get("hostPort") for p in c.get("ports", [])))
                self.assertNotIn("envFrom", c)
                self.assertEqual(len(mounts(c)), len(c["volumeMounts"]))
                for key in ("requests", "limits"):
                    self.assertLessEqual({"cpu", "memory"}, c["resources"][key].keys())
        self.assertEqual(workloads, {("Deployment", PLATFORM, GATEWAY), ("Deployment", PLATFORM, OTEL),
                                     ("DaemonSet", PLATFORM, "seccheck"), ("StatefulSet", PLATFORM, "postgres"),
                                     ("Job", SANDBOXES, "attempt-001")})

    def test_only_review_and_single_job_stop_are_granted(self):
        grants = [(None, "ClusterRole", "llm-gateway-tokenreview", GATEWAY,
                   {"apiGroups": ["authentication.k8s.io"], "resources": ["tokenreviews"], "verbs": ["create"]}),
                  (SANDBOXES, "Role", "stop-attempt-001", "enforcer-attempt-001",
                   {"apiGroups": ["batch"], "resources": ["jobs"], "verbs": ["delete"],
                    "resourceNames": ["attempt-001"]})]
        allowed = set()
        for ns, kind, name, sa, rule in grants:
            self.get("ServiceAccount", sa)
            role = self.get(kind, name, ns)
            self.assertNotIn("aggregationRule", role)
            self.assertEqual(role["rules"], [rule])
            binding = self.get(kind + "Binding", name, ns)
            self.assertEqual(binding["roleRef"], {"apiGroup": RBAC, "kind": kind, "name": name})
            self.assertEqual(binding["subjects"], [{"kind": "ServiceAccount", "name": sa, "namespace": PLATFORM}])
            allowed.update([(kind, ns, name), (kind + "Binding", ns, name)])
        self.assertEqual({k for k in self.objects if k[0].endswith(("Role", "Binding"))}, allowed)
        for key in allowed:
            self.assertEqual(self.objects[key]["apiVersion"], RBAC + "/v1")

    def test_attempt_identity_and_workspace(self):
        job = self.get("Job", "attempt-001", SANDBOXES)
        self.assertEqual(job["apiVersion"], "batch/v1")
        spec = job["spec"]
        self.assertEqual((spec["backoffLimit"], spec["parallelism"], spec["completions"]), (0, 1, 1))
        self.assertEqual(spec["podReplacementPolicy"], "Failed")
        self.assertGreater(spec["activeDeadlineSeconds"], 0)
        pod = spec["template"]["spec"]
        self.assertEqual(pod["restartPolicy"], "Never")
        self.assertIs(pod["shareProcessNamespace"], False)
        self.assertEqual(pod["securityContext"]["fsGroup"], 10003)
        agent, = pod["containers"]
        auth, = pod["initContainers"]
        self.assertEqual((agent["name"], auth["name"]), ("agent", "llm-auth-sidecar"))
        for c, uid in [(agent, 10001), (auth, 10002)]:
            self.assertEqual(c["securityContext"]["runAsUser"], uid)
            self.assertEqual(c["securityContext"]["runAsGroup"], uid)
            self.assertNotIn("volumeDevices", c)
        self.assertEqual(env(agent), {"OPENAI_BASE_URL": "http://127.0.0.1:8080/v1",
                                      "OPENAI_API_KEY": "placeholder", "OPENAI_MODEL": "coder"})
        self.assertEqual(agent["volumeMounts"], [{"name": "workspace", "mountPath": "/workspace"},
                                                {"name": "input", "mountPath": "/input", "readOnly": True},
                                                {"name": "tmp", "mountPath": "/tmp"}])
        volumes = named(pod["volumes"])
        self.assertEqual(set(volumes), {"workspace", "input", "tmp", "identity", "gateway-ca"})
        task_name = "input-" + job["metadata"]["name"]
        self.assertEqual(volumes["input"]["configMap"], {"name": task_name, "defaultMode": 0o444,
                                                         "items": [{"key": "TASK.md", "path": "TASK.md"}]})
        task = self.get("ConfigMap", task_name, SANDBOXES)
        self.assertIs(task["immutable"], True)
        self.assertTrue(task["data"]["TASK.md"].strip())
        self.assertEqual(volumes["tmp"]["emptyDir"]["medium"], "Memory")
        claim = volumes["workspace"]["persistentVolumeClaim"]["claimName"]
        self.assertEqual(claim, "workspace-attempt-001")
        self.assertEqual(self.get("PersistentVolumeClaim", claim, SANDBOXES)["spec"]["accessModes"],
                         ["ReadWriteOncePod"])
        self.assertEqual(auth["command"], ["python", "-B", "-m", "gateway.auth_sidecar"])
        self.assertEqual(auth["startupProbe"]["exec"]["command"][:3], ["python", "-B", "-c"])
        self.assertNotIn("args", auth)
        self.assertEqual(auth["restartPolicy"], "Always")
        self.assertEqual(auth["volumeMounts"], [
            {"name": "identity", "mountPath": "/var/run/agent-identity", "readOnly": True},
            {"name": "gateway-ca", "mountPath": "/etc/gateway", "readOnly": True}])
        self.assertEqual(volumes["identity"]["projected"], {"defaultMode": 0o400, "sources": [
            {"serviceAccountToken": {"path": "token", "audience": "llm-gateway.agent-platform.svc",
                                     "expirationSeconds": 600}}]})
        host = "llm-gateway.agent-platform.svc.cluster.local"
        self.assertEqual(env(auth), {"GATEWAY_HOST": host, "GATEWAY_CA": "/etc/gateway/ca.crt"})
        service = self.get("Service", GATEWAY)["spec"]
        self.assertEqual(service["ports"], [{"name": "https", "port": 443, "targetPort": 8443}])
        self.assertEqual(pod["hostAliases"], [{"ip": service["clusterIP"], "hostnames": [host]}])
        self.assertEqual(pod["dnsPolicy"], "None")

    def test_gateway_postgres_and_tokenreview(self):
        self.assertEqual(self.get("Deployment", GATEWAY)["spec"]["replicas"], 2)
        pod = self.pod("Deployment", GATEWAY)
        gw, = pod["containers"]
        self.assertEqual(gw["command"], ["/usr/local/bin/stage2-gateway"])
        values = env(gw)
        self.assertEqual(values["GATEWAY_STORE"], "gateway.postgres_store.PostgresStore")
        self.assertEqual(values["DATABASE_URL"], {"secretKeyRef": {"name": "gateway-db", "key": "DATABASE_URL"}})
        self.assertEqual(values["PGSSLMODE"], "verify-full")
        self.assertEqual(values["GATEWAY_TOKEN_VERIFIER"], "gateway.token_review.verify_token")
        self.assertEqual(values["GATEWAY_AUDIENCE"], "llm-gateway.agent-platform.svc")
        self.assertEqual(values["GATEWAY_SERVICE_ACCOUNT"], "system:serviceaccount:agent-sandboxes:sandbox")
        self.assertEqual(values["GATEWAY_EVIDENCE_BARRIER"], "on")
        self.assertEqual(values["GATEWAY_LOG_CONTENT"], "0")
        self.assertEqual(values["GATEWAY_AUDIT_LOG"], "/var/log/gateway/audit.jsonl")
        volumes = named(pod["volumes"])
        self.assertEqual(values["GATEWAY_CONFIG"], "/etc/gateway/config.json")
        self.assertEqual(volumes[mounts(gw)["/etc/gateway"]]["configMap"]["name"], GATEWAY)
        self.assertEqual(volumes[mounts(gw)["/etc/tls"]]["secret"]["secretName"], "gateway-tls")
        self.assertEqual(values["GATEWAY_LISTEN"], "0.0.0.0:8443")
        for path in ("/tmp", "/var/log/gateway", "/run/gateway"):
            m, = [m for m in gw["volumeMounts"] if m["mountPath"] == path]
            self.assertFalse(m.get("readOnly"))
            directory = volumes[m["name"]]["emptyDir"]
            self.assertIn("sizeLimit", directory)
            if path == "/tmp":
                self.assertEqual(directory["medium"], "Memory")
        review = mounts(gw)["/var/run/secrets/kubernetes.io/serviceaccount"]
        self.assertEqual(volumes[review]["projected"]["sources"], [
            {"serviceAccountToken": {"path": "token", "expirationSeconds": 600}},
            {"configMap": {"name": "kube-root-ca.crt", "items": [{"key": "ca.crt", "path": "ca.crt"}]}}])
        config = json.loads(self.get("ConfigMap", GATEWAY)["data"]["config.json"])
        self.assertEqual(config["dlp_action"], "block")
        self.assertEqual(config["data_classes"], ["internal"])
        self.assertEqual(config["upstreams"], {"local": {"provider": "local-openai", "base_url": "https://10.80.0.20/v1"}})
        pg = self.get("StatefulSet", "postgres")["spec"]
        claim, = pg["volumeClaimTemplates"]
        db, = pg["template"]["spec"]["containers"]
        self.assertEqual(mounts(db)["/var/lib/postgresql/data"], claim["metadata"]["name"])
        self.assertEqual(claim["spec"]["accessModes"], ["ReadWriteOncePod"])
        self.assertIn("ssl=on", db["args"])
        self.assertIn("secretKeyRef", env(db)["POSTGRES_PASSWORD"])

    def test_exact_network_allowlists_and_deny_precedence(self):
        for ns in (PLATFORM, SANDBOXES):
            default = self.get("NetworkPolicy", "default-deny", ns)
            self.assertEqual(default["apiVersion"], "networking.k8s.io/v1")
            self.assertEqual(default["spec"],
                             {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]})
        # Compare whole specs so extra peers, ports, empty rules and additive policies fail.
        sandbox = {"app": "sandbox", SA: "sandbox"}
        gateway = {"app": GATEWAY, SA: GATEWAY}
        pg = {"app": "postgres", SA: "postgres"}
        otel = {"app": OTEL}
        policies = {
            (SANDBOXES, "sandbox"): {
                "endpointSelector": {"matchLabels": sandbox},
                "egress": [tcp(8443, toEndpoints=[{"matchLabels": {NS: PLATFORM, **gateway}}])],
                "egressDeny": [{"toEntities": ["world", "host", "remote-node", "kube-apiserver"]}]},
            (SANDBOXES, "quarantine"): {
                "endpointSelector": {"matchLabels": {"sandbox.agent/quarantined": "true"}},
                "ingressDeny": [{"fromEntities": ["all"]}], "egressDeny": [{"toEntities": ["all"]}]},
            (PLATFORM, GATEWAY): {
                "endpointSelector": {"matchLabels": gateway},
                "ingress": [tcp(8443, fromEndpoints=[{"matchLabels": {NS: SANDBOXES, **sandbox}}])],
                "egress": [tcp(443, toCIDR=["10.80.0.20/32"]), tcp(5432, toEndpoints=[{"matchLabels": pg}]),
                           {"toEntities": ["kube-apiserver"], "toPorts": [{"ports": [
                               {"port": p, "protocol": "TCP"} for p in ("6443", "443")]}]},
                           dns("postgres.agent-platform.svc.cluster.local", "kubernetes.default.svc.cluster.local")]},
            (PLATFORM, "postgres"): {
                "endpointSelector": {"matchLabels": pg},
                "ingress": [tcp(5432, fromEndpoints=[{"matchLabels": gateway}])]},
            (PLATFORM, OTEL): {
                "endpointSelector": {"matchLabels": otel},
                "ingress": [tcp(4317, fromEndpoints=[{"matchLabels": {SA: s}} for s in ("seccheck", "collector")])],
                "egress": [tcp(443, toCIDR=["10.80.0.21/32"])]},
            (PLATFORM, "metadata-senders"): {
                "endpointSelector": {"matchExpressions": [
                    {"key": SA, "operator": "In", "values": ["seccheck", "collector"]}]},
                "egress": [tcp(4317, toEndpoints=[{"matchLabels": otel}]),
                           dns("otel-collector.agent-platform.svc.cluster.local")]},
        }
        for (ns, name), expected in policies.items():
            obj = self.get("CiliumNetworkPolicy", name, ns)
            self.assertNotIn("specs", obj)
            self.assertEqual(obj["spec"], expected, name)
        host = self.get("CiliumClusterwideNetworkPolicy", "sandbox-host-firewall", None)
        self.assertNotIn("specs", host)
        self.assertEqual(host["spec"], {
            "nodeSelector": {},
            "enableDefaultDeny": {"ingress": False, "egress": False},
            "ingressDeny": [{"fromEndpoints": [{"matchLabels": {NS: SANDBOXES}}]}]})
        self.assertEqual(sum(kind.endswith("NetworkPolicy") for kind, _, _ in self.objects), 9)
        for obj in self.objects.values():
            if obj["kind"].startswith("Cilium"):
                self.assertEqual(obj["apiVersion"], "cilium.io/v2")
            self.assertNotRegex(json.dumps(obj).lower(), r"egress-proxy|3128|(?:http|https|all|upstream)_proxy")

    def test_gvisor_seccheck_pair(self):
        job = self.pod("Job", "attempt-001", SANDBOXES)
        self.assertEqual(job["runtimeClassName"], "gvisor")
        runtime = self.get("RuntimeClass", "gvisor", None)
        self.assertEqual(runtime["handler"], "runsc")
        receiver = self.pod("DaemonSet", "seccheck")
        self.assertNotIn("runtimeClassName", receiver)
        for workload in (job, receiver):
            self.assertEqual(workload["nodeSelector"], {"sandbox.node-restriction.kubernetes.io/gvisor": "true"})
            self.assertEqual(workload["nodeSelector"], runtime["scheduling"]["nodeSelector"])
            self.assertEqual(workload["tolerations"], runtime["scheduling"]["tolerations"])
        sensor, = receiver["containers"]
        self.assertIn("/seccheck:", sensor["image"])
        self.assertEqual(sensor["command"], ["/usr/local/bin/seccheck-receiver"])
        self.assertIn("--socket=/run/seccheck/receiver.sock", sensor["args"])
        self.assertEqual(mounts(sensor)["/run/seccheck"], "socket")
        self.assertEqual(env(sensor)["OTEL_EXPORTER_OTLP_ENDPOINT"],
                         "https://otel-collector.agent-platform.svc.cluster.local:4317")
        trace = json.loads((K8S / "node/pod-init.json").read_text())["trace_session"]
        required = json.loads((ROOT / "sensor/gvisor/required.json").read_text())
        self.assertIs(trace["ignore_missing"], False)
        self.assertEqual(trace["sinks"], [{"name": "remote", "ignore_setup_error": False,
                                           "config": {"endpoint": "/run/seccheck/receiver.sock"}}])
        self.assertEqual(trace["points"], [{"name": p, "optional_fields": required["optional_fields"][p],
                                            "context_fields": required["context"]} for p in required["points"]])
        values = json.loads((K8S / "node/hubble-values.json").read_text())
        self.assertIs(values["hostFirewall"]["enabled"], True)
        self.assertIs(values["hubble"]["enabled"], True)
        export = values["hubble"]["export"]["static"]
        self.assertIs(export["enabled"], True)
        self.assertEqual(list(map(json.loads, export["allowList"])), [{"verdict": ["DROPPED", "ERROR"]}])

    def test_siem_metadata_matches_contracts_and_hubble(self):
        cfg, = documents(self.get("ConfigMap", OTEL)["data"]["collector.yaml"])
        transform = cfg["processors"]["transform/metadata"]
        self.assertEqual(transform["error_mode"], "propagate")
        *redactions, keep = transform["log_statements"]
        self.assertEqual(redactions, [
            'delete_matching_keys(resource.attributes, ".*")',
            'delete_matching_keys(scope.attributes, ".*")',
            'set(scope.name, "sandbox")',
            'set(scope.version, "")',
            'set(log.body, "sandbox metadata")',
            'set(log.severity_text, "")',
            'set(log.event_name, "")',
        ])
        prefix = "keep_keys(log.attributes, "
        self.assertTrue(keep.startswith(prefix) and keep.endswith(")"))
        keys = json.loads(keep[len(prefix):-1])
        self.assertIsInstance(keys, list)
        forbidden = {"prompt", "stdout", "content", "path", "command", "cmdline", "authorization"}
        for key in keys:
            self.assertTrue(forbidden.isdisjoint(key.lower().split(".")), key)

        hubble = json.loads((K8S / "node/hubble-values.json").read_text())
        expected = set(hubble["hubble"]["export"]["static"]["fieldMask"])
        for name in ("audit_event", "decision", "action_receipt"):
            schema = json.loads((ROOT / "contracts" / f"{name}.schema.json").read_text())
            for variant in [schema, *schema.get("oneOf", [])]:
                expected.update(variant.get("required", []))
                expected.update(variant.get("properties", {}))
        self.assertCountEqual(keys, expected)

    def test_metadata_only_persistent_queue(self):
        pod = self.pod("Deployment", OTEL)
        c, = pod["containers"]
        volumes = named(pod["volumes"])
        self.assertEqual(c["args"], ["--config=/etc/otel/collector.yaml"])
        config = volumes[mounts(c)["/etc/otel"]]["configMap"]["name"]
        self.assertEqual(config, OTEL)
        cfg, = documents(self.get("ConfigMap", config)["data"]["collector.yaml"])
        self.assertEqual(cfg["service"], {"extensions": ["file_storage"], "pipelines": {"logs": {
            "receivers": ["otlp"], "processors": ["transform/metadata"], "exporters": ["otlp_http/siem"]}}})
        grpc = cfg["receivers"]["otlp"]["protocols"]["grpc"]
        self.assertEqual(grpc["tls"]["client_ca_file"], "/etc/receiver/ca.crt")
        siem = cfg["exporters"]["otlp_http/siem"]
        self.assertEqual(siem["endpoint"], "https://10.80.0.21")
        self.assertEqual(set(siem["tls"]), {"ca_file", "cert_file", "key_file"})
        self.assertIs(siem["sending_queue"]["enabled"], True)
        self.assertEqual(siem["sending_queue"]["storage"], "file_storage")
        self.assertEqual(siem["retry_on_failure"], {"enabled": True, "max_elapsed_time": "0s"})
        storage = cfg["extensions"]["file_storage"]
        self.assertIs(storage["fsync"], True)
        volume = volumes[mounts(c)[storage["directory"]]]
        claim = volume["persistentVolumeClaim"]["claimName"]
        self.assertEqual(self.get("PersistentVolumeClaim", claim)["spec"]["accessModes"], ["ReadWriteOncePod"])
