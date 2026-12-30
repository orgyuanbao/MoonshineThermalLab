"""Active search over expressions. There is deliberately no oracle import here."""
from __future__ import annotations
from collections import Counter
from random import Random
from .grammar import language, tabulate
from .problems import digest
import numpy as np


POLICIES = ("active", "random", "random_dispute", "fixed")


class Library:
    def __init__(self, trials):
        self.trials = tuple(trials)
        if not self.trials or len(self.trials) > 2048 or len(set(self.trials)) != len(self.trials):
            raise ValueError("designs must be distinct and nonempty")
        self.rules = language()
        self.matrix = tabulate(self.trials)
        self.matrix.setflags(write=False)
        self.identity = digest([t.record() for t in self.trials])
        self.complexity = [(len(t.cells), sum(abs(l)+abs(u)+w for l,u,w in t.cells)+t.q+t.budget, i)
                           for i,t in enumerate(self.trials)]
        self.order = np.asarray(sorted(range(len(self.trials)), key=self.complexity.__getitem__))


class Planner:
    """A bounded explorer with explicit unresolved and refuted outcomes."""
    def __init__(self, library, policy="active", seed=0):
        if policy not in POLICIES:
            raise ValueError("unknown strategy")
        self.lib = library
        self.policy = policy
        self.ids = np.arange(len(library.rules))
        self.used = set()
        self.rng = Random(seed)
        self.history = []
        self.waiting = None
        self.status = "searching"
        self.preplanned = None

    def _votes(self):
        a = self.lib.matrix
        if len(self.ids) != len(a):
            a = a[self.ids]
        return a

    def _split_scores(self, a):
        # Minimize worst surviving bucket, then the expected surviving
        # population under a uniform prior on syntactic expressions.
        ncols = a.shape[1]
        stride = int(a.max()) + 1
        addresses = np.arange(ncols, dtype=np.int32)*stride
        hist = np.bincount((a+addresses).ravel(), minlength=ncols*stride).reshape(ncols,stride)
        return hist.max(axis=1), (hist*hist).sum(axis=1)

    def choices(self, limit=1):
        if self.waiting is not None:
            raise ValueError("pending experiment")
        if not len(self.ids):
            self.status = "refuted"
            return []
        a = self._votes()
        disputed = a.min(axis=0) != a.max(axis=0)
        if not np.any(disputed):
            self.status = "identified" if len(self.ids) == 1 else "pool_agreement"
            return []
        if self.policy in ("active", "fixed"):
            if self.preplanned is None:
                worst, typical = self._split_scores(a)
                order = self.lib.order
                idx = order[np.lexsort((typical[order], worst[order]))]
                if self.policy == "active":
                    return [int(i) for i in idx[:limit] if disputed[i]]
                self.preplanned = idx.tolist()
            return [i for i in self.preplanned if i not in self.used][:limit]
        if self.policy == "random_dispute":
            eligible = np.flatnonzero(disputed).tolist()
        else:
            eligible = [i for i in range(len(disputed)) if i not in self.used]
        return self.rng.sample(eligible, min(len(eligible),limit))

    def propose(self, index):
        if self.waiting is not None or self.status != "searching":
            raise ValueError("not ready for a query")
        if type(index) is not int or not 0 <= index < len(self.lib.trials) or index in self.used:
            raise ValueError("unknown or repeated experiment")
        col = self.lib.matrix[self.ids,index]
        votes = Counter(col.tolist())
        # Record the most economical surviving conjecture AND a concrete rival.
        witness = np.flatnonzero(col != col[0])
        show = [0] + ([int(witness[0])] if len(witness) else [])
        question = {
            "turn": len(self.history)+1, "index": index, "trial": self.lib.trials[index].record(),
            "survivors_before": len(self.ids), "worst_remaining": max(votes.values()),
            "votes2": {str(v): votes[v] for v in sorted(votes)},
            "conjectures": [{"formula":self.lib.rules[self.ids[j]].code, "prediction2":int(col[j])}
                            for j in show],
            "prior": self.history[-1]["digest"] if self.history else self.lib.identity,
        }
        self.waiting = (question, digest(question))
        # Only the public index and commitment leave the planner.
        return index, self.waiting[1]

    def observe(self, index, value2, commitment):
        if not self.waiting or self.waiting[1] != commitment or self.waiting[0]["index"] != index:
            raise ValueError("receipt does not match the pending query")
        if type(value2) is not int or value2 < 0:
            raise ValueError("invalid observation")
        q = self.waiting[0]
        col = self.lib.matrix[self.ids,index]
        matches = col == value2
        self.ids = self.ids[matches]
        self.used.add(index)
        top = self.winner()
        row = {**q, "commitment":commitment, "observed2":value2,
               "refuted_incumbent": bool(not matches[0]), "survivors":len(self.ids),
               "next_conjecture": top.code if top else None}
        row["digest"] = digest(row)
        self.history.append(row)
        self.waiting = None
        if not len(self.ids):
            self.status = "refuted"
        return row

    def winner(self):
        return self.lib.rules[self.ids[0]] if len(self.ids) else None

    def finish(self):
        if self.waiting:
            raise ValueError("missing receipt")
        if self.status == "searching":
            if self.choices():
                self.status = "budget"
        return dict(status=self.status, remaining=len(self.ids),
                    selected=self.winner().code if self.winner() else None,
                    survivor_digest=digest([self.lib.rules[i].code for i in self.ids]),
                    alternatives=[self.lib.rules[i].code for i in self.ids[:6]])
