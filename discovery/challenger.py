"""Find a small input that distinguishes surviving formulae. No access to labels.

A distinction is semantic, not just a difference in spelling. This module can be
used with a human experimenter via propose()/observe() as well as the dispatcher.
"""
from __future__ import annotations
from collections import Counter
from functools import lru_cache
from random import Random

import numpy as np

from .grammar import language
from .problems import digest
from .semantics import micro_domain, micro_predictions, representatives

POLICIES = ("balanced", "raw", "random", "joint")


@lru_cache(maxsize=1)
def order_key():
    trials = micro_domain()
    sizes = np.array([len(t.cells) for t in trials], np.int32)
    costs = np.array([t.q + t.budget + sum(abs(l)+abs(u)+p for l,u,p in t.cells)
                      for t in trials], np.int32)
    return sizes, costs


def choose(ids, policy, rng):
    """Optimize the worst bucket, then sum of squares, then incumbent support.

    The default spends a second cell only when every one-cell experiment is
    inconclusive. 'joint' removes that preference. 'raw' weights spellings.
    'random' samples uniformly from disputed inputs at the same size.
    """
    reps = representatives(ids)
    if len(reps) < 2:
        raise ValueError("No rival remains")
    table = micro_predictions()
    sizes, costs = order_key()
    voters = ids if policy == "raw" else reps
    split = int(np.count_nonzero(sizes == 1))
    segments = [(0, len(sizes))] if policy == "joint" else [(0, split), (split, len(sizes))]
    for start, stop in segments:
        a = table[voters, start:stop]
        disputed = np.flatnonzero(a.min(axis=0) != a.max(axis=0))
        if not len(disputed):
            continue
        if policy == "random":
            return int(disputed[rng.randrange(len(disputed))]) + start
        # At most thirteen possible doubled values. Working in int64 also
        # protects the square tie-breaker if the grammar grows.
        hist = np.stack([(a == k).sum(axis=0, dtype=np.int64) for k in range(int(a.max())+1)])
        worst = hist.max(axis=0)
        square = (hist * hist).sum(axis=0)
        incumbent = hist[a[0], np.arange(a.shape[1])]
        ix = disputed + start
        order = np.lexsort((ix, costs[ix], sizes[ix], incumbent[disputed],
                            square[disputed], worst[disputed]))
        return int(ix[order[0]])
    raise ValueError("Separating domain incomplete for active classes")


class Challenger:
    """Blind state machine. Observations must refer to the current prediction."""
    def __init__(self, ids, prior, policy="balanced", seed=0):
        ids = np.asarray(ids)
        if policy not in POLICIES or ids.ndim != 1 or ids.dtype.kind not in "iu":
            raise ValueError("Invalid policy or ids")
        if not len(ids) or ids.min() < 0 or ids.max() >= len(language()):
            raise ValueError("Unknown candidate")
        self.ids = np.unique(ids)
        self.prior = prior
        self.policy = policy
        self.rng = Random(seed)
        self.history = []
        self.waiting = None

    def status(self):
        remaining = len(representatives(self.ids))
        return "refuted" if not remaining else "unique_class" if remaining == 1 else "unresolved"

    def propose(self):
        if self.waiting is not None or self.status() != "unresolved":
            raise ValueError("No new experiment is due")
        i = choose(self.ids, self.policy, self.rng)
        reps = representatives(self.ids)
        col = micro_predictions()[reps, i]
        votes = Counter(col.tolist())
        opposition = int(np.flatnonzero(col != col[0])[0])
        q = {
            "turn":len(self.history)+1, "index":i, "trial":micro_domain()[i].record(),
            "policy":self.policy, "survivors_before":len(self.ids), "classes_before":len(reps),
            "class_votes2":{str(k):votes[k] for k in sorted(votes)},
            "conjectures":[{"formula":language()[reps[k]].code, "prediction2":int(col[k])}
                           for k in (0, opposition)],
            "prior":self.history[-1]["digest"] if self.history else self.prior,
        }
        self.waiting = (q, digest(q))
        return i, self.waiting[1]

    def observe(self, index, value2, commitment):
        if (self.waiting is None or type(index) is not int or index != self.waiting[0]["index"]
                or self.waiting[1] != commitment or digest(self.waiting[0]) != commitment):
            raise ValueError("Mismatched experiment receipt")
        if type(value2) is not int or value2 < 0:
            raise ValueError("Expected a nonnegative doubled error")
        question = self.waiting[0]
        matches = micro_predictions()[self.ids, index] == value2
        self.ids = self.ids[matches]
        event = dict(question, commitment=commitment, observed2=value2,
                     refuted_incumbent=bool(not matches[0]), survivors=len(self.ids),
                     classes=len(representatives(self.ids)),
                     next_conjecture=language()[self.ids[0]].code if len(self.ids) else None)
        event["digest"] = digest(event)
        self.history.append(event)
        self.waiting = None
        return event

    def result(self):
        if self.waiting is not None:
            raise ValueError("Outstanding experiment")
        return {"status":self.status(), "classes":len(representatives(self.ids)),
                "remaining":len(self.ids), "queries":len(self.history),
                "selected":language()[self.ids[0]].code if len(self.ids) else None,
                "survivor_digest":digest(self.ids.tolist())}
