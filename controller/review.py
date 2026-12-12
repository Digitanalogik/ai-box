"""Model for a controller-owned decision. Never exports or issues credentials."""
from dataclasses import dataclass
from enum import Enum
import re

from observe.decision import READY
from observe.events import Binding


@dataclass(frozen=True)
class Candidate:
    binding: Binding
    artifact: str
    tests: str
    evidence: str

    def __post_init__(self):
        if not all(re.fullmatch("[a-f0-9]{64}", s) for s in
                   (self.artifact, self.tests, self.evidence)):
            raise ValueError("missing digest")


class Vote(Enum):
    APPROVE = "approve"
    REJECT = "reject"


class Review:
    """One local review. A real store must authenticate the reviewer and transact."""
    def __init__(self, candidate, verdict):
        if verdict.action != READY or verdict.rules or verdict.drain_host:
            raise ValueError("review blocked")
        self.candidate = candidate
        self.vote = None
        self.consumed = False

    def record(self, vote):
        if self.vote is not None or not isinstance(vote, Vote):
            raise ValueError("invalid or duplicate decision")
        self.vote = vote

    def consume_once(self, candidate, verdict):
        if self.consumed or self.vote is not Vote.APPROVE:
            return False
        # A mismatch burns this approval. A fresh review is mandatory.
        self.consumed = True
        return (self.candidate == candidate and verdict.action == READY and
                not verdict.rules and not verdict.drain_host)
