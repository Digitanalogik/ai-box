"""VM-0a ownership/2: one fresh, journaled authorization for one read-only copy.

vm0a-ownership/1 stays an ordering fixture. Its five fields show that a check
came after the second case and nothing more, and prefix_gate's COLLECT stays
advisory. This module models what could authorize the single simulated copy
instead. Pure functions over synthetic records: nothing runs, reads or copies.

Time model after T2, when both capture receipts are held:

  T3a prepare    Recompute the validated prefix and the plan digest. The basis
                 binds attempt, allocation, owner nonce, host key, measured
                 approval, target, the separately reserved canary executable
                 digest, the ordered pair, the private window digests and the
                 capture receipts. It pins the last sequence number and the
                 digest of all evidence so far, and names no later receipt.
  T3b challenge  The controller journals one single-use challenge per attempt
                 (ISSUE) before handing it out. Boot ID, monotonic start and a
                 hard deadline DEADLINE_NS later are its own clock readings.
  T3c authorize  A fresh ownership read and a second isolation and management
                 check, both bound to that challenge, from the observer and
                 channel epoch named by trusted input, received strictly after
                 the challenge and no later than the deadline.
  T3d consume    One check-and-consume on the controller-owned ledger. Only a
                 committed CONSUME releases the one read request, addressed by
                 the immutable VM ID.
  T4  copy       The typed copy receipt echoes the authorization and the
                 consumption digests. The accepted receipt is journaled (RECEIPT).
  T5  appraise   bound.assess plus a recomputation of the prefix, the basis, the
                 authorization, the ledger chain and the copy receipt.

Use start and step with the latest controller-owned state. A single serialized
owner must install each returned world before publishing any output. Calling
a pure function on two copies of a previous world does not provide exclusion.
issue, consume and commit are controller internals. A proposal is never a
wire message. This model permits at most one simulated request per attempt
under those assumptions. There is no guarantee of delivery. The five-second
window includes the consume timestamp. A later receipt cannot renew it.

Trust boundary. Trusted inputs are passed separately and never read from a
payload: trust (observer, channel epoch, boot ID, controller instance), the
controller's clock stamps, the reserved canary executable digest and the ledger
with its separately kept anchor. The ownership read, the recheck and the copy
receipt are untrusted until they bind. Records have exact keys and strict
types. No payload boolean is taken as proof of authentication, freshness or
persistence. In the ownership/2 records the only booleans read are the
measured forwarding flags, which the existing isolation rules require to be
false. Records that arrive as bytes go through load(), which also rejects
duplicate keys and non-canonical encodings.

What this fake cannot prove:
  - that the observer, its channel or the controller are authentic. Identity
    and epoch are test inputs; nothing is signed and no crypto is invented.
  - that the ledger is atomic or durable. One pure value and a compare-and-swap
    on its anchor stand in for a store with ordered, synced writes. A
    consistent rollback of journal and anchor together is not detectable here;
    the anchor must be monotonic and kept apart from the journal.
  - that the clock is monotonic, that a reboot changes the boot ID or that a
    deadline was enforced. Stamps are inputs; no timer runs. A timeout is never
    evidence that something did not happen.
  - that the observer really read anything after the challenge, or that the
    challenge ID was unpredictable. Only binding and receive stamps are checked.
  - that the copy was read-only, complete or the only one, or that a lost
    response means no copy took place. That is why the only continuation is
    PRESERVE. The single request is the model's own emission; a lower layer
    that retries on its own is outside the model.
  - that the canary executable digest was measured. It is a reserved input;
    no existing observation measures the executable.
"""
import copy
import json

from lab.vm0 import bound, isolation, lifecycle
from lab.vm0.pair import CASES
from lab.vm0.reasons import REASONS, Findings
from lab.vm0.strict import (FINGERPRINT, HEX64, MAC, TOKEN, UUID, canonical, digest, has_keys,
                            is_int, is_list, is_text)

DEADLINE_NS = 5_000_000_000            # challenge to consumption, hard
MAX_NS = 1 << 62
MAX_ENTRIES = 256
MAX_RECORD = 1 << 16
GENESIS = "0" * 64

TRUST = ("observer", "channel_epoch", "boot_id", "instance")
STAMP = ("boot_id", "t_ns")
BASIS = ("schema", "attempt_id", "planned_name", "vm_id", "host_key_fp", "owner_nonce",
         "plan_sha256", "approval_sha256", "target_sha256", "canary_sha256", "pair",
         "captures_sha256", "after_seq", "evidence_sha256", "context_sha256")
PAIR = ("case", "seq", "case_attempt_id", "runtime_id", "source_epoch", "window_ref",
        "window_sha256")
CONTEXT = ("inet_mac", "mgmt_mac", "before")
PREPARED = ("status", "basis", "context", "reasons", "label")
CHALLENGE = ("schema", "challenge_id", "basis_sha256", "attempt_id", "vm_id", "observer",
             "channel_epoch", "boot_id", "instance", "issued_ns", "deadline_ns")
OWNER_READ = ("schema", "challenge_sha256", "observer", "channel_epoch", "vm_id", "name",
              "owner_nonce", "host_key_fp")
RECHECK = ("schema", "challenge_sha256", "observer", "channel_epoch", "id", "cut", "after",
           "channel", "identity")
AUTHORIZATION = ("schema", "basis", "challenge_sha256", "owner_read_sha256", "recheck_sha256",
                 "observer", "channel_epoch", "boot_id", "instance", "issued_ns", "deadline_ns",
                 "owner_read_ns", "recheck_ns", "authorized_ns")
COPY_RECEIPT = ("schema", "attempt_id", "vm_id", "plan_sha256", "authorization_sha256",
                "consumption_sha256", "transport_rc", "guest_manifest", "host_copy")
MANIFEST = ("files", "bytes", "sha256")
REQUEST = ("verb", "id", "authorization_sha256", "consumption_sha256")
ANCHOR = ("generation", "head_sha256")
ENTRY_BASE = ("schema", "index", "prev_sha256", "op", "attempt_id", "instance")
ENTRY = {"ISSUE": ENTRY_BASE + ("challenge_id", "challenge_sha256", "basis_sha256", "vm_id",
                                "boot_id", "t_ns"),
         "CONSUME": ENTRY_BASE + ("vm_id", "challenge_sha256", "authorization_sha256", "boot_id",
                                  "t_ns"),
         "RECEIPT": ENTRY_BASE + ("consumption_sha256", "copy_receipt_sha256"),
         "BLOCK": ENTRY_BASE}
GRAMMAR = ("ISSUE", "CONSUME", "RECEIPT")       # per attempt, optionally ended by one BLOCK
HELD = ("canary_sha256", "challenge", "owner_read", "owner_read_stamp", "recheck",
        "recheck_stamp", "authorize_stamp", "copy_receipt", "ledger")

PHASES = ("READY", "CHALLENGED", "AUTHORIZED", "REQUESTED", "COPIED", "PRESERVE_ONLY")
CONTROLLER = ("instance", "phase", "challenge", "authorization", "request", "consumed_ns",
              "reasons", "trust_sha256", "evidence")
