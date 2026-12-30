"""Secondary grid experiment. Compare certificates at a fixed PCG prefix.

Reference direct solves are diagnostics only and are computed after the two
candidate procedures have finished. No label is passed to the controller.
"""
from __future__ import annotations
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from statistics import median
from time import perf_counter_ns
from runtime import ROOT, dump, require
import numpy as np
from verify_proof import read, verify
from boundary import separable
from thermal_agent import CASES, ThermalService
from proofs import export, save_proof
from repair import plan
from certificate import Q
from .tilt import bounded_run
from .problems import digest

CFG={"seed":732741,"cases_per_grid":512,"sizes":[24,48,96],"first_pcg_steps":0,
     "h_distribution":"independent 5**Uniform(-1,1), four sides", "tau":"1/1000",
     "stopping":"one template search if unresolved, against first certificate and one more PCG step"}


def demonstration(folder=None):
    _,n,h=CASES["refine"]
    with TemporaryDirectory() as home:
        service=ThermalService(Path(home))
        regular=service.run(n,h)
        t=bounded_run(service,n,h,initial=4)
        ref=t.log[1]
        require(ref["state"]=="unresolved" and regular.state==t.state=="accept" and
                regular.s.steps==5 and t.s.steps==4,"Unexpected classroom case")
        require(np.array_equal(regular.s.pred,t.s.pred) and np.array_equal(regular.witnesses[0],t.witnesses[0]),
                "Different inputs")
        repair=plan(t)
        require(repair.state=="minimum" and repair.possible==0,"Edits not needed")
        independent=verify(export(t,repair))
        view={"case":"original-165","n":n,"h":h,"scale":Q,"tau":str(t.tau),"original":regular.point(),
              "alternative":t.point(),"checked_after":independent["status"],
              "edits":repair.possible,"before_hi":ref["hi"],"after_hi":t.hi}
        if folder:
            dump(folder/"tilt165.json",view)
            save_proof(folder/"tilt165.json.gz",t,repair)
        return view


def assess(folder,per_grid=None):
    cfg=CFG.copy()
    if per_grid is not None:
        cfg["cases_per_grid"]=per_grid
    directory=Path(folder)
    dump(directory/"grid_design.json",cfg)
    gen=Random(cfg["seed"])
    counts={}
    detail=[]
    checked=0
    with TemporaryDirectory() as home:
        service=ThermalService(Path(home))
        for n in cfg["sizes"]:
            c=Counter()
            for j in range(cfg["cases_per_grid"]):
                h=[5**gen.uniform(-1,1) for _ in range(4)]
                # Alternative trial first. The prior certificate is its prefix.
                t=bounded_run(service,n,h)
                prior=t.log[0]
                c["tested"]+=1
                raw=prior["state"]
                c["base_"+raw]+=1
                row={"n":n,"index":j,"h":h,"base":raw,"new":t.state,
                     "prior_bounds":[prior["lo"],prior["hi"]],"after_bounds":[t.lo,t.hi]}
                if raw=="unresolved":
                    bench=bounded_run(service,n,h,extra=1,allow_tilt=False)
                    require(np.array_equal(bench.witnesses[0],t.witnesses[0]),"Mismatched starting points")
                    row.update(next_pcg=bench.state,probes=len(t.log[-1].get("attempts",[])),
                               transform=t.log[-1].get("basis"),multiplier=t.log[-1].get("multiplier"))
                    c["attempted_directions"]+=row["probes"]
                    c["new_numeric_certificates"]+=int(t.checks==2)
                    if bench.ready():
                        c["one_more_pcg"]+=1
                    # Secondary endpoint: a zero-edit plan can sometimes certify a
                    # pass by intersecting cell intervals before taking a maximum.
                    for key,res in (("tilt",t),("pcg",bench)):
                        if not res.ready():
                            fixed=plan(res)
                            if fixed.state=="minimum" and not fixed.possible:
                                verified=verify(export(res,fixed))
                                require(verified["repair"]["changes"]==0,"Not a zero-edit proof")
                                c[key+"_extra_zero"]+=1
                                row[key+"_zero_upper"]=fixed.max_error_units
                    if (t.ready() or "tilt_zero_upper" in row) and not (bench.ready() or "pcg_zero_upper" in row):
                        c["tilt_only"]+=1
                    if t.ready():
                        c["gained"]+=1
                        c["gained_"+t.state]+=1
                        proof=export(t)
                        require(verify(proof)["status"]==t.state,"Independent check failed")
                        checked+=1
                        require(not bench.ready() or t.state==bench.state,"Contradictory decisions")
                c["unresolved_after"]+=int(not t.ready())
                # Only now is the independent diagnostic computed.
                actual=float(np.max(np.abs(separable(t.s.cache.g,h)-t.s.pred)))
                require(t.lo/Q-2e-11<=actual<=t.hi/Q+2e-11, "Numeric diagnostic outside bounds")
                if t.ready():
                    require((actual<=float(t.tau))==(t.state=="accept"),"Inconsistent diagnostic")
                detail.append(row)
            counts[str(n)]=dict(c)
            print(n,dict(c),flush=True)
    total=sum((Counter(c) for c in counts.values()),Counter())
    report={"config":cfg,"by_n":counts,"total":dict(total),"verified_new":checked,"records_hash":digest(detail)}
    dump(directory/"grid_trials.json",detail)
    dump(directory/"grid_score.json",report)
    return report


def times(folder, rounds=5):
    """Measure the two complete paths including setup of the states, with geometry cached."""
    directory=Path(folder)
    rows=read(directory/"grid_trials.json")
    select=[]
    for n in CFG["sizes"]:
        select += [r for r in rows if r["base"]=="unresolved" and r["n"]==n][:24]
    require(select and rounds>=1,"No diagnostic sample")
    with TemporaryDirectory() as home:
        service=ThermalService(Path(home))
        a=[]
        b=[]
        for k in range(rounds+1):
            for use in ((True,False) if k%2==0 else (False,True)):
                start=perf_counter_ns()
                finished=0
                for r in select:
                    t=bounded_run(service,r["n"],r["h"],extra=0 if use else 1,allow_tilt=use)
                    finished+=int(t.ready())
                ms=(perf_counter_ns()-start)/(1e6*len(select))
                if k:
                    (a if use else b).append(ms)
                if use:
                    yes_a=finished
                else:
                    yes_b=finished
        out={"type":"diagnostic only, no timing claim outside this machine","count":len(select),
             "sample":"first up to 24 initially unresolved cases per grid, warmed caches, alternating order",
             "harmonic":{"resolved":yes_a,"mean_ms_by_round":a,"median_ms":median(a)},
             "one_more_pcg":{"resolved":yes_b,"mean_ms_by_round":b,"median_ms":median(b)}}
        dump(directory/"grid_time.json",out)
        return out
