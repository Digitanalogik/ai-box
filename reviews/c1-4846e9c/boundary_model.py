"""Small counterexample model, independent of production decision code.
A fresh remote session starts from 0. No result grants authority.
All event names, failure paths and expected sets are synthetic.
"""
from dataclasses import dataclass, replace, asdict
import json


@dataclass(frozen=True)
class Snapshot:
    session: bool = True
    paused: bool = True
    start_seen: bool = True
    hdr_drops: int | None = 0
    list_drops: int | None = 0
    epoch_continuous: bool = True
    prior_gap: bool = False
    read: tuple = ('start',)
    valid: tuple = ('start',)
    durable: tuple = ('start',)
    judged: tuple = ('start',)
    critical_verified: bool = False

    def assess(self):
        if self.critical_verified:
            return 'STOP_AND_QUARANTINE'
        if not (self.session and self.paused and self.start_seen and self.epoch_continuous):
            return 'GAP_HOLD'
        if self.prior_gap or self.hdr_drops != 0 or self.list_drops != 0:
            return 'GAP_HOLD'
        if not self.read or self.read[0] != 'start' or len(set(self.read)) != len(self.read):
            return 'GAP_HOLD'
        if not self.read == self.valid == self.durable == self.judged:
            return 'GAP_HOLD'
        return 'OBSERVED_PREFIX_ONLY_HOLD'


def simulate():
    base = Snapshot()
    frames = ('start', 'enter', 'exit')
    observed = replace(base, read=frames, valid=frames, durable=frames, judged=frames)
    prefix, gap, stop = 'OBSERVED_PREFIX_ONLY_HOLD', 'GAP_HOLD', 'STOP_AND_QUARANTINE'
    # Cause is known to the experimenter only. It must not be used by assess().
    experiments = [
        ('quiet_control', base, prefix),
        ('hypothetical_pre_send_loss', base, prefix),
        ('point_not_active_in_existing_session', base, prefix),
        ('complete_observed_pair', observed, prefix),
        ('tail_loss', replace(base, list_drops=2), gap),
        ('prior_drop_equal_counters', replace(observed, hdr_drops=1, list_drops=1), gap),
        ('missing_status', replace(base, list_drops=None), gap),
        ('missing_start', replace(base, start_seen=False, hdr_drops=None), gap),
        ('loss_after_read', replace(observed, durable=frames[:-1], judged=frames[:-1]), gap),
        ('equal_lengths_wrong_receipt', replace(observed, durable=('start', 'enter', 'enter')), gap),
        ('epoch_changed', replace(observed, epoch_continuous=False), gap),
        ('previous_gap_then_clean', replace(observed, prior_gap=True), gap),
        ('stop_priority', replace(observed, prior_gap=True, critical_verified=True), stop),
    ]
    rows = []
    for case, snapshot, expect in experiments:
        value = snapshot.assess()
        if value != expect:
            raise AssertionError(case)
        rows.append(dict(case=case, observed=asdict(snapshot), result=value))
    if not rows[0]['observed'] == rows[1]['observed'] == rows[2]['observed']:
        raise AssertionError('The counterexample must have the same visible inputs')
    return {'mode': 'logical counterexamples only', 'runtime_verified': False,
            'release_authorized': False, 'cases': rows}


if __name__ == '__main__':
    print(json.dumps(simulate(), sort_keys=True, indent=2))