WORLD = ("schema", "prepared", "ledger", "controller", "inflight")
EVENTS = {"challenge": ("kind", "challenge_id", "stamp"),
          "authorize": ("kind", "owner_read", "owner_read_stamp", "recheck", "recheck_stamp",
                        "stamp"),
          "consume": ("kind", "stamp"),
          "response": ("kind", "copy_receipt", "stamp"),
          "lost": ("kind", "stamp"),
          "interrupt": ("kind",),
          "restart": ("kind", "fault")}
# "inflight" marks the last append for fault injection AFTER commit. A lost
# journal write cannot rewind the independently observed anchor. Losing both
# together is outside this model. Before commit there is no released proposal.
FAULTS = ("none", "lost_write", "journal_ahead", "torn", "journal_behind")
READY_GATES = {"reservation": "BOUND", "allocation": "BOUND", "preflight": "BOUND",
               "start": "NOT_RUN", "capture": "BOUND", "ownership": "MISSING"}
INVARIANTS = dict(lifecycle.INVARIANTS, live_collection_authorized=False, actual_collection=False)
CHECKS = ("basis", "authorization", "ledger", "consumption", "copy")
STATUS = ("HOLD", "ALLOW", "BLOCKED", "COMPLETE_PENDING_REVIEW", "INCOMPLETE")
OWNERSHIP = ("CONSUMED_ONCE", "NOT_BOUND")
PRESERVE = {"verb": "PRESERVE"}
same = bound.same


# Strict values ----------------------------------------------------------------

def _sha(obj):
    try:
        return digest(obj)
    except (TypeError, ValueError, RecursionError):
        return None


def _hex(value):
    return is_text(value, HEX64, 64)


def _ns(value):
    return is_int(value, 1, MAX_NS)


def load(raw):
    """A record that arrives as bytes: canonical JSON, no duplicate keys, finite numbers only."""
    if type(raw) is not bytes or len(raw) > MAX_RECORD:
        return None

    def pairs(items):
        if len({k for k, _ in items}) != len(items):
            raise ValueError("duplicate key")
        return dict(items)

    def constant(name):
        raise ValueError(name)
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant)
        return obj if canonical(obj) == raw else None
    except (UnicodeDecodeError, ValueError, TypeError, RecursionError):
        return None


def trust_ok(trust):
    return (has_keys(trust, TRUST) and is_text(trust["observer"], TOKEN)
            and is_int(trust["channel_epoch"], 1, 1 << 31) and is_text(trust["boot_id"], UUID, 36)
            and is_text(trust["instance"], TOKEN))


def _stamp_ok(stamp, boot_id):
    return has_keys(stamp, STAMP) and same(stamp["boot_id"], boot_id) and _ns(stamp["t_ns"])


def _pair_ok(p):
    return (has_keys(p, PAIR) and type(p["case"]) is str and p["case"] in CASES
            and is_int(p["seq"], 1, 1 << 20) and is_text(p["case_attempt_id"], TOKEN)
            and _hex(p["runtime_id"]) and is_int(p["source_epoch"], 1, 1 << 31)
            and is_text(p["window_ref"], TOKEN) and _hex(p["window_sha256"]))


def basis_ok(b):
    """Exact keys, strict types and distinct identities of a basis."""
    if not has_keys(b, BASIS) or b["schema"] != "vm0a-basis/1":
        return False
    digests = ("plan_sha256", "approval_sha256", "target_sha256", "canary_sha256",
               "captures_sha256", "evidence_sha256", "context_sha256")
    if not (is_text(b["attempt_id"], TOKEN) and same(b["planned_name"], "vm0a-" + b["attempt_id"])
            and is_text(b["vm_id"], UUID, 36) and is_text(b["host_key_fp"], FINGERPRINT, 50)
            and _hex(b["owner_nonce"]) and all(_hex(b[k]) for k in digests)
            and is_int(b["after_seq"], 1, 1 << 20)):
        return False
    if len({b["target_sha256"], b["canary_sha256"], b["approval_sha256"]}) != 3:
        return False                                   # executable, target and approval differ
    pair = b["pair"]
    if not is_list(pair, 2) or len(pair) != 2 or not all(_pair_ok(p) for p in pair):
        return False
    first, second = pair
    if not first["seq"] < second["seq"] == b["after_seq"]:
        return False                                   # ordered, and the second case is last
    return not any(same(first[k], second[k]) for k in PAIR)


def _context_ok(c):
    return (has_keys(c, CONTEXT) and is_text(c["inet_mac"], MAC, 17)
            and is_text(c["mgmt_mac"], MAC, 17) and type(c["before"]) is dict)


def _prepared_ok(p):
    return (has_keys(p, PREPARED) and p["status"] == "READY" and basis_ok(p["basis"])
            and same(p["reasons"], []) and p["label"] == "SIMULATED"
            and _context_ok(p["context"]) and same(_sha(p["context"]), p["basis"]["context_sha256"]))


def authorization_ok(a):
    """Exact keys, strict types and internal order of a vm0a-ownership/2 record."""
    times = ("issued_ns", "deadline_ns", "owner_read_ns", "recheck_ns", "authorized_ns")
    return (has_keys(a, AUTHORIZATION) and a["schema"] == "vm0a-ownership/2"
            and basis_ok(a["basis"])
            and all(_hex(a[k]) for k in ("challenge_sha256", "owner_read_sha256", "recheck_sha256"))
            and is_text(a["observer"], TOKEN) and is_int(a["channel_epoch"], 1, 1 << 31)
            and is_text(a["boot_id"], UUID, 36) and is_text(a["instance"], TOKEN)
            and all(_ns(a[k]) for k in times)
            and a["deadline_ns"] == a["issued_ns"] + DEADLINE_NS
            and a["owner_read_ns"] != a["recheck_ns"]
            and a["issued_ns"] < min(a["owner_read_ns"], a["recheck_ns"])
            and max(a["owner_read_ns"], a["recheck_ns"]) < a["authorized_ns"] <= a["deadline_ns"])


# T3a basis ----------------------------------------------------------------------

def _not_ready(f):
    f.add("bound.collection_unauthorized")
    return {"status": "BLOCKED", "basis": None, "context": None, "reasons": list(f.codes),
            "label": "SIMULATED"}


