"""Exploratory post-test study. Do not change the locked prospective experiment."""
from __future__ import annotations
import argparse
from pathlib import Path
import csv
import json
import tempfile
from time import perf_counter
from statistics import median
from collections import Counter
from runtime import ROOT, require, dump
from certificate import Q
from controller import dispatcher, ResearchAgent
from boundary import BoundaryCache, kernel, np, separable
from experiment import dataset, selected, PRECISE, SPEC, PAST, FRESH
from repair import refine_goals, plan
from proofs import export, save_proof, locate

TOL=1/1000


def fix_case(agent,h):
    t=agent.solve(h,store=True)
    first=t.s.steps
    start=plan(t)
    if start.state=="minimum":
        fix=start
    else:
        fix,_=refine_goals(agent,t,want_peak=False,want_edits=True)
    if fix.state=="unresolved":
        return t,fix,None,first,start
    return t,fix,fix.field(t),first,start


def continue_locations(folder,data,mgr,policy):
    report=[]
    with (ROOT/"results/locations.csv").open(encoding="utf8",newline="") as src:
        pending=[r for r in csv.DictReader(src) if int(r["candidates_precise"])>1]
    for r in pending:
        n=int(r["n"])
        i=int(r["index"])
        stream=r["stream"]
        a=ResearchAgent(mgr,BoundaryCache(kernel.Geometry(n),data[f"V{n}"]),policy)
        t=a.solve(data[stream][i],target=PRECISE,store=True)
        before=locate(t)
        require(before["possible_count"]==int(r["candidates_precise"]),"Localization changed")
        first=t.s.steps
        _,z=refine_goals(a,t,want_peak=True,want_edits=False)
        report.append(dict(stream=stream,n=n,index=i,initial=first,steps=t.s.steps,
                           before=before,after=z,dense=t.used_dense))
        save_proof(folder/"proofs"/f"peak_{stream}_{i}.json.gz",t)
    return report


def summarize(rows):
    changed=[r for r in rows if r["actual"]]
    edits=[r["edits"] for r in changed if r["edits"]>=0]
    return {"cases":len(rows),"exceed":len(changed),
            "minimum":sum(r["status"]=="minimum" for r in rows),
            "sufficient":sum(r["status"]=="sufficient" for r in rows),
            "unknown":sum(r["status"]=="unresolved" for r in rows),
            "dense":sum(r["dense"] for r in rows),
            "minimum_initial":sum(r["initial_status"]=="minimum" for r in changed),
            "refined":sum(r["pcg"]>r["initial_pcg"] for r in rows),
            "pcg_max":max(r["pcg"] for r in rows),
            "pcg_extra":sum(r["pcg"]-r["initial_pcg"] for r in rows),
            "edits":sum(edits),"edited_fields_cells":sum(r["n"]**2 for r in changed),
            "max_edits":max(edits,default=0),"median_edits":median(edits) if edits else None,
            "upper_max":max((r["upper"] for r in changed if r["upper"] is not None),default=None),
            "reference_max":max((r["after"] for r in changed if r["after"] is not None),default=None),
            "standalone_verified":sum(r["verified"] for r in rows)}


def run(out):
    policy=selected()
    data=dataset(True)
    out.mkdir(parents=True,exist_ok=True)
    rows=[]
    time_results={}
    with tempfile.TemporaryDirectory() as tmp:
        mgr=dispatcher(Path(tmp))
        for n in SPEC["grids"]:
            g=kernel.Geometry(n)
            agent=ResearchAgent(mgr,BoundaryCache(g,data[f"V{n}"]),policy)
            full=data[FRESH]
            # Supplementary timings use the entire fresh set. No truth calls in timed path.
            for h in data["validation"][:4]:
                fix_case(agent,h)
            runs=[]
            for _ in range(3):
                start=perf_counter()
                for h in full:
                    fix_case(agent,h)
                runs.append((perf_counter()-start)*1000/len(full))
            time_results[str(n)]={"ms":runs,"median_ms":median(runs)}
            for stream in PAST+[FRESH]:
                for i,h in enumerate(data[stream]):
                    task,fix,field,initial,provisional=fix_case(agent,h)
                    checked=0
                    if fix.state!="unresolved" and task.state!="accept":
                        # Rebuild sub/supersolutions in pure Python on every flagged field.
                        export(task,fix)
                        checked=1
                        if (stream,n,i)==("fresh",24,330):
                            save_proof(out/"proofs"/"repair_one.json.gz",task,fix)
                    # Independent separation-of-variables solution, consulted only after repair.
                    sol=separable(g,h)
                    truth=np.abs(sol-task.s.pred)
                    required=np.flatnonzero(truth>TOL)
                    before=float(truth.max())
                    after=None
                    if field is not None:
                        after=float(np.max(np.abs(field-sol)))
                        require(after<=fix.max_error_units/Q+1e-9 and fix.max_error_units*1000<=Q,
                                "Repair failed")
                        if fix.state=="minimum":
                            require(required.tolist()==[k for k,_ in fix.edits],
                                    "Required cell list differs from spectral reference")
                            require(np.array_equal(np.flatnonzero(field!=task.s.pred),required),
                                    "Unnecessary change")
                    rows.append(dict(stream=stream,n=n,index=i,actual=int(before>TOL),before=before,after=after,
                                  initial_pcg=initial,pcg=task.s.steps,dense=int(task.used_dense),
                                  initial_status=provisional.state,forced=fix.forced,possible=fix.possible,
                                  edits=len(fix.edits) if field is not None else -1,status=fix.state,
                                  upper=fix.max_error_units/Q if field is not None else None,verified=checked))
            print(n,"repair verification finished",flush=True)
        extra=continue_locations(out,data,mgr,policy)
    require(len(rows)==6144,"Incomplete study")
    with (out/"repairs.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    report={"scope":"Exploratory, post-test continuation of the same frozen predictions. No independent holdout.",
            "precision":"Accepted predictions unchanged. Edit certificates independently checked with exact arithmetic.",
            "location_continuations":extra,"timings_all_fresh":time_results,
            "all":summarize(rows),"fresh":summarize([r for r in rows if r["stream"]==FRESH]),
            "historical":summarize([r for r in rows if r["stream"]!=FRESH]),
            "n":{str(n):summarize([r for r in rows if r["n"]==n]) for n in SPEC["grids"]}}
    dump(out/"repair_summary.json",report)
    print(report["all"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    dest=p.parse_args().out
    require(dest.resolve()!=(ROOT/"results").resolve(),"Choose a separate directory")
    run(dest)
