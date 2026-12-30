"""Choose an experiment design under the user's question constraints.

Only the questions, never the answer tables from the offline design, are sent to
a fixed-plan learner. The simulator receives the scoring configuration separately.
"""
from __future__ import annotations
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from runtime import require
from verify_proof import read
from . import diagnose
from .grammar import language, tabulate
from .problems import Trial, digest
from .semantics import representatives
from .session import ASK, Apparatus

FORMAT = "thermal-fixed-1"
STRATEGIES = {"three":"扩展题域 · 固定三题", "tree":"小题域 · 自适应四问",
              "seven":"小题域 · 固定七题"}


def strategy(scope, batch):
    require(scope in ("micro","full") and type(batch) is bool, "Unknown experiment constraints")
    return "three" if scope=="full" else "seven" if batch else "tree"


def fixed_trials(name):
    require(name in ("three","seven"), "Not a fixed suite")
    doc = read(diagnose.DATA/(name+".json"))
    require(digest({k:v for k,v in doc.items() if k!="digest"})==doc["digest"], "Changed suite")
    return tuple(Trial.load(r["trial"]) for r in doc["tests"])


def fixed_run(world, name):
    trials = fixed_trials(name)
    route = digest([t.record() for t in trials])
    prior = route
    matrix = tabulate(trials)
    live = np.arange(len(language()))
    history = []
    with TemporaryDirectory() as home:
        lab = Apparatus(trials,world,len(trials),Path(home))
        for i,t in enumerate(trials):
            col = matrix[live,i]
            values, counts = np.unique(matrix[representatives(live),i],return_counts=True)
            q = {"index":i,"trial":t.record(),"turn":i+1,"method":name,
                 "survivors_before":len(live),"classes_before":int(counts.sum()),
                 "class_votes2":{str(int(k)):int(v) for k,v in zip(values,counts)},
                 "prior":prior}
            lab.register(q)
            j,y,receipt = lab.query(i,digest(q))
            require(i==j and digest(q)==receipt and type(y) is int,"Wrong test receipt")
            live = live[col==y]
            event = dict(q, commitment=receipt, observed2=y, survivors=len(live),
                         classes=len(representatives(live)))
            event["digest"] = prior = digest(event)
            history.append(event)
        require(len(lab.used)==len(trials),"Incomplete panel")
    k = len(representatives(live))
    result = dict(status="unique_class" if k==1 else "unresolved" if k else "refuted",
                  queries=len(history),classes=k,remaining=len(live),
                  selected=language()[live[0]].code if k else None,
                  survivor_digest=digest(live.tolist()))
    record = {"format":FORMAT,"settings":{"world":world,"name":name},
              "source":"Moonshine ToolManager.dispatch","tool":ASK,
              "unit":"doubled loss","fixed_before_first_query":route,"history":history,"result":result}
    return {**record,"run_hash":digest(record)}


def run(world, scope="full", batch=False):
    selected = strategy(scope,batch)
    if selected=="tree":
        return diagnose.run(world)
    return fixed_run(world,selected)


def replay(report):
    if report["format"]==diagnose.FORMAT:
        return diagnose.replay(report)
    require(report["format"]==FORMAT and set(report["settings"])=={"world","name"},
            "Invalid fixed design record")
    require(digest(fixed_run(**report["settings"]))==digest(report),"Fixed panel failed to reproduce")
    return True


def deploy(report, case, step, corner, budget):
    from .application import apply_case, check_case
    replay(report)
    result = report["result"]
    require(result["status"]=="unique_class" and result["classes"]==1,"Ambiguous identification")
    record = apply_case(case, result, step=step, corner=corner, budget=budget)
    require(check_case(record),"Invalid grid certificate")
    return {"inspection":report["run_hash"],"grid":record}


def verify_designs(full=False):
    from verify_questions import verify_three
    from .environment import WORLDS
    folder=diagnose.DATA
    proof=read(folder/"three.json")
    verify_three(proof)
    for name in ("three","seven"):
        lab=read(folder/(name+".json"))
        for w in WORLDS:
            report=fixed_run(w,name)
            rows=report["history"]
            require([r["observed2"] for r in rows]==[t["answers2"][w] for t in lab["tests"]]
                    and report["result"]["classes"]==1,"Changed fixed response")
            if name=="three":
                require([r["survivors"] for r in rows]==proof["worlds"][w]["remaining"],
                        "Changed fixed survivors")
    if full:
        from .three import construct
        require(construct()==proof,"Changed three-question design")
    return True