def prepare(attempt, raw_windows, reservation, allocation, captures, canary_sha256):
    """T3a: the validated prefix after the second capture, recomputed. Inputs are not changed.

    The prefix must end with the second case, and prefix_gate must have reached
    the ownership step with every earlier gate bound. The canary executable
    digest is the separately reserved value. It differs from the read-only
    target and from the approval.
    """
    f = Findings()
    g = bound.prefix_gate(attempt, raw_windows, reservation, allocation, captures=captures)
    if g["status"] != "HOLD" or g["gates"] != READY_GATES:
        f.extend(g["reasons"])
        if g["status"] == "ALLOW":
            f.add("lifecycle.out_of_order")       # before both captures, or past the copy
        return _not_ready(f)
    obs = attempt["observations"]
    cases = [o for o in obs if o["stage"] == "case"]
    if len(cases) != 2 or obs[-1] is not cases[-1]:
        f.add("lifecycle.out_of_order")
        return _not_ready(f)
    plan = dict(reservation, **allocation)
    if canary_sha256 is None:
        f.add("bound.plan_missing")
    elif (not _hex(canary_sha256)
          or canary_sha256 in (reservation["target_sha256"], reservation["approval_sha256"])):
        f.add("bound.plan_mismatch")
    if not bound.plan_ok(plan):
        f.add("bound.plan_mismatch")
    if f:
        return _not_ready(f)
    preflight = next(o for o in obs if o["stage"] == "preflight")
    inventory = next(o for o in obs if o["stage"] == "inventory")
    first_cut = next(o for o in obs if o["stage"] == "isolation")
    pair = []
    for o in cases:
        window = bound.measured(raw_windows[o["case_attempt_id"]], o["window"]["ref"])
        pair.append({"case": o["case"], "seq": o["seq"], "case_attempt_id": o["case_attempt_id"],
                     "runtime_id": o["runtime_id"], "source_epoch": o["source_epoch"],
                     "window_ref": window["ref"], "window_sha256": window["sha256"]})
    refs = [{"seq": o["seq"], "sha256": digest(o)} for o in obs]
    context = {"inet_mac": inventory["nics"]["inet"], "mgmt_mac": inventory["nics"]["mgmt"],
               "before": copy.deepcopy(first_cut["before"])}
    basis = {"schema": "vm0a-basis/1", "context_sha256": digest(context),
             "attempt_id": reservation["attempt_id"],
             "planned_name": reservation["planned_name"], "vm_id": allocation["vm_id"],
             "host_key_fp": allocation["host_key_fp"], "owner_nonce": reservation["owner_nonce"],
             "plan_sha256": digest(plan), "approval_sha256": digest(preflight["approval"]),
             "target_sha256": reservation["target_sha256"], "canary_sha256": canary_sha256,
             "pair": pair, "captures_sha256": digest(captures), "after_seq": obs[-1]["seq"],
             "evidence_sha256": digest(refs)}
    if not basis_ok(basis):
        f.add("bound.plan_mismatch")
        return _not_ready(f)
    return {"status": "READY", "basis": basis, "context": context, "reasons": [],
            "label": "SIMULATED"}


# T3c fresh evidence -------------------------------------------------------------

def _challenge_ok(ch, basis, trust, f):
    """The controller's own challenge for exactly this basis, observer, epoch, boot and instance."""
    if (not has_keys(ch, CHALLENGE) or ch["schema"] != "vm0a-challenge/1"
            or not is_text(ch["challenge_id"], TOKEN) or not _ns(ch["issued_ns"])
            or not _ns(ch["deadline_ns"])):
        f.add("lifecycle.missing_evidence")
        return False
    ok = True
    if (not same(ch["basis_sha256"], _sha(basis)) or not same(ch["attempt_id"], basis["attempt_id"])
            or not same(ch["vm_id"], basis["vm_id"])):
        f.extend(("lifecycle.contradictory", "bound.plan_mismatch"))
        ok = False
    if not same(ch["observer"], trust["observer"]) or not same(ch["channel_epoch"], trust["channel_epoch"]):
        f.extend(("lifecycle.untrusted_source", "ownership.observer_unbound"))
        ok = False
    if not same(ch["boot_id"], trust["boot_id"]) or not same(ch["instance"], trust["instance"]):
        f.extend(("lifecycle.contradictory", "lifecycle.out_of_order"))
        ok = False
    if ch["deadline_ns"] != ch["issued_ns"] + DEADLINE_NS:
        f.add("lifecycle.out_of_order")
        ok = False
    return ok


def _response_ok(rec, keys, schema, ch, trust, stamp, f):
    """Shape, observer, epoch, challenge binding and receive time of one response."""
    if not has_keys(rec, keys) or rec["schema"] != schema:
        f.add("lifecycle.unexpected_field" if type(rec) is dict and set(rec) - set(keys)
              else "lifecycle.missing_evidence")
        return False
    if not same(rec["observer"], trust["observer"]) or not same(rec["channel_epoch"], trust["channel_epoch"]):
        f.extend(("lifecycle.untrusted_source", "ownership.observer_unbound"))
    if not same(rec["challenge_sha256"], _sha(ch)):
        f.extend(("lifecycle.contradictory", "lifecycle.out_of_order", "ownership.challenge_stale"))
    if not _stamp_ok(stamp, ch["boot_id"]):
        f.extend(("lifecycle.out_of_order", "ownership.clock_ambiguous"))
    elif not ch["issued_ns"] < stamp["t_ns"] <= ch["deadline_ns"]:
        f.extend(("lifecycle.out_of_order", "ownership.challenge_stale"))
    return True


def _owner_ok(rec, basis, f):
    if not same(rec["vm_id"], basis["vm_id"]):
        f.add("lifecycle.id_changed")
    if not same(rec["name"], basis["planned_name"]):
        f.add("lifecycle.contradictory")
    if not same(rec["owner_nonce"], basis["owner_nonce"]):
        f.add("lifecycle.owner_changed")
    if not same(rec["host_key_fp"], basis["host_key_fp"]):
        f.add("lifecycle.host_key_mismatch")


def _recheck_ok(rec, basis, context, f):
    """Isolation by the existing rules, with the positive control from before the cut."""
    vm, key = basis["vm_id"], basis["host_key_fp"]
    if not same(rec["id"], vm):
        f.add("lifecycle.id_changed")
    res = isolation.check({"seq": 1, "stage": "isolation", "source": "controller", "id": rec["id"],
                           "before": context["before"], "cut": rec["cut"], "after": rec["after"]},
                          {"id": vm, "inet_mac": context["inet_mac"],
                           "mgmt_mac": context["mgmt_mac"], "host_key_fp": key})
    if res["status"] != "ISOLATED":
        f.add("lifecycle.isolation_unproven")
        f.extend(res["reasons"])
    ch, ident = rec["channel"], rec["identity"]
    if (not has_keys(ch, ("kind", "transport_rc", "host_key_fp", "mac"))
            or not has_keys(ident, ("vm_id",)) or not same(ch["kind"], "ssh")):
        f.add("lifecycle.missing_evidence")
        return
    if not same(ch["transport_rc"], 0) or not same(ch["mac"], context["mgmt_mac"]):
        f.add("lifecycle.management_unhealthy")
    if not same(ch["host_key_fp"], key):
        f.add("lifecycle.host_key_mismatch")
    if not same(ident["vm_id"], vm):
        f.add("lifecycle.identity_mismatch")


