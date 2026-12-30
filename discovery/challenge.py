"""Run a frozen pool search and follow up with adaptive out-of-pool probes."""
from __future__ import annotations
from pathlib import Path
from tempfile import TemporaryDirectory

from runtime import require
from .challenger import Challenger, POLICIES
from .environment import WORLDS
from .grammar import language
from .planner import Library, Planner
from .problems import designs, digest
from .semantics import micro_domain, representatives
from .session import Apparatus, ASK

PROBE = "probe_counterexample"
FORMAT = "thermal-challenge-1"


class MicroLab(Apparatus):
    """Use a separate Moonshine schema for the larger public probe domain."""
    def __init__(self, world, budget, folder):
        super().__init__(micro_domain(), world, budget, folder)
        from moonshine.tools.registry import ToolDefinition
        self.manager.registry.register(ToolDefinition(
            name=PROBE, description="Score one committed 1- or 2-cell test by exhaustive search.",
            parameters={"type":"object","additionalProperties":False,"required":["index","commitment"],
                        "properties":{"index":{"type":"integer","minimum":0,"maximum":len(self.trials)-1},
                                      "commitment":{"type":"string"}}},
            handler=self._answer, handler_name="challenge.probe_counterexample", source="project",
            source_path=str(Path(__file__).resolve()), body="One observation per prior commitment."))

    def query(self, index, commitment):
        return self.manager.dispatch(PROBE, dict(index=index, commitment=commitment), {"mode":"challenge"})


def prefix(lib, world, seed, budget, folder):
    # Keep the original algorithm unchanged in *all* study arms.
    mind = Planner(lib, "active", seed+1000003)
    lab = Apparatus(lib.trials, world, budget, folder)
    for _ in range(budget):
        options = mind.choices()
        if not options:
            break
        question = mind.propose(options[0])
        lab.register(mind.waiting[0])
        mind.observe(*lab.query(*question))
    status = mind.finish()
    require(len(mind.history) == len(lab.used), "Unaccounted pool query")
    status["classes"] = len(representatives(mind.ids))
    return mind, status


def extend(mind, world, seed, extra, policy, folder):
    require(type(extra) is int and 0 <= extra <= 128 and policy in POLICIES, "Invalid probe settings")
    if not len(mind.ids):
        return [], {"status":"refuted", "classes":0, "remaining":0, "selected":None, "queries":0,
                    "survivor_digest":digest([])}
    prior = mind.history[-1]["digest"] if mind.history else mind.lib.identity
    learner = Challenger(mind.ids, prior, policy, seed+2000003)
    if extra and learner.status() == "unresolved":
        lab = MicroLab(world, extra, folder)
        for _ in range(extra):
            if learner.status() != "unresolved":
                break
            proposal = learner.propose()
            lab.register(learner.waiting[0])
            learner.observe(*lab.query(*proposal))
        require(len(lab.used) == len(learner.history), "Unaccounted probe")
    return learner.history, learner.result()


def run(world="both", *, seed=45, count=32, budget=16, extra=7, policy="balanced"):
    require(type(count) is int and 1 <= count <= 2048 and world in WORLDS, "Invalid pool or world")
    config = dict(world=world, seed=seed, count=count, budget=budget, extra=extra, policy=policy)
    lib = Library(designs(seed, count))
    with TemporaryDirectory() as home:
        mind, before = prefix(lib, world, seed, budget, Path(home))
        probes, after = extend(mind, world, seed, extra, policy, Path(home))
    report = {"format":FORMAT, "settings":config, "unit":"doubled loss",
              "tools":[ASK, PROBE], "dispatcher":"Moonshine ToolManager.dispatch",
              "pool_hash":lib.identity, "grammar_hash":digest([r.code for r in language()]),
              "history":mind.history, "before":before, "probes":probes, "result":after}
    return {**report, "run_hash":digest(report)}


def replay(report):
    require(report["format"] == FORMAT and
            set(report["settings"]) == {"world", "seed", "count", "budget", "extra", "policy"},
            "Unexpected challenge format")
    expected = run(**report["settings"])
    require(digest(expected) == digest(report), "Changed counterexample record")
    return True
