"""As nobody: present a throwaway self-signed client certificate to incusd's vsock listener; one GET /1.0."""
import socket, ssl, subprocess, sys, tempfile
d = tempfile.mkdtemp()
subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-384", "-nodes", "-subj",
                "/CN=root@ib-probe", "-days", "1", "-keyout", d + "/k.pem", "-out", d + "/c.pem"],
               check=True, capture_output=True)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
ctx.load_cert_chain(d + "/c.pem", d + "/k.pem")
s = socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM)
s.settimeout(5)
s.connect((2, int(sys.argv[1])))
t = ctx.wrap_socket(s)
t.sendall(b"GET /1.0 HTTP/1.1\r\nHost: incus\r\nConnection: close\r\n\r\n")
print("any-cert:", t.version(), t.recv(4096).split(b"\r\n", 1)[0].decode())