def authorize(prepared, challenge, owner_read, owner_read_stamp, recheck, recheck_stamp, stamp,
              trust):
    """T3c: check the fresh evidence against the challenge and build vm0a-ownership/2.

    Pure. The returned record grants nothing until the ledger consumes it once.
    """
    f = Findings()
    if not _prepared_ok(prepared):
        f.add("lifecycle.missing_evidence")
    if not trust_ok(trust):
        f.extend(("lifecycle.untrusted_source", "lifecycle.missing_evidence"))
    if f:
        return _denied(f)
    basis, context = prepared["basis"], prepared["context"]
    if not _challenge_ok(challenge, basis, trust, f):
        return _denied(f)
    if _response_ok(owner_read, OWNER_READ, "vm0a-owner-read/1", challenge, trust,
                    owner_read_stamp, f):
        _owner_ok(owner_read, basis, f)
    if _response_ok(recheck, RECHECK, "vm0a-recheck/1", challenge, trust, recheck_stamp, f):
        _recheck_ok(recheck, basis, context, f)
    if f:
        return _denied(f)
    seen = max(owner_read_stamp["t_ns"], recheck_stamp["t_ns"])
    if (owner_read_stamp["t_ns"] == recheck_stamp["t_ns"]
            or not _stamp_ok(stamp, challenge["boot_id"])
            or not seen < stamp["t_ns"] <= challenge["deadline_ns"]):
        f.extend(("lifecycle.out_of_order", "ownership.clock_ambiguous"))
        return _denied(f)
    auth = {"schema": "vm0a-ownership/2", "basis": copy.deepcopy(basis),
            "challenge_sha256": _sha(challenge), "owner_read_sha256": _sha(owner_read),
            "recheck_sha256": _sha(recheck), "observer": trust["observer"],
            "channel_epoch": trust["channel_epoch"], "boot_id": challenge["boot_id"],
            "instance": challenge["instance"], "issued_ns": challenge["issued_ns"],
            "deadline_ns": challenge["deadline_ns"], "owner_read_ns": owner_read_stamp["t_ns"],
            "recheck_ns": recheck_stamp["t_ns"], "authorized_ns": stamp["t_ns"]}
    if not authorization_ok(auth):
        f.add("lifecycle.missing_evidence")
        return _denied(f)
    return {"status": "AUTHORIZED", "authorization": auth, "reasons": []}


def _denied(f):
    f.add("bound.collection_unauthorized")
    return {"status": "BLOCKED", "authorization": None, "reasons": list(f.codes)}


# Ledger ---------------------------------------------------------------------------

def _entry_ok(e, index, prev):
    op = e.get("op") if type(e) is dict else None
    if type(op) is not str or op not in ENTRY or not has_keys(e, ENTRY[op]):
        return False
    if (e["schema"] != "vm0a-ledger/1" or not same(e["index"], index)
            or not same(e["prev_sha256"], prev) or not is_text(e["attempt_id"], TOKEN)
            or not is_text(e["instance"], TOKEN)):
        return False
    if op in ("ISSUE", "CONSUME") and not (is_text(e["vm_id"], UUID, 36) and _hex(e["challenge_sha256"])
                                           and is_text(e["boot_id"], UUID, 36) and _ns(e["t_ns"])):
        return False
    if op == "ISSUE":
        return (is_text(e["challenge_id"], TOKEN) and _hex(e["basis_sha256"])
                and _ns(e["t_ns"] + DEADLINE_NS))
    if op == "CONSUME":
        return _hex(e["authorization_sha256"])
    if op == "RECEIPT":
        return _hex(e["consumption_sha256"]) and _hex(e["copy_receipt_sha256"])
    return True


def _grammar_ok(entries):
    """Per attempt: ISSUE, CONSUME, RECEIPT in order from one instance, then at most one BLOCK."""
    by_attempt = {}
    for e in entries:
        by_attempt.setdefault(e["attempt_id"], []).append(e)
    ids = [e["challenge_id"] for e in entries if e["op"] == "ISSUE"]
    if len(set(ids)) != len(ids):
        return False
    for history in by_attempt.values():
        ops = [e["op"] for e in history]
        work = ops[:-1] if ops[-1] == "BLOCK" else ops
        if "BLOCK" in work or work != list(GRAMMAR[:len(work)]):
            return False
        chain = history[:len(work)]
        if any(not same(e["instance"], chain[0]["instance"]) for e in chain):
            return False
        if len(chain) >= 2 and not (same(chain[1]["challenge_sha256"], chain[0]["challenge_sha256"])
                                    and same(chain[1]["vm_id"], chain[0]["vm_id"])
                                    and same(chain[1]["boot_id"], chain[0]["boot_id"])
                                    and chain[0]["t_ns"] < chain[1]["t_ns"]
                                    <= chain[0]["t_ns"] + DEADLINE_NS):
            return False
        if len(chain) == 3 and not same(chain[2]["consumption_sha256"], _sha(chain[1])):
            return False
    return True


def verify(store):
    """The ledger entries when the journal parses, chains, follows the grammar and matches
    its separately kept anchor. None means the ledger is uncertain."""
    if (not has_keys(store, ("journal", "anchor")) or not is_list(store["journal"], MAX_ENTRIES)
            or not has_keys(store["anchor"], ANCHOR)):
        return None
    prev = GENESIS
    for i, e in enumerate(store["journal"]):
        if not _entry_ok(e, i, prev):
            return None
        prev = _sha(e)
        if prev is None:
            return None
    if not same(store["anchor"], {"generation": len(store["journal"]), "head_sha256": prev}):
        return None
    return store["journal"] if _grammar_ok(store["journal"]) else None


def anchor_for(journal):
    return {"generation": len(journal), "head_sha256": _sha(journal[-1]) if journal else GENESIS}


def empty_ledger():
    return {"journal": [], "anchor": anchor_for([])}


def _history(entries, attempt_id):
    return [e for e in entries if same(e["attempt_id"], attempt_id)]


def _propose(store, entries, fields, release):
    entry = dict({"schema": "vm0a-ledger/1", "index": len(entries),
                  "prev_sha256": _sha(entries[-1]) if entries else GENESIS}, **fields)
    journal = copy.deepcopy(list(entries)) + [entry]
    return {"base": copy.deepcopy(store["anchor"]), "store": {"journal": journal,
                                                            "anchor": anchor_for(journal)},
            "entry_sha256": _sha(entry), "release": release}


def _request(entry):
    return {"verb": "COLLECT", "id": entry["vm_id"],
            "authorization_sha256": entry["authorization_sha256"],
            "consumption_sha256": _sha(entry)}


def _issued_challenge(entry, trust):
    return {"schema": "vm0a-challenge/1", "challenge_id": entry["challenge_id"],
            "basis_sha256": entry["basis_sha256"], "attempt_id": entry["attempt_id"],
            "vm_id": entry["vm_id"], "observer": trust["observer"],
            "channel_epoch": trust["channel_epoch"], "boot_id": entry["boot_id"],
            "instance": entry["instance"], "issued_ns": entry["t_ns"],
            "deadline_ns": entry["t_ns"] + DEADLINE_NS}


