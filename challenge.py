"""Second holdout for the minimum-change theorem. No solver access before the decision."""
from __future__ import annotations
from datetime import datetime,timezone
from pathlib import Path
from itertools import product
import csv
import json
import tempfile
import argparse
from runtime import ROOT,dump,require
from experiment import digest,dataset,selected,PAST,FRESH,lock_design
from controller import dispatcher,ResearchAgent
from boundary import kernel,BoundaryCache,separable,np
from certificate import Q
from repair_study import fix_case
from proofs import export,save_proof

CONFIG=json.loads((ROOT/"challenge.json").read_text(encoding="utf8"))
LOCK=ROOT/"results/repair_lock.json"
PROTECTED=["challenge.json","challenge.py","results/design_lock.json","repair.py","repair_study.py",
           "proofs.py","verify_proof.py","results/repair_summary.json"]


def lock(create=False):
    lock_design()
    hashes={k:digest(ROOT/k) for k in PROTECTED}
    if create:
        require(not LOCK.exists(),"Repair protocol already locked")
        dump(LOCK,{"created_utc":datetime.now(timezone.utc).isoformat(),"files":hashes,
                   "scope":"Local design record for a new holdout. No third-party timestamp."})
    original=json.loads(LOCK.read_text(encoding="utf8"))["files"]
    require(set(original)==set(hashes),"Protected file list changed")
    if original!=hashes:
        # The original experiment is immutable. A later type-validation patch has
        # a separate digest record and byte-for-byte copies of the sealed files.
        import zipfile,hashlib
        fixes=json.loads((ROOT/"results/maintenance.json").read_text(encoding="utf8"))
        require(fixes["original_lock_sha256"]==digest(LOCK),"Unknown original repair lock")
        modified={k:v for k,v in hashes.items() if v!=original[k]}
        require(modified==fixes["patched_files"],"Unrecorded change to the release")
        with zipfile.ZipFile(ROOT/"results/sealed_sources.zip") as archive:
            require(set(archive.namelist())==set(modified),"Recovery material mismatch")
            for name in modified:
                require(hashlib.sha256(archive.read(name)).hexdigest()==original[name],"Changed sealed source")
    return digest(LOCK)


def batches(data):
    lock()
    a,b=CONFIG["uniform"],CONFIG["tails"]
    def logdraw(seed,count):
        return np.exp(np.random.default_rng(seed).uniform(np.log(.2),np.log(5.),(count,4)))
    uniform=logdraw(a["seed"],a["count"])
    gen=np.random.default_rng(b["seed"])
    side=gen.integers(0,2,size=(b["count"],4))
    u=gen.uniform(size=side.shape)
    tails=np.where(side==0,.2+.05*u,4.+u)
    extreme=np.array(list(product((.2,5.),repeat=4)))
    old=np.vstack([data[x] for x in ["train","tune",*PAST,FRESH]]+[logdraw(20261121,128)])
    known=set(map(tuple,old))
    new=set(map(tuple,np.vstack([uniform,tails])))
    require(not (known&new) and len(new)==len(uniform)+len(tails),"Parameter collision")
    require(len(extreme)==CONFIG["deterministic"]["count"],"Corner design")
    return {"uniform":uniform,"tails":tails,"deterministic":extreme}


def summary(rows):
    edits=[r for r in rows if r["actual"]]
    return {"cases":len(rows),"actual":len(edits),
        "verified":sum(r["verified"] for r in rows),
        "minimal":sum(r["status"]=="minimum" for r in rows),
        "unknown":sum(r["status"]=="unresolved" for r in rows),
        "only_sufficient":sum(r["status"]=="sufficient" for r in rows),
        "false":sum(r["state"]!="accept" and not r["actual"] for r in rows),
        "miss":sum(r["state"]=="accept" and r["actual"] for r in rows),
        "extra":sum(r["extra"] for r in rows),"omitted":sum(r["omitted"] for r in rows),
        "dense":sum(r["dense"] for r in rows),"total_changes":sum(r["changed"] for r in rows),
        "worst_changes":max(r["changed"] for r in rows),"max_pcg":max(r["pcg"] for r in rows),
        "affected_cells":sum(r["n"]**2 for r in edits),
        "certified":sum(r["status"]!="unresolved" and r["upper"]<=.001 for r in rows),
        "post_max":max((r["after"] for r in rows if r["after"] is not None),default=None)}


def run(out):
    token=lock()
    out.mkdir(exist_ok=True,parents=True)
    policy=selected()
    data=dataset(True)
    streams=batches(data)
    rows=[]
    best=None
    with tempfile.TemporaryDirectory() as temp:
        mgr=dispatcher(Path(temp))
        for n in CONFIG["grids"]:
            g=kernel.Geometry(n)
            a=ResearchAgent(mgr,BoundaryCache(g,data[f"V{n}"]),policy)
            for name,H in streams.items():
                for index,h in enumerate(H):
                    t,f,u,initial,_=fix_case(a,h)
                    checked=0
                    if f.edits:
                        export(t,f)
                        checked=1
                        if best is None or len(f.edits)>best[0]:
                            best=(len(f.edits),name,index,n,t,f)
                    # No full temperature field was available to the controller.
                    sol=separable(g,h)
                    true=np.abs(sol-t.s.pred)
                    need=set(np.flatnonzero(true>.001).tolist())
                    field=t.s.pred if u is None else u
                    after=None if u is None else float(np.max(np.abs(u-sol)))
                    changed=set(np.flatnonzero(field!=t.s.pred).tolist())
                    if u is not None:
                        require(after<=f.max_error_units/Q+1e-9 and f.max_error_units*1000<=Q,
                                "Unexpected corrected-field discrepancy")
                    rows.append(dict(stream=name,index=index,n=n,left=h[0],right=h[1],bottom=h[2],top=h[3],
                        state=t.state,status=f.state,actual=int(bool(need)),before=float(true.max()),after=after,
                        upper=f.max_error_units/Q if u is not None else None,verified=checked,
                        changed=len(changed),extra=len(changed-need),omitted=len(need-changed),
                        dense=int(t.used_dense),initial_steps=initial,pcg=t.s.steps))
                print(n,name,len(H),"verified",flush=True)
    require(len(rows)==sum(len(h) for h in streams.values())*len(CONFIG["grids"]),"Missing cases")
    if best is not None:
        save_proof(out/"proofs"/"repair_largest.json.gz",best[-2],best[-1])
    with (out/"challenge.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    report={"lock":token,"largest":list(best[:4]) if best else None,"all":summary(rows),
            "streams":{name:summary([r for r in rows if r["stream"]==name]) for name in streams},
            "n":{str(n):summary([r for r in rows if r["n"]==n]) for n in CONFIG["grids"]}}
    dump(out/"challenge_summary.json",report)
    print(report["all"],flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    path=parser.parse_args().out
    require(path.resolve()!=(ROOT/"results").resolve(),"Select a new output folder")
    run(path)
