#!/bin/sh
# Transport-level reachability of the host's vsock listener from inside the VM; nothing is sent.
port=${1:-45447}
for u in root nobody; do
  su -s /bin/sh "$u" -c "python3 -c 'import socket; s = socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM); s.settimeout(3); s.connect((2, $port)); print(\"connected\"); s.close()'" 2>&1 | tail -1 | sed "s/^/$u: /"
done
ls -la /run/incus_agent/ 2>&1 | head -8
