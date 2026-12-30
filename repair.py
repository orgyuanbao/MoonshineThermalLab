"""Optional goal-directed refinements: certify a unique peak or change a minimum set of cells."""
from __future__ import annotations
from dataclasses import dataclass
from fractions import Fraction as F
from runtime import require
from certificate import Q,canonical
from proofs import pointwise, locate
import numpy as np


def robust_radius(boxes, prediction, budget):
    """Exact real-valued K-edit minimax radius. Rational inputs, no sample lookup."""
    require(type(budget) is int and 0<=budget<=len(boxes) and len(boxes)==len(prediction)>0,
            "Bad edit budget")
    boxes=[tuple(canonical(F(value)) for value in cell) for cell in boxes]
    prediction=[canonical(F(value)) for value in prediction]
    costs, floor = [], F(0)
    for (l,u),p in zip(boxes,prediction):
        l,u,p=map(F,(l,u,p))
        require(l<=u, "Empty interval")
        costs.append(max(p-l,u-p))
        floor=max(floor,(u-l)/2)
    rank=sorted(range(len(costs)),key=lambda i:(-costs[i],i))
    best=max(floor,costs[rank[budget]] if budget<len(rank) else F(0))
    z=[min(max(F(p),F(u)-best),F(l)+best) for p,(l,u) in zip(prediction,boxes)]
    require(sum(a!=b for a,b in zip(z,prediction))<=budget,"Infeasible projection")
    return best,z


def temperature_box(task):
    signed_lo,signed_hi=pointwise(task)
    # pointwise includes +/-1 for the rounded prediction. Undo those two units.
    p=task.s.check.p
    return signed_lo+p+1,signed_hi+p-1


@dataclass
class Plan:
    forced: int
    possible: int
    max_error_units: int
    edits: list
    state: str

    def record(self):
        return {"forced":self.forced,"possible":self.possible,"upper":self.max_error_units,
                "state":self.state,"edits":self.edits}

    def field(self, task):
        require(self.state in ("minimum","sufficient"),"Repair cannot be certified")
        out=task.s.pred.copy()
        for k,z in self.edits:
            out[k]=z/Q
        return out


def plan(task):
    """Use exact midpoint replacements on suspect cells only, with integer proof margins."""
    if task.state=="accept":
        return Plan(0,0,task.hi,[],"minimum")
    lo,hi=pointwise(task)
    cut=(task.tau.numerator*Q)//task.tau.denominator
    certain=np.maximum(lo,-hi)
    possible=np.maximum(-lo,hi)
    fix=possible>cut
    forced=int((certain>cut).sum())
    count=int(fix.sum())
    ids=np.flatnonzero(fix)
    left=lo[ids]+task.s.check.p[ids]+1
    right=hi[ids]+task.s.check.p[ids]-1
    require(np.all(left<=right),"Crossed temperature box")
    center=left+(right-left)//2
    radius=int(((right-left+1)//2).max(initial=0))
    bound=max(radius,int(possible[~fix].max(initial=0)))
    require(0<=forced<=count, "Invalid edit bounds")
    if bound>cut or np.max(np.abs(center),initial=0)>2**53:
        return Plan(forced,count,bound,[],"unresolved")
    edits=[[i,z] for i,z in zip(ids.tolist(),center.tolist()) if z/Q!=float(task.s.pred[i])]
    return Plan(forced,count,bound,edits,"minimum" if forced==count else "sufficient")


def refine_goals(agent, task, *, want_peak=False, want_edits=True):
    """Continue from the original Krylov state. Never reset its step budget or read a full solve."""
    require(agent.cache is task.s.cache and task.store, "Use the original agent and stored witnesses")
    runtime={"task":task,"mode":"research"}
    def call(name,reason,**args):
        z=agent.manager.dispatch(name,args,runtime)
        task.log.append({"tool":name,"reason":reason,**z})
        return z
    stalled=False
    while True:
        fix=plan(task) if want_edits else None
        pos=locate(task) if want_peak else None
        need_change=bool(fix and fix.state!="minimum")
        need_peak=bool(pos and not pos["unique"])
        if not (need_change or need_peak) or task.used_dense:
            break
        reason="resolve_edit_set" if need_change else "resolve_peak"
        remain=task.budget-task.s.steps
        if remain>0 and not stalled:
            many=bool((need_change and fix.possible-fix.forced>=4) or
                      (need_peak and pos["possible_count"]>4))
            count=min(2 if many else 1,remain)
            result=call("boundary_cg",reason,count=count)
            stalled=result["steps"]<count
            if result["steps"]==0:
                continue
        elif task.allow_dense:
            call("boundary_solve",reason)
        else:
            break
        call("integer_enclosure","validate_goal")
    return fix,pos
