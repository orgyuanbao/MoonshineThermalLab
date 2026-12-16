"""Independent standard-library checks of the projection table and the safeguard."""
from __future__ import annotations

import csv
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
import json
from math import isclose, isfinite
from statistics import median

from factor_tool import BASE, STRONG, WEAK
from verify_math import assemble, matvec, norm, require, solve

RESULTS = BASE/"results"
METHODS = ("sharp_factor", "two_peak", "boundary_range", "safe_plain", "safe_projected")
TAU = 1/1000


def rational_example():
    """Projecting in energy need not improve the original pointwise bound."""
    a = assemble(2, [WEAK, WEAK, WEAK, STRONG])
    aw = assemble(2, [WEAK]*4)
    V = [1,1,-1,-1]
    v = [F(1)]*4
    r = matvec(aw,v)
    err = solve(a,r)

    def dot(x,y):
        return sum(s*t for s,t in zip(x,y))

    def diff(x,y):
        return [s-t for s,t in zip(x,y)]

    require(dot(V,r)==0, "Orthogonality")
    y = dot(V,matvec(a,v))/dot(V,matvec(a,V))
    t = diff(v,[y*c for c in V])
    require(y == F(-16,85) and dot(V,matvec(a,t)) == 0, "Projection")
    require(err == [F(i,269) for i in (101,101,69,69)], "Truth")

    def bound(direction):
        u = solve(aw,diff(r,matvec(a,direction)))
        s = [x+w for x,w in zip(direction,u)]
        z = [(1-sum(w)/sum(row))*x for w,row,x in zip(aw,a,u)]
        return max(max(s)-min(z),max(z)-min(s))

    require(bound([0]*4)==1 and bound(t)==F(23,17), "Nonmonotonic estimate")
    require(bound([F(85,269)*x for x in t])==norm(err), "Interior equality")


def summarize(rows, stats):
    require(len(rows)==stats["cases"] and
            sum(r["error"]>TAU for r in rows)==stats["actual"], "Counts")
    for key in METHODS + ("raw_plain","raw_projected"):
        s = stats[key]
        f = sum(r[key]>TAU>=r["error"] for r in rows)
        m = sum(r[key]<=TAU<r["error"] for r in rows)
        require((f,m)==(s["false"],s["missed"]) and not m, "Alarm counts")
        require(isclose(min(r[key]-r["error"] for r in rows),s["min_margin"],abs_tol=1e-14)
                and isclose(median(r[key]/r["error"] for r in rows),s["median_ratio"]), "Mismatch")
        if key.startswith("raw"):
            require(sum(r[key]>r["boundary_range"] for r in rows)==s["looser_than_baseline"]
                    and sum(r[key]>TAU>=r["boundary_range"] for r in rows)
                    ==s["protection_changed_decision"], "Protection counts")
    changed = [(r["stream"],r["index"]) for r in rows if r["safe_projected"]<=TAU<r["boundary_range"]]
    require((len(changed),len(set(changed)))==(stats["fewer_alarms"],stats["distinct_conditions"]),
            "Paired counts")
    require(sum(r["raw_projected"]>r["raw_plain"] for r in rows)==stats["projected_above_plain"],
            "Ablation count")


