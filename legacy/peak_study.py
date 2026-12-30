"""Paired comparison of the sharp two-peak bound with the archived predictors.

From this folder run python -B peak_study.py. To export a fresh copy, pass
--output plus an empty target directory. The models and sampling do not change.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from fractions import Fraction
from pathlib import Path

from grid_study import (
    BASE, PROTOCOL, SLACK, TAU, WeakResponses, check_inputs, kernel,
    maximum_abs, np, reduced_prediction, summarize,
)
from verify_math import STRONG, WEAK, assemble, matvec, norm, require, solve

RESULTS = BASE / "results"
STREAMS = ("original", "holdout")


def two_peaks(a, b, n):
    """Minimax bound for all reference fields with the prescribed peaks, n>=3."""
    if n < 3 or not (a >= 0 and b >= 0):
        raise ValueError("Require n>=3 and nonnegative peaks")
    c = Fraction(48*n, 50*n+5)
    if not isinstance(a, (int, Fraction)) or not isinstance(b, (int, Fraction)):
        c = float(c)
    return max(a, b) + c * min(a, b)


def exact_cases():
    cases = 0
    for n in (3, 4, 5):
        low = assemble(n, [WEAK]*4)
        high = assemble(n, [STRONG]*4)
        for a in (0, Fraction(2, 7), 1, Fraction(7, 3)):
            for b in (0, Fraction(2, 7), 1, Fraction(7, 3)):
                v = [-b if a >= b else a]*(n*n)
                v[n+1] = a if a >= b else -b
                rhs = matvec(low, v)
                e = solve(high, rhs)
                target = two_peaks(a, b, n)
                require(max(0, max(v)) == a and max(0, -min(v)) == b, "Peaks")
                require(norm(e) == target == abs(e[n+1]), "Extremizer")
                cases += 1
    return cases


def evaluate(cache, pred, coeff, h):
    values, v = cache.evaluate(h, pred, coeff)
    pv = max(0., float(v.max()))
    nv = max(0., float(-v.min()))
    bound = two_peaks(pv, nv, cache.g.n)
    indices = cache.boundary
    d = np.zeros_like(v)
    for ids, beta in zip(cache.g.ids, cache.g.beta(h)):
        d[ids] += beta
    z = (1 - cache.beta_w * cache.count[indices] / d[indices]) * v[indices]
    require(values['boundary_range'] <= bound+SLACK, 'Bad lower comparison')
    require(bound <= values['sharp_factor']+SLACK, 'Bad upper comparison')
    require(np.isfinite([pv, nv, bound, z.min(), z.max()]).all(), 'Nonfinite')
    return dict(pos=pv, neg=nv, zmin=float(z.min()), zmax=float(z.max()),
                two_peak=bound, **values), v


def csv_rows(path):
    with path.open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))


def study():
    inputs = check_inputs()
    fixed_archive = csv_rows(RESULTS/'fixed.csv')
    archive = {(v['stream'], int(v['n']), int(v['index'])): v for v in fixed_archive}
    require(len(archive)==len(fixed_archive)==1536, "Archive mismatch")
    fixed, updated = [], []
    for n in PROTOCOL['n']:
        g = kernel.Geometry(n)
        basis = inputs[f"V{n}"]
        for sample in STREAMS:
            f_model, u_model = kernel.Reduced(g, basis), kernel.Reduced(g, basis)
            f_res, u_res = WeakResponses(g, basis), WeakResponses(g, basis)
            for k, h in enumerate(inputs[sample]):
                ids = dict(stream=sample, n=n, index=k)
                pred, coeff = reduced_prediction(f_model, h)
                values, v = evaluate(f_res, pred, coeff, h)
                alarm = values["two_peak"] > TAU
                direct = f_res.lu.solve(g.b - g.action(h, pred))
                require(maximum_abs(direct-v)<SLACK, "Reference-field mismatch")
                before = u_model.V.shape[1]
                up, uc = reduced_prediction(u_model, h)
                est, _ = evaluate(u_res, up, uc, h)
                fallback = est['two_peak'] > TAU
                output = up
                if fallback:
                    output = kernel.full_solve(g, h)[0]
                    u_model.augment(output)
                    u_res.add_columns(u_model.V)

                # Assess only after both decisions.
                ref = kernel.full_solve(g, h)[0]
                error = maximum_abs(ref - pred)
                pre = maximum_abs(ref - up)
                returned = maximum_abs(ref - output)
                require(error <= values['boundary_range']+SLACK, "Fixed error")
                require(pre <= est['two_peak']+SLACK and returned <= TAU, "Adaptive error")
                old = archive[(sample,n,k)]
                base_fields = dict(zip(('left','right','bottom','top'),map(float,h)))
                for key, val in {**base_fields,'error':error,**values}.items():
                    if key in old:
                        require(math.isclose(float(old[key]), val, abs_tol=1e-10, rel_tol=1e-8),key)
                        require((float(old[key])>TAU)==(val>TAU), 'Archived decision mismatch')
                fixed.append({**ids,**base_fields,**values,'alarm':int(alarm),'error':error,
                              'two_endpoint':float(old['two_endpoint'])})
                updated.append({**ids,'estimate':est['two_peak'],'fallback':int(fallback),
                                'rank_before':before, 'rank_after':u_model.V.shape[1],
                                'pre_error':pre,'returned_error':returned})
            print('Computed',n,sample,flush=True)
    report = dict(exact_equalities=exact_cases(),threshold=TAU)
    for sample in STREAMS:
        report[sample]={}
        for n in (*PROTOCOL['n'],None):
            def select(data):
                return [v for v in data if v['stream']==sample and (n is None or v['n']==n)]
            f, u = select(fixed), select(updated)
            summary = {key:summarize(f,key,'error') for key in
                       ('two_endpoint','sharp_factor','two_peak','boundary_range')}
            require(all(s['missed']==0 and s['underestimates_beyond_slack']==0
                        for s in summary.values()), "Enclosure violated")
            stats = summarize(u,'estimate','pre_error')
            stats['fallbacks']=sum(v['fallback'] for v in u)
            stats['max_returned_error']=max(v['returned_error'] for v in u)
            report[sample][str(n or 'all')]={'fixed':summary,'adaptive':stats}
            print(sample,n or 'all','alarms:',[s['alarms'] for s in summary.values()],
                  'actual:',summary['two_peak']['exceedances'],'peak updates:',stats['fallbacks'])
    return report, fixed, updated


def compare(observed,expected,field):
    if isinstance(observed,dict):
        require(observed.keys()==expected.keys(), field)
        for k in observed:
            compare(observed[k],expected[k],field+'/'+k)
    elif isinstance(observed,float):
        require(math.isclose(observed,float(expected),rel_tol=1e-8,abs_tol=1e-10),field)
    else:
        require(str(observed)==str(expected),field)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,help='write to an empty folder')
    dest=parser.parse_args().output
    if dest is not None:
        dest.mkdir(parents=True,exist_ok=True)
        if any(dest.iterdir()):
            raise SystemExit('Please choose a new or empty directory.')
    report,fixed,updated=study()
    records={'peak_fixed.csv':fixed,'peak_adaptive.csv':updated}
    if dest is not None:
        (dest/'peak_summary.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
        for name,rows in records.items():
            with (dest/name).open('x',encoding='utf8',newline='') as fd:
                writer=csv.DictWriter(fd,fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
    else:
        compare(report,json.loads((RESULTS/'peak_summary.json').read_text(encoding='utf8')),'summary')
        for name,rows in records.items():
            for idx,(v,old) in enumerate(zip(rows,csv_rows(RESULTS/name),strict=True)):
                compare(v,old,f"{name}/{idx}")
        print('Verified',len(fixed),'fixed,',len(updated),'adaptive,',
              report['exact_equalities'],'exact two-peak extremizers.')


if __name__=='__main__':
    main()
