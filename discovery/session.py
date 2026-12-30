"""Moonshine bridge and event-sourced experiment loop."""
from __future__ import annotations
from pathlib import Path
from tempfile import TemporaryDirectory
from runtime import dump, require
from factor_tool import make_manager
from .problems import designs, digest
from .environment import WORLDS, measure
from .planner import Library, Planner, POLICIES

ASK = "measure_edit_loss"


def bridge(folder, answer):
    manager = make_manager(folder)
    from moonshine.tools.registry import ToolDefinition
    manager.registry.register(ToolDefinition(
        name=ASK, description="Measure a single committed experiment by exhaustive support search.",
        parameters={"type":"object","additionalProperties":False, "required":["index","commitment"],
                    "properties":{"index":{"type":"integer","minimum":0,"maximum":2047},
                                  "commitment":{"type":"string"}}},
        handler=answer, handler_name="session.measure_edit_loss",source="project",
        source_path=str(Path(__file__).resolve()),body="One label per prior experiment commitment."))
    return manager


class Apparatus:
    def __init__(self, trials, world, budget, folder):
        if world not in WORLDS or type(budget) is not int or not 1 <= budget <= 128:
            raise ValueError("invalid world or budget")
        self.trials = trials
        self._world = world
        self.budget = budget
        self.used = set()
        self.pending = None
        self.manager = bridge(folder,self._answer)

    def register(self, question):
        index=question["index"]
        require(self.pending is None and type(index) is int and 0<=index<len(self.trials)
                and index not in self.used and len(self.used)<self.budget
                and question["trial"]==self.trials[index].record()
                and question["turn"]==len(self.used)+1,"Invalid or duplicate commitment")
        self.pending=(index,digest(question))

    def _answer(self, runtime, *, index, commitment):
        require(type(index) is int and 0<=index<len(self.trials) and index not in self.used,
                "Trial missing or repeated")
        require(self.pending == (index, commitment) and len(commitment)==64,
                "Missing experiment commitment")
        require(len(self.used)<self.budget,"Observation budget exceeded")
        self.used.add(index)
        self.pending=None
        return index, measure(self.trials[index], self._world), commitment

    def query(self, index, commitment):
        return self.manager.dispatch(ASK,dict(index=index,commitment=commitment),
                                     {"mode":"research"})


def run(world="both", *, seed=47, count=384, budget=16, policy="active", on_event=None,
        checkpoint=None, resume=None):
    require(type(count) is int and 1<=count<=2048 and policy in POLICIES,"invalid pool or policy")
    lib = Library(designs(seed,count))
    planner = Planner(lib, policy, seed+1000003)
    config = dict(world=world, seed=seed, count=count, budget=budget, policy=policy)
    report = dict(format="thermal-discovery-1", settings=config, unit="doubled loss",
                  dispatcher="Moonshine ToolManager.dispatch", tool=ASK,
                  pool_hash=lib.identity, candidates=len(lib.rules),
                  grammar_hash=digest([r.code for r in lib.rules]), history=planner.history)
    previous = []
    if resume is not None:
        settings = resume["settings"]
        require(all(settings[k]==v for k,v in config.items() if k != "budget") and
                settings["budget"]<=budget,"Can only extend the budget of the same run")
        require(all(report[k]==resume[k] for k in report if k not in ("settings","history")),
                "Pool or grammar changed")
        previous = resume["history"]
        require(type(settings["budget"]) is int and 1<=settings["budget"]<=128 and
                len(previous)<=settings["budget"] and set(config)==set(settings),"Overspent prior budget")
        extra=set(resume)-set(report)
        require(extra in (set(),{"result","run_hash"},{"pending","commitment"}),"Unexpected resume fields")
        if "result" in resume:
            replay(resume)
        if "pending" in resume:
            require(len(previous)<settings["budget"],"Unfunded pending query")
        require(digest({k:resume[k] for k in report if k not in ("settings","history")})==
                digest({k:report[k] for k in report if k not in ("settings","history")}),
                "Malformed session metadata")
    with TemporaryDirectory() as home:
        lab = Apparatus(lib.trials,world,budget,Path(home))
        for step in range(budget):
            candidates = planner.choices()
            if not candidates:
                break
            ix, commit = planner.propose(candidates[0])
            lab.register(planner.waiting[0])
            if step==len(previous) and resume is not None and "pending" in resume:
                require(digest(resume["pending"])==commit==resume["commitment"],
                        "Pending question was altered")
            if checkpoint and step>=len(previous):
                dump(checkpoint, {**report,"pending":planner.waiting[0],"commitment":commit})
            event = planner.observe(*lab.query(ix,commit))
            if step < len(previous):
                require(digest(event)==digest(previous[step]),"Previous evidence does not replay")
            elif on_event:
                on_event(event)
            if checkpoint and step>=len(previous):
                dump(checkpoint,report)
        require(len(planner.history)>=len(previous)+int(resume is not None and "pending" in resume),
                "Prior run has spurious records")
        require(len(lab.used)==len(planner.history),"Unaccounted observation")
    decision = planner.finish()
    report["result"] = decision
    report["run_hash"] = digest(report)
    if checkpoint:
        dump(checkpoint,report)
    return report


def replay(report):
    require(set(report["settings"])=={"world","seed","count","budget","policy"},
            "Unexpected replay arguments")
    expected = run(**report["settings"])
    require(expected==report and digest(expected)==digest(report), "Experiment log does not reproduce")
    return True
