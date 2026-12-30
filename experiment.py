"""Prospective paired experiment. All decisions predate the per-row direct solve."""
from __future__ import annotations
import argparse
from collections import Counter
import csv
from fractions import Fraction as F
import gzip
import hashlib
import json
from pathlib import Path
import tempfile

from runtime import ARCHIVE, ROOT, dump, require
from boundary import BoundaryCache, kernel, np
from controller import ResearchAgent, dispatcher, DEFAULT_TAU
from certificate import Q, status
from projection_study import BoundaryResponse, samples, TAU

SPEC=json.loads((ROOT/"protocol.json").read_text(encoding="utf8"))
PAST=SPEC["historical"]
FRESH=SPEC["fresh"]["stream"]
OLD=["sharp_factor","two_peak","boundary_range","safe_projected"]
FIELDS=OLD+["minimax_factor"]
SIDES=["left","right","bottom","top"]
LOCKED=["protocol.json","runtime.py","boundary.py","certificate.py","controller.py","experiment.py",
        "lab.py","minimax.py","policy_lab.py","benchmark.py","results/policy_session.json",
        "results/model_session.json","legacy/SHA256SUMS"]
PRECISE=F(SPEC["secondary"]["width"])
SEAL=ROOT/"results/design_lock.json"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


from publication import validate_dependencies, sealed_experiment_digest, public_design_files


def selected():
    s=json.loads((ROOT/"results/policy_session.json").read_text(encoding="utf8"))
    from policy_lab import select
    records=[e["result"] for e in s["history"]]
    require(select(records)==s["selected"],"Invalid selected policy")
    return s["selected"]


def lock_design(create=False):
    validate_dependencies()
    current={k:digest(ROOT/k) for k in LOCKED}
    current["experiment.py"]=sealed_experiment_digest()
    if create:
        require(not SEAL.exists(),"Design already locked")
        from datetime import datetime,timezone
        dump(SEAL,{"created_utc":datetime.now(timezone.utc).isoformat(),"policy":selected(),"files":current,
                   "scope":"Local integrity record; no external timestamp service."})
    old=json.loads(SEAL.read_text(encoding="utf8"))
    require(public_design_files(old["files"])==current and old["policy"]==selected(),"Design or pilot runs changed")
    return digest(SEAL)


def dataset(fresh):
    ds=samples()
    require(TAU==float(DEFAULT_TAU) and DEFAULT_TAU==F(SPEC["tolerance"]) and
            SPEC["grids"]==[24,48,96] and SPEC["rank"]==8,"Inconsistent protocol")
    if fresh:
        lock_design()
        def draw(seed, size):
            return np.exp(np.random.default_rng(seed).uniform(np.log(.2),np.log(5.),(size,4)))
        old = np.vstack([ds[key] for key in ["train","tune",*PAST]]+[draw(20261121,128)])
        avoid=set(map(tuple,old))
        design=SPEC["fresh"]
        new=draw(design["seed"],design["count"])
        require(len(set(map(tuple,new)) | avoid)==len(avoid)+design["count"],"Overlap detected")
        ds[FRESH]=new
    return ds


def summarize(rows):
    out={"cases":len(rows),"distinct_inputs":len({(r["stream"],r["index"]) for r in rows}),
         "actual":sum(r["actual"] for r in rows)}
    for field in FIELDS+["adaptive"]:
        alarms = [r[field]>TAU if field!="adaptive" else r["state"]!="accept" for r in rows]
        false = [r for r,a in zip(rows,alarms) if a and not r["actual"]]
        missed = [r for r,a in zip(rows,alarms) if not a and r["actual"]]
        upper = np.array([r[field] if field!="adaptive" else r["hi"]/Q for r in rows])
        truth = np.array([r["error"] for r in rows])
        out[field]={"false":len(false),"missed":len(missed),"alarms":sum(alarms),
                    "false_conditions":len({(r["stream"],r["index"]) for r in false}),
                    "median_over_error":float(np.median(upper/truth)),
                    "min_margin":float(np.min(upper-truth))}
    out["precision"]={
        "not_met":sum(1-r["precise_met"] for r in rows),
        "dense":sum(r["precise_dense"] for r in rows),
        "max_width":max((r["precise_hi"]-r["precise_lo"])/Q for r in rows),
        "max_upper_distance":max((r["precise_hi"]-r["truth_lo"])/Q for r in rows),
        "median_over_error":float(np.median([r["precise_hi"]/Q/r["error"] for r in rows])),
        "larger_than_projected":sum(r["precise_hi"]/Q>r["safe_projected"] for r in rows),
        "steps_median":float(np.median([r["precise_pcg"] for r in rows])),
        "steps_max":max(r["precise_pcg"] for r in rows),
        "steps_total":sum(r["precise_pcg"] for r in rows),
        "checks":sum(r["precise_checks"] for r in rows)}
    out["unknown"]=sum(r["state"]=="unresolved" for r in rows)
    out["direct"]=sum(int(r["dense"]) for r in rows)
    out["pcg_hist"]={str(i):j for i,j in sorted(Counter(r["pcg"] for r in rows).items())}
    out["pcg_total"]=sum(r["pcg"] for r in rows)
    out["checks_total"]=sum(r["checks"] for r in rows)
    out["checks_max"]=max(r["checks"] for r in rows)
    out["minimum_gap"]=min(abs(r["error"]-TAU) for r in rows)
    out["width_median"]=float(np.median([(r["hi"]-r["lo"])/Q for r in rows]))
    out["max_truth_width"]=max((r["truth_hi"]-r["truth_lo"])/Q for r in rows)
    out["minimax_gt_old"]=sum(r["minimax_factor"]>r["sharp_factor"] for r in rows)
    out["minimax_gt_two_peak"]=sum(r["minimax_factor"]>r["two_peak"] for r in rows)
    return out


