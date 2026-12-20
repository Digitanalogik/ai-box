"""Gateway-side verification. All expected identity fields come from the controller."""
import http.client
import json
import os
import re
import ssl
import stat
from pathlib import Path
from typing import Callable

POD_UID = "authentication.kubernetes.io/pod-uid"
VERSION = "authentication.k8s.io/v1"
JWT = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
SERVICE_ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")


def read_token(path):
    # Kubernetes rotates projected files via symlinks in a trusted, read-only mount.
    with open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NONBLOCK)) as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError("projected token must be a regular file")
        token = source.read(16385).decode("ascii")
    if len(token) > 16384 or not JWT.fullmatch(token):
        raise ValueError("invalid projected token")
    return token


def _invalid_constant(value):
    raise ValueError("invalid JSON constant")


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate response field")
    return result


def _review(spec):
    context = ssl.create_default_context(cafile=str(SERVICE_ACCOUNT / "ca.crt"))
    conn = http.client.HTTPSConnection("kubernetes.default.svc", context=context, timeout=5)
    try:
        conn.request("POST", "/apis/" + VERSION + "/tokenreviews",
                     json.dumps({"apiVersion": VERSION, "kind": "TokenReview", "spec": spec}),
                     {"Authorization": "Bearer " + read_token(SERVICE_ACCOUNT / "token"),
                      "Content-Type": "application/json"})
        with conn.getresponse() as response:
            if response.status not in (200, 201):
                return None
            body = response.read(65537)
            if len(body) > 65536 or response.length:
                return None
            return json.loads(body, object_pairs_hook=_unique, parse_constant=_invalid_constant)
    finally:
        conn.close()


def verify_token(token: str, *, audience: str, pod_uid: str, service_account: str,
                 sandbox_id: str, attempt: int,
                 is_active: Callable[[str, int, str], bool]) -> bool:
    """Require a fresh review and a current (sandbox, attempt, Pod UID) binding.

    service_account is the full system:serviceaccount:namespace:name username.
    No token-derived claims or cached approvals are used for the lookup.
    """
    try:
        if (type(attempt) is not int or attempt < 1
                or not all(isinstance(s, str) and s and s == s.strip()
                           for s in (audience, pod_uid, sandbox_id, service_account))
                or not re.fullmatch(r"system:serviceaccount:[a-z0-9-]+:[a-z0-9.-]+", service_account)
                or len(token) > 16384 or not JWT.fullmatch(token)):
            return False
        result = _review({"token": token, "audiences": [audience]})
        status = result["status"]
        user = status["user"]
        return (result["apiVersion"] == VERSION and result["kind"] == "TokenReview"
                and status["authenticated"] is True and "error" not in status
                and status["audiences"] == [audience]
                and user["username"] == service_account
                and user["extra"][POD_UID] == [pod_uid]
                and is_active(sandbox_id, attempt, pod_uid) is True)
    except Exception:
        # Never log credentials, review bodies, or backend exception text.
        return False
