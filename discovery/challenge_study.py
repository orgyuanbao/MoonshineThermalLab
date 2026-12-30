"""Paired, deterministic evaluation, with a fresh held-out set scored after fitting."""
from __future__ import annotations
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from runtime import dump, require
from .benchmark import sources
from .challenge import prefix, extend
from .challenger import POLICIES
from .environment import WORLDS, measure
from .grammar import language, tabulate
from .planner import Library
from .problems import designs, digest
from .semantics import representatives


def plan():
    hashes = sources()
    for name in ("challenge_study.py", "challenge.py", "challenger.py", "semantics.py"):
        hashes[name] = sha256(Path(__file__).with_name(name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return {"first_seed":940100, "repeats":64, "pool_size":32, "pool_budget":16,
            "extra":7, "checkpoints":[0,1,2,3,4,5,6,7], "test_seed":809541, "test_size":1024,
            "worlds":list(WORLDS), "strategies":list(POLICIES), "sources":hashes,
            "grammar":digest([r.code for r in language()])}


def fit(directory, quiet=False):
    directory = Path(directory)
    cfg = plan()
    dump(directory/"plan.json", cfg)
    index = {r.code:i for i,r in enumerate(language())}
    records = []
    with TemporaryDirectory() as home:
        for j in range(cfg["repeats"]):
            seed = cfg["first_seed"] + j
            lib = Library(designs(seed, cfg["pool_size"]))
            for w in WORLDS:
                mind, start = prefix(lib, w, seed, cfg["pool_budget"], Path(home))
                require(len(mind.ids)>0, "No candidate left on these four worlds")
                row = {"seed":seed, "world":w, "status":start["status"],
                       "base":[[e["index"],e["observed2"]] for e in mind.history],
                       "initial":[int(mind.ids[0]), start["remaining"], start["classes"]],
                       "base_chain":mind.history[-1]["digest"], "arms":{}}
                for policy in POLICIES:
                    probes, end = extend(mind, w, seed, cfg["extra"], policy, Path(home))
                    require(end["remaining"]>0, "Unknown rule in experiment")
                    row["arms"][policy] = {
                        "path":[[p["index"], p["observed2"], index[p["next_conjecture"]],
                                 p["survivors"], p["classes"]] for p in probes],
                        "chain":probes[-1]["digest"] if probes else row["base_chain"]}
                records.append(row)
            if not quiet and (j+1)%8 == 0:
                print("fit", j+1, "/", cfg["repeats"], flush=True)
    dump(directory/"runs.json", records)
    lock = {"plan":digest(cfg), "records":digest(records), "pairs":len(records)}
    dump(directory/"lock.json", lock)
    return lock


def load(directory, name):
    return json.loads((Path(directory)/(name+".json")).read_bytes())


def grade(directory):
    cfg, records, lock = (load(directory, name) for name in ("plan","runs","lock"))
    require(cfg == plan() and lock == {"plan":digest(cfg),"records":digest(records),"pairs":len(records)},
            "Study sources or records changed")
    expected = [(cfg["first_seed"]+j,w) for j in range(cfg["repeats"]) for w in WORLDS]
    require([(r["seed"], r["world"]) for r in records] == expected, "Unpaired study")
    for r in records:
        require(set(r["arms"]) == set(POLICIES) and 1<=len(r["base"])<=cfg["pool_budget"],
                "Missing arm or pool observation")
        for info in r["arms"].values():
            path = info["path"]
            sizes = [r["initial"][-1]]+[p[-1] for p in path]
            require(len(path)<=cfg["extra"] and (sizes[-1]==1 or len(path)==cfg["extra"])
                    and all(a>b>=1 for a,b in zip(sizes,sizes[1:])), "Invalid probe sequence")
    test = designs(cfg["test_seed"], cfg["test_size"], large=True)
    require(min(len(t.cells) for t in test)>4, "Held-out size overlaps")
    y = {w:[measure(t,w) for t in test] for w in WORLDS}
    table = tabulate(test)
    hits = {w:(table==np.asarray(y[w])).sum(axis=1).tolist() for w in WORLDS}

    def snapshot(r, policy, k):
        path = r["arms"][policy]["path"]
        best, _, n = path[min(k,len(path))-1][2:] if k and path else r["initial"]
        score = hits[r["world"]][best]
        if n == 1:
            require(score == len(test), "Claimed uniqueness fails on a fresh test")
        return (int(n==1), int(score==len(test)), len(test)-score, min(k,len(path)))

    def summary(rows, policy, k):
        a = [snapshot(r,policy,k) for r in rows]
        return dict(zip(("identified","perfect","errors","additional_calls"), map(sum, zip(*a))))

    def difference(policy, k, key):
        # Pair by (seed,world), not by individual test input.
        diff = [snapshot(r, "balanced", k)[key] - snapshot(r,policy,k)[key] for r in records]
        return {"win":sum(x>0 for x in diff), "tie":diff.count(0), "loss":sum(x<0 for x in diff)}

    by_budget = {p:{str(k):summary(records,p,k) for k in cfg["checkpoints"]} for p in POLICIES}
    return {"run_hash":digest(lock), "pairs":len(records), "base_queries":sum(len(r["base"]) for r in records),
            "base_status":dict(Counter(r["status"] for r in records)),
            "test_input_hash":digest([t.record() for t in test]),"test_labels_hash":digest(y),
            "test_inputs":len(test),"test_labels":len(test)*len(y), "by_budget":by_budget,
            "by_world":{w:{str(k):summary([r for r in records if r["world"]==w],"balanced",k)
                            for k in (0,1,2,7)} for w in WORLDS},
            "paired_at_two":{p:{"identified":difference(p,2,0), "perfect":difference(p,2,1)}
                             for p in POLICIES if p != "balanced"},
            "calls_histogram":{p:{str(k):v for k,v in sorted(Counter(
                len(r["arms"][p]["path"]) for r in records).items())} for p in POLICIES}}


def verify(directory, full=False):
    from .challenge import replay
    from verify_questions import verify as check_seven
    replay(load(directory,"demo"))
    check_seven(load(directory,"seven"))
    require(grade(directory)==load(directory,"score"), "Stored challenge scores changed")
    if full:
        from .seven import construct
        require(construct()==load(directory,"seven"), "Shared panel construction changed")
        with TemporaryDirectory() as home:
            require(fit(home, quiet=True)==load(directory,"lock"),"Changed study decisions")
            require(grade(home)==load(directory,"score"),"Changed study score")
    return True


if __name__ == "__main__":
    import sys
    root = Path(sys.argv[1])
    if any((root/(name+".json")).exists() for name in ("plan","runs","score","lock")):
        raise SystemExit("Select a fresh output directory")
    fit(root)
    dump(root/"score.json", grade(root))
