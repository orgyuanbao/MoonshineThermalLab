"""Action selection and rule revision. This module receives observations one at a time."""
from __future__ import annotations

from collections import Counter
from random import Random

import numpy as np

from discovery.problems import Trial, digest
from .solvers import need
from .tasks import TASKS, guess


class Controller:
    """A state machine over predictions only. Each proposal must be consumed once."""

    def __init__(self, kind, cases, policy, seed, matrix=None):
        self.kind, self.cases = kind, cases
        self.rng, self.policy = Random(seed ^ 0xD13A), policy
        self.generated = {}
        if kind == "thermal":
            from discovery.grammar import language, tabulate
            self.names = [g.code for g in language()]
            self.votes = tabulate([Trial.load(c) for c in cases])
        elif kind == "table":
            self.names, self.votes = matrix
        else:
            self.names = list(TASKS[kind].rules)
            self.votes = np.asarray([[guess(kind, c, r)["value"] for c in cases]
                                     for r in self.names], dtype=np.int64)
        self.rows = {r: a for r, a in zip(self.names, self.votes, strict=True)}
        self.initial = self.names.copy()
        self.observed, self.pending = {}, None

    def _scores(self, votes):
        """Minimize the largest bucket, then the sum of squared bucket sizes."""
        if self.kind == "thermal":
            stride = int(votes.max())+1
            bins = votes.astype(np.int64)+stride*np.arange(votes.shape[1])
            hist = np.bincount(bins.ravel(), minlength=votes.shape[1]*stride).reshape(-1, stride)
            return list(zip(hist.max(axis=1).tolist(), (hist**2).sum(axis=1).tolist()))
        scores = []
        for col in votes.T:
            sizes = Counter(col.tolist()).values()
            scores.append((max(sizes), sum(s*s for s in sizes)))
        return scores

    def propose(self):
        need(self.pending is None and self.names, "等待核验或已无候选")
        available = [i for i in range(len(self.cases)) if i not in self.observed]
        need(available, "已测完题池")
        votes = (self.votes if self.names == self.initial else
                 np.stack([self.rows[name] for name in self.names]))
        scores = self._scores(votes)
        split = [i for i in available if scores[i][0] < len(self.names)]
        if not split:
            # Old, refuted policies still give feasible plans. Any strict improvement
            # is an observable counterexample, even without knowing the optimum.
            i, reason = available[0], "audit"
            if self.kind not in ("table", "thermal"):
                sign = 1 if TASKS[self.kind].maximize else -1
                gaps = (sign*self.votes).max(axis=0) - sign*votes[0]
                better = [k for k in available if gaps[k] > 0]
                if better:
                    i = max(better, key=lambda k: int(gaps[k]))
                    reason = "dominated"
        elif self.policy == "random":
            i, reason = self.rng.choice(split), "random_split"
        else:
            i, reason = min(split, key=lambda k: (*scores[k], k)), "minimax_split"
        pred = {r: int(self.rows[r][i]) for r in self.names}
        groups = sorted(Counter(pred.values()).items())
        question = dict(turn=1+len(self.observed), index=i, case=self.cases[i], reason=reason,
                        before=len(pred), votes_digest=digest(pred),
                        predictions=pred if len(pred) <= 20 else {},
                        buckets=[[y, n] for y, n in groups], worst=scores[i][0])
        if reason == "dominated":
            k = int(np.argmax(sign*self.votes[:, i]))
            question["challenger"] = dict(rule=self.initial[k], value=int(self.votes[k, i]))
        self.pending = (i, digest(question))
        return question

    def observe(self, i, value, commitment):
        need(type(i) is int and type(value) is int and self.pending == (i, commitment)
             and i not in self.observed, "回答与本轮登记不符")
        self.pending = None
        self.observed[i] = value
        kept, removed, proposals = [], [], []
        for rule in self.names:
            if int(self.rows[rule][i]) == value:
                kept.append(rule)
                continue
            removed.append(rule)
            if self.kind in ("thermal", "table") or rule.startswith("try:"):
                continue
            # One bounded repair per failed direct policy. It must pass ALL prior trials.
            child = "try:"+rule
            row = np.array([guess(self.kind, x, child)["value"] for x in self.cases])
            failed = [j for j, label in self.observed.items() if int(row[j]) != label]
            self.generated[child] = i
            proposals.append(dict(rule=child, prediction=int(row[i]), failed_indices=failed))
            if not failed:
                self.rows[child] = row
                kept.append(child)
        self.names = kept
        return dict(rejected=removed if len(removed) <= 20 else [],
                    rejected_count=len(removed), proposed=proposals,
                    active=kept if len(kept) <= 20 else [], after=len(kept),
                    direct_left=sum(r in self.initial for r in kept) if self.kind != "thermal" else len(kept),
                    active_digest=digest(kept))

    def result(self):
        need(self.pending is None, "有题目待核验")
        reason = ("refuted" if not self.names else
                  "pool_checked" if len(self.observed) == len(self.cases) else "budget")
        return dict(stop=reason, questions=len(self.observed), remaining=len(self.names),
                    revisions=len(self.generated), survivors=self.names[:20],
                    survivors_digest=digest(self.names))
