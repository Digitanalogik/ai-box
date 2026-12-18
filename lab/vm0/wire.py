"""Claude VM-0 decoder subset, gVisor tag release-20261207.4.
Decode lab frames in memory only. Do not export the decoded object.
No endpoint, raw-frame storage or authorization capability.
"""
import hashlib
import ipaddress
import struct

MAX_FRAME = 1 << 20          # bytes per frame accepted from the sink
MAX_STR = 4096               # characters kept from any decoded string
MAX_DEPTH = 4
HEADER = struct.Struct("<HHI")
TYPES = {1: "CONTAINER_START", 2: "SENTRY_CLONE", 3: "SENTRY_EXEC",
         4: "SENTRY_EXIT_NOTIFY_PARENT", 5: "SENTRY_TASK_EXIT", 6: "SYSCALL_RAW",
         7: "SYSCALL_OPEN", 8: "SYSCALL_CLOSE", 9: "SYSCALL_READ", 10: "SYSCALL_CONNECT",
         11: "SYSCALL_EXECVE", 12: "SYSCALL_SOCKET", 34: "SYSCALL_WRITE"}

CRED = {1: ("real_uid", "u"), 2: ("effective_uid", "u"), 3: ("saved_uid", "u"),
        4: ("real_gid", "u"), 5: ("effective_gid", "u"), 6: ("saved_gid", "u")}
CTX = {1: ("time_ns", "i"), 2: ("thread_id", "i"), 3: ("thread_start_time_ns", "i"),
       4: ("thread_group_id", "i"), 5: ("thread_group_start_time_ns", "i"),
       6: ("container_id", "s"), 7: ("credentials", CRED), 8: ("cwd", "s"),
       9: ("process_name", "s"), 10: ("parent_thread_group_id", "i"),
       11: ("is_exec_session", "b")}
EXIT = {1: ("result", "i"), 2: ("errorno", "i")}
SCHEMAS = {
    1: {1: ("context_data", CTX), 2: ("id", "s"), 3: ("cwd", "s"), 4: ("args", "args"),
        5: ("env", "env"), 6: ("terminal", "b")},
    6: {1: ("context_data", CTX), 2: ("exit", EXIT), 4: ("sysno", "u"), 5: ("arg1", "u"),
        6: ("arg2", "u"), 7: ("arg3", "u"), 8: ("arg4", "u"), 9: ("arg5", "u"), 10: ("arg6", "u")},
    7: {1: ("context_data", CTX), 2: ("exit", EXIT), 3: ("sysno", "u"), 4: ("fd", "i"),
        5: ("fd_path", "s"), 6: ("pathname", "s"), 7: ("flags", "u"), 8: ("mode", "u")},
    8: {1: ("context_data", CTX), 2: ("exit", EXIT), 3: ("sysno", "u"), 4: ("fd", "i"),
        5: ("fd_path", "s")},
    9: {1: ("context_data", CTX), 2: ("exit", EXIT), 3: ("sysno", "u"), 4: ("fd", "i"),
        5: ("fd_path", "s"), 6: ("count", "u"), 7: ("has_offset", "b"), 8: ("offset", "i"),
        9: ("flags", "u")},
    34: {1: ("context_data", CTX), 2: ("exit", EXIT), 3: ("sysno", "u"), 4: ("fd", "i"),
         5: ("fd_path", "s"), 6: ("count", "u"), 7: ("has_offset", "b"), 8: ("offset", "i"),
         9: ("flags", "u")},
    # points/syscall.proto at release-20261207.4: Connect, Execve and Socket.
    10: {1: ("context_data", CTX), 2: ("exit", EXIT), 3: ("sysno", "u"), 4: ("fd", "i"),
         5: ("fd_path", "s"), 6: ("address", "addr")},
    11: {1: ("context_data", CTX), 2: ("exit", EXIT), 3: ("sysno", "u"), 4: ("fd", "i"),
         5: ("fd_path", "s"), 6: ("pathname", "s"), 7: ("argv", "args"), 8: ("envv", "env"),
         9: ("flags", "u")},
    12: {1: ("context_data", CTX), 2: ("exit", EXIT), 3: ("sysno", "u"), 4: ("domain", "i"),
         5: ("type", "i"), 6: ("protocol", "i")},
}


