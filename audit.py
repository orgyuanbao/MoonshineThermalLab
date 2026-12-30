"""Integrity check, independent recount, model replay and optional full recomputation."""
from __future__ import annotations
import argparse
import csv
import contextlib
from fractions import Fraction as F
import gzip
import io
import json
from pathlib import Path
import tempfile
from runtime import ROOT,dump,require
import experiment as ex
import challenge
import localization
import repair_study
from certificate import Q, status
from verify_proof import read,verify
import lab,policy_lab,budget_lab
from minimax import optimize,oracle,WEAK,STRONG
from thermal_agent import CASES

SAVED=ROOT/"results"


def load(key):
    return json.loads((SAVED/key).read_text(encoding="utf8"))


def rows(path):
    with path.open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def key(r):
    return r["stream"],int(r["n"]),int(r["index"])


def proof_sessions():
    with contextlib.redirect_stdout(io.StringIO()):
        lab.replay(SAVED/"model_session.json")
        results=policy_lab.replay(SAVED/"policy_session.json")
        require(results==load("policy_audit.json"),"Alternate policy count changed")
        budget_lab.replay(SAVED/"edit_session.json")
    print("Moonshine replay: 6 reference searches, 4 policy tests, 5 edit games, plus 2 control policies.")


def audit_paired():
    seen={}
    for part in ("historical","fresh"):
        summary=load(part+"_summary.json")
        expected_lock=ex.lock_design() if part=="fresh" else None
        require(summary["seal_sha256"]==expected_lock,"Incorrect prospective design record")
        for file,sha in summary["source"].items():
            require(ex.digest(SAVED/file)==sha, "Paired record changed")
        data=rows(SAVED/(part+".csv"))
        require(len(data)==3072,"Case total")
        with gzip.open(SAVED/(part+"_actions.jsonl.gz"),"rt",encoding="utf8") as gz:
            for r,v in zip(data,map(json.loads,gz),strict=True):
                require(key(r)==key(v) and key(r) not in seen,"Case alignment")
                require(list(map(float,[r[k] for k in ex.SIDES]))==v["h"],"Input mismatch")
                seen[key(r)]=r
                state=status(int(r["truth_lo"]),int(r["truth_hi"]),F(1,1000))
                require(state==r["state"] and (state=="exceed")==bool(int(r["actual"])),
                        "Reference verdict mismatch")
                for tag,t in [("",v),("precise_",v["precision"])]:
                    lo,hi,steps=0,None,0
                    for a in t["actions"]:
                        if a["kind"]=="pcg":
                            steps+=a["steps"]
                        if a["kind"]!="certify":
                            continue
                        lo=max(lo,a["raw_lo"])
                        hi=a["raw_hi"] if hi is None else min(hi,a["raw_hi"])
                        require((lo,hi)==(a["lo"],a["hi"]) and a["state"]==status(lo,hi,F(1,1000)),
                                "Invalid trace intersection")
                    require((lo,hi,steps)==(int(r[tag+"lo"]),int(r[tag+"hi"]),int(r[tag+"pcg"])),
                            "Action count")
                    require(t["status"]==state and t["goal_met"] and not t["dense"],"Incomplete task")
                    if tag:
                        require((hi-lo)*10**8<=Q and hi/Q<=float(r["safe_projected"]),"Precision goal")
        old_false=sum(float(r["safe_projected"])>.001 and r["actual"]=="0" for r in data)
        old_miss=sum(float(r["safe_projected"])<=.001 and r["actual"]=="1" for r in data)
        require(old_false==summary["all"]["safe_projected"]["false"] and old_miss==0,"Old errors")
        print(part,len(data),"true exceedances",sum(int(r["actual"]) for r in data),
              "previous false alarms",old_false,"new false/missed/undecided 0/0/0")
    for name in ("accept","exceed","refine"):
        batch,n,i={"accept":("fresh",96,517),"exceed":("fresh",24,330),
                   "refine":("original",96,164)}[name]
        row=seen[batch,n,i]
        require((n,[float(row[k]) for k in ex.SIDES])==CASES[name][1:],"CLI case mismatch")
    return seen


def additional(seen):
    loc=rows(SAVED/"locations.csv")
    require(len(loc)==len(seen) and {key(r) for r in loc}==seen.keys(),"Location join")
    ambiguous={key(r) for r in loc if int(r["candidates_precise"])!=1}
    extra=load("repair_summary.json")["location_continuations"]
    require({key(r) for r in extra}==ambiguous and all(r["after"]["unique"] for r in extra),
            "Peak continuation")
    repairs=rows(SAVED/"repairs.csv")
    require(len(repairs)==len(seen) and {key(r) for r in repairs}==seen.keys(),"Repair join")
    for r in repairs:
        require(r["actual"]==seen[key(r)]["actual"] and r["status"]=="minimum" and
                r["forced"]==r["possible"]==r["edits"] and float(r["upper"])<=.001 and
                float(r["after"])<=.001 and r["verified"]==r["actual"], "Repair mismatch")
    test=rows(SAVED/"challenge.csv")
    report=load("challenge_summary.json")
    require(report["lock"]==challenge.lock() and len(test)==len(set(map(key,test)))==2352,"Challenge count")
    for r in test:
        require(r["status"]=="minimum" and r["actual"]==r["verified"] and
                int(r["extra"])==int(r["omitted"])==0 and float(r["upper"])<=.001 and
                float(r["after"])<=.001,"Challenge mismatch")
    proof_files=sorted((SAVED/"proofs").glob("*.json.gz"))
    for path in proof_files:
        verify(read(path))
    require(len(proof_files)>=11,"Missing proof examples")
    print("Minimum edits:",sum(int(r["edits"]) for r in repairs),
          "primary +",sum(int(r["changed"]) for r in test),"challenge.")
    print(len(proof_files),"standalone proof files passed, resolved peak ties",len(ambiguous))


def rational_check():
    for n in (2,3,4):
        for t in (F(0),F(1,10),F(1,5),F(1,3),F(1,2),F(3,4),F(1)):
            r=optimize(n,t,F(1))
            require(r["proved"],"Open optimization gap")
            more=oracle(n,F(r["reference_h"]),t,levels=(WEAK,F(1),STRONG))
            require(more["ratio"]==r["upper"],"Ternary off-endpoint mismatch")
    print("21 rational optima verified, including 81 actual parameter combinations per grid/ratio.")


def replicate():
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)
        for part in ("historical","fresh"):
            r=ex.run(part,out)
            old=load(part+"_summary.json")
            for k in ("actual","unknown","direct","cases","pcg_hist"):
                require(r["all"][k]==old["all"][k],"Aggregation mismatch: "+k)
            for row,record in zip(rows(out/(part+".csv")),rows(SAVED/(part+".csv")),strict=True):
                require(key(row)==key(record) and row["state"]==record["state"],"Case mismatch")
                for field in (*ex.FIELDS,"error"):
                    require(abs(float(row[field])-float(record[field]))<1e-9,"Numerical regression")
        localization.analyze(out)
        repair_study.run(out)
        challenge.run(out)
        for file,fields in [("locations.csv",("candidates_precise","x","y")),
                            ("repairs.csv",("edits","status","actual")),
                            ("challenge.csv",("changed","status","actual"))]:
            for r,a in zip(rows(out/file),rows(SAVED/file),strict=True):
                require(key(r)==key(a) and all(r[f]==a[f] for f in fields),"Reproduction: "+file)
    print("Full reproduction of paired and additional studies passed.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--full",action="store_true")
    args=p.parse_args()
    proof_sessions()
    rational_check()
    additional(audit_paired())
    if args.full:
        replicate()
