"""Compare residual error bounds on frozen predictors and independent update trajectories.

Numerical decisions use doubles. The exact theorems are proved in the paper.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path

for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "BLIS_NUM_THREADS"):
    os.environ[key] = "1"

import numpy as np
from scipy.sparse.linalg import splu

from resources import BASE, KERNELS, register_runtime
register_runtime()
import stage4_kernels_v1 as kernel
from residual_study.bounds import Certificates
from factor_tool import F

PROTOCOL = json.loads((BASE/"protocol.json").read_text(encoding="utf-8"))
TAU = PROTOCOL["threshold"]
SLACK = 1e-9


def optimal_factor(n):
    if n == 1:
        return F(1)
    if n == 2:
        return F(5483, 3131)
    return F(98*n+5, 50*n+5)


def maximum_abs(vector):
    return float(np.max(np.abs(vector)))


def reduced_prediction(model, h):
    """The archived Galerkin solve, returning its coefficients as well as its field."""
    matrix = model.Kr.copy()
    for weight, boundary_gram in zip(model.g.beta(h), model.Dr):
        matrix += weight*boundary_gram
    coeff = np.linalg.solve(matrix, model.br)
    return model.V @ coeff, coeff


class WeakResponses:
    """Cache one weak solve of the load and four weak responses per basis column."""

    def __init__(self, geometry, basis):
        self.g = geometry
        self.factor = float(optimal_factor(geometry.n))
        self.beta_w = geometry.beta([0.2]*4)[0]
        self.lu = splu(geometry.matrix([0.2]*4).tocsc())
        self.base = self.lu.solve(geometry.b)
        self.responses = [np.empty((geometry.n**2, 0)) for _ in range(4)]
        self.boundary = np.unique(np.concatenate(geometry.ids))
        self.count = np.zeros(geometry.n**2)
        for ids in geometry.ids:
            self.count[ids] += 1
        self.add_columns(basis)

    @property
    def rhs_count(self):
        return 1 + 4*self.responses[0].shape[1]

    def add_columns(self, basis):
        """Handle appended orthogonal columns only, matching Reduced.augment."""
        start = self.responses[0].shape[1]
        if basis.shape[1] == start:
            return
        if basis.shape[1] < start:
            raise ValueError("Basis was truncated instead of enlarged")
        for side, ids in enumerate(self.g.ids):
            rhs = np.zeros_like(basis[:,start:], order="F")
            rhs[ids] = basis[ids,start:]
            added = self.lu.solve(rhs)
            self.responses[side] = np.column_stack((self.responses[side], added))

    def evaluate(self, h, field, coeff):
        """No reference solution or per-query full system solve in this calculation."""
        beta = self.g.beta(h)
        v = self.base-field
        diagonal = np.zeros_like(field)
        for weight, ids, response in zip(beta, self.g.ids, self.responses):
            diagonal[ids] += weight
            v -= (weight-self.beta_w)*(response @ coeff)
        ids = self.boundary
        z = (1.0-self.beta_w*self.count[ids]/diagonal[ids])*v[ids]
        upper = max(float(v.max()-z.min()), float(z.max()-v.min()))
        basic = maximum_abs(v)
        sharp = self.factor*basic
        if self.g.n >= 3 and upper > sharp + SLACK:
            raise ArithmeticError("Boundary range exceeds the sharp multiplier bound")
        if not np.all(np.isfinite([upper, basic, sharp])):
            raise ArithmeticError("Non-finite estimate")
        return {"weak_unscaled":basic, "sharp_factor":sharp, "boundary_range":upper}, v


def check_inputs():
    data = BASE/"inputs/frozen.npz"
    meta = json.loads((BASE/"inputs/provenance.json").read_text(encoding="utf8"))
    if hashlib.sha256(data.read_bytes()).hexdigest() != meta["bundle_sha256"]:
        raise ValueError("Unexpected training or original input file")
    for file, sha in meta["sources"].items():
        if hashlib.sha256((KERNELS/file).read_bytes()).hexdigest()!=sha:
            raise ValueError("Different archived kernel or solver")
    with np.load(data,allow_pickle=False) as fp:
        arrays = {k:fp[k].copy() for k in fp.files}
    def draw(seed,count):
        return np.exp(np.random.default_rng(seed).uniform(np.log(.2), np.log(5.), (count,4)))
    historical = PROTOCOL["original"]
    holdout = PROTOCOL["holdout"]
    if not np.allclose(draw(historical["seed"], historical["count"]),arrays["original"],rtol=3e-15,atol=0):
        raise ArithmeticError("Archive sampling mismatch")
    arrays["holdout"] = draw(holdout["seed"],holdout["count"])
    previous = set(map(tuple,np.vstack([arrays["train"],arrays["tune"],arrays["original"],draw(20261121,128)])))
    new = set(map(tuple,arrays["holdout"]))
    if len(new)!=holdout["count"] or previous.intersection(new):
        raise ValueError("The holdout is not distinct")
    return arrays


def summarize(rows, field, error):
    estimates = np.array([r[field] for r in rows])
    truth = np.array([r[error] for r in rows])
    triggers = estimates>TAU
    exceeded = truth>TAU
    keep = truth>1e-13
    return {
        "cases":len(rows), "exceedances":int(exceeded.sum()),
        "alarms":int(triggers.sum()), "false_alarms":int((triggers & ~exceeded).sum()),
        "missed":int((~triggers & exceeded).sum()),
        "underestimates_beyond_slack":int((estimates + SLACK < truth).sum()),
        "min_margin":float(np.min(estimates-truth)),
        "median_bound_over_error":float(np.median(estimates[keep]/truth[keep])),
        "max_accepted_error":float(np.max(truth[~triggers], initial=0.0)),
    }


def fixed_run(n, stream, g, basis, params, refs, blocks):
    rows=[]
    model=kernel.Reduced(g,basis)
    estimator=WeakResponses(g,basis)
    largest=0.
    for index,(h,ref) in enumerate(zip(params,refs)):
        pred,coeff = reduced_prediction(model,h)
        bound,v = estimator.evaluate(h,pred,coeff)
        residual = g.b-g.action(h,pred)
        bound["two_endpoint"]=blocks.bound("two_endpoint",residual)
        bound["joint"]=min(bound["two_endpoint"],bound["boundary_range"])
        actual = maximum_abs(ref-pred)
        diff = maximum_abs(v-estimator.lu.solve(residual))
        largest=max(largest,diff)
        if maximum_abs(pred-model.predict(h)[0])>1e-12 or diff>SLACK:
            raise ArithmeticError("Offline response expansion failed")
        if not np.isfinite(actual) or min(bound["joint"],bound["sharp_factor"]) + SLACK < actual:
            raise ArithmeticError("Computed enclosure falls below the discrete error")
        rows.append({"stream":stream,"n":n,"index":index,"left":h[0],"right":h[1],
                     "bottom":h[2],"top":h[3],"error":actual,**bound})
    return rows,largest


def adaptive_run(n, stream, name, g, basis, params, refs, blocks):
    model=kernel.Reduced(g,basis)
    cache=WeakResponses(g,basis) if name!="two_endpoint" else None
    rows=[]
    for index,h in enumerate(params):
        before=model.V.shape[1]
        pred,coeff=reduced_prediction(model,h)
        if cache is None:
            value=blocks.bound(name,g.b-g.action(h,pred))
        else:
            value=cache.evaluate(h,pred,coeff)[0][name]
        fallback = value > TAU
        output = pred
        if fallback:
            output = kernel.full_solve(g,h)[0]
            model.augment(output)
            if cache is not None:
                cache.add_columns(model.V)
        # The independently computed reference is only consulted after the decision.
        pre_error=maximum_abs(refs[index]-pred)
        returned=maximum_abs(refs[index]-output)
        if not np.isfinite([value,pre_error,returned]).all() or pre_error > value + SLACK or returned > TAU:
            raise ArithmeticError("Independent policy failed")
        rows.append({"stream":stream,"n":n,"method":name,"index":index,"estimate":value,
                     "fallback":int(fallback),"rank_before":before,"rank_after":model.V.shape[1],
                     "pre_error":pre_error,"returned_error":returned})
    stats=summarize(rows,"estimate","pre_error")
    stats.update({"fallbacks":sum(r["fallback"] for r in rows),"final_rank":model.V.shape[1],
                  "max_returned_error":max(r["returned_error"] for r in rows),
                  "auxiliary_rhs":cache.rhs_count if cache is not None else 32})
    return rows,stats


def calculate():
    inputs=check_inputs()
    paired=[]
    adaptive=[]
    result={"protocol_sha256":hashlib.sha256((BASE/"protocol.json").read_bytes()).hexdigest(),
            "nonspeed_study":True,"grids":{}}
    for n in PROTOCOL["n"]:
        g=kernel.Geometry(n)
        snapshots=np.column_stack([kernel.full_solve(g,h)[0] for h in inputs["train"]])
        q,_,_=np.linalg.svd(snapshots,full_matrices=False)
        basis=inputs[f"V{n}"]
        subspace_error=maximum_abs(basis-q[:,:8]@(q[:,:8].T@basis))
        if subspace_error>1e-8:
            raise ArithmeticError("Training eigenspace has changed")
        blocks=Certificates(g)
        stats={"factor":str(optimal_factor(n)), "basis_reproduction_error":subspace_error}
        for stream in ("original","holdout"):
            params=inputs[stream]
            refs=[kernel.full_solve(g,h)[0] for h in params]
            rows,largest=fixed_run(n,stream,g,basis,params,refs,blocks)
            paired.extend(rows)
            fixed={k:summarize(rows,k,"error") for k in PROTOCOL["paired"]}
            closed={}
            for name in PROTOCOL["independent_update"]:
                trajectory,closed[name]=adaptive_run(n,stream,name,g,basis,params,refs,blocks)
                adaptive.extend(trajectory)
            stats[stream]={"fixed":fixed,"adaptive":closed,"weak_expansion_max_error":largest}
            print(n,stream,"actual",fixed["joint"]["exceedances"],"fixed alarms",
                  {k:v["alarms"] for k,v in fixed.items()},"independent fallbacks",
                  {k:v["fallbacks"] for k,v in closed.items()},flush=True)
        result["grids"][str(n)]=stats
    result["totals"]={}
    for stream in ("original","holdout"):
        group=[r for r in paired if r["stream"]==stream]
        fixed={name:summarize(group,name,"error") for name in PROTOCOL["paired"]}
        closed={}
        for name in PROTOCOL["independent_update"]:
            group=[r for r in adaptive if r["stream"]==stream and r["method"]==name]
            closed[name]=summarize(group,"estimate","pre_error")
            closed[name]["fallbacks"]=sum(r["fallback"] for r in group)
            closed[name]["max_returned_error"]=max(r["returned_error"] for r in group)
        result["totals"][stream]={"fixed":fixed,"adaptive":closed}
    return result,paired,adaptive


def save(folder,result,paired,adaptive):
    folder.mkdir(exist_ok=True,parents=True)
    files={"fixed.csv":paired,"adaptive.csv":adaptive}
    for name,rows in files.items():
        with (folder/name).open("w",encoding="utf-8",newline="") as fp:
            writer=csv.DictWriter(fp,fieldnames=list(rows[0]),lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    (folder/"grid_summary.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf-8")


def verify(result, paired, adaptive):
    stored = json.loads((BASE/"results/grid_summary.json").read_text(encoding="utf8"))
    if stored["protocol_sha256"] != result["protocol_sha256"]:
        raise ValueError("The saved protocol has changed")
    for file,rows in (("fixed.csv", paired), ("adaptive.csv", adaptive)):
        with (BASE/"results"/file).open(encoding="utf8",newline="") as fp:
            saved=list(csv.DictReader(fp))
        if len(saved)!=len(rows):
            raise ArithmeticError("Record count differs: "+file)
        for s,r in zip(saved,rows):
            if set(s)!=set(r):
                raise ArithmeticError("Data columns differ")
            for key,x in r.items():
                if isinstance(x,(str,int)):
                    same=str(x)==s[key]
                else:
                    same=np.isclose(x,float(s[key]),atol=1e-9,rtol=1e-8)
                if not same:
                    raise ArithmeticError(f"Changed {file} {r['stream']} {r['n']} {r['index']} {key}")
    def compare(actual, expected, path):
        if isinstance(actual, dict):
            if not isinstance(expected, dict) or set(actual) != set(expected):
                raise ArithmeticError("Changed fields at " + path)
            for key,value in actual.items():
                compare(value,expected[key],path+"."+key)
        elif isinstance(actual, float):
            if not np.isclose(actual,expected,atol=1e-9,rtol=1e-7):
                raise ArithmeticError("Changed numerical summary at " + path)
        elif actual != expected:
            raise ArithmeticError("Changed statistic at " + path)
    compare(result, stored, "summary")
    print("Reproduced",len(paired),"fixed and",len(adaptive),"adaptive records.")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,help="write a new run to an empty folder instead of comparing")
    args=parser.parse_args()
    if args.output and args.output.exists() and any(args.output.iterdir()):
        raise SystemExit("Choose a new, empty folder")
    outcomes=calculate()
    if args.output:
        save(args.output,*outcomes)
    else:
        verify(*outcomes)
