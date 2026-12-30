"""Exact exchange algorithm for reference selection on the square Robin grid."""
from __future__ import annotations

from functools import lru_cache
from itertools import product
from fractions import Fraction as F
from runtime import require
from factor_tool import WEAK, STRONG, beta, boundary_diagonal
from residual_study.exact_audit import inverse_grid, apply
from balanced_agent import controls, check_identity, check_off_grid


def balanced_h(t):
    """Analytic minimizer for n >= 3 and minor/major peak <= t."""
    return (1 + t) / (1/WEAK + t/STRONG)


def invert_beta(n, z):
    return 2*n*z / (2-z)


def formula(n, h0, t):
    lo, hi, ref = [beta(n, h) for h in (WEAK, STRONG, h0)]
    return max(ref/lo, 1+t*(1-ref/hi))


@lru_cache(maxsize=128)
def operator_rows(n, levels):
    """Affine row h_i(s) = a_i + s b_i, s the reference face coefficient."""
    multiplicity = boundary_diagonal(n, [WEAK]*4)
    counts = [d / beta(n, WEAK) for d in multiplicity]
    rows = []
    for h in product(levels, repeat=4):
        d = boundary_diagonal(n, h)
        for i, green in enumerate(inverse_grid(n, h)):
            a = tuple(int(i == j) - g*dk for j, (g, dk) in enumerate(zip(green, d)))
            b = tuple(g*c for g,c in zip(green, counts))
            rows.append((h, i, a, b))
    return rows


def support(row, s, t):
    """The larger peak can be taken positive by global sign reversal."""
    h, i, a, b = row
    vals = [u+s*v for u, v in zip(a,b)]
    # The row sum is positive, so the negative extreme cannot be larger.
    require(sum(vals) > 0, "Row sum must be positive")
    field = [F(1) if x >= 0 else -t for x in vals]
    intercept = sum(z*x for z,x in zip(a,field))
    slope = sum(z*x for z,x in zip(b,field))
    return intercept+slope*s, intercept, slope, field


def oracle(n, h0, t, levels=(WEAK, STRONG)):
    require(type(n) is int and 2 <= n <= 4 and WEAK <= h0 <= STRONG and 0 <= t <= 1,
            "Unsupported exact search")
    s = beta(n, h0)
    rows = operator_rows(n, levels)
    top, row = max(((support(row, s, t), row) for row in rows), key=lambda pair:pair[0][0])
    value, a, b, field = top
    h, i, _, _ = row
    ref = inverse_grid(n, (h0,)*4)
    d = boundary_diagonal(n, (h0,)*4)
    r = []
    for j,v in enumerate(field):
        y,x = divmod(j,n)
        flux = sum(v-field[p*n+q] for p,q in ((y-1,x),(y+1,x),(y,x-1),(y,x+1))
                   if 0<=p<n and 0<=q<n)
        r.append(flux+d[j]*v)
    e = apply(inverse_grid(n,h),r)
    require(apply(ref,r) == field and e[i] == value == max(map(abs,e)),
            "Witness does not solve both equations")
    return {"n":n, "minor_ratio":str(t), "reference_h":str(h0), "reference_beta":str(s),
            "ratio":str(value), "line":[str(a),str(b)], "target":i,
            "h":list(map(str,h)), "field":list(map(str,field)),
            "residual":list(map(str,r)), "error":list(map(str,e)), "rows":len(rows)}


def master(n, cuts):
    """Minimize the maximum of the current affine witnesses."""
    low, high = beta(n,WEAK), beta(n,STRONG)
    points = {low, high}
    for i,(a,b) in enumerate(cuts):
        for c,d in cuts[:i]:
            if b != d:
                z = (c-a)/(b-d)
                if low <= z <= high:
                    points.add(z)
    return min((max(a+s*b for a,b in cuts), s) for s in points)


@lru_cache(maxsize=1)
def small_hull():
    """Old Bernstein matrices represent A^-1 Aw. Multiply by Aw^-1 A_ref."""
    table = controls(2)
    check_off_grid(2, table)
    count = check_identity(2,table)
    weak = inverse_grid(2,(WEAK,)*4)
    rows = []
    for k,values in table.items():
        det = values[0]
        require(det > 0, "Nonpositive Bernstein weight")
        for i in range(4):
            row = [F(v,det) for v in values[1+4*i:5+4*i]]
            delta = apply(weak,row)
            b = [2*v for v in delta]
            a = [x-beta(2,WEAK)*z for x,z in zip(row,b)]
            rows.append((k,i,a,b))
    return rows,count


def continuous_two(s, t):
    rows,count = small_hull()
    bound, key = max(((support(row,s,t)[0],row[0]) for row in rows), key=lambda x:x[0])
    return bound, {"coefficients_verified":count,"control_matrices":len(rows)//4,
                   "max_index":list(key),"hull_upper":str(bound)}


def exchange(n, t=F(1), start=WEAK):
    require(type(n) is int and n in (2,3,4) and 0<=t<=1 and WEAK<=start<=STRONG, "Bad task")
    cuts, records = [], []
    h0=start
    for step in range(18):
        receipt=oracle(n,h0,t)
        a,b=map(F,receipt["line"])
        cuts.append((a,b))
        lower, next_s=master(n,cuts)
        records.append({"query":receipt,"lower":str(lower),"next_reference":str(invert_beta(n,next_s))})
        if F(receipt["ratio"]) == lower:
            break
        h0=invert_beta(n,next_s)
    else:
        raise ArithmeticError("Exchange budget exhausted")
    return records


def optimize(n, t=F(1), start=WEAK):
    records = exchange(n, t, start)
    h0 = F(records[-1]["query"]["reference_h"])
    lower = F(records[-1]["lower"])
    if n==2:
        bound, audit = continuous_two(beta(n,h0), t)
    else:
        bound = formula(n,h0,t)
        audit = {"analytic_reference":str(balanced_h(t)), "box_upper":str(bound)}
        require(h0==balanced_h(t), "Analytic optimum mismatch")
    return {"n":n,"minor_ratio":str(t),"reference_h":str(h0),"lower":str(lower),
            "upper":str(bound),"proved":lower==bound,"certificate":audit,"rounds":records}
