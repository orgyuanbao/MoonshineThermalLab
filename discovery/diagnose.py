"""Execute the compiled four-target strategy or accept answers from another instrument.

Only the response tree is passed to the navigator. It filters the entire grammar
after every answer. If a response leaves the tree, use blind dispute search.
"""
from __future__ import annotations
from collections import Counter
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

import numpy as np

from runtime import ROOT, require
from verify_proof import read
from .challenge import MicroLab, PROBE
from .challenger import choose
from .grammar import language, tabulate
from .problems import digest
from .semantics import micro_domain, representatives

DATA = ROOT/"results"/"counterexample"
FORMAT = "thermal-inspection-1"


def policy_tree():
    proof = read(DATA/"tree.json")
    require(proof["digest"]==digest({k:v for k,v in proof.items() if k!="digest"}),
            "Modified adaptive policy")
    return proof["tree"]


class Navigator:
    def __init__(self, tree):
        self.node = tree
        self.ids = np.arange(len(language()))
        self.waiting = None
        self.history = []
        self.prior = digest(tree)

    def status(self):
        if not len(self.ids):
            return "refuted"
        if len(representatives(self.ids)) == 1:
            return "unique_class"
        return "unresolved"

    def propose(self):
        require(self.status()=="unresolved" and self.waiting is None, "No question due")
        if self.node:
            i = self.node["index"]
            require(type(i) is int and 0<=i<len(micro_domain()), "Invalid branch")
        else:
            i = choose(self.ids, "joint", Random(0))
        trial = micro_domain()[i]
        column = tabulate([trial])[:,0]
        reps = representatives(self.ids)
        votes = Counter(column[reps].tolist())
        require(len(votes)>1 and not any(r["index"]==i for r in self.history),
                "Non-discriminating or repeated question")
        codes = language()
        rival = next(j for j in reps if column[j]!=column[reps[0]])
        q = {"index":i, "turn":len(self.history)+1, "trial":trial.record(),
             "method":"tree" if self.node else "fallback",
             "survivors_before":len(self.ids), "classes_before":len(reps),
             "class_votes2":{str(k):votes[k] for k in sorted(votes)},
             "conjectures":[{"formula":codes[k].code, "prediction2":int(column[k])}
                            for k in (reps[0],rival)], "prior":self.prior}
        self.waiting = (q,digest(q),column)
        return i,self.waiting[1]

    def observe(self,index,value2,commitment):
        require(self.waiting is not None and type(index) is int and type(value2) is int
                and value2>=0, "Invalid measurement")
        q,link,column = self.waiting
        require(q["index"]==index and digest(q)==link==commitment, "Measurement for a different question")
        matches = column[self.ids]==value2
        self.ids = self.ids[matches]
        self.node = self.node["next2"].get(str(value2)) if self.node else None
        event = dict(q, commitment=link, observed2=value2, survivors=len(self.ids),
                     classes=len(representatives(self.ids)), refuted_incumbent=bool(not matches[0]),
                     next_conjecture=language()[self.ids[0]].code if len(self.ids) else None,
                     left_tree=q["method"]=="tree" and self.node is None)
        event["digest"] = digest(event)
        self.prior = event["digest"]
        self.history.append(event)
        self.waiting = None
        return event


def run(world="both", *, budget=12, answers2=None):
    """Explicit manual mode has no connection to the simulator or its target."""
    require(type(budget) is int and 1<=budget<=128,"Budget must be in 1..128")
    manual = answers2 is not None
    if manual:
        require(world is None and type(answers2) is list and len(answers2)<=budget,
                "Provide one source of observations")
    tree = policy_tree()
    nav = Navigator(tree)
    with TemporaryDirectory() as home:
        lab = None if manual else MicroLab(world,budget,Path(home))
        for turn in range(budget):
            if nav.status()!="unresolved":
                break
            i,link = nav.propose()
            if manual:
                if turn==len(answers2):
                    break
                nav.observe(i, answers2[turn],link)
            else:
                lab.register(nav.waiting[0])
                nav.observe(*lab.query(i,link))
        require(len(nav.history)==(len(answers2) if manual else len(lab.used)),
                "Surplus measurement or query")
    result = {"status":nav.status(), "queries":len(nav.history),
              "classes":len(representatives(nav.ids)), "remaining":len(nav.ids),
              "selected":language()[nav.ids[0]].code if len(nav.ids) else None,
              "survivor_digest":digest(nav.ids.tolist())}
    report = {"format":FORMAT, "settings":{"world":world,"budget":budget,"answers2":answers2},
              "unit":"doubled loss", "tree_hash":digest(tree),
              "source":"manual" if manual else "Moonshine ToolManager.dispatch",
              "tool":None if manual else PROBE, "history":nav.history, "result":result,
              "pending":nav.waiting[0] if nav.waiting else None}
    return {**report, "run_hash":digest(report)}


def replay(report):
    require(report["format"]==FORMAT and set(report["settings"])=={"world","budget","answers2"},
            "Unknown inspection format")
    require(digest(run(**report["settings"]))==digest(report),"Inspection failed to replay")
    return True
