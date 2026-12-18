#!/bin/sh
# Guest (golden template build copy): build the pinned Hermes image, then record
# provenance with python3/pip only. No Hermes code runs here (C5).
set -eu
IMG=agent-sandbox/harness-hermes:dev
cd /root/build-27d9844
start=$(date +%s)
docker build -t "$IMG" --build-arg HERMES_VERSION=0.19.0 \
    -f images/harnesses/hermes/Dockerfile images/harnesses > /root/hermes-build.log 2>&1
echo "build ok in $(( $(date +%s) - start )) s"
docker image inspect "$IMG" --format 'image {{.Id}} size {{.Size}}'
docker run --rm --network none --entrypoint python3 "$IMG" -I -c '
import base64, hashlib, importlib.metadata as m, pathlib
d = m.distribution("hermes-agent")
rows, bad = [], 0
for f in d.files:
    if f.hash is None:
        continue
    data = pathlib.Path(f.locate()).read_bytes()
    h = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    bad += h != f.hash.value
    p = str(f)
    if not p.startswith(("hermes_agent-", "../")):
        rows.append(p + "," + f.hash.mode + "=" + f.hash.value)
digest = hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()
print("hermes-agent", d.version, "hashed files", len(rows), "mismatches", bad, "package-record sha256", digest)
'
docker run --rm --network none --entrypoint python3 "$IMG" -m pip freeze --all > /root/hermes-freeze.txt
echo "pip freeze: $(wc -l < /root/hermes-freeze.txt) packages"
docker run --rm --network none --entrypoint sh "$IMG" -c '
python3 --version
stat -c "%U:%G %a %F %n" /usr/local/bin/hermes /opt/sandbox/harnesses/hermes/run.sh /opt/sandbox/harnesses/launcher.py
sha256sum /opt/sandbox/harnesses/hermes/run.sh /opt/sandbox/harnesses/launcher.py
id'
docker images --no-trunc --format '{{.Repository}}:{{.Tag}} {{.ID}}'