def _release_for(entry, offered):
    """Derive the only valid result from the entry. No free-form actions."""
    if entry["op"] == "ISSUE":
        if not has_keys(offered, ("challenge",)):
            return None
        ch = offered["challenge"]
        if not has_keys(ch, CHALLENGE) or not trust_ok({k: ch[k] for k in TRUST}):
            return None
        expected = _issued_challenge(entry, ch)
        if not same(_sha(expected), entry["challenge_sha256"]):
            return None
        return {"challenge": expected}
    if entry["op"] == "CONSUME":
        return {"request": _request(entry)}
    return {}  # BLOCK and RECEIPT never dispatch anything.


def commit(current, proposal):
    """Compare-and-swap of the whole ledger value on its anchor.

    Returns (ledger, released). released is None when nothing was committed: the
    ledger changed since the proposal was made, or the result would not verify.
    Nothing is released before its entry is in the ledger.
    """
    entries = verify(current)
    if (entries is None or not has_keys(proposal, ("base", "store", "entry_sha256", "release"))
            or not same(current["anchor"], proposal["base"])):
        return current, None
    new = verify(proposal["store"])
    if new is None or len(new) != len(entries) + 1 or not same(new[:-1], entries) \
            or not same(_sha(new[-1]), proposal["entry_sha256"]):
        return current, None
    expected = _release_for(new[-1], proposal["release"])
    if expected is None or not same(expected, proposal["release"]):
        return current, None
    return copy.deepcopy(proposal["store"]), expected


def issue(store, prepared, trust, stamp, challenge_id):
    """T3b: one challenge per attempt, journaled before it is handed out.

    Returns (proposal, findings). The challenge is released only by commit().
    """
    f = Findings()
    entries = verify(store)
    if entries is None:
        f.extend(("lifecycle.missing_evidence", "bound.collection_unauthorized"))
    if not _prepared_ok(prepared):
        f.extend(("lifecycle.missing_evidence", "bound.collection_unauthorized"))
    if not trust_ok(trust):
        f.extend(("lifecycle.untrusted_source", "bound.collection_unauthorized"))
    elif not _stamp_ok(stamp, trust["boot_id"]) or not _ns(stamp["t_ns"] + DEADLINE_NS):
        f.extend(("lifecycle.out_of_order", "ownership.clock_ambiguous"))
    if not is_text(challenge_id, TOKEN):
        f.add("lifecycle.missing_evidence")
    if f:
        return None, f
    basis = prepared["basis"]
    if _history(entries, basis["attempt_id"]):
        f.extend(("lifecycle.duplicate_id", "bound.collection_unauthorized", "ownership.replayed"))
    if any(e["op"] == "ISSUE" and same(e["challenge_id"], challenge_id) for e in entries):
        f.add("lifecycle.duplicate_id")
    if f:
        return None, f
    fields = {"op": "ISSUE", "attempt_id": basis["attempt_id"], "instance": trust["instance"],
              "challenge_id": challenge_id, "basis_sha256": _sha(basis), "vm_id": basis["vm_id"],
              "boot_id": trust["boot_id"], "t_ns": stamp["t_ns"]}
    challenge = _issued_challenge(fields, trust)
    fields["challenge_sha256"] = _sha(challenge)
    return _propose(store, entries, fields, {"challenge": challenge}), f


def consume(store, authorization, trust, stamp):
    """T3d: check and consume in one step on one ledger value.

    The authorization must match the journaled ISSUE of this instance and boot,
    nothing may have been consumed or blocked, and the stamp must fall before
    the deadline. Returns (proposal, findings). The read request by immutable ID
    is released only when commit() appends the CONSUME entry.
    """
    f = Findings()
    entries = verify(store)
    if entries is None:
        f.extend(("lifecycle.missing_evidence", "bound.collection_unauthorized"))
    if not trust_ok(trust):
        f.extend(("lifecycle.untrusted_source", "bound.collection_unauthorized"))
    if not authorization_ok(authorization):
        f.extend(("lifecycle.missing_evidence", "bound.collection_unauthorized"))
    if f:
        return None, f
    a, basis = authorization, authorization["basis"]
    history = _history(entries, basis["attempt_id"])
    ops = [e["op"] for e in history]
    if ops != ["ISSUE"]:
        if "CONSUME" in ops:
            f.add("ownership.consumed")
        f.extend(("lifecycle.duplicate_id" if "CONSUME" in ops else "lifecycle.out_of_order",
                  "bound.collection_unauthorized"))
    elif not (same(history[0]["challenge_sha256"], a["challenge_sha256"])
              and same(_sha(_issued_challenge(history[0], trust)), a["challenge_sha256"])
              and same(history[0]["basis_sha256"], _sha(basis))
              and same(history[0]["vm_id"], basis["vm_id"])
              and same(history[0]["instance"], a["instance"])
              and same(history[0]["boot_id"], a["boot_id"])
              and same(history[0]["t_ns"], a["issued_ns"])):
        f.extend(("lifecycle.contradictory", "bound.collection_unauthorized"))
    if not same(a["observer"], trust["observer"]) or not same(a["channel_epoch"], trust["channel_epoch"]):
        f.extend(("lifecycle.untrusted_source", "ownership.observer_unbound", "bound.collection_unauthorized"))
    if not same(a["instance"], trust["instance"]) or not same(a["boot_id"], trust["boot_id"]):
        f.extend(("lifecycle.out_of_order", "bound.collection_unauthorized"))   # nothing resumes
    if not _stamp_ok(stamp, a["boot_id"]) or not a["authorized_ns"] < stamp["t_ns"] <= a["deadline_ns"]:
        f.extend(("lifecycle.out_of_order", "bound.collection_unauthorized", "ownership.challenge_stale"))
    if f:
        return None, f
    auth_sha = _sha(a)
    fields = {"op": "CONSUME", "attempt_id": basis["attempt_id"], "instance": trust["instance"],
              "vm_id": basis["vm_id"], "challenge_sha256": a["challenge_sha256"],
              "authorization_sha256": auth_sha, "boot_id": trust["boot_id"], "t_ns": stamp["t_ns"]}
    proposal = _propose(store, entries, fields, {})
    proposal["release"] = {"request": _request(proposal["store"]["journal"][-1])}
    return proposal, f


