"""Offline design of an optimal adaptive certificate for the four study worlds.

This is deliberately separate from blind counterexample search. It uses all
four response functions to compile a decision tree. Its node ids and edge
labels are sufficient to deploy the policy without a world identifier.
"""
from __future__ import annotations
from collections import defaultdict
from functools import lru_cache

import numpy as np

from runtime import require
from .environment import WORLDS, measure
from .grammar import language
from .problems import digest
from .semantics import micro_domain, micro_predictions
from .seven import critical_constraints, complexity, packing, positions


class Space:
    """A set cover instance for a single possible target function."""
    def __init__(self, world, y, trials, table):
        sets, unique, _ = critical_constraints(table, {world:y})
        self.sets = sets
        lower = packing(sets)
        union = 0
        for i in lower:
            require(not union & sets[i], "Inconsistent lower bound")
            union |= sets[i]
        self.bucket = {j:sets[i] for i in lower for j in positions(sets[i])}
        nbytes = (len(trials)+7)//8
        raw = np.stack([np.frombuffer(bits.to_bytes(nbytes,"little"), dtype=np.uint8) for bits in sets])
        incidence = np.unpackbits(raw, axis=1, bitorder="little")[:,:len(trials)]
        self.columns = [int.from_bytes(x,"little") for x in np.packbits(
            incidence.T, axis=1, bitorder="little")]
        self.initial = (world, (1<<len(sets))-1, union)
        self.lower = [{"formula":unique[sets[i]][1], "count":sets[i].bit_count()} for i in lower]


def synthesize(trials, table, labels):
    spaces = {w:Space(w, y, trials, table) for w,y in labels.items()}
    depth = len(next(iter(spaces.values())).lower)
    require(all(len(s.lower)==depth for s in spaces.values()), "Expect matching lower bounds")

    @lru_cache(maxsize=50000)
    def visit(rows):
        # A path meeting the lower bound must hit one unused bucket per
        # question for *each* possible world consistent with the prefix.
        if not rows[0][1]:
            return {} if all(not left for _,left,_ in rows) else None
        eligible = rows[0][2]
        for _,_,available in rows[1:]:
            eligible &= available
        if not eligible:
            return None
        for w,left,available in rows:
            smallest = min((spaces[w].sets[i]&available for i in positions(left)),
                           key=lambda x:(x.bit_count(),x), default=0)
            if not smallest:
                return None
            # Reordering questions is valid once only a single target remains.
            if len(rows)==1:
                eligible = smallest

        def priority(j):
            distinct = len({int(labels[w][j]) for w,_,_ in rows})
            gain = sum((left & spaces[w].columns[j]).bit_count() for w,left,_ in rows)
            return -distinct, -gain, complexity(trials[j]), j

        for j in sorted(positions(eligible), key=priority):
            branches = defaultdict(list)
            for w,left,available in rows:
                space = spaces[w]
                branches[int(labels[w][j])].append(
                    (w, left & ~space.columns[j], available & ~space.bucket[j]))
            children = {}
            for answer, branch in sorted(branches.items(), key=lambda x:-len(x[1])):
                child = visit(tuple(branch))
                if child is None:
                    break
                children[str(answer)] = child
            else:
                return {"index":j, "next2":children}
        return None

    tree = visit(tuple(space.initial for space in spaces.values()))
    require(tree is not None, "Matching adaptive tree not found")
    paths = {}
    for w,space in spaces.items():
        node = tree
        left = np.arange(len(language()))
        path = []
        while node:
            j = node["index"]
            y = int(labels[w][j])
            left = left[table[left,j]==y]
            path.append({"index":j,"trial":trials[j].record(),"observed2":y,"survivors":len(left)})
            node = node["next2"][str(y)]
        require(len(path)==depth and len(left) and np.all(table[left]==labels[w]),
                "Path fails to identify the target function")
        paths[w] = {"path":path, "survivors":[language()[i].code for i in left], "disjoint":space.lower}
    result = {"format":"thermal-adaptive-tree-1", "domain_size":len(trials),
              "offline_evaluations":len(labels)*len(trials), "minimum_depth":depth,
              "tree":tree,"worlds":paths}
    return {**result,"digest":digest(result)}


def construct():
    trials = micro_domain()
    labels = {w:np.array([measure(t,w) for t in trials], np.uint8) for w in WORLDS}
    return synthesize(trials, micro_predictions(), labels)
