"""Exact identifications in the frozen grammar. The planning code never sees a target.

All identities hold for ordered signed intervals, integer prices 1..100 and the
exact distance-to-lattice features of grammar.py. Never collapse rows simply
because they happen to coincide on the current experiment pool.
"""
from __future__ import annotations
from collections import Counter
from functools import lru_cache
from itertools import combinations_with_replacement, product
import numpy as np
from .grammar import TERMS, RANKS, language, tabulate
from .problems import Trial


def norm_term(term):
    x, op, y = term
    pair = frozenset((x, y))
    if op == "+" and pair == {"W", "C"}:
        return "D", "", ""
    if op == "|-|" and "D" in pair:
        if "C" in pair:
            return "W", "", ""
        if "W" in pair:
            return "C", "", ""
    if op == "max":
        if pair == {"L", "U"}:
            return "D", "", ""
        # The first entry bounds every element of the second one.
        for big, small in (("D", {"W","C","L","U","G","GL","GU"}),
                           ("C", {"G"}), ("L", {"GL"}), ("U", {"GU"}),
                           ("Q", {"G","GL","GU"})):
            if big in pair and (pair - {big}) <= small:
                return big, "", ""
    return term


def signature(rule):
    term = norm_term(TERMS[rule.term])
    order, charge = RANKS[rule.rank]
    if not rule.term:
        return "tail", order, charge
    if not rule.rank:
        return "peak", term
    if rule.op == "max":
        x,op,y = term
        covers = {x, y} if op in ("+", "max") else {x} if not op else set()
        if "D" in covers or {"L","U"} <= covers:
            return "peak", term
        # For any remaining D strictly above this peak, D must equal U
        # (or L). All those cells are ahead of the others under both sorts.
        if (order == "U" and "L" in covers) or (order == "L" and "U" in covers):
            order = "D"
    return rule.op, term, order, charge


@lru_cache(maxsize=1)
def groups():
    by_key = {}
    for k,r in enumerate(language()):
        by_key.setdefault(signature(r), []).append(k)
    return tuple(tuple(block) for block in by_key.values())


@lru_cache(maxsize=1)
def canonical_map():
    out = np.empty(len(language()), dtype=np.int32)
    for block in groups():
        out[list(block)] = block[0]
    out.setflags(write=False)
    return out


def representatives(ids):
    return np.unique(canonical_map()[ids])


@lru_cache(maxsize=1)
def micro_domain():
    """Ordered cells. Never sort a pair because tie-breaking uses input order."""
    atoms = tuple((l,u,p) for l,u in combinations_with_replacement(range(-2,3), 2) for p in (1,2))
    return tuple(Trial(rows, q, budget)
                 for size in (1,2) for rows in product(atoms, repeat=size)
                 for q in (1,2,3) for budget in range(1+sum(c[2] for c in rows)))


@lru_cache(maxsize=1)
def micro_predictions():
    """Unlabeled table. The entries are doubled errors and are at most 12 here."""
    trials = micro_domain()
    table = np.empty((len(language()),len(trials)), dtype=np.uint8)
    for start in range(0, len(trials), 256):
        block = tabulate(trials[start:start+256])
        if block.min() < 0 or block.max() > 12:
            raise ValueError("micro-domain bound violated")
        table[:, start:start+block.shape[1]] = block
    table.setflags(write=False)
    return table


def distinguishing_inputs():
    """Extract an irredundant set of *unlabeled* witnesses to all class differences."""
    trials = micro_domain()
    a = micro_predictions()
    known = np.zeros(len(language()),dtype=np.int64)
    chosen = []
    n = 1
    for j,t in enumerate(trials):
        if len(t.cells)!=2:
            continue
        # Re-encode without collisions. Every column value is nonnegative.
        _, updated = np.unique(known*(int(a[:,j].max())+1)+a[:,j].astype(np.int64),return_inverse=True)
        size = int(updated.max())+1
        if size>n:
            chosen.append(j)
            known,n = updated,size
        if n==len(groups()):
            break
    if n != len(groups()) or not np.array_equal(known,known[canonical_map()]):
        raise ValueError("symbolic upper bound and numerical lower bound disagree")
    for j in chosen.copy():
        proposal = [k for k in chosen if k!=j]
        if len(set(row.tobytes() for row in a[:,proposal].copy())) == n:
            chosen=proposal
    return [trials[k].record() for k in chosen]


def partition_evidence():
    return {"expressions":len(language()), "classes":len(groups()),
            "multiplicity":{str(k):v for k,v in sorted(Counter(map(len, groups())).items())},
            "witnesses":distinguishing_inputs()}
