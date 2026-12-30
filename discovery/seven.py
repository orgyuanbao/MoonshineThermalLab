"""Offline exact design of a shared regression suite. Never imported by the blind planner.

A constraint is a pair (scoring world, wrong expression). The legal tests
refuting it form a bit set. Seven disjoint sets lower-bound every fixed suite.
A hitting set of the same cardinality is a constructive upper bound.
"""
from __future__ import annotations
import numpy as np
from runtime import require
from .environment import WORLDS, measure
from .grammar import language
from .problems import digest
from .semantics import micro_domain, micro_predictions, partition_evidence


def positions(bits):
    while bits:
        bit = bits & -bits
        yield bit.bit_length()-1
        bits -= bit


def critical_constraints(table, labels):
    # Equal sets are interchangeable. Hitting a subset also hits its superset.
    unique = {}
    correct = {}
    for world, y in labels.items():
        correct[world] = []
        for i, packed in enumerate(np.packbits(table != y, axis=1, bitorder="little")):
            bits = int.from_bytes(packed, "little")
            if not bits:
                correct[world].append(language()[i].code)
            else:
                unique.setdefault(bits, (world, language()[i].code))
    minimal = []
    for bits in sorted(unique,key=int.bit_count):
        if not any(x & bits == x for x in minimal):
            minimal.append(bits)
    return minimal, unique, correct


def packing(sets, width=64):
    """Search a small prefix of sparse constraints. Only a witnessed bound is used."""
    best = []
    def visit(tail, chosen):
        nonlocal best
        if len(chosen)>len(best):
            best = chosen
        while len(chosen)+len(tail)>len(best):
            i, *tail = tail
            visit([x for x in tail if sets[i]&sets[x]==0], chosen+[i])
    visit(list(range(min(width,len(sets)))), [])
    return best


def complexity(t):
    return len(t.cells), sum(abs(l)+abs(u)+w for l,u,w in t.cells)+t.q+t.budget


def match_bound(sets, packed, trials):
    """Seek one column per disjoint set. No floating point optimization is needed."""
    nbytes=(len(trials)+7)//8
    raw=np.stack([np.frombuffer(bits.to_bytes(nbytes,"little"),dtype=np.uint8) for bits in sets])
    incidence=np.unpackbits(raw,axis=1,bitorder="little")[:,:len(trials)]
    columns=[int.from_bytes(x,"little") for x in np.packbits(incidence.T,axis=1,bitorder="little")]
    union=0
    for i in packed:
        require(not union & sets[i],"Overlapping lower-bound witnesses")
        union |= sets[i]
    # If equality is attained, every question lies in exactly one packed set.
    pool=0
    seen=set()
    for j in sorted(positions(union),key=lambda x:(complexity(trials[x]),x)):
        if columns[j] not in seen:
            pool |= 1<<j
            seen.add(columns[j])
    def dfs(uncovered, eligible, picked):
        if not uncovered:
            return picked
        if len(picked)>=len(packed):
            return None
        choices = min((sets[i]&eligible for i in positions(uncovered)),key=int.bit_count)
        for j in sorted(positions(choices),
                        key=lambda x:(-(columns[x]&uncovered).bit_count(),complexity(trials[x]),x)):
            bucket=next(sets[i] for i in packed if sets[i] & (1<<j))
            found=dfs(uncovered & ~columns[j],eligible & ~bucket,picked+[j])
            if found is not None:
                return found
            eligible &= ~(1<<j)
        return None
    return dfs((1<<len(sets))-1,pool,[])


def construct():
    trials = micro_domain()
    a = micro_predictions()
    # The following labels are paid for exhaustively in this OFFLINE phase.
    labels = {world:np.array([measure(t,world) for t in trials],np.uint8) for world in WORLDS}
    sets, distinct, correct = critical_constraints(a,labels)
    lower = packing(sets)
    tests = match_bound(sets,lower,trials)
    require(tests is not None and len(tests)==len(lower),"Gap between upper and lower bounds")
    survivors = {}
    for world,y in labels.items():
        valid = np.flatnonzero(np.all(a[:,tests]==y[tests],axis=1))
        survivors[world] = [language()[i].code for i in valid]
        require(survivors[world]==correct[world],"Suite misses an incorrect expression")
    proof = {"format":"thermal-shared-panel-1", "partition":partition_evidence(),
             "domain_size":len(trials),"offline_evaluations":len(labels)*len(trials),
             "incorrect_pairs":sum(len(language())-len(v) for v in correct.values()),
             "distinct_refutation_sets":len(distinct), "inclusion_minimal_sets":len(sets),
             "minimum":len(lower), "survivors":correct,
             "tests":[{"id":j,"trial":trials[j].record(),
                       "answers2":{w:int(y[j]) for w,y in labels.items()}} for j in tests],
             "disjoint":[{"world":distinct[sets[i]][0], "formula":distinct[sets[i]][1],
                          "count":sets[i].bit_count(),
                          "hit":next(j for j in tests if sets[i] & (1<<j))} for i in lower]}
    return {**proof, "digest":digest(proof)}
