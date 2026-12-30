"""Search for a tighter proof without changing the temperature prediction.

For one target t and sign s use y = s*x + a*phi + B + k*(psi-psi[t]).
Each boundary row gives a closed half-line in the INTEGER k. Intersect the
half-lines, then check the proposed x' independently with the original verifier.
"""
from __future__ import annotations
from functools import lru_cache
from pathlib import Path
from fractions import Fraction as F
from runtime import require
import numpy as np
from certificate import Q, status, canonical
from controller import Task, LIMIT
from proofs import pointwise


@lru_cache(maxsize=4)
def templates(n):
    y,x=np.indices((n,n),dtype=np.int64)
    raw={"x+y":x+y, "x-y":x-y, "x":x, "y":y, "xy":x*y, "xx-yy":x*x-y*y,
         "x(y-N)":x*(y-n+1),"(x-N)y":(x-n+1)*y, "(x-N)(y-N)":(x-n+1)*(y-n+1)}
    result={}
    for key,v in raw.items():
        lap=4*v[1:-1,1:-1]-v[:-2,1:-1]-v[2:,1:-1]-v[1:-1,2:]-v[1:-1,:-2]
        require(not np.any(lap),"Non-harmonic template")
        result[key]=v.reshape(-1)
        result[key].setflags(write=False)
    return result


def obligations(task):
    """At most two questions. Can we exclude the worst risk, or prove an exceedance?"""
    lo,hi=pointwise(task)
    cut=task.tau.numerator*Q//task.tau.denominator
    absolute=np.maximum(-lo,hi)
    safe=int(np.argmax(absolute))
    if absolute[safe]<=cut:
        return []
    sure=np.maximum(lo,-hi)
    forced=int(np.argmax(sure))
    if sure[forced]>cut:
        return []
    sign=1 if hi[safe]>=-lo[safe] else -1
    opp=-1 if lo[forced]>=-hi[forced] else 1
    return [(safe,sign,cut-1,"safe"),(forced,opp,-cut-2,"forced")]


def boundary_rows(prepared,x,curv,sign):
    grid=prepared.grid
    flux=grid.K@x
    rhs=grid.high if sign==1 else -grid.low
    out=[]
    for (_,ids,phi,kphi),(num,den) in zip(grid.groups,prepared.D,strict=True):
        for i,f in zip(ids.tolist(),phi,strict=True):
            rhs0=(int(rhs[i])-sign*int(flux[i])-curv*kphi)*den-num*(sign*int(x[i])+curv*f)
            out.append((i,num,den,rhs0))
    return out


def slopes(rows,psi,flux,target,B,limit):
    """Complete integer interval for this one-sided obligation and slope envelope."""
    left,right=-limit,limit
    at=int(psi[target])
    for i,num,den,rhs0 in rows:
        # k * coeff >= rhs
        coeff=den*int(flux[i])+num*(int(psi[i])-at)
        rhs=rhs0-num*B
        if coeff>0:
            left=max(left,-((-rhs)//coeff))
        elif coeff<0:
            right=min(right,rhs//coeff)
        elif rhs>0:
            return None
        if left>right:
            return None
    return left,right


def suggest(task):
    require(task.witnesses and task.checks<27 and len(task.witnesses)==task.checks,
            "Missing witness or proof limit reached")
    goals=obligations(task)
    if not goals:
        return None,[]
    p=task.s.check
    x=task.witnesses[-1]
    grid=p.grid
    last=next(r for r in reversed(task.log) if r["kind"]=="certify")
    trials=[]
    for target,sigma,offset,kind in goals:
        a=last["curvatures"][1 if sigma>0 else 0]
        rows=boundary_rows(p,x,a,sigma)
        zt=sigma*int(x[target])+a*int(grid.phi[target])
        B=offset+sigma*int(p.p[target])-zt
        for name,psi in templates(grid.n).items():
            limit=(16*Q-int(np.max(np.abs(x))))//int(np.max(np.abs(psi)))
            bounds=slopes(rows,psi,grid.K@psi,target,B,limit)
            item={"focus":target,"direction":sigma,"goal":kind,"basis":name}
            trials.append(item)
            if bounds is None:
                item["condition"]="empty"
                continue
            lo,hi=bounds
            k=(lo+hi)//2
            item.update(condition="feasible",lower=lo,upper=hi,slope=k)
            if k:
                # Moving the constant offset into the new verifier's free shift
                # yields x' within the original int64 safety envelope.
                return (sigma*k, name),trials
    return None,trials


def tilted_certificate(runtime):
    t=runtime["task"]
    candidate, attempts=suggest(t)
    if candidate is None:
        return {"kind":"search","found":False,"attempts":attempts}
    k,name=candidate
    x=t.witnesses[-1]+k*templates(t.s.cache.n)[name]
    proof=t.s.check.from_ints(x)
    t.witnesses.append(x)
    t.checks+=1
    t.lo,t.hi=max(t.lo,proof.lo),min(t.hi,proof.hi)
    require(t.lo<=t.hi,"Crossed proof bounds")
    t.state=status(t.lo,t.hi,t.tau)
    return {"kind":"certify","found":True,"attempts":attempts,
            "at_step":t.s.steps,"method":"harmonic","basis":name,"multiplier":k,
            **proof.summary(),"lo":t.lo,"hi":t.hi,"state":t.state}


def install(manager):
    from moonshine.tools.registry import ToolDefinition
    name="search_harmonic_certificate"
    if not any(t["name"]==name for t in manager.schemas(mode="research")):
        manager.registry.register(ToolDefinition(
            name=name, description="Search for an integer slope to resolve an ambiguous thermal certificate.",
            parameters={"type":"object","properties":{},"additionalProperties":False},
            handler=tilted_certificate,handler_name="tilt.tilted_certificate",
            source="project",source_path=str(Path(__file__).resolve()),
            body="No change to prediction. The original verifier checks every candidate."))


def bounded_run(service,n,h,*,initial=0,extra=0,tau=F(1,1000),allow_tilt=True):
    """Budgeted inference, with the pre-existing PCG as an explicit fallback."""
    tau=canonical(tau)
    require(type(initial) is int and type(extra) is int and min(initial,extra)>=0 and
            initial+extra<=LIMIT and type(tau) is F and 0<=tau<=16,"Invalid budget or tolerance")
    # Ensure the same immutable geometry/data cache as the live service.
    if n not in service.agents:
        require(n in (24,48,96),"Unknown grid")
        from boundary import BoundaryCache, kernel
        from controller import ResearchAgent
        cache=BoundaryCache(kernel.Geometry(n),service.data[f"V{n}"])
        service.agents[n]=ResearchAgent(service.mgr,cache,"trace")
    manager=service.mgr
    if allow_tilt:
        install(manager)
    agent=service.agents[n]
    t=Task(agent.cache.state(h),tau,initial+extra,False,True,None)

    def call(name, reason, **args):
        receipt=manager.dispatch(name,args,{"mode":"research","task":t})
        t.log.append({"tool":name,"reason":reason,**receipt})
        return receipt

    if initial:
        call("boundary_cg","specified_prefix",count=initial)
    call("integer_enclosure","first_bound")
    if not t.ready() and allow_tilt:
        call("search_harmonic_certificate","test_an_alternative_proof")
    while not t.ready() and t.s.steps<t.budget:
        if not call("boundary_cg","unresolved_after_checks",count=1)["steps"]:
            break
        call("integer_enclosure","validate_extra_step")
    return t
