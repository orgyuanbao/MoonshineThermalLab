"""A single boundary response, with and without Galerkin projection.

The four fixed batches share one eight-column basis for each grid. The first
three are paired with the prior release. Read the full equation only *after*
forming all decisions. No wall-time benefit is assumed.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

from grid_study import (BASE, TAU, SLACK, check_inputs, kernel, maximum_abs,
                        np, optimal_factor, reduced_prediction, splu)
from peak_study import compare, csv_rows, two_peaks
from verify_math import require

SPEC_FILE = BASE / "projection_protocol.json"
SPEC = json.loads(SPEC_FILE.read_text(encoding="utf8"))
METRICS = ("sharp_factor", "two_peak", "boundary_range", "safe_plain", "safe_projected")


class BoundaryResponse:
    """Cache the weak response to a unit source at each distinct boundary cell."""

    def __init__(self, g, basis):
        if g.n < 3:
            raise ValueError("This comparison uses grids with interior cells")
        self.g = g
        self.model = kernel.Reduced(g, basis)
        self.j = np.unique(np.concatenate(g.ids))
        self.beta_w = g.beta([.2]*4)[0]
        self.faces = np.stack([np.isin(self.j, side) for side in g.ids], axis=1).astype(float)
        self.dw = self.beta_w * self.faces.sum(axis=1)
        self.Vj = self.model.V[self.j]
        self.lu = splu(g.matrix([.2]*4).tocsc())
        self.base = self.lu.solve(g.b)
        self.F = np.empty((g.n*g.n, self.j.size), order="F")
        for k in range(0, self.j.size, 32):
            indices = self.j[k:k+32]
            rhs = np.zeros((g.n*g.n, len(indices)), order="F")
            rhs[indices, np.arange(len(indices))] = 1.
            self.F[:, k:k+len(indices)] = self.lu.solve(rhs)
        self.responses = [self.F @ (side[:, None]*self.Vj) for side in self.faces.T]
        require(self.j.size == 4*g.n-4, "Corners must appear once in the response matrix")

    def predict_and_bound(self, h):
        """Return estimates before looking at any full solution."""
        pred, coeff = reduced_prediction(self.model, h)
        beta = self.g.beta(h)
        delta = self.faces @ (beta-self.beta_w)
        theta = delta / (self.dw + delta)
        v = self.base-pred
        reduced = self.model.Kr.copy()
        for k, weight in enumerate(beta):
            v -= (weight-self.beta_w)*(self.responses[k] @ coeff)
            reduced += weight*self.model.Dr[k]
        y = np.linalg.solve(reduced, self.Vj.T @ (delta*v[self.j]))
        t = v - self.model.V @ y

        def enclosure(a, u_boundary):
            z = theta*u_boundary
            return float(max(a.max()-z.min(), z.max()-a.min()))

        def step(direction):
            a = v - self.F @ (delta*direction[self.j])
            return enclosure(a, a[self.j]-direction[self.j]), a-direction

        original = enclosure(v, v[self.j])
        plain, _ = step(v)
        projected, u = step(t)
        pos, neg = max(0., float(v.max())), max(0., float(-v.min()))
        stats = dict(sharp_factor=float(optimal_factor(self.g.n))*max(pos, neg),
                     two_peak=float(two_peaks(pos, neg, self.g.n)),
                     boundary_range=original, raw_plain=plain, raw_projected=projected,
                     safe_plain=min(original, plain), safe_projected=min(original, projected))
        require(all(np.isfinite(x) and x >= 0 for x in stats.values()), "Invalid estimate")
        require(original <= stats["two_peak"]+SLACK <= stats["sharp_factor"]+2*SLACK,
                "Original ordering changed")
        return stats, pred, v, t, u


def samples():
    require((SPEC["n"], SPEC["threshold"], SPEC["rank"], tuple(SPEC["fixed"])) ==
            ([24, 48, 96], TAU, 8, METRICS), "Bad design")
    require([(item["stream"],item["count"]) for item in SPEC["batches"]] ==
            [(key,256) for key in ("original","holdout","extension","validation")],
            "Expected four distinct streams of 256 proposals")
    data = check_inputs()
    def draw(seed, count):
        return np.exp(np.random.default_rng(seed).uniform(np.log(.2), np.log(5.), (count, 4)))
    reserved = np.vstack([data["train"], data["tune"], draw(20261121, 128)])
    seen = set(map(tuple, reserved))
    for batch in SPEC["batches"]:
        name = batch["stream"]
        h = draw(batch["seed"], batch["count"])
        if name in data:
            require(np.allclose(data[name], h, rtol=3e-15, atol=0), "Previous sample mismatch")
            h = data[name]
        require(len(seen | set(map(tuple,h))) == len(seen) + batch["count"], "Reused condition")
        seen.update(map(tuple,h))
        data[name] = h
    return data


def summary(group):
    out = {"cases": len(group), "actual": sum(r["error"]>TAU for r in group)}
    for key in (*METRICS, "raw_plain", "raw_projected"):
        errors = np.array([r["error"] for r in group])
        bounds = np.array([r[key] for r in group])
        require(np.isfinite(errors).all() and (errors>0).all(), "Error not positive")
        out[key] = dict(false=int(np.sum((bounds>TAU)&(errors<=TAU))),
                        missed=int(np.sum((bounds<=TAU)&(errors>TAU))),
                        min_margin=float(np.min(bounds-errors)),
                        median_ratio=float(np.median(bounds/errors)))
        require(out[key]["missed"] == 0 and out[key]["min_margin"] >= -SLACK, key)
    changed = [r for r in group if r["safe_projected"] <= TAU < r["boundary_range"]]
    out["fewer_alarms"] = len(changed)
    out["distinct_conditions"] = len({(r["stream"],r["index"]) for r in changed})
    for key in ("raw_plain","raw_projected"):
        out[key]["looser_than_baseline"] = sum(r[key]>r["boundary_range"] for r in group)
        out[key]["protection_changed_decision"] = sum(
            r["boundary_range"]<=TAU<r[key] for r in group)
    out["projected_above_plain"] = sum(r["raw_projected"]>r["raw_plain"] for r in group)
    return out


def run():
    data = samples()
    rows = []
    report = {"protocol_sha256":hashlib.sha256(SPEC_FILE.read_bytes()).hexdigest(),
              "grids":{}, "batches":{}}
    for n in SPEC["n"]:
        g = kernel.Geometry(n)
        V = data[f"V{n}"]
        require(V.shape == (n*n, 8), "Basis shape changed")
        est = BoundaryResponse(g,V)
        defects = np.zeros(5)
        for b in SPEC["batches"]:
            name = b["stream"]
            for i, h in enumerate(data[name]):
                values, pred, v, t, u = est.predict_and_bound(h)
                decisions = {k:values[k]>TAU for k in METRICS}
                # These extra solves are diagnostics, separated from the predictor.
                r = g.b-g.action(h,pred)
                error = kernel.full_solve(g,h)[0] - pred
                actual = maximum_abs(error)
                require(actual <= TAU or all(decisions.values()), "Missed exceedance")
                d = v-t
                current = [maximum_abs(V.T @ r), maximum_abs(V.T @ g.action(h,t)),
                           maximum_abs(est.lu.solve(r)-v),
                           maximum_abs(est.lu.solve(r-g.action(h,t))-u),
                           abs((error-v) @ g.action(h,error-v)
                               - (error-t) @ g.action(h,error-t) - d @ g.action(h,d))]
                defects = np.maximum(defects, current)
                rows.append(dict(stream=name, n=n, index=i,
                                 **dict(zip(("left","right","bottom","top"),map(float,h))),
                                 **values, error=actual))
            print(n,name,"complete",flush=True)
        require(np.all(defects < SLACK), "Orthogonality, residual or energy check failed")
        gap = np.ones(n*n) - V @ (V.T @ np.ones(n*n))
        report["grids"][str(n)] = dict(column_count=int(est.j.size),
                                      boundary_bytes=int(est.F.nbytes),
                                      constant_projection_error=maximum_abs(gap))
        report["grids"][str(n)]["max_defects"] = dict(zip(
            ("orthogonal_r","orthogonal_At","reference","correction","energy"),map(float,defects)))
    require(len(rows)==len({(r["stream"],r["n"],r["index"]) for r in rows})==3072,
            "Repeated or missing observations")
    # Only after the numerical work compare previous inputs, estimates and errors.
    archive = {(r["stream"],int(r["n"]),int(r["index"])):r
               for f in ("peak_fixed.csv", "peak_extra.csv")
               for r in csv_rows(BASE/"results"/f)}
    require(len(archive)==2304, "Missing historical data")
    for row in rows:
        if row["stream"]=="validation":
            continue
        old = archive[row["stream"],row["n"],row["index"]]
        for key in ("left","right","bottom","top","error",*METRICS[:3]):
            val = float(old[key])
            require(abs(val-row[key])<1e-10 and (val>TAU)==(row[key]>TAU), key)
    for batch in SPEC["batches"]:
        name = batch["stream"]
        group = [r for r in rows if r["stream"]==name]
        stats = {str(n):summary([r for r in group if r["n"]==n]) for n in SPEC["n"]}
        stats["all"] = summary(group)
        report["batches"][name] = stats
        total = stats["all"]
        print(name, "actual",total["actual"],"false alarms", [total[k]["false"] for k in METRICS],
              "changes", total["fewer_alarms"], "conditions",total["distinct_conditions"])
    report["previous_three"] = summary([r for r in rows if r["stream"]!="validation"])
    report["all"] = summary(rows)
    return report, rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,help="write results into a new or empty directory")
    dest = p.parse_args().output
    if dest is not None:
        dest.mkdir(exist_ok=True,parents=True)
        if any(dest.iterdir()):
            p.error("Supply an empty directory")
    report, rows = run()
    if dest is not None:
        (dest/"projection_summary.json").write_text(
            json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf8",newline="\n")
        with (dest/"projection_fixed.csv").open("x",encoding="utf8",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        return
    compare(report, json.loads((BASE/"results/projection_summary.json").read_text("utf8")), "projection")
    reference = csv_rows(BASE/"results/projection_fixed.csv")
    require(len(rows)==len(reference)==3072,"Coverage")
    for i,(current,saved) in enumerate(zip(rows,reference)):
        compare(current,saved,f"projection row {i}")
        for key in (*METRICS,"error"):
            require((current[key]>TAU)==(float(saved[key])>TAU), "Decision mismatch")
    print("Verified 3072 predictions from the four parameter streams.")


if __name__ == "__main__":
    main()
