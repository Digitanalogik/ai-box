"""In-process normalization boundary. The actor is never parsed from stdout."""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from uuid import uuid4

from jsonschema import Draft202012Validator

from controller.policy import POLICY_HASH, ROOT, parse

SCHEMA = parse((ROOT / "contracts/audit_event.schema.json").read_bytes())
Draft202012Validator.check_schema(SCHEMA)
VALIDATOR = Draft202012Validator(SCHEMA)


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def uid():
    return uuid4().hex


@dataclass(frozen=True)
class Binding:
    run_id: str
    attempt: int
    task_digest: str
    source_digest: str
    workload_digest: str
    runtime: str
    container_id: str
    pod_uid: str | None = None
    policy_digest: str = POLICY_HASH


def validate(record):
    VALIDATOR.validate(record)
    for field in ("attempt", "sequence", "dropped", "bytes_written"):
        if field in record and type(record[field]) is not int:
            raise ValueError("invalid integer")
    for key in ("occurred_at", "received_at"):
        datetime.strptime(record[key], "%Y-%m-%dT%H:%M:%S.%fZ" if "." in record[key]
                          else "%Y-%m-%dT%H:%M:%SZ")
    if record.get("proof") == "close_write" and record["operation"] != "close_write":
        raise ValueError("inconsistent evidence")
    if record.get("operation") == "close_write" and record["proof"] != "close_write":
        raise ValueError("inconsistent evidence")


class LocalSource:
    """Used by the trusted adapter only, with a new epoch per subscription."""
    def __init__(self, binding, source):
        self.binding = binding
        self.source = source
        self.epoch = uid()
        self.seq = 0

    def emit(self, event, *, occurred_at=None, **data):
        self.seq += 1
        record = dict(schema="sandbox.audit.v1", event_id=uid(), **asdict(self.binding),
                      occurred_at=occurred_at or utc(), received_at=utc(),
                      trust="platform", source=self.source, source_epoch=self.epoch,
                      sequence=self.seq, event=event)
        if data.keys() & record.keys():
            raise ValueError("reserved envelope field")
        record.update(data)
        validate(record)
        return record
