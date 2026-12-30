"""Post-search deployment on grid certificates. The fitting code never imports this module."""
from __future__ import annotations
from fractions import Fraction as F
from functools import lru_cache
from runtime import ROOT, dump, require
from verify_proof import read
from .edits import signed_intervals, analyze_box, check_application, check_plan, reviewed_expression
from .problems import digest

# The prices in the extension are our own hypothetical accounting units.
GRIDS = {"331":"repair_one", "518":"accept_fast", "963":"repair_largest"}


@lru_cache(maxsize=3)
def grid(case):
    source=read(ROOT/"results"/"proofs"/(GRIDS[case]+".json.gz"))
    return source["n"], tuple(signed_intervals(source)), digest(source)


def apply_case(case, result, *, step=F(1,1000), corner=1, budget=1, tau=F(1,1000)):
    require(case in GRIDS and type(corner) is int and corner>0,"Unknown case or price")
    world = ("step" if step else "free") if corner==1 else ("both" if step else "priced")
    check_application(world,result)
    n,box,source=grid(case)
    prices=[1]*len(box)
    prices[-1]=corner
    plan=analyze_box(box,prices,step,budget,tau)
    return {"case":case,"n":n,"source":source,"world":world,"selected":result["selected"],
            "corner_price":corner,"corner_interval":[str(t) for t in box[-1]],"plan":plan}


def check_case(record):
    n,box,source=grid(record["case"])
    p=record["plan"]
    require(record["n"]==n and record["source"]==source and
            record["corner_interval"]==[str(v) for v in box[-1]],"Changed source")
    prices=[1]*(len(box)-1)+[record["corner_price"]]
    world=("step" if F(p["step"]) else "free") if prices[-1]==1 else ("both" if F(p["step"]) else "priced")
    require(world==record["world"],"Rule mismatch")
    require(record["selected"]==reviewed_expression(world),"Unreviewed expression")
    return check_plan(box,prices,p)


def examples(reports):
    for world,report in reports.items():
        require(report["settings"]["world"]==world,"Unexpected automatic study")
    results=[]
    for case,step,price,budget,world in (
        ("518",0,1,0,"free"), ("331",0,1,1,"free"), ("331",1,1,1,"step"),
        ("331",3,1,1,"step"), ("331",1,2,1,"both"), ("331",1,2,2,"both"),
        ("331",0,2,1,"priced"), ("963",1,1,963,"step"), ("963",1,1,962,"step")):
        r=apply_case(case,reports[world]["result"],step=F(step,1000),corner=price,budget=budget)
        require(check_case(r),"Grid replay")
        results.append(r)
    return results
