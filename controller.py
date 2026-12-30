"""Goal-driven inference. The boundary proxy selects actions; only checked integers certify."""
from __future__ import annotations

from fractions import Fraction as F
from pathlib import Path
from runtime import require
from boundary import BoundaryCache, np
from certificate import Q, canonical, scaled, status
from factor_tool import make_manager

POLICIES = ("reference", "project", "cg1", "cg2", "trace", "project_trace")
DEFAULT_TAU = F(1,1000)
LIMIT = 24


def boundary_hint(s):
    """Cheap floating diagnostic restricted to B. It never certifies a stop."""
    c = s.cache
    d = c.side @ c.g.beta(s.h)
    z = -s.r / d
    v = s.v-s.u
    l, u = float(z.min()), float(z.max())
    a, b = float(v.min()), float(v.max())
    return max(0., b+l, -a-u), max(b+u,-a-l)


def inspect_trace(runtime):
    task = runtime["task"]
    l,u = boundary_hint(task.s)
    return {"kind":"trace", "estimate":[l,u]}


def project_trace(runtime):
    task = runtime["task"]
    require(not task.projected and task.s.steps == 0, "Projection must precede PCG")
    task.s.project()
    task.projected = True
    return {"kind":"project"}


def refine(runtime, *, count):
    task = runtime["task"]
    require(type(count) is int and 1<=count<=task.budget-task.s.steps, "PCG budget exceeded")
    actual = task.s.advance(count)
    return {"kind":"pcg","requested":count,"steps":actual}


def direct(runtime):
    task = runtime["task"]
    require(task.allow_dense and not task.used_dense, "Dense solve disabled")
    task.s.direct()
    task.used_dense = True
    return {"kind":"dense"}


def verify(runtime):
    task = runtime["task"]
    s = task.s
    x = scaled(s.candidate(),len(s.pred))
    proof = s.check.from_ints(x)
    if task.store:
        task.witnesses.append(x)
    task.lo = max(task.lo, proof.lo)
    task.hi = proof.hi if task.hi is None else min(task.hi, proof.hi)
    require(task.lo <= task.hi, "Disjoint rigorous intervals")
    task.state = status(task.lo,task.hi,task.tau)
    task.checks += 1
    return {"kind":"certify","at_step":s.steps,"method":s.method,**proof.summary(),
            "lo":task.lo,"hi":task.hi,"state":task.state}


TOOLS = {"trace_hint":inspect_trace, "coarse_project":project_trace,
         "boundary_cg":refine, "boundary_solve":direct, "integer_enclosure":verify}


def dispatcher(folder):
    manager = make_manager(folder)
    from moonshine.tools.registry import ToolDefinition
    for name,fn in TOOLS.items():
        args = {"count":{"type":"integer","minimum":1,"maximum":LIMIT}} if fn is refine else {}
        manager.registry.register(ToolDefinition(name=name,description=name.replace("_"," "),
            parameters={"type":"object","properties":args,"required":list(args),"additionalProperties":False},
            handler=fn,handler_name="controller."+fn.__name__,source="project",
            source_path=str(Path(__file__).resolve()),body="A single bounded step of the thermal controller."))
    return manager


class Task:
    def __init__(self, s, tau, budget, allow_dense, store, target):
        self.s = s
        self.tau, self.budget, self.allow_dense, self.store = tau,budget,allow_dense,store
        self.projected = self.used_dense = False
        self.target = target
        self.lo, self.hi, self.checks = 0, None, 0
        self.state = "unresolved"
        self.witnesses, self.log = [], []

    def ready(self):
        return self.state != "unresolved" and (self.target is None or
                (self.hi-self.lo)*self.target.denominator <= self.target.numerator*Q)

    def point(self):
        require(self.hi is not None, "No certificate")
        return {"lo":self.lo, "hi":self.hi, "scale":Q, "status":self.state,
                "goal_met":self.ready(),"tau":str(self.tau),
                "target":None if self.target is None else str(self.target),
                "n":self.s.cache.n,"reference":str(self.s.cache.ref),"h":self.s.h.tolist(),
                "pcg":self.s.steps,"checks":self.checks,"dense":self.used_dense,
                "projected":self.projected,"actions":self.log}


class ResearchAgent:
    def __init__(self, manager, cache: BoundaryCache, policy="trace"):
        require(policy in POLICIES, "Unknown policy")
        self.manager, self.cache, self.policy = manager, cache, policy

    def solve(self, h, tau=DEFAULT_TAU, budget=LIMIT, allow_dense=True, store=False, target=None):
        tau = canonical(tau)
        if target is not None:
            target = canonical(target)
        require(isinstance(tau,F) and 0 <= tau <= 16, "Tolerance must be rational in [0,16]")
        require(type(budget) is int and 0 <= budget <= LIMIT, "Invalid computational budget")
        require(target is None or (isinstance(target,F) and target>0), "Width must be positive")
        task = Task(self.cache.state(h),tau,budget,allow_dense,store,target)
        run = {"task":task,"mode":"research"}
        def invoke(name, reason, **arguments):
            receipt = self.manager.dispatch(name,arguments,run)
            require(receipt.get("kind"), "Missing receipt")
            task.log.append({"tool":name,"reason":reason,**receipt})
            return receipt

        if self.policy in ("project","project_trace"):
            invoke("coarse_project","test_coarse_space")
        if self.policy in ("cg1","cg2") and budget:
            invoke("boundary_cg","fixed_warmup",count=min(budget,int(self.policy[-1])))
        stalled = False
        if self.policy in ("trace","project_trace"):
            for _ in range(min(4,budget)):
                estimate = invoke("trace_hint","choose_first_check")["estimate"]
                if not estimate[0] <= float(tau) < estimate[1]:
                    break
                observed = invoke("boundary_cg","ambiguous_boundary",count=1)
                if observed["steps"] != 1:
                    stalled = True
                    break
        invoke("integer_enclosure","first_check")
        last = None
        while not task.ready() and task.s.steps < budget and not stalled:
            # If the interval is wide or shrinking slowly, batch steps.
            width = task.hi-task.lo
            cut = tau.numerator*Q
            wide = width*tau.denominator > cut//2
            central = abs((task.lo+task.hi)*tau.denominator-2*cut)*4 < width*tau.denominator
            count = 3 if wide and central else (2 if wide or central else 1)
            if last is not None and width*2 >= last:
                count = max(4,count)
            if target is not None and task.state != "unresolved":
                count = 3
            count = min(budget-task.s.steps,count)
            reason = "threshold_inside" if task.state=="unresolved" else "requested_width"
            last = width
            observed = invoke("boundary_cg",reason,count=count)
            stalled = observed["steps"] != count
            if observed["steps"]:
                invoke("integer_enclosure","check_progress")
        if not task.ready() and allow_dense:
            invoke("boundary_solve","stagnation" if stalled else "budget_reached")
            invoke("integer_enclosure","check_dense")
        require(task.checks and task.log[-1]["kind"]=="certify", "No authority to stop")
        return task
