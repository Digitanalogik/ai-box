"""Outer boundary as an unprivileged VM user: can it use Incus's vsock endpoints or the guest API
without the agent's key? Sends at most one read-only GET /1.0 per endpoint; prints status lines and key names."""
import fcntl, hashlib, json, os, socket, ssl, struct, sys


def http_get(sock, path):
    sock.sendall(f"GET {path} HTTP/1.1\r\nHost: incus\r\nConnection: close\r\n\r\n".encode())
    data = b""
    while len(data) < 1 << 20:
        chunk = sock.recv(65536)
        if not chunk:
            break
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    out = {"status": head.split(b"\r\n", 1)[0].decode("ascii", "replace")}
    try:
        if b"transfer-encoding: chunked" in head.lower():
            body = body.split(b"\r\n", 1)[1].rsplit(b"\r\n0\r\n", 1)[0]
        doc = json.loads(body)
        meta = doc.get("metadata") if isinstance(doc, dict) else None
        out["keys"] = sorted(doc) if isinstance(doc, dict) else type(doc).__name__
        out["metadata"] = sorted(meta) if isinstance(meta, dict) else (len(meta) if isinstance(meta, list) else None)
    except (ValueError, IndexError):
        out["body_bytes"] = len(body)
    return out


def vsock_tls(cid, port):
    out = {"target": f"vsock {cid}:{port}"}
    s = socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM)
    s.settimeout(5)
    try:
        s.connect((cid, port))
    except OSError as e:
        out["connect"] = f"{type(e).__name__} errno={e.errno}"
        return out
    out["connect"] = "ok"
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    try:
        t = ctx.wrap_socket(s)
        out["handshake"] = t.version()
        out["server_cert"] = hashlib.sha256(t.getpeercert(binary_form=True)).hexdigest()[:16]
        out["request"] = http_get(t, "/1.0")  # TLS 1.3 reports a missing client certificate here
    except (ssl.SSLError, OSError) as e:
        out.setdefault("handshake", "failed")
        out["error"] = f"{type(e).__name__}: {getattr(e, 'reason', None) or e}"[:120]
    return out


def local_cid():
    try:
        with open("/dev/vsock", "rb") as f:
            return struct.unpack("I", fcntl.ioctl(f, 0x7B9, struct.pack("I", 0)))[0]
    except OSError as e:
        return f"{type(e).__name__} errno={e.errno}"


def guest_api():
    out = {"target": "/dev/incus/sock"}
    try:
        st = os.stat("/dev/incus/sock")
        out["mode"] = oct(st.st_mode & 0o777)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(5)
        s.connect("/dev/incus/sock")
        out["root"] = http_get(s, "/1.0")
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(5)
        s.connect("/dev/incus/sock")
        out["config"] = http_get(s, "/1.0/config")
    except OSError as e:
        out["error"] = f"{type(e).__name__} errno={e.errno}"
    return out


port = int(sys.argv[1])
cid = local_cid()
report = {"uid": os.getuid(), "local_cid": cid, "host_listener": vsock_tls(2, port),
          "agent_via_local_cid": vsock_tls(1, 8443),
          "agent_via_own_cid": vsock_tls(cid, 8443) if isinstance(cid, int) else None,
          "guest_api": guest_api()}
print(json.dumps(report, indent=1))
