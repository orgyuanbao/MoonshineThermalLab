"""Standalone, standard-library-only verifier for a saved thermal proof.

It uses the original cell equations. No Moonshine, NumPy, SciPy, assumed
maximum-principle constants, or assumption about how the candidate was made.
"""
from __future__ import annotations
import json
import math
import argparse
import gzip
from pathlib import Path
from fractions import Fraction as F

Q = 2**52


def check(value, why):
    if not value:
        raise ValueError(why)


def integer(v):
    check(type(v) is int,"Expected integer")
    return v


def binary(v):
    check(type(v) is float and math.isfinite(v),"Expected binary64 input")
    return F.from_float(v)


def read(path):
    file=Path(path)
    text=gzip.open if file.suffix==".gz" else open
    with text(file,"rt",encoding="utf8") as f:
        return json.load(f)


def exact_system(n,h):
    faces=[2*t/(2*n+t) for t in h]
    w1,w2=[],[]
    for i in range(n):
        # Source areas on a common integer grid of side length 5*n.
        for left,out in ((n,w1),(3*n,w2)):
            out.append(max(0,min(5*(i+1),left+n)-max(5*i,left)))
    rows=[]
    for y in range(n):
        for x in range(n):
            ids=[v*n+u for u,v in ((x+1,y),(x,y-1),(x-1,y),(x,y+1))
                 if 0<=u<n and 0<=v<n]
            diag=sum((b for b,on in zip(faces,(x==0,x==n-1,y==0,y==n-1)) if on),F(0))
            b=w1[x]*w1[y]+2*w2[x]*w2[y]
            rows.append((ids,diag.numerator,diag.denominator,Q*b))
    return rows


