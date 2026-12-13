"""In-memory doubles for a future reviewed launcher. No process, socket or file.

drive() plays the launcher: it asks lifecycle.validate for the next allowed
action, hands that one action to an in-memory host and records the
resulting observation. The host double has no delete, destroy or stop
method, so a test can see exactly which requests a launcher would send.
"""
import copy

from lab.vm0 import fixtures, lifecycle

STAGE_OF = {verb: stage for stage, verb in lifecycle.ACTION.items()}


class FakeHost:
    """A hypervisor as a dictionary. Requests are logged, never interpreted as shell."""

    def __init__(self, existing=None, create="ok"):
        self.vms = copy.deepcopy(existing or {})      # name -> {"id", "owner"}
        self.create_mode = create
        self.calls = []

    def handle(self, action, obs):
        verb = action.get("verb")
        if verb not in lifecycle.VERBS or ("name" in action and verb not in lifecycle.BY_NAME):
            raise AssertionError("launcher received an action outside the model")
        self.calls.append(copy.deepcopy(action))
        if verb == "LOOKUP_ABSENT":
            name = action["name"]
            found = name in self.vms
            obs["lookup"]["result"] = "found" if found else "not_found"
            obs["lookup"]["code"] = "domain_present" if found else "no_such_resource"
            obs["listing"]["names"] = sorted(self.vms)
            obs["listing"]["ids"] = sorted(v["id"] for v in self.vms.values())
        elif verb == "CREATE":
            if self.create_mode == "ok" and action["name"] not in self.vms:
                self.vms[action["name"]] = {"id": fixtures.VM_ID, "owner": action["owner_nonce"]}
            else:
                status = "collision" if action["name"] in self.vms else self.create_mode
                obs["create"] = {"status": status, "rc": None if status == "interrupted" else 1}
                obs["lookup"] = {"result": "unknown", "name": action["name"], "id": None,
                                 "owner_nonce": None, "host_key_fp": None}
        return obs


def drive(scenario=None, existing=None, create="ok", used_names=frozenset(),
          used_ids=frozenset(), raw_override=None):
    """Run one synthetic attempt to its terminal state.

    scenario maps a stage (or ("case", name)) to a function that edits the
    observation the double would return. Returns (result, host, observations).
    """
    scenario = scenario or {}
    base, raw = fixtures.stages()
    raw = dict(raw, **(raw_override or {}))
    by_key = {(o["stage"], o["case"]) if o["stage"] == "case" else o["stage"]: o for o in base}
    host = FakeHost(existing, create)
    header, _ = fixtures.attempt(observations=[], preserve=False)
    observations = []
    for _ in range(32):
        header["observations"] = observations
        result = lifecycle.validate(header, raw, used_names, used_ids)
        if not result["next_actions"]:
            return result, host, observations
        action = result["next_actions"][0]
        if action["verb"] == "PRESERVE":
            host.handle(action, None)
            observations = observations + [fixtures.preservation(observations)]
            continue
        stage = STAGE_OF[action["verb"]]
        key = (stage, action["case"]) if stage == "case" else stage
        obs = copy.deepcopy(by_key[key])
        obs["seq"] = len(observations) + 1
        obs = host.handle(action, obs)
        if key in scenario:
            obs = scenario[key](obs) or obs
        observations = observations + [obs]
    raise AssertionError("no terminal state within the step bound")