def balanced_examples():
    """Two different equality vectors from the text, in bottom-to-top order."""
    half = F(1,2)
    for h,v,target in (
            ([STRONG]*4,[half,-1,half,-1,1,-1,half,-1,half],F(1621,1333)),
            ([WEAK]*3+[STRONG],[1,1,1,0,1,0,-1,-1,-1],F(11490183979,6761758471))):
        aw = assemble(3,[WEAK]*4)
        a = assemble(3,h)
        r = matvec(aw,v)
        e = solve(a,r)
        require(sum(r)==0 and norm(v)==1 and e[4]==norm(e)==target,"Nine-cell constrained example")
        if h[0] == STRONG:
            coeff = matvec(aw,solve(a,[0,0,0,0,1,0,0,0,0]))
            require([x*6665 for x in coeff]==[-792,-756,-792,-756,6665,-756,-792,-756,-792],
                    "Center row")
    require(F(399,538)/F(21,46)==F(437,269), "Four-cell witness")
    # Additional equalizer used in the talk. Compare with the adjacent-edge
    # witness from round six, using the bottom-to-top convention throughout.
    last = json.loads((RESULTS/"balanced_trace.json").read_text(encoding="utf8"))["history"][-1]["result"]
    vector = [1]*5+[0]*10+[0,0,1,0,0]+[-1]*5
    adjacent = list(map(F,last["maximizer"]["weak_solution"]))
    for h,v,i,key in (([WEAK]*3+[STRONG],vector,17,"one_strong_value"),
                      ([WEAK,STRONG,WEAK,STRONG],adjacent,18,"adjacent_value")):
        r = matvec(assemble(5,[WEAK]*4),v)
        e = solve(assemble(5,h),r)
        require(sum(r)==0 and norm(v)==1 and e[i]==norm(e)==F(last[key]), "Five-by-five example")


def verify():
    balanced_examples()
    rational_example()
    spec = BASE/"projection_protocol.json"
    meta = json.loads(spec.read_text(encoding="utf8"))
    result = json.loads((RESULTS/"projection_summary.json").read_text(encoding="utf8"))
    require(sha256(spec.read_bytes()).hexdigest() == result["protocol_sha256"], "Protocol mismatch")
    streams = [b["stream"] for b in meta["batches"]]
    require(meta["threshold"]==TAU and tuple(meta["fixed"])==METHODS and
            streams==["original","holdout","extension","validation"], "Wrong protocol")
    observations = {}
    params = {}
    with (RESULTS/"projection_fixed.csv").open("r",encoding="utf8",newline="") as f:
        for row in csv.DictReader(f):
            stream, n, j = row["stream"], int(row["n"]), int(row["index"])
            key = stream,n,j
            require(key not in observations, "Repeated key")
            r = {k:(x if k=="stream" else float(x)) for k,x in row.items()}
            require(all(isfinite(x) for k,x in r.items() if k!="stream"), "Nonfinite numbers")
            h = tuple(r[k] for k in ("left","right","bottom","top"))
            require(params.setdefault((stream,j),h)==h and all(.2<=x<=5 for x in h), "Unpaired grid")
            require(0<r["error"]<=min(r["safe_plain"],r["safe_projected"])
                    and r["boundary_range"]<=r["two_peak"]+1e-12<=r["sharp_factor"]+2e-12,
                    "Unsafe bound")
            for tag in ("plain","projected"):
                require(r["safe_"+tag]==min(r["boundary_range"],r["raw_"+tag]), "Safeguard")
            observations[key]=r
    require(set(observations)==set(product(streams,(24,48,96),range(256)))
            and len(set(params.values()))==1024, "Incomplete grid or repeated proposals")
    rows = list(observations.values())
    for stream in streams:
        part = [r for r in rows if r["stream"]==stream]
        stats = result["batches"][stream]
        for n in meta["n"]:
            summarize([r for r in part if r["n"]==n],stats[str(n)])
        summarize(part,stats["all"])
    summarize([r for r in rows if r["stream"]!="validation"],result["previous_three"])
    summarize(rows,result["all"])
    require([result["batches"]["validation"]["all"][k]["false"] for k in METHODS]
            == [158,79,72,46,17], "Held-back comparison")
    example = observations["validation",48,65]
    require([round(example[k]/TAU,3) for k in ("boundary_range","safe_plain","safe_projected","error")]
            == [1.586,1.275,.831,.621], "Lecture example")
    exceeded = {i+1 for (s,n,i),r in observations.items() if s=="validation" and r["error"]>TAU}
    require(exceeded=={34,173,190}, "Distinct conditions")
    return result["all"]


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