def sockaddr(raw):
    """Family, port and IP of a raw sockaddr. A Unix socket path is never kept."""
    fam = int.from_bytes(raw[:2], "little") if len(raw) >= 2 else None
    if fam == 2 and len(raw) >= 8:
        return {"family": "inet", "port": int.from_bytes(raw[2:4], "big"),
                "ip": str(ipaddress.IPv4Address(raw[4:8]))}
    if fam == 10 and len(raw) >= 24:
        return {"family": "inet6", "port": int.from_bytes(raw[2:4], "big"),
                "ip": str(ipaddress.IPv6Address(raw[8:24]))}
    if fam == 1:
        return {"family": "unix", "abstract": len(raw) > 2 and raw[2] == 0}
    return {"family": None if fam is None else f"af{fam}"}


def varint(buf, i):
    shift = value = 0
    while True:
        if i >= len(buf):
            raise ValueError("truncated varint")
        byte = buf[i]
        i += 1
        if shift == 63 and byte > 1:
            raise ValueError("varint overflow")
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, i
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def wire_fields(buf):
    """One protobuf message level as (field, wire type, value). Bounded by len(buf)."""
    i, out = 0, []
    while i < len(buf):
        key, i = varint(buf, i)
        field, wtype = key >> 3, key & 7
        if len(out) >= 512 or field >= 1 << 29:
            raise ValueError("field bound")
        if field == 0:
            raise ValueError("field number 0")
        if wtype == 0:
            value, i = varint(buf, i)
        elif wtype in (1, 5):
            width = 8 if wtype == 1 else 4
            if i + width > len(buf):
                raise ValueError("truncated fixed field")
            value, i = bytes(buf[i:i + width]), i + width
        elif wtype == 2:
            size, i = varint(buf, i)
            if i + size > len(buf):
                raise ValueError("truncated length-delimited field")
            value, i = bytes(buf[i:i + size]), i + size
        else:
            raise ValueError(f"unsupported wire type {wtype}")
        out.append((field, wtype, value))
    return out


def signed(value):
    return value - (1 << 64) if value >= 1 << 63 else value


def decode(buf, schema, depth=0):
    if depth > MAX_DEPTH:
        raise ValueError("nesting too deep")
    out, args, env = {}, [], 0
    for field, wtype, value in wire_fields(buf):
        spec = schema.get(field)
        if spec is None:
            raise ValueError("unknown field")
        name, kind = spec
        if name in out:
            raise ValueError("duplicate scalar")
        if isinstance(kind, dict):
            if wtype != 2:
                raise ValueError(f"{name}: expected a message")
            out[name] = decode(value, kind, depth + 1)
        elif kind == "addr":
            if wtype != 2:
                raise ValueError(f"{name}: expected bytes")
            out[name] = sockaddr(value)
        elif kind in ("s", "args", "env"):
            if wtype != 2:
                raise ValueError(f"{name}: expected bytes")
            if kind == "args":
                args.append(value)  # raw bytes: a long or binary argument is legal, never decoded
            elif kind == "env":
                env += 1          # environment values are never stored
            elif len(value) > MAX_STR:
                raise ValueError("oversized string")
            else:
                out[name] = value.decode("utf-8")[:MAX_STR]
        else:
            if wtype != 0:
                raise ValueError(f"{name}: expected a varint")
            out[name] = signed(value) if kind == "i" else bool(value) if kind == "b" else value
    if args:                      # command lines are digested, not stored (D56)
        out["argc"] = len(args)
        out["args_sha256"] = hashlib.sha256(b"\0".join(args)).hexdigest()
    if env:
        out["env_count"] = env
    return out


def decode_frame(data):
    """Return (header dict or None, type name, fields or None, error or None)."""
    if type(data) is not bytes or len(data) > MAX_FRAME:
        return None, "INVALID", None, "frame bound"
    if len(data) < HEADER.size:
        return None, "INVALID", None, "frame shorter than the 8-byte header"
    size, mtype, dropped = HEADER.unpack_from(data)
    header = {"size": size, "type": mtype, "dropped": dropped}
    if size != HEADER.size or size >= len(data):
        return header, "INVALID", None, "unexpected header or missing payload"
    name = TYPES.get(mtype, f"TYPE_{mtype}")
    schema = SCHEMAS.get(mtype)
    if schema is None:
        return header, name, None, "unsupported message"
    try:
        fields = decode(memoryview(data)[size:], schema)
    except (ValueError, IndexError) as exc:
        return header, name, None, f"decode: {exc}"[:200]
    if mtype in (6, 7, 8, 9, 10, 11, 12, 34):
        fields["phase"] = "exit" if "exit" in fields else "enter"
        if "exit" in fields:
            fields["exit"].setdefault("result", 0)
            fields["exit"].setdefault("errorno", 0)
    return header, name, fields, None
