"""Generate and evaluate a typed expression language, independently of the oracle.

All lengths are stored in half units. Features use no labels. Prices can be
ignored or paid as displayed. An order spends its budget on a prefix only.
"""
from __future__ import annotations
from dataclasses import dataclass
from itertools import combinations, product
from functools import lru_cache
from math import lcm
import numpy as np

ATOMS = ("W", "C", "D", "L", "U", "Q", "G", "GL", "GU")
ORDERS = ("D", "C", "W", "L", "U", "G", "D/price", "price", "-price", "-D", "index")
BINARY = ("+", "|-|", "max")
JOIN = ("max", "+", "|-|")
FACTOR = lcm(*range(1, 101))


def apply(op, x, y):
    if op == "max":
        return np.maximum(x, y)
    if op == "+":
        return x + y
    if op == "|-|":
        return np.abs(x - y)
    raise ValueError(op)


def display(op, x, y):
    return {"max": f"max({x},{y})", "+": f"({x}+{y})", "|-|": f"|{x}-{y}|"}[op]


TERMS = (("0", "", ""),) + tuple((x, "", "") for x in ATOMS) + tuple(
    (x, op, y) for (x,y), op in product(combinations(ATOMS, 2), BINARY))
RANKS = (("none", ""),) + tuple(product(ORDERS, ("unit", "price")))


@dataclass(frozen=True)
class Rule:
    term: int
    rank: int
    op: str

    @property
    def code(self):
        x, op, y = TERMS[self.term]
        order, payment = RANKS[self.rank]
        a = "peak(" + (display(op, x, y) if op else x) + ")"
        b = f"rest({order},{payment})"
        return b if not self.term else a if not self.rank else display(self.op, a, b)

    @property
    def complexity(self):
        x, op, y = TERMS[self.term]
        order, payment = RANKS[self.rank]
        return (int(bool(self.rank)) + int(bool(self.term)) + int(bool(op))
                + int(payment == "price") + int(order == "D/price")
                + sum(s in ("G", "GL", "GU") for s in (x,y))), self.term, self.rank, JOIN.index(self.op)


@lru_cache(maxsize=1)
def language():
    rules = [Rule(i,j,op) for i in range(len(TERMS)) for j in range(len(RANKS))
             for op in (JOIN if i and j else JOIN[:1]) if i or j]
    return tuple(sorted(rules, key=lambda r: r.complexity))


def price_ranks(trial, features):
    # One family of generic greedy policies. Remainder = largest untreated D.
    n = len(trial.cells)
    price = [r[2] for r in trial.cells]
    d = features["D"]
    keys = {**features, "D/price": [v*(FACTOR//w) for v,w in zip(d, price)],
            "price": price, "-price": [-w for w in price], "-D": [-v for v in d],
            "index": list(range(n,0,-1))}
    out = [0]
    for order in ORDERS:
        key = keys[order]
        ids = sorted(range(n), key=lambda i: -key[i])
        for costs in ([1]*n, price):
            remain = trial.budget
            for k,i in enumerate(ids):
                if remain < costs[i]:
                    out.append(max(d[j] for j in ids[k:]))
                    break
                remain -= costs[i]
            else:
                out.append(0)
    return out


def features(t):
    def dist(x):
        r = x % (2*t.q)
        return min(r, 2*t.q-r)
    a = {f: [] for f in ATOMS}
    for l,u,_ in t.cells:
        for key,value in zip(ATOMS, (u-l, abs(l+u), 2*max(-l,u), abs(2*l), abs(2*u),
                                     t.q, dist(l+u), dist(2*l), dist(2*u)), strict=True):
            a[key].append(value)
    return a


def tabulate(trials):
    """Rows are all syntactic hypotheses. Columns are unlabeled experiments."""
    m = max(len(t.cells) for t in trials)
    f = {s: np.zeros((len(trials),m),dtype=np.int16) for s in ("0",)+ATOMS}
    r = []
    for i,t in enumerate(trials):
        a = features(t)
        for name,row in a.items():
            f[name][i,:len(row)] = row
        r.append(price_ranks(t,a))
    terms = np.stack([(apply(op,f[x],f[y]) if op else f[x]).max(axis=1) for x,op,y in TERMS])
    ranks = np.asarray(r, dtype=np.int16).T
    return np.stack([apply(g.op, terms[g.term], ranks[g.rank]) for g in language()])


def predict(rule, trial):
    """Scalar evaluator for one selected expression, including unseen inputs."""
    data = features(trial)
    data["0"] = [0]*len(trial.cells)
    x,op,y = TERMS[rule.term]
    t = max(apply(op,a,b) for a,b in zip(data[x],data[y])) if op else max(data[x])
    r = price_ranks(trial,data)[rule.rank]
    return int(apply(rule.op,t,r))