def legacy_rows():
    with (ARCHIVE/"results/projection_fixed.csv").open(encoding="utf8",newline="") as f:
        return {(r["stream"],int(r["n"]),int(r["index"])):r for r in csv.DictReader(f)}


def run(part,out):
    require(part in ("historical","fresh"), "Unknown sample")
    names = PAST if part=="historical" else [FRESH]
    seal=lock_design() if part=="fresh" else None
    ds=dataset(part=="fresh")
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    policy=selected()
    rows=[]
    logs=out/(part+"_actions.jsonl.gz")
    with tempfile.TemporaryDirectory() as temp, logs.open("wb") as file, gzip.GzipFile(
            mode="wb",fileobj=file,filename="",mtime=0) as zipped:
        mgr=dispatcher(Path(temp))
        for n in SPEC["grids"]:
            g=kernel.Geometry(n)
            V=ds[f"V{n}"]
            require(V.shape==(n*n,8),"Basis changed")
            old=BoundaryResponse(g,V)
            cache=BoundaryCache(g,V)
            agent=ResearchAgent(mgr,cache,policy)
            for name in names:
                for i,h in enumerate(ds[name]):
                    estimates,pred,*_=old.predict_and_bound(h)
                    task=agent.solve(h)
                    tight=agent.solve(h,target=PRECISE)
                    require(np.array_equal(pred,task.s.pred) and np.array_equal(pred,tight.s.pred),
                            "Different prediction")
                    measured={k:float(estimates[k]) for k in OLD}
                    measured["minimax_factor"]=task.s.norm_factor()
                    actual_decision=task.state
                    record=task.point()
                    record.update(stream=name,index=i,precision=tight.point())
                    zipped.write((json.dumps(record,allow_nan=False,separators=(",",":"))+"\n").encode())
                    # No model or controller has access to the following solution.
                    sol=kernel.full_solve(g,h)[0]
                    exact=cache.verify.enclose(h,pred,sol)
                    truth=status(exact.lo,exact.hi,DEFAULT_TAU)
                    error=float(np.max(np.abs(sol-pred)))
                    require(truth!="unresolved" and (truth=="exceed")==(error>TAU),
                            "The reference solve is inconclusive")
                    require(max(exact.lo,task.lo,tight.lo)<=min(exact.hi,task.hi,tight.hi),
                            "Independent candidate enclosures disagree")
                    require({actual_decision,tight.state} <= {truth,"unresolved"},"Incorrect certified decision")
                    row={"stream":name,"n":n,"index":i,**dict(zip(SIDES,map(float,h))),
                         **measured, "lo":task.lo,"hi":task.hi,"state":actual_decision,
                         "pcg":task.s.steps,"checks":task.checks,"dense":int(task.used_dense),
                         "precise_lo":tight.lo,"precise_hi":tight.hi,"precise_pcg":tight.s.steps,
                         "precise_checks":tight.checks,"precise_dense":int(tight.used_dense),
                         "precise_met":int(tight.ready()),"truth_lo":exact.lo,"truth_hi":exact.hi,"error":error,"actual":int(truth=="exceed")}
                    rows.append(row)
                print(n,name,len(ds[name]),"finished",flush=True)
    require(len(rows)==len({(r["stream"],r["n"],r["index"]) for r in rows})==
            sum(len(ds[k]) for k in names)*len(SPEC["grids"]),"Missing cases")
    if part=="historical":
        legacy=legacy_rows()
        require(len(legacy)==len(rows)==3072,"Old archive incomplete")
        for row in rows:
            old=legacy[row["stream"],row["n"],row["index"]]
            require(all(float(old[k])==row[k] for k in SIDES),"Wrong parameters")
            require(all(abs(float(old[k])-row[k])<1e-10 and
                        (float(old[k])>TAU)==(row[k]>TAU) for k in OLD+["error"]),"Baseline mismatch")
    csvfile=out/(part+".csv")
    with csvfile.open("w",encoding="utf8",newline="") as fh:
        writer=csv.DictWriter(fh,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    summary={"part":part,"seal_sha256":seal,"policy":policy,
             "source":{f.name:digest(f) for f in (csvfile,logs)},
             "all":summarize(rows),
             "n":{str(n):summarize([r for r in rows if r["n"]==n]) for n in SPEC["grids"]},
             "by_stream":{k:summarize([r for r in rows if r["stream"]==k]) for k in names}}
    dump(out/(part+"_summary.json"),summary)
    print(part,summary["all"],flush=True)
    return summary


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("part",choices=("historical","fresh","both"))
    p.add_argument("--out",type=Path,required=True,help="A new results directory")
    args=p.parse_args()
    require(args.out.resolve()!=(ROOT/"results").resolve(),"Use a separate directory for reproduction")
    for part in (["historical","fresh"] if args.part=="both" else [args.part]):
        run(part,args.out)