def check_copy(rec, request, basis, f):
    """T4: the typed copy receipt against the released request. Adds findings."""
    if not has_keys(rec, COPY_RECEIPT) or rec["schema"] != "vm0a-copy-receipt/1":
        f.extend(("lifecycle.unexpected_field" if type(rec) is dict and set(rec) - set(COPY_RECEIPT)
                  else "lifecycle.missing_evidence", "bound.receipt_mismatch"))
        return
    if (not has_keys(request, REQUEST) or not same(request["verb"], "COLLECT")
            or not same(rec["attempt_id"], basis["attempt_id"]) or not same(rec["vm_id"], basis["vm_id"])
            or not same(rec["vm_id"], request["id"]) or not same(rec["plan_sha256"], basis["plan_sha256"])):
        f.extend(("lifecycle.contradictory", "bound.receipt_mismatch"))
        return
    if (not same(rec["authorization_sha256"], request["authorization_sha256"])
            or not same(rec["consumption_sha256"], request["consumption_sha256"])):
        f.extend(("bound.receipt_mismatch", "bound.collection_unauthorized", "ownership.copy_unbound"))
    g, h = rec["guest_manifest"], rec["host_copy"]
    if not is_int(rec["transport_rc"], 0, 255):
        f.extend(("lifecycle.missing_evidence", "bound.receipt_mismatch"))
    elif rec["transport_rc"] != 0:
        f.add("lifecycle.collection_transport_error")
    if (not has_keys(g, MANIFEST) or not is_int(g["files"], 1, 4096) or not is_int(g["bytes"], 1)
            or not _hex(g["sha256"]) or not has_keys(h, ("bytes", "sha256"))
            or not is_int(h["bytes"], 1) or not _hex(h["sha256"])):
        f.extend(("lifecycle.missing_evidence", "bound.receipt_mismatch"))
    elif not same(h, {"bytes": g["bytes"], "sha256": g["sha256"]}):
        f.add("lifecycle.collection_mismatch")       # partial or different copy


# State transition -------------------------------------------------------------------

def _out(phase, status, actions=(), reasons=(), released=None):
    out = {"schema": "vm0a-ownership-step/1", "phase": phase, "status": status,
           "next_actions": [copy.deepcopy(a) for a in actions], "reasons": list(reasons),
           "destructive_actions": 0, "label": "SIMULATED", "terminal": "PRESERVE_FOR_REVIEW"}
    out.update(copy.deepcopy(released or {}))
    out.update(INVARIANTS)
    return out


def _controller(instance, phase, reasons=(), trust_sha256=None):
    return {"instance": instance, "phase": phase, "challenge": None, "authorization": None,
            "request": None, "consumed_ns": None, "reasons": list(reasons),
            "trust_sha256": trust_sha256, "evidence": None}


def _world_ok(w):
    return (has_keys(w, WORLD) and w["schema"] == "vm0a-ownership-world/1"
            and type(w["inflight"]) is bool and type(w["prepared"]) is dict
            and has_keys(w["controller"], CONTROLLER)
            and type(w["controller"]["phase"]) is str and w["controller"]["phase"] in PHASES
            and is_list(w["controller"]["reasons"], len(REASONS))
            and all(type(r) is str and r in REASONS for r in w["controller"]["reasons"]))


def _recover(prepared, ledger, trust, previous):
    """Controller state from durable records only. Nothing in flight resumes."""
    f = Findings()
    phase, instance = "READY", trust.get("instance") if trust_ok(trust) else None
    fence = False
    if not _prepared_ok(prepared):
        f.extend(r for r in (prepared.get("reasons") if type(prepared) is dict
                             and is_list(prepared.get("reasons"), len(REASONS)) else [])
                 if type(r) is str and r in REASONS)
        f.extend(("lifecycle.missing_evidence", "bound.collection_unauthorized"))
    elif instance is None or same(instance, previous):
        f.extend(("lifecycle.untrusted_source", "bound.collection_unauthorized"))
    else:
        entries = verify(ledger)
        if entries is None:
            f.extend(("lifecycle.missing_evidence", "bound.collection_unauthorized",
                      "ownership.ledger_uncertain"))
        else:
            basis = prepared["basis"]
            history = _history(entries, basis["attempt_id"])
            ops = [e["op"] for e in history]
            if ops == list(GRAMMAR):
                if (same(history[0]["basis_sha256"], _sha(basis))
                        and same(history[0]["vm_id"], basis["vm_id"])):
                    phase = "COPIED"  # prior receipt only, not a fresh appraisal
                else:
                    f.extend(("bound.plan_mismatch", "ownership.copy_unbound"))
            elif ops:
                # A phase flag alone cannot invalidate another writer's pending CAS.
                # Commit a terminal entry on recovery of interrupted work.
                fence = ops[-1] != "BLOCK"
                f.extend(("bound.collection_unauthorized", "ownership.replayed"))
                if ops[-1] == "CONSUME":
                    f.extend(("lifecycle.collection_transport_error", "ownership.copy_ambiguous"))
    if f:
        phase = "PRESERVE_ONLY"
    world = {"schema": "vm0a-ownership-world/1",
             "prepared": copy.deepcopy(prepared) if type(prepared) is dict else {},
             "ledger": copy.deepcopy(ledger),
             "controller": _controller(instance, phase, f.codes, _sha(trust) if instance else None),
             "inflight": False}
    if fence:
        return _block(world, f.codes)
    status = {"READY": "HOLD", "COPIED": "ALLOW"}.get(phase, "BLOCKED")
    actions = () if phase == "READY" else (PRESERVE,)
    return world, _out(phase, status, actions, f.codes)


def start(prepared, ledger, trust):
    """A controller instance over a prepared basis and its ledger."""
    return _recover(prepared, ledger, trust, None)


def _block(w, reasons):
    """PRESERVE only, from now on. The block is journaled when the ledger allows it."""
    c = w["controller"]
    f = Findings()
    f.extend(c["reasons"])
    f.extend(r for r in reasons if r in REASONS)
    w["controller"] = _controller(c["instance"], "PRESERVE_ONLY", f.codes or
                                  ["bound.collection_unauthorized"])
    entries = verify(w["ledger"])
    if entries is not None and is_text(c["instance"], TOKEN) and _prepared_ok(w["prepared"]):
        attempt = w["prepared"]["basis"]["attempt_id"]
        ops = [e["op"] for e in _history(entries, attempt)]
        if "BLOCK" not in ops:
            proposal = _propose(w["ledger"], entries, {"op": "BLOCK", "attempt_id": attempt,
                                                        "instance": c["instance"]}, {})
            w["ledger"], released = commit(w["ledger"], proposal)
            w["inflight"] = released is not None
    return w, _out("PRESERVE_ONLY", "BLOCKED", (PRESERVE,), w["controller"]["reasons"])


def _on_challenge(w, event, trust):
    proposal, f = issue(w["ledger"], w["prepared"], trust, event["stamp"], event["challenge_id"])
    if f:
        return _block(w, f.codes)
    w["ledger"], released = commit(w["ledger"], proposal)
    if released is None:
        return _block(w, ["bound.collection_unauthorized"])
    w["inflight"] = True
    w["controller"].update(phase="CHALLENGED", challenge=released["challenge"])
    return w, _out("CHALLENGED", "HOLD", (), (), released)


def _on_authorize(w, event, trust):
    r = authorize(w["prepared"], w["controller"]["challenge"], event["owner_read"],
                  event["owner_read_stamp"], event["recheck"], event["recheck_stamp"],
                  event["stamp"], trust)
    if r["status"] != "AUTHORIZED":
        return _block(w, r["reasons"])
    w["controller"].update(phase="AUTHORIZED", authorization=r["authorization"],
                           evidence=copy.deepcopy(event))
    return w, _out("AUTHORIZED", "HOLD")


