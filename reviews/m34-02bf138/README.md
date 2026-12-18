# M3.4 DeepSeek Harness feasibility without a model

These scripts belong to [M3.4](../../docs/ROADMAP.md#56-tagged-harness-benchmark). On base revision `02bf138`, they check the DeepSeek Harness (dsh) wrapper in [`images/harnesses/deepseek/`](../../images/harnesses/deepseek/). The checks run before the shared adapter wiring and before any GPU window. They show three things:

- The pinned release builds without package scripts and matches the upstream tag.
- The intended profile composes.
- dsh's first model request goes only to the configured endpoint, with the `coder` alias and a 2,048-token cap, in a form the gateway accepts.

No model, key or network is involved.

**Upstream pin.** npm `@deepseek-ai/dsh@0.3.0-rc.4` corresponds to tag `dsh-v0.3.0-rc.4`, commit `22a53e17f6b4c38096bfa655da76c46f2f9887b3`. The npm package carries no commit reference or provenance attestation. The wrapper runs `dsh --profile headless` with the [overlay](../../images/harnesses/deepseek/sandbox.cordis.yml). The overlay sets one model route to the per-run gateway with a 65,536-token context. It keeps the dsh default tools except web_search and web_fetch (D10). It turns off the title request, automatic summaries, project instruction files, the official DeepSeek routes, uploads and telemetry. The wrapper uses `danger-full-access`, which skips the dsh sandbox and its approvals. The container is the boundary, as for Pi and Hermes.

| Script | Where | Purpose |
|---|---|---|
| [`npm_vs_tag.py`](npm_vs_tag.py) | inside the image, VM | Compares every installed `@deepseek-ai` package's `src/` and bundle patch with the tag, byte for byte. |
| [`startup_probe.py`](startup_probe.py) | inside the image, VM | Starts dsh with the wrapper's flags against a loopback stub that records each request's shape and answers HTTP 400. Also captures the composed tree and checks that `run.sh` refuses a workspace `.env`. |
| [`dsh_startup.sh`](dsh_startup.sh) | VM root | Runs the probe with the held container's hardening and passes the captured request through the gateway's `rebuild_openai` and DLP scan. |

## Preliminary host observation (2026-12-18, data only)

On the host, the published tarballs of the internal dependency closure were fetched as data with a registry cutoff of `2026-12-18T00:00:00Z`. Nothing was installed or run. 368 of 370 packages matched the tag: 3,808 files, no differences, equal versions. The two others, `@deepseek-ai/libreoffice-kit` 0.2.5 and `-linux-x64-glibc` 0.2.4, are not built in the repository. Their sha512 integrity matches the tag's `pnpm-lock.yaml`, and they have no install scripts. The built `lib/` was not compared. Third-party packages resolve through npm and differ from the tag's lockfile at least for `@earendil-works/pi-ai`: npm gives 1.10.0, while the lockfile has 1.9.0 plus a patch that affects only Gemini. Treat this as preliminary; the VM step below checks the installed tree. The probe was smoke-tested on the host with a stand-in client, not dsh. A body in pi-ai's shape passed `rebuild_openai` with `max_tokens` 2,048.

## 1. Host: stage Node.js and the tag sources

Keep these files outside the checkout. Verify the Node.js checksums with the [release keys](https://github.com/nodejs/node#release-keys).

```bash
mkdir -p ~/stage/m34 && cd ~/stage/m34
for f in node-v24.24.0-linux-x64.tar.gz SHASUMS256.txt SHASUMS256.txt.asc; do curl -fsSLO "https://nodejs.org/dist/v24.24.0/$f"; done
gpg --verify SHASUMS256.txt.asc SHASUMS256.txt
grep ' node-v24.24.0-linux-x64.tar.gz$' SHASUMS256.txt && sha256sum node-v24.24.0-linux-x64.tar.gz
# expect dde10a3a9dc4b3a942ecd0aef322dd9ed3ad869eebe7988cfba8101efd6ea937 twice
git clone --depth 1 --branch dsh-v0.3.0-rc.4 https://github.com/deepseek-ai/deepseek-harness dsh-src
git -C dsh-src rev-parse HEAD   # expect 22a53e17f6b4c38096bfa655da76c46f2f9887b3
git -C dsh-src archive -o dsh-22a53e1-src.tar HEAD apps packages vendor native
```

## 2. Preparation VM: build the image (online, owner action)

Copy a stopped template that holds the base and verifier images, for example `agent-sandbox-golden-01`. Switch its `eth0` to the `agent-sandbox-online` ACL, as for the Hermes image. Use `incus config device override` instead of `set` if `eth0` comes from a profile. Add the two `DOCKER-USER` rules from [testing.md §2](../../docs/testing.md#2-one-time-incus-host-setup-ubuntu-2604). Remove them after the build.

```bash
PREP=local:agent-sandbox-golden-02
incus copy local:agent-sandbox-golden-01 "$PREP"
incus config show "$PREP" --expanded | grep -A4 'eth0:'
incus config device set "$PREP" eth0 security.acls=agent-sandbox-online
incus start "$PREP"
incus exec "$PREP" -- mkdir -p /root/p21
git archive HEAD | incus exec -T "$PREP" -- tar xmof - -C /root/p21
incus file push --uid 0 --gid 0 ~/stage/m34/node-v24.24.0-linux-x64.tar.gz "$PREP/root/p21/images/harnesses/"
incus exec --cwd /root/p21 "$PREP" -- docker build -t agent-sandbox/harness-deepseek:dev \
    --build-arg DEEPSEEK_VERSION=0.3.0-rc.4 -f images/harnesses/deepseek/Dockerfile images/harnesses
incus exec "$PREP" -- docker image inspect -f '{{.Id}}' agent-sandbox/harness-deepseek:dev
incus exec "$PREP" -- rm /root/p21/images/harnesses/node-v24.24.0-linux-x64.tar.gz
incus stop "$PREP"
incus config device set "$PREP" eth0 security.acls=agent-sandbox-offline
incus snapshot create "$PREP" deepseek-build-<sha>
```

Record the build log, the image ID and the tree head. The build ran `dsh --version` once, as the Pi build runs `pi --version`. Check template ancestry (C5).

## 3. NIC-less run copy: provenance and startup

```bash
VM=local:ib-dsh-01
incus copy --ephemeral local:agent-sandbox-golden-02/deepseek-build-<sha> "$VM"
incus config device remove "$VM" eth0
incus config device add "$VM" eth0 none
incus start "$VM"
incus exec "$VM" -- mkdir -p /root/dsh-src
incus exec -T "$VM" -- tar -xf - -C /root/dsh-src < ~/stage/m34/dsh-22a53e1-src.tar
incus exec --cwd /root/p21 "$VM" -- docker run --rm --network none -v /root/dsh-src:/src:ro \
    -v /root/p21/reviews/m34-02bf138:/m34:ro --entrypoint python3 agent-sandbox/harness-deepseek:dev \
    -I -B /m34/npm_vs_tag.py /opt/dsh /src
incus exec --cwd /root/p21 "$VM" -- sh reviews/m34-02bf138/dsh_startup.sh agent-sandbox/harness-deepseek:dev runsc
```

Import the printed evidence directory as content with `cat`, then stop the copy. Require:

- **Provenance.** Exit 0, no `different` entries, and `not_in_tag` containing only the two LibreOffice kit packages.
- **Image.** Version `0.3.0-rc.4`, Node `v24.24.0` and an `rg` binary are present. Record the pi-ai version and the lockfile hash.
- **Composed tree.** Every overlay row is in effect, and the dump warns of no unmatched patch target.
- **Startup.**
  - `rc` is 1 because the stub refused, and `timed_out` is false.
  - Every request is `POST /v1/chat/completions` with a virtual bearer key, `key_in_body` false, model `coder`, `max_completion_tokens` 2,048 and no reasoning fields.
  - There is one request, unless retries are recorded.
  - Record `tasks_max` against nproc 32 and `rss_max_kib` against 512 MiB.
  - `workspace_entries` and `startup_logs` are empty.
  - `first_request_ms` is the startup time. The `tools` list is the tool inventory for the protocol record.
- **Gateway.** `allowed` true, `max_tokens` 2,048, no DLP findings.
- **`.env`.** `rc` 4 with `workspace_dotenv`, and `new_dsh_homes` 0.

## Next

After M3.3's shared edits merge, add `deepseek` to the registry, the launcher, `RELAY_HARNESSES`, the wrapper lint (rc versions, Node checksum, npm pin) and the tests. Then pilot S1 with the host relay in a GPU window (`--harness deepseek`), followed by S1–S4.
