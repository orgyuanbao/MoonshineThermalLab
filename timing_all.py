"""Post-run sensitivity: repeat the same timing on all 1024 fresh conditions.

The primary paired measurement remains the predeclared 64-case timing. This
supplement is descriptive: those 64 conditions had no true exceedances.
"""
from __future__ import annotations
import argparse
import gc
import tempfile
from pathlib import Path
from runtime import ROOT, dump, require
from benchmark import measure
from experiment import dataset, FRESH, selected, lock_design, SPEC
from controller import dispatcher


def full_timing(path):
    require(path.resolve()!=(ROOT/"results/timing_all.json").resolve(),"Choose a separate timing path")
    data=dataset(True)
    count=len(data[FRESH])
    report={"batch":FRESH,"first":count,"paired_runs":3,"seal":lock_design(),
            "supplement":"After inspection of original 64-case timing; includes all fresh rows.","n":{}}
    with tempfile.TemporaryDirectory() as tmp:
        mgr=dispatcher(Path(tmp))
        for n in SPEC["grids"]:
            gc.collect()
            result=measure(n,data,mgr,FRESH,count,3,selected())
            report["n"][str(n)]=result
            print(n,result["old_alarms"],result["new_alarms"],result["ms_per_condition_median"],flush=True)
    dump(path,report)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    full_timing(p.parse_args().out)