def _on_consume(w, event, trust):
    proposal, f = consume(w["ledger"], w["controller"]["authorization"], trust, event["stamp"])
    if f:
        return _block(w, f.codes)
    w["ledger"], released = commit(w["ledger"], proposal)
    if released is None:
        return _block(w, ["bound.collection_unauthorized"])
    w["inflight"] = True
    w["controller"].update(phase="REQUESTED", request=released["request"],
                           consumed_ns=event["stamp"]["t_ns"])
    return w, _out("REQUESTED", "ALLOW", (released["request"],))


def _on_response(w, event, trust):
    c, basis = w["controller"], w["prepared"]["basis"]
    f = Findings()
    check_copy(event["copy_receipt"], c["request"], basis, f)
    if f:
        f.add("ownership.copy_ambiguous")
    stamp = event["stamp"]
    if not _stamp_ok(stamp, c["authorization"]["boot_id"]) or not stamp["t_ns"] > c["consumed_ns"]:
        f.add("lifecycle.out_of_order")
    entries = verify(w["ledger"])
    if entries is None:
        f.extend(("lifecycle.missing_evidence", "bound.collection_unauthorized"))
    if f:
        return _block(w, f.codes)
    fields = {"op": "RECEIPT", "attempt_id": basis["attempt_id"], "instance": c["instance"],
              "consumption_sha256": c["request"]["consumption_sha256"],
              "copy_receipt_sha256": _sha(event["copy_receipt"])}
    w["ledger"], released = commit(w["ledger"], _propose(w["ledger"], entries, fields, {}))
    if released is None:
        return _block(w, ["bound.receipt_mismatch"])
    w["inflight"] = True
    w["controller"].update(phase="COPIED", request=None)
    return w, _out("COPIED", "ALLOW", (PRESERVE,))


def _restart(w, event, trust, inflight):
    """A new controller instance reads the ledger as storage left it."""
    fault = event.get("fault")
    ledger = w["ledger"]
    if not has_keys(event, EVENTS["restart"]) or type(fault) is not str or fault not in FAULTS:
        fault = "journal_behind"                     # unknown storage state counts as uncertain
    journal = verify(ledger)
    if journal is None:
        # Fault injection must never repair a previous uncertainty.
        return _recover(w["prepared"], ledger, trust, w["controller"]["instance"])
    if inflight and journal and fault == "lost_write":
        ledger = {"journal": journal[:-1], "anchor": ledger["anchor"]}
    elif inflight and journal and fault in ("journal_ahead", "torn"):
        before = journal[:-1]
        last = journal[-1:] if fault == "journal_ahead" else [dict(list(journal[-1].items())[:4])]
        ledger = {"journal": before + last, "anchor": anchor_for(before)}
    elif fault == "journal_behind":
        ledger = {"journal": journal[:-1], "anchor": anchor_for(journal)} if journal else \
            {"journal": [], "anchor": {"generation": 1, "head_sha256": GENESIS}}
    return _recover(w["prepared"], ledger, trust, w["controller"]["instance"])


HANDLERS = {("READY", "challenge"): _on_challenge, ("CHALLENGED", "authorize"): _on_authorize,
            ("AUTHORIZED", "consume"): _on_consume, ("REQUESTED", "response"): _on_response}
UNEXPECTED = {"lost": ("lifecycle.collection_transport_error", "bound.receipt_mismatch",
                       "ownership.copy_ambiguous"),
              "interrupt": ("lifecycle.collection_transport_error", "ownership.copy_ambiguous"),
              "consume": ("lifecycle.out_of_order", "bound.collection_unauthorized")}


def _active_matches(w, trust):
    """Check all the links a pending operation will use, before it returns any action."""
    p, c = w["prepared"], w["controller"]
    if not _prepared_ok(p) or c["reasons"]:
        return False
    if c["phase"] == "READY":
        return all(c[k] is None for k in ("challenge", "evidence", "authorization", "request", "consumed_ns"))
    entries = verify(w["ledger"])
    if entries is None:
        return False
    history = _history(entries, p["basis"]["attempt_id"])
    requested = c["phase"] == "REQUESTED"
    if [e["op"] for e in history] != (["ISSUE", "CONSUME"] if requested else ["ISSUE"]):
        return False
    ch = c["challenge"]
    if (not _challenge_ok(ch, p["basis"], trust, Findings())
            or not same(ch, _issued_challenge(history[0], trust))
            or not same(_sha(ch), history[0]["challenge_sha256"])):
        return False
    if not requested and (c["request"] is not None or c["consumed_ns"] is not None):
        return False
    if c["phase"] == "CHALLENGED":
        return c["authorization"] is None and c["evidence"] is None
    ev = c["evidence"]
    if not has_keys(ev, EVENTS["authorize"]) or ev["kind"] != "authorize":
        return False
    result = authorize(p, ch, ev["owner_read"], ev["owner_read_stamp"], ev["recheck"],
                       ev["recheck_stamp"], ev["stamp"], trust)
    if result["status"] != "AUTHORIZED" or not same(result["authorization"], c["authorization"]):
        return False
    if not requested:
        return True
    consumed = history[1]
    return (same(c["request"], _request(consumed)) and same(c["consumed_ns"], consumed["t_ns"])
            and same(consumed["authorization_sha256"], _sha(result["authorization"]))
            and consumed["t_ns"] > result["authorization"]["authorized_ns"])


def step(world, event, trust):
    """One pure transition: (world, event, trust) -> (world, output). Inputs are not changed.

    Events: challenge, authorize, consume, response, lost, interrupt and
    restart. trust is the current controller instance's trusted input. Only
    the transition that commits CONSUME returns COLLECT; any failure ends in
    PRESERVE_ONLY, which every later event keeps.
    """
    if not _world_ok(world):
        return world, _out("PRESERVE_ONLY", "BLOCKED", (PRESERVE,),
                           ("lifecycle.missing_evidence", "bound.collection_unauthorized"))
    w = copy.deepcopy(world)
    inflight, w["inflight"] = w["inflight"], False
    kind = event.get("kind") if type(event) is dict else None
    if type(kind) is not str or kind not in EVENTS:
        kind = None
    if kind == "restart":
        return _restart(w, event, trust, inflight)
    c = w["controller"]
    if c["phase"] == "PRESERVE_ONLY":
        return w, _out("PRESERVE_ONLY", "BLOCKED", (PRESERVE,), c["reasons"])
    if (not trust_ok(trust) or not same(trust["instance"], c["instance"])
            or not same(_sha(trust), c["trust_sha256"])):
        return _block(w, ("lifecycle.untrusted_source", "bound.collection_unauthorized",
                          "ownership.observer_unbound"))
    if kind is None or not has_keys(event, EVENTS[kind]):
        return _block(w, ("lifecycle.missing_evidence",))
    handler = HANDLERS.get((c["phase"], kind))
    if handler is None:
        if kind == "consume" and c["phase"] in ("REQUESTED", "COPIED"):
            return _block(w, (*UNEXPECTED["consume"], "ownership.consumed"))
        return _block(w, UNEXPECTED.get(kind, ("lifecycle.out_of_order",)))
    if not _active_matches(w, trust):
        return _block(w, ("lifecycle.contradictory", "bound.collection_unauthorized"))
    return handler(w, event, trust)


