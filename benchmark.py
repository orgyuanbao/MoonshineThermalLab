"""Paired median time of full services, including recomputations on every alarm."""
from __future__ import annotations
import argparse
import gc
import platform
import sys
import tempfile
from statistics import median
from time import perf_counter
from pathlib import Path
from runtime import ROOT, dump, require
from boundary import BoundaryCache, separable, np, kernel
import scipy
from projection_study import BoundaryResponse, reduced_prediction, TAU
from controller import dispatcher, ResearchAgent
from experiment import selected, SPEC, FRESH, dataset, lock_design, PRECISE


def legacy_gate(old, h):
    """Same threshold rule as safe_projected, skipping its unnecessary paths."""
    field,weights=reduced_prediction(old.model,h)
    beta=old.g.beta(h)
    delta=old.faces @ (beta-old.beta_w)
    theta=delta/(old.dw+delta)
    v=old.base-field
    for k,weight in enumerate(beta):
        v -= (weight-old.beta_w)*(old.responses[k]@weights)
    z=theta*v[old.j]
    if max(v.max()-z.min(),z.max()-v.min())<=TAU:
        return False
    rom=old.model.Kr.copy()
    for k,weight in enumerate(beta):
        rom += weight*old.model.Dr[k]
    y=np.linalg.solve(rom,old.Vj.T@(delta*v[old.j]))
    t=v[old.j]-old.Vj@y
    a=v-old.F@(delta*t)
    z=theta*(a[old.j]-t)
    return bool(max(a.max()-z.min(),z.max()-a.min())>TAU)


def milliseconds(op, batch):
    start=perf_counter()
    flags=[]
    for h in batch:
        flags.append(op(h))
    return (perf_counter()-start)*1e3/len(batch), flags


def measure(n, data, manager, name, count, repeats, policy):
    g=kernel.Geometry(n)
    V=data[f"V{n}"]
    batch=data[name][:count]
    start=perf_counter()
    old=BoundaryResponse(g,V)
    old_setup=perf_counter()-start
    start=perf_counter()
    cache=BoundaryCache(g,V)
    new=ResearchAgent(manager,cache,policy)
    new_setup=perf_counter()-start

    def previous(h):
        return legacy_gate(old,h)
    def adaptive(h):
        return new.solve(h).state!="accept"
    def precision(h):
        return new.solve(h,target=PRECISE).state!="accept"
    def sparse(h):
        kernel.full_solve(g,h)
        return True
    def spectral(h):
        separable(g,h)
        return True
    def prior_service(h):
        return previous(h) and sparse(h)
    def new_service(h):
        return adaptive(h) and sparse(h)
    def prior_spectral(h):
        return previous(h) and spectral(h)
    def new_spectral(h):
        return adaptive(h) and spectral(h)
    ops={"previous_gate":previous,"adaptive_gate":adaptive,"precision_gate":precision,
         "previous_plus_sparse":prior_service,"adaptive_plus_sparse":new_service,
         "always_sparse":sparse,"always_separable":spectral,"previous_plus_separable":prior_spectral,
         "adaptive_plus_separable":new_spectral}
    warm=data["validation"][-4:]
    for func in ops.values():
        milliseconds(func,warm)
    durations={k:[] for k in ops}
    flags={}
    for i in range(repeats):
        for key in (list(ops)[::-1] if i%2 else ops):
            duration, alarms=milliseconds(ops[key],batch)
            require(key not in flags or flags[key]==alarms,"Unstable decisions")
            flags[key]=alarms
            durations[key].append(duration)
    expected=[bool(old.predict_and_bound(h)[0]["safe_projected"]>TAU) for h in batch]
    require(flags["previous_gate"]==flags["previous_plus_sparse"]==flags["previous_plus_separable"]==expected,"Prior short-circuit mismatch")
    require(flags["adaptive_gate"]==flags["adaptive_plus_sparse"]==flags["adaptive_plus_separable"]==flags["precision_gate"],
            "Changed adaptive path")
    differences=[]
    for h in batch:
        differences.append(float(np.max(np.abs(kernel.full_solve(g,h)[0]-separable(g,h)))))
    require(max(differences)<1e-9,"Spectral solve mismatch")
    return {"setup_ms":{"old":old_setup*1e3,"new":new_setup*1e3},
            "main_arrays_bytes":{"old_F":old.F.nbytes,"new_S_G":cache.S.nbytes+cache.G.nbytes},
            "old_alarms":sum(flags["previous_gate"]),"new_alarms":sum(flags["adaptive_gate"]),
            "worst_spectral_difference":max(differences),
            "ms_per_condition_median":{k:median(v) for k,v in durations.items()},"runs_ms":durations}


def run(output,pilot=False):
    timing=SPEC["timing"]
    data=dataset(not pilot)
    name="original" if pilot else FRESH
    count=32 if pilot else timing["prefix"]
    repeats=2 if pilot else timing["pairs"]
    policy=selected()
    report={"batch":name,"policy":policy,"seal":None if pilot else lock_design(),
            "first":count,"paired_runs":repeats,"threads":1,"python":sys.version.split()[0],
            "platform":platform.system(),"arch":platform.machine(),"numpy":np.__version__,
            "scipy":scipy.__version__,"n":{}}
    with tempfile.TemporaryDirectory() as temp:
        mgr=dispatcher(Path(temp))
        for n in SPEC["grids"]:
            gc.collect()
            row=measure(n,data,mgr,name,count,repeats,policy)
            report["n"][str(n)]=row
            print(n,row["old_alarms"],row["new_alarms"],row["ms_per_condition_median"],flush=True)
    dump(output,report)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--pilot",action="store_true")
    args=p.parse_args()
    require(args.out.resolve()!=(ROOT/"results/timing.json").resolve(),"Use a fresh timing file")
    run(args.out,args.pilot)
