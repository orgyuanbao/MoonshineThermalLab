"""A paired experiment. No held-out score is computed until all runs are frozen."""
from __future__ import annotations
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
from collections import Counter
import json
from runtime import dump, require
from .environment import WORLDS, measure
from .grammar import language, tabulate
from .planner import Library, Planner, POLICIES
from .session import Apparatus
from .problems import designs, digest
import numpy as np

HERE = Path(__file__).resolve().parent


def design():
    cfg=json.loads((HERE/"design.json").read_bytes())
    require(tuple(cfg["worlds"])==tuple(WORLDS) and tuple(cfg["strategies"])==POLICIES, "Plan mismatch")
    return cfg


def sources():
    files=("design.json","environment.py","planner.py","problems.py","grammar.py","session.py","benchmark.py")
    return {name:sha256((HERE/name).read_bytes().replace(b"\r\n",b"\n")).hexdigest() for name in files}


def fit_one(lib,world,seed,policy,cfg,folder):
    mind = Planner(lib,policy,seed+1000003)
    lab = Apparatus(lib.trials,world,cfg["budget"],folder)
    ids = []
    for _ in range(cfg["budget"]):
        options = mind.choices()
        if not options:
            break
        proposal = mind.propose(options[0])
        lab.register(mind.waiting[0])
        mind.observe(*lab.query(*proposal))
        require(len(mind.ids)>0,"All hypotheses refuted")
        ids.append(int(mind.ids[0]))
    out = mind.finish()
    require(len(mind.history)==len(lab.used) and len(ids)>0,"Unaccounted query")
    return dict(world=world, seed=seed, policy=policy, queries=len(ids), status=out["status"],
                x=[r["index"] for r in mind.history],y2=[r["observed2"] for r in mind.history],
                left=[r["survivors"] for r in mind.history],best=ids,
                chain=mind.history[-1]["digest"])


def fit(directory, quiet=False):
    folder=Path(directory)
    cfg=design()
    header={"design":cfg, "hashes":sources(), "grammar":digest([r.code for r in language()])}
    dump(folder/"plan.json",header)
    records=[]
    with TemporaryDirectory() as home:
        for k in range(cfg["repeats"]):
            seed = k+cfg["first_seed"]
            lib = Library(designs(seed,cfg["pool_size"]))
            for world in WORLDS:
                for policy in POLICIES:
                    row=fit_one(lib,world,seed,policy,cfg,Path(home))
                    records.append(row)
            if not quiet and (k+1)%8==0:
                print("fitted", k+1,"/", cfg["repeats"],flush=True)
    frozen = {"plan":digest(header),"runs":records}
    dump(folder/"fitted.json",frozen)
    lock = {"runs":len(records),"hash":digest(frozen)}
    dump(folder/"lock.json",lock)
    return lock


def grade(directory):
    folder=Path(directory)
    cfg=design()
    header=json.loads((folder/"plan.json").read_bytes())
    frozen=json.loads((folder/"fitted.json").read_bytes())
    lock=json.loads((folder/"lock.json").read_bytes())
    rules=language()
    require(header == {"design":cfg, "hashes":sources(), "grammar":digest([r.code for r in rules])} and
            frozen["plan"]==digest(header) and digest(frozen)==lock["hash"], "Training artifacts changed")
    records=frozen["runs"]
    expected=[(s,w,p) for s in range(cfg["first_seed"],cfg["first_seed"]+cfg["repeats"])
              for w in WORLDS for p in POLICIES]
    require(len(records)==lock["runs"] and [(r["seed"],r["world"],r["policy"]) for r in records]==expected,
            "Missing paired runs")
    test=designs(cfg["test_seed"],cfg["test_size"],large=True)
    require(min(len(t.cells) for t in test)>cfg["pool_cells"][1],"Overlapping problem sizes")
    scores=tabulate(test)
    truth = {w:[measure(t,w) for t in test] for w in WORLDS}
    hits = {w:(scores==np.asarray(truth[w])).sum(axis=1).tolist() for w in WORLDS}
    def summarize(rows):
        def at(r,k):
            return r["best"][min(k,r["queries"])-1]
        check={}
        for k in cfg["checkpoints"]:
            complete=[r for r in rows if r["queries"]<=k and r["status"] in ("pool_agreement","identified")]
            correct=sum(hits[r["world"]][at(r,k)] for r in rows)
            perfect=sum(hits[r["world"]][at(r,k)]==len(test) for r in rows)
            check[str(k)]={"agreed":len(complete),"correct":correct,"tests":len(rows)*len(test),"perfect":perfect}
        return {"runs":len(rows), "capped_queries":sum(r["queries"] for r in rows),
                "at":check,"selected":dict(Counter(rules[r["best"][-1]].code for r in rows))}
    summary={w:{p:summarize([r for r in records if r["policy"]==p and (w=="all" or r["world"]==w)])
                for p in POLICIES} for w in ("all",*WORLDS)}
    pairs={}
    for p in POLICIES[1:]:
        a=[r["queries"] for r in records if r["policy"]=="active"]
        b=[r["queries"] for r in records if r["policy"]==p]
        pairs[p]=dict(fewer=sum(x<y for x,y in zip(a,b)),equal=sum(x==y for x,y in zip(a,b)),
                      more=sum(x>y for x,y in zip(a,b)))
    report={"train_lock":lock,"test_hash":digest([t.record() for t in test]),"label_hash":digest(truth),
            "n_unique_cases":len(test), "n_labels":len(WORLDS)*len(test),"n_expressions":len(rules),
            "summary":summary,"paired_capped_queries_active":pairs}
    dump(folder/"scores.json",report)
    return report


def reproduce(folder):
    folder=Path(folder)
    with TemporaryDirectory() as td:
        fit(td,quiet=True)
        grade(td)
        for name in ("plan.json","fitted.json","lock.json","scores.json"):
            require(json.loads((Path(td)/name).read_bytes())==json.loads((folder/name).read_bytes()),
                    "Paired study mismatch: "+name)
    return True
