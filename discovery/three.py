"""Search a larger, structured design space for a sharp three-experiment suite.

The analytical lower bound uses the continuous unit-cost target. Along its
path we must separately disprove a peak alone, a left-endpoint substitute and
a right-endpoint substitute. See docs/research.tex. Any legal suite meeting
that bound proves optimality, even if the design search is not exhaustive.
"""
from __future__ import annotations
from itertools import combinations_with_replacement, product

import numpy as np

from runtime import require
from .grammar import language, tabulate
from .environment import WORLDS, measure
from .problems import Trial, digest
from .seven import critical_constraints, match_bound

WITNESSES = ("peak(W)", "max(peak(|C-L|),rest(D,unit))", "max(peak(|C-U|),rest(D,unit))")


def designs():
    """Structured search. Include a pricing contrast and two signs of midpoint."""
    intervals = tuple(combinations_with_replacement(range(-4,5),2))
    for prices,q in (((1,1,2),1), ((1,1,1),1), ((1,1),4)):
        for rows in product(intervals,repeat=len(prices)):
            width2 = max(u-l for l,u in rows)
            risk = [max(-l,u) for l,u in rows]
            if prices[-1]==2:
                # Target one trial where the unit-price budget cannot buy
                # every dangerous cell and the expensive one is most at risk.
                if 2*min(risk)<=width2 or risk[-1]<=max(risk[:-1]) or risk[0]==risk[1]:
                    continue
            else:
                if len(rows)==3 and 2*min(risk)>=width2:
                    continue
                widest = [(l,u) for l,u in rows if u-l==width2]
                if not (all(l<0<u and l+u>0 for l,u in widest) or
                        all(l<0<u and l+u<0 for l,u in widest)):
                    continue
            yield Trial(tuple((l,u,p) for (l,u),p in zip(rows,prices)),q,2)


def construct():
    trials = tuple(designs())
    rules = language()
    a = np.empty((len(rules),len(trials)),dtype=np.uint8)
    for i in range(0,len(trials),256):
        values = tabulate(trials[i:i+256])
        require(values.min()>=0 and values.max()<=24,"Candidate overflow")
        a[:,i:i+256] = values
    y = {w:np.array([measure(t,w) for t in trials],dtype=np.uint8) for w in WORLDS}
    sets, _, correct = critical_constraints(a,y)
    index = {r.code:i for i,r in enumerate(rules)}
    # Add the three analytical witnesses even when a smaller set subsumes one.
    for name in WITNESSES:
        mask = np.packbits(a[index[name]]!=y["free"],bitorder="little")
        sets.append(int.from_bytes(mask,"little"))
    ids = match_bound(sets, list(range(len(sets)-3,len(sets))), trials)
    require(ids and len(ids)==3 and sum(map(len,correct.values()))==6, "Design search failed")
    chosen = sorted(ids)
    tests = [{"trial":trials[i].record(), "answers2":{w:int(v[i]) for w,v in y.items()}}
             for i in chosen]
    steps = {}
    for w,target in y.items():
        live = np.arange(len(rules))
        counts = []
        for i in chosen:
            live = live[a[live,i]==target[i]]
            counts.append(len(live))
        survivors = [rules[k].code for k in live]
        require(survivors==correct[w],"Some alternative remains")
        steps[w] = {"remaining":counts, "survivors":survivors}
    result = {"format":"thermal-three-1", "design_count":len(trials),
              "offline_evaluations":len(y)*len(trials), "minimum":3,
              "lower_target":"free", "lower_rivals":list(WITNESSES), "tests":tests, "worlds":steps}
    return {**result,"digest":digest(result)}