def verify(data):
    check(data["format"]=="thermal-proof-1" and data["scale"]==Q,"Unknown proof format")
    n=integer(data["n"])
    check(3<=n<=512,"Grid size")
    h=list(map(binary,data["h"]))
    check(len(h)==4 and all(F(1,5)<=a<=5 for a in h),"Parameter box")
    tau=F(data["tau"])
    check(tau>=0,"Tolerance")
    pred=list(map(binary,data["prediction"]))
    check(len(pred)==n*n,"Prediction length")
    p=[round(Q*w) for w in pred]
    check(all(abs(Q*a-b)<=1 for a,b in zip(pred,p)),"Prediction quantization")
    rows=exact_system(n,h)
    check(1<=len(data["witnesses"])<=27,"Witness budget")
    lo,hi=0,None
    low_cells=high_cells=None
    for step,item in enumerate(data["witnesses"]):
        x=list(map(integer,item["candidate"]))
        L,U=map(integer,item["shifts"])
        a,b=map(integer,item["curvatures"])
        check(a>=0 and b>=0 and len(x)==n*n,"Grid fields")
        lower,upper=[],[]
        for k,word in enumerate(x):
            i,j=divmod(k,n)
            phi=i*(n-1-i)+j*(n-1-j)
            lower.append(word+L-a*phi)
            upper.append(word+U+b*phi)
        # Test sub-/supersolutions at every cell by direct stencil evaluation.
        for k,(ids,num,den,rhs) in enumerate(rows):
            for z,sign in ((lower,1),(upper,-1)):
                flux=sum(z[k]-z[j] for j in ids)
                defect=(flux*den+z[k]*num)*(25*n*n)-rhs*den
                check(sign*defect<=0,f"Equation check failed at step {step}, cell {k}")
        l=[a-b-1 for a,b in zip(lower,p)]
        u=[a-b+1 for a,b in zip(upper,p)]
        check(all(a<=b for a,b in zip(l,u)),"Crossed intervals")
        low_cells=l if low_cells is None else list(map(max,low_cells,l))
        high_cells=u if high_cells is None else list(map(min,high_cells,u))
        cur_lo=max(0,max(l),-min(u))
        cur_hi=max(max(u),-min(l))
        check((cur_lo,cur_hi)==(integer(item["raw_lo"]),integer(item["raw_hi"])),"Incorrect norm interval")
        lo=max(lo,cur_lo)
        hi=cur_hi if hi is None else min(hi,cur_hi)
        check(lo<=hi,"Disjoint witnesses")
    check((lo,hi)==(integer(data["lo"]),integer(data["hi"])),"Incorrect intersection")
    state="accept" if F(hi,Q)<=tau else "exceed" if F(lo,Q)>tau else "unresolved"
    check(state==data["status"],"Incorrect decision")
    allowed=None if data["target"] is None else F(data["target"])
    check(allowed is None or allowed>0,"Nonpositive precision goal")
    met=state!="unresolved" and (allowed is None or F(hi-lo,Q)<=allowed)
    check(met is data["goal_met"],"Incorrect stopping flag")
    check(all(a<=b for a,b in zip(low_cells,high_cells)),"Crossed cell intersections")
    certain=[max(0,a,-b) for a,b in zip(low_cells,high_cells)]
    possible=[max(-a,b) for a,b in zip(low_cells,high_cells)]
    a,b=max(certain),max(possible)
    i=certain.index(a)
    other=max(possible[:i]+possible[i+1:])
    count=sum(v>=a for v in possible)
    coord={"possible_count":count,"unique":a>other,"x":i%n+1 if a>other else None,
           "y":i//n+1 if a>other else None,"lo":a,"hi":b,"other_hi":other,
           "gap":max(0,a-other),"sign":(1 if low_cells[i]>0 else -1) if a>other else 0}
    check(data["location"]==coord,"Incorrect peak location or margin")
    corrected=None
    if "repair" in data:
        plan=data["repair"]
        check(plan["state"] in ("minimum","sufficient"),"No repair supplied")
        changes={integer(i):integer(z) for i,z in plan["edits"]}
        cut=(tau.numerator*Q)//tau.denominator
        forced_ids={i for i,v in enumerate(certain) if v>cut}
        suspect={i for i,v in enumerate(possible) if v>cut}
        check(0<=integer(plan["forced"])==len(forced_ids) and
              integer(plan["possible"])==len(suspect),"Incorrect necessary/possible counts")
        check(forced_ids<=set(changes)<=suspect, "Invalid changed cells")
        check(len(changes)==len(plan["edits"]) and
              all(0<=i<n*n and abs(z)<=2**53 for i,z in changes.items()),"Invalid changes")
        radius=F(integer(plan["upper"]),Q)
        check(0<=radius<=tau,"Repair tolerance")
        forced=0
        for i in range(n*n):
            lb=F(low_cells[i]+p[i]+1,Q)
            ub=F(high_cells[i]+p[i]-1,Q)
            check(lb<=ub,"Empty temperature interval")
            before=pred[i]
            after=F(changes[i],Q) if i in changes else before
            if i in changes:
                check(after!=before, "No-op counted as an edit")
            check(ub-radius<=after<=lb+radius,f"Repair cannot be confirmed at cell {i}")
            if before+tau<lb or before-tau>ub:
                forced+=1
                check(i in changes,"Required change missing")
        check(0<=integer(plan["forced"])<=forced<=len(changes),"Incorrect lower count")
        if plan["state"]=="minimum":
            check(forced==len(changes)==plan["forced"],"Minimality unproved")
        corrected={"minimum":plan["state"]=="minimum","changes":len(changes),"upper":float(radius)}
    return {"n":n,"lower":lo/Q,"upper":hi/Q,"status":state,"threshold":str(tau),
            "repair":corrected,"checks":len(data["witnesses"]),"goal_met":met,
            "peak_xy":(coord["x"],coord["y"]),"possible_count":count}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path",type=Path,nargs="+")
    for path in parser.parse_args().path:
        print(path.name,verify(read(path)))