# T5 appraisal -------------------------------------------------------------------------

def appraise(attempt, raw_windows, plan, receipt, held, trust):
    """T5: bound.assess, then recompute and re-check everything the copy depended on.

    held: what the controller kept (HELD keys). Nothing in it is believed: the
    basis and the authorization are recomputed, the ledger is verified and the
    copy receipt must match both, the final receipt and the observed collection.
    Inputs are not changed.
    """
    r = bound.assess(attempt, raw_windows, plan, receipt)
    f = Findings()
    checks = {name: False for name in CHECKS}
    if not has_keys(held, HELD):
        f.extend(("lifecycle.missing_evidence", "bound.collection_unauthorized"))
    elif r["status"] != "COMPLETE_PENDING_REVIEW":
        f.add("bound.collection_unauthorized")
    else:
        _appraise(attempt, raw_windows, plan, receipt, held, trust, f, checks)
    return _appraisal(r, f, checks)


def _appraise(attempt, raw_windows, plan, receipt, held, trust, f, checks):
    obs = attempt["observations"]
    last_case = max(i for i, o in enumerate(obs) if o["stage"] == "case")
    prefix = dict(attempt, observations=obs[:last_case + 1])
    prepared = prepare(prefix, raw_windows, {k: plan[k] for k in bound.RESERVATION},
                       {k: plan[k] for k in bound.ALLOCATION}, receipt["windows"],
                       held["canary_sha256"])
    if prepared["status"] != "READY":
        f.extend(prepared["reasons"])
        return
    checks["basis"] = True
    a = authorize(prepared, held["challenge"], held["owner_read"], held["owner_read_stamp"],
                  held["recheck"], held["recheck_stamp"], held["authorize_stamp"], trust)
    if a["status"] != "AUTHORIZED":
        f.extend(a["reasons"])
        return
    checks["authorization"] = True
    auth, basis = a["authorization"], prepared["basis"]
    entries = verify(held["ledger"])
    if entries is None:
        f.extend(("lifecycle.missing_evidence", "bound.collection_unauthorized", "ownership.ledger_uncertain"))
        return
    checks["ledger"] = True
    history = _history(entries, basis["attempt_id"])
    if [e["op"] for e in history] != list(GRAMMAR):
        f.extend(("lifecycle.missing_evidence", "bound.collection_unauthorized"))
        return
    issued, consumed, accepted = history
    if not (same(issued["challenge_id"], held["challenge"]["challenge_id"])
            and same(issued["challenge_sha256"], auth["challenge_sha256"])
            and same(issued["basis_sha256"], held["challenge"]["basis_sha256"])
            and same(issued["vm_id"], basis["vm_id"])
            and same(issued["boot_id"], auth["boot_id"])
            and same(issued["instance"], auth["instance"])
            and same(issued["t_ns"], auth["issued_ns"])
            and same(consumed["authorization_sha256"], _sha(auth))
            and auth["authorized_ns"] < consumed["t_ns"] <= auth["deadline_ns"]):
        f.extend(("lifecycle.contradictory", "bound.collection_unauthorized"))
        return
    checks["consumption"] = True
    request = {"verb": "COLLECT", "id": basis["vm_id"], "authorization_sha256": _sha(auth),
               "consumption_sha256": _sha(consumed)}
    copy_receipt = held["copy_receipt"]
    check_copy(copy_receipt, request, basis, f)
    if f:
        return
    collected = [o for o in obs if o["stage"] == "collection"]
    o = collected[0] if len(collected) == 1 else {}
    if (not same(accepted["copy_receipt_sha256"], _sha(copy_receipt))
            or not same(copy_receipt["guest_manifest"], receipt["collection"])
            or not same(copy_receipt["guest_manifest"], o.get("guest_manifest"))
            or not same(copy_receipt["host_copy"], o.get("host_copy"))
            or not same(copy_receipt["transport_rc"], o.get("transport_rc"))
            or not same(o.get("id"), basis["vm_id"])
            or not same(o.get("seq"), basis["after_seq"] + 1)):
        f.extend(("lifecycle.collection_mismatch", "bound.receipt_mismatch", "ownership.copy_unbound"))
        return
    checks["copy"] = True


def _appraisal(r, f, checks):
    out = copy.deepcopy(r)
    ok = not f and r["status"] == "COMPLETE_PENDING_REVIEW" and all(checks.values())
    out["ownership"] = {"status": "CONSUMED_ONCE" if ok else "NOT_BOUND", "checks": dict(checks)}
    if not ok:
        reasons = Findings()
        reasons.extend(r["reasons"])
        reasons.extend(f.codes)
        if not reasons:
            reasons.add("bound.collection_unauthorized")
        out.update(status="BLOCKED", reasons=list(reasons.codes), preserved=False,
                   next_actions=[dict(PRESERVE)], destructive_actions=0,
                   blocked_at=r["blocked_at"] or "collection",
                   pair="NOT_RUN" if r["pair"] == "NOT_RUN" else "UNMATCHED")
        if out["collection"] != "NOT_STARTED":
            out["collection"] = "BLOCKED"
        if out["decision_hint"] == "SIMULATION_ONLY":
            out["decision_hint"] = "FIX_COLLECTION"
    out.update(INVARIANTS, label="SIMULATED", terminal="PRESERVE_FOR_REVIEW")
    return out


# Summary ------------------------------------------------------------------------------

def _pick(value, allowed):
    return value if type(value) in (str, type(None)) and value in allowed else "REDACTED"


def summarize(result):
    """Allowlisted aggregate of a step output or an appraisal. No ID, digest, path or text."""
    r = result if type(result) is dict else {}
    actions = r.get("next_actions") if type(r.get("next_actions")) is list else []
    verbs = [a.get("verb") for a in actions[:4] if type(a) is dict]
    own = r.get("ownership") if type(r.get("ownership")) is dict else {}
    checks = own.get("checks") if type(own.get("checks")) is dict else {}
    reasons = r.get("reasons") if type(r.get("reasons")) is list else []
    return {"schema": "vm0a-ownership-summary/1", "dataset": "SYNTHETIC", "label": "SIMULATED",
            "status": _pick(r.get("status"), STATUS),
            "phase": _pick(r.get("phase"), PHASES + (None,)),
            "ownership": _pick(own.get("status"), OWNERSHIP + (None,)),
            "checks": {k: checks.get(k) is True for k in CHECKS},
            "reasons": [c for c in reasons[:32] if type(c) is str and c in REASONS],
            "next_actions": [_pick(v, lifecycle.VERBS) for v in verbs],
            "requests": sum(v == "COLLECT" for v in verbs),
            "destructive_actions": sum(v not in lifecycle.VERBS for v in verbs),
            "terminal": "PRESERVE_FOR_REVIEW", **INVARIANTS}
