"""Export independent proof objects and localize the largest absolute error."""
from __future__ import annotations
import gzip
import json
from pathlib import Path
from runtime import require
from certificate import Q
import numpy as np
from verify_proof import verify


def pointwise(task):
    """Intersect the signed fields before taking extrema (tighter than scalar intersection)."""
    require(task.witnesses and len(task.witnesses)==task.checks, "Store witnesses when solving")
    checks=[r for r in task.log if r["kind"]=="certify"]
    phi=task.s.cache.verify.phi
    p=task.s.check.p
    lo=hi=None
    for r,x in zip(checks,task.witnesses,strict=True):
        a,b=r["curvatures"]
        l,u=r["shifts"]
        # Keep these explicit guards for nonstandard predictors or safety envelopes.
        require(max(abs(l),abs(u))<2**61,"Position shifts too large")
        left=x-p-a*phi+l-1
        right=x-p+b*phi+u+1
        lo=left if lo is None else np.maximum(lo,left)
        hi=right if hi is None else np.minimum(hi,right)
    require(np.all(lo<=hi), "Disjoint pointwise intervals")
    return lo,hi


def locate(task):
    lo,hi=pointwise(task)
    guaranteed=np.maximum(0,np.maximum(lo,-hi))
    possible=np.maximum(hi,-lo)
    i=int(np.argmax(guaranteed))
    a,b=int(guaranteed[i]),int(possible.max())
    other=int(max(possible[:i].max(initial=0),possible[i+1:].max(initial=0)))
    count=int(np.count_nonzero(possible>=a))
    require(task.lo<=a<=b<=task.hi and (count==1)==(a>other), "Position certificate")
    n=task.s.cache.n
    return {"possible_count":count,"unique":a>other,"x":i%n+1 if a>other else None,
            "y":i//n+1 if a>other else None,"lo":a,"hi":b,"other_hi":other,
            "gap":max(0,a-other),"sign":(1 if lo[i]>0 else -1) if a>other else 0}


def export(task,repair=None):
    run=task.point()
    keys=("n","h","tau","scale","lo","hi","status","goal_met","target")
    proof={k:run[k] for k in keys}
    proof.update(format="thermal-proof-1",prediction=task.s.pred.tolist(),location=locate(task))
    fields=("shifts","curvatures","raw_lo","raw_hi")
    recs=[v for v in task.log if v["kind"]=="certify"]
    proof["witnesses"]=[dict(candidate=x.tolist(),**{k:r[k] for k in fields})
                        for x,r in zip(task.witnesses,recs,strict=True)]
    if repair is not None:
        require(repair.state in ("minimum","sufficient"), "Cannot issue a valid repaired result")
        proof["repair"]=repair.record()
    verify(proof)
    return proof


def save_proof(path, task,repair=None):
    path=Path(path)
    require(path.name.endswith(".json") or path.name.endswith(".json.gz"), "Use .json or .json.gz")
    obj=export(task,repair)
    raw=(json.dumps(obj,allow_nan=False,separators=(",",":"))+"\n").encode()
    if path.suffix==".gz":
        raw=gzip.compress(raw,mtime=0)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(raw)
    return obj
