"""Bounded type checks for synthetic VM-0a observations. Pure; no I/O."""
import hashlib
import json
import re

MAX_ITEMS = 64            # entries in any list
MAX_TEXT = 256            # characters in any accepted string
MAX_INT = (1 << 63) - 1

HEX64 = re.compile(r"[0-9a-f]{64}")
HEX128 = re.compile(r"[0-9a-f]{128}")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
TOKEN = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
MAC = re.compile(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}")
FINGERPRINT = re.compile(r"SHA256:[A-Za-z0-9+/]{43}")

# Lifecycle facts come only from "host" or "controller" records (see
# lifecycle.SOURCE). Sandbox frames are the evidence under test; workload and
# guest material is never a decision input.


def is_int(value, lo=0, hi=MAX_INT):
    return type(value) is int and lo <= value <= hi


def is_text(value, pattern=None, limit=MAX_TEXT):
    if type(value) is not str or not 0 < len(value) <= limit:
        return False
    return pattern is None or pattern.fullmatch(value) is not None


def is_list(value, limit=MAX_ITEMS):
    return type(value) is list and len(value) <= limit


def is_dict(value):
    return type(value) is dict


def has_keys(obj, required, optional=()):
    """Exact schema: every required key, nothing outside required | optional."""
    if type(obj) is not dict:
        return False
    names = set(obj)
    return set(required) <= names <= set(required) | set(optional)


def canonical(obj):
    """Canonical JSON bytes for digests. Raises on non-JSON values."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode()


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def window_digest(frames):
    """Length-prefixed SHA-256 over raw frames, so boundaries are bound too."""
    h = hashlib.sha256()
    for frame in frames:
        h.update(len(frame).to_bytes(4, "big"))
        h.update(frame)
    return h.hexdigest()
