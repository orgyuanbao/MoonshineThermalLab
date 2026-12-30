"""Post hoc analysis of peak locations. The original two policies are unchanged."""
from __future__ import annotations
import argparse
import csv
from pathlib import Path
import tempfile
from runtime import ROOT, dump, require
from experiment import dataset, selected, PRECISE, SPEC, PAST, FRESH, SIDES
from controller import dispatcher, ResearchAgent
from boundary import BoundaryCache, kernel
from proofs import locate, save_proof

EXAMPLES={("fresh",96,517):"accept",("fresh",24,330):"exceed",("original",96,164):"refine"}


def analyze(out):
    data=dataset(True)
    policy=selected()
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    records=[]
    with tempfile.TemporaryDirectory() as folder:
        mgr=dispatcher(Path(folder))
        for n in SPEC["grids"]:
            c=BoundaryCache(kernel.Geometry(n),data[f"V{n}"])
            agent=ResearchAgent(mgr,c,policy)
            for name in PAST+[FRESH]:
                for i,h in enumerate(data[name]):
                    key=(name,n,i)
                    a=agent.solve(h,store=True)
                    b=agent.solve(h,store=True,target=PRECISE)
                    p,q=locate(a),locate(b)
                    require(q["possible_count"]<=p["possible_count"],
                            "Further intersections cannot increase the candidate set")
                    if key in EXAMPLES:
                        for tag,t in [("fast",a),("precision",b)]:
                            save_proof(out/"proofs"/(EXAMPLES[key]+"_"+tag+".json.gz"),t)
                    records.append(dict(stream=name,n=n,index=i,
                        candidates_fast=p["possible_count"],candidates_precise=q["possible_count"],
                        x=q["x"],y=q["y"],sign=q["sign"],gap_units=q["gap"],
                        lo=q["lo"],hi=q["hi"],other_hi=q["other_hi"]))
            print(n,"location pass complete",flush=True)
    def stats(rows):
        unique=[r for r in rows if r["candidates_precise"]==1]
        corners=[r for r in unique if r["x"] in (1,r["n"]) and r["y"] in (1,r["n"])]
        interior=[r for r in unique if 1<r["x"]<r["n"] and 1<r["y"]<r["n"]]
        return {"cases":len(rows),"fast_unique":sum(int(r["candidates_fast"]==1) for r in rows),
                "precise_unique":len(unique),"corners":len(corners),"interior":len(interior),
                "ambiguous":len(rows)-len(unique),"positive_error":sum(int(r["sign"]>0) for r in unique)}
    with (out/"locations.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(records)
    report={"stage":"Exploratory localization after the paired run; fixed policies and widths.",
            "coordinates":"1-based, x from left, y from bottom; positive means exact minus predicted > 0.",
            "historical":stats([r for r in records if r["stream"]!=FRESH]),
            "fresh":stats([r for r in records if r["stream"]==FRESH]),"all":stats(records)}
    dump(out/"location_summary.json",report)
    print(report,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    target=p.parse_args().out
    require(target.resolve()!=(ROOT/"results").resolve(),"Choose a separate directory")
    analyze(target)
