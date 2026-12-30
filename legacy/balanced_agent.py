"""Exact certificates for the amplification of residuals with zero sum.

For n=2,...,5 a tensor Bernstein enclosure over the four *continuous*
Robin conductances coincides with an attained corner lower bound.
Only the standard library and the vendored Moonshine runtime are used.
"""
from __future__ import annotations

import argparse
from fractions import Fraction as F
from functools import lru_cache
import hashlib
from itertools import product
import json
from math import comb, lcm, prod
from pathlib import Path
import re

from factor_tool import BASE, STRONG, WEAK, beta, make_manager
from integration.bound_agent import run_agent
from verify_math import assemble, matvec, norm, require, solve

NAME = "check_balanced_factor"
GOAL = "总残差为零时，寻找各网格上误差的最坏放大倍数，检查一条强边是否总能达到该倍数。"
DOMAINS = ("all_strong", "vertices", "continuous")
PATTERN = r"^[1-9][0-9]{0,120}(/[1-9][0-9]{0,120})?$"
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["n", "domain", "scale"],
    "properties": {
        "n": {"type": "integer", "minimum": 2, "maximum": 5},
        "domain": {"type": "string", "enum": list(DOMAINS)},
        "scale": {"type": "string", "pattern": PATTERN},
    },
}


def quotient(x, d):
    q, remainder = divmod(x, d)
    require(remainder == 0, "Expected an exact division")
    return q


@lru_cache(maxsize=4)
def stencil(n):
    """A(k)=L*Aw + diag(step * incident(k)) for integer k in [0,n]^4."""
    jump = (beta(n, STRONG)-beta(n, WEAK))/n
    scale = lcm(jump.denominator, beta(n, WEAK).denominator)
    aw = [[int(t * scale) for t in row] for row in assemble(n, [WEAK]*4)]
    sides = [(i % n == 0, i % n == n-1, i < n, i >= n*n-n) for i in range(n*n)]
    boundary = [j for j, faces in enumerate(sides) if any(faces)]
    return aw, sides, boundary, int(jump * scale)


def node(n, k):
    """Return [D, vec(N[:,boundary])] with D=det(L*A), N=D*A^-1*Aw.

    Fraction-free elimination with simultaneous right hand sides. Columns
    indexed by interior cells are exactly the corresponding columns of D*I.
    """
    aw, sides, boundary, step = stencil(n)
    size = n*n
    width = len(boundary)
    matrix = [row + [row[j] for j in boundary] for row in aw]
    for i, faces in enumerate(sides):
        matrix[i][i] += step * sum(x for x, on in zip(k, faces) if on)
    prev = 1
    for j in range(size-1):
        p = matrix[j][j]
        require(p > 0, "Expected SPD leading minors")
        piv = matrix[j][j+1:]
        for i in range(j+1, size):
            m = matrix[i]
            c = m[j]
            m[j+1:] = [quotient(p*x-c*y, prev) for x, y in zip(m[j+1:], piv)]
        prev = p
    det = matrix[-1][size-1]
    require(det > 0, "Nonpositive determinant")
    result = [None]*size
    for i in reversed(range(size)):
        rhs = [det*x for x in matrix[i][size:]]
        for j in range(i+1, size):
            c = matrix[i][j]
            if c:
                rhs = [x-c*y for x,y in zip(rhs, result[j])]
        require(len(rhs) == width, "Truncated RHS")
        result[i] = [quotient(x, matrix[i][i]) for x in rhs]
    return [det] + [x for row in result for x in row]


def inverse_collocation(n):
    """Integer multiple of E^-1, E[k,j] = Bernstein_j^n(k/n)."""
    m = n+1
    e = [[F(comb(n,j) * k**j * (n-k)**(n-j), n**n) for j in range(m)] for k in range(m)]
    rows = [row + [F(i == k) for i in range(m)] for k, row in enumerate(e)]
    for j in range(m):
        pivot = rows[j][j]
        require(pivot != 0, "Singular interpolation")
        rows[j] = [x/pivot for x in rows[j]]
        for i in range(m):
            if i != j:
                c = rows[i][j]
                rows[i] = [a-c*b for a,b in zip(rows[i], rows[j])]
    q = lcm(*(x.denominator for row in rows for x in row[m:]))
    u = [[int(x*q) for x in row[m:]] for row in rows]
    for i in range(m):
        for j in range(m):
            require(sum(e[i][k]*u[k][j] for k in range(m)) == q*(i == j), "Bad inverse")
    return q, u


def controls(n):
    """Apply the inverse collocation matrix separately on each of four axes."""
    r = range(n+1)
    table = {k: node(n,k) for k in product(r, repeat=4)}
    q, u = inverse_collocation(n)
    for axis in range(4):
        for stem in product(r, repeat=3):
            keys = [stem[:axis]+(j,)+stem[axis:] for j in r]
            old = [table[key] for key in keys]
            for key, weights in zip(keys,u):
                z = [0]*len(old[0])
                for c, row in zip(weights,old):
                    if c:
                        z = [x+c*y for x,y in zip(z,row)]
                table[key] = z
    # Interpolation at two corners preserves the exact common scaling.
    for k in ((0,)*4, (n,0,0,n)):
        require(table[k] == [q**4*x for x in node(n,k)], "Endpoint check failed")
    return table


def check_off_grid(n, table):
    """Reconstruct an off-grid rational operator and verify A*N = D*Aw."""
    x = (F(1,2), F(1,4), F(3,4), F(1,3))
    h = []
    for t in x:
        conductance = beta(n,WEAK) + t*(beta(n,STRONG)-beta(n,WEAK))
        h.append(2*n*conductance/(2-conductance))
    weights = [[comb(n,j)*t.numerator**j*(t.denominator-t.numerator)**(n-j)
                for j in range(n+1)] for t in x]
    z = [0]*len(table[(0,)*4])
    for k, vec in table.items():
        w = prod(row[j] for row,j in zip(weights,k))
        z = [a+w*b for a,b in zip(z,vec)]
    _, _, boundary, _ = stencil(n)
    m = len(boundary)
    a, aw = assemble(n,h), assemble(n,[WEAK]*4)
    for j, cell in enumerate(boundary):
        require(matvec(a, z[1+j::m]) == [z[0]*row[cell] for row in aw], "Off-grid identity failed")



def check_identity(n, table):
    """Prove A(x)N(x) = D(x)Aw coefficient by coefficient.

    On a row touching side s, multiplication by x_s raises the degree in
    that variable by one. Elevate the other terms to the same degree.
    Interior columns are D times columns of I and hold identically.
    """
    aw, sides, boundary, step = stencil(n)
    m = len(boundary)
    tested = 0
    for i, faces in enumerate(sides):
        touched = [s for s,flag in enumerate(faces) if flag]
        nonzero = [(j,a) for j,a in enumerate(aw[i]) if a]
        base = {}
        for k, vec in table.items():
            z = [-vec[0]*aw[i][j] for j in boundary]
            for j,c in nonzero:
                x = 1+j*m
                z = [a+c*b for a,b in zip(z,vec[x:x+m])]
            base[k] = z
        sizes = [range(n+1+int(flag)) for flag in faces]
        for kk in product(*sizes):
            test = [0]*m
            for bits in product((0,1),repeat=len(touched)):
                k, weight = list(kk), 1
                for s,b in zip(touched,bits):
                    k[s] -= b
                    weight *= kk[s] if b else n+1-kk[s]
                if weight:
                    key, offset = tuple(k), 1+i*m
                    linear = n*step*sum(bits)
                    values = table[key][offset:offset+m]
                    test = [t+weight*(a+linear*b) for t,a,b in zip(test,base[key],values)]
            require(not any(test), "Nonzero Bernstein coefficient in the matrix equation")
            tested += m
    return tested


def best_row(n, vector):
    """Weighted median solves min_l ||row - l * face_count||_1 exactly.

    Work in units 1/(2D) since the boundary face counts are 1 and 2.
    """
    _, sides, boundary, _ = stencil(n)
    d = vector[0]
    require(d > 0, "A nonpositive denominator coefficient invalidates the hull")
    faces = [sum(sides[j]) for j in boundary]
    width = len(faces)
    require(sum(faces) == 4*n, "Missing face")
    winner = -1
    for i in range(n*n):
        offset = 1+i*width
        row = vector[offset:offset+width]
        expanded = []
        for c, m in zip(row, faces):
            expanded.extend([c,c] if m==2 else [2*c])
        mid = sorted(expanded)[2*n-1]
        score = sum(abs(2*c-mid*m) for c,m in zip(row,faces))
        if not any(sides[i]):
            score += 2*d
        if score > winner:
            winner, target, median = score, i, mid
    return F(winner,2*d), target, median


def realize(n, k, vector):
    """Produce an admissible, exact equality case at a physical corner."""
    require(all(s in (0,n) for s in k), "Expected a physical vertex")
    value, i, mid = best_row(n,vector)
    _, sides, boundary, _ = stencil(n)
    v, tied = [F(0)]*(n*n), []
    if i not in boundary:
        v[i] = F(1)
    offset = 1+i*len(boundary)
    for j,c in zip(boundary, vector[offset:offset+len(boundary)]):
        diff = 2*c - mid*sum(sides[j])
        if diff == 0:
            tied.append(j)
        else:
            v[j] = F(1 if diff > 0 else -1)
    if tied:
        remaining = -sum(sum(s)*x for s,x in zip(sides,v))
        for j in tied:
            v[j] = remaining / sum(sum(sides[a]) for a in tied)
    h = [STRONG if side else WEAK for side in k]
    r = matvec(assemble(n,[WEAK]*4),v)
    err = solve(assemble(n,h),r)
    require(sum(r)==0 and norm(v)==1 and norm(err)==err[i]==value, "Bad witness")
    return {"boundaries": list(map(str,h)), "target_zero_based":i,
            "weak_solution": list(map(str,v)), "residual": list(map(str,r)),
            "error": list(map(str,err)), "true_error_inf": str(value)}


@lru_cache(maxsize=12)
def certify(n, domain):
    if domain == "continuous":
        table = controls(n)
        check_off_grid(n, table)
    else:
        keys = [(n,)*4] if domain == "all_strong" else product((0,n),repeat=4)
        table = {k:node(n,k) for k in keys}
    scores = {k:best_row(n,vec)[0] for k,vec in table.items()}
    lower = max(v for k,v in scores.items() if all(i in (0,n) for i in k))
    ceiling = max(scores.values())
    # A nonvertex control need not be an attainable matrix. Fail closed if
    # there is a gap between the enclosure and the physical witness.
    require(lower == ceiling, "Unresolved gap: refine the Bernstein enclosure")
    maximizers = [k for k,x in scores.items() if x == lower and all(i in (0,n) for i in k)]
    key = maximizers[0]
    witness = realize(n, key, table[key])
    digest = hashlib.sha256()
    for k in sorted(table):
        digest.update((str(k)+" "+str(table[k])+"\n").encode("ascii"))
    certificate = {
        "checked_cases":len(table), "total_cases":(n+1)**4 if domain=="continuous" else
        (1 if domain=="all_strong" else 16),
        "operator_rows":len(table)*n*n, "positive_denominators":sum(v[0]>0 for v in table.values()),
        "table_sha256":digest.hexdigest(), "attained_lower":str(lower), "certified_upper":str(ceiling),
        "maximizing_vertices":[[int(i==n) for i in k] for k in maximizers],
        "off_grid_check":domain=="continuous",
        "all_strong_value":str(scores[(n,)*4]),
    }
    if domain == "continuous":
        certificate["verified_scalar_identities"] = check_identity(n, table)
        interior = max(v for k,v in scores.items() if any(0<i<n for i in k))
        require(interior < ceiling, "Cannot rule out a nonvertex maximizer")
        certificate["max_nonvertex_control"] = str(interior)
    if domain != "all_strong":
        certificate["one_strong_value"] = str(scores[(n,0,0,0)])
        certificate["adjacent_value"] = str(scores[(n,0,n,0)])
    return certificate, witness


def evaluate(runtime, *, n, domain, scale):
    if (type(n) is not int or n not in range(2,6) or domain not in DOMAINS or
            not isinstance(scale, str) or not re.fullmatch(PATTERN, scale) or F(scale)>10):
        raise ValueError("Expected n=2,...,5, a known domain and a positive rational scale <= 10")
    cert, opt = certify(n, domain)
    ratio = F(cert["attained_lower"])
    fails = ratio > F(scale)
    return {**cert, "candidate":"zero_sum_factor", "grid":[n,n], "partition":"all_cells",
            "residual_values":"real vectors with sum(r)=0", "scale":str(F(scale)),
            "arithmetic":"integers and fractions.Fraction", "boundary_levels":[domain],
            "boundary_order":["left","right","bottom","top"],
            "unit":"Bernstein controls" if domain=="continuous" else "boundary tuples",
            "status":"counterexample" if fails else "no_counterexample_in_domain",
            "maximizer":opt, "witness":{**opt, "candidate_bound":str(F(scale)),
                                        "violation_margin":str(ratio-F(scale))} if fails else None}


def policy(goal, history):
    """Probe increasingly general domains. Stop when the one-side pattern breaks."""
    def propose(n, domain, scale, reason):
        return {"action":"check", "arguments":{"n":n, "domain":domain, "scale":str(scale)},
                "reason":reason}

    if not history:
        return propose(3,"all_strong",1,"从九格四边最强开始。总残差为零时，误差还会放大吗？")
    last = history[-1]
    rec = last["result"]
    tested = last["arguments"]["domain"]
    if tested == "all_strong":
        return propose(3,"vertices",rec["attained_lower"],
                       "把四边最强的精确值作为候选上界，检查其余强弱组合。")
    if tested == "vertices":
        return propose(3,"continuous",rec["attained_lower"],
                       "用端点最大值作猜想，检验四个换热系数连续变化时上界是否成立。")
    if rec["status"] == "counterexample" or rec["one_strong_value"] != rec["attained_lower"]:
        return {"action":"finish","reason":"一条强边的取值低于已验证的最大值。保留更坏的边界组合和等号向量。"}
    remaining = [n for n in (2,4,5) if n not in {x["arguments"]["n"] for x in history}]
    if not remaining:
        return {"action":"finish","reason":"指定网格全部检验完毕。"}
    n = remaining[0]
    # Construct the next test value at exactly one prescribed boundary.
    single = best_row(n, node(n,(n,0,0,0)))[0]
    return propose(n,"continuous",single,
                   f"上一网格一条强边达到上界。用 {n}×{n} 下单强边的精确值检验同一规律。")


def research():
    manager = make_manager(BASE/"results"/"offline_home")
    from moonshine.tools.registry import ToolDefinition
    manager.registry.register(ToolDefinition(
        name=NAME, description="Exact operator norm for zero-sum residuals; "
        "test strong edges, binary vertices or certify continuous coefficients.",
        parameters=SCHEMA, handler=evaluate, handler_name="balanced_agent.evaluate",
        source="project", source_path=str(Path(__file__).resolve()),
        body="Use weighted medians for rows and Bernstein enclosures for continuous boundary values.",
    ))

    def check(args):
        receipt = manager.dispatch(NAME, args, {"mode":"research"})
        require(receipt.get("candidate") == "zero_sum_factor", "Moonshine dispatch failed")
        return receipt

    run = run_agent(policy, check, goal=GOAL, max_rounds=6)
    require(run["status"]=="counterexample_found" and len(run["history"])==6,
            "Unexpected termination: "+run["reason"])
    certs = [x["result"] for x in run["history"] if x["arguments"]["domain"]=="continuous"]
    require(sorted(r["grid"][0] for r in certs)==[2,3,4,5] and
            sum(r["operator_rows"] for r in certs)==45028, "Incomplete coverage")
    require(sum(r["verified_scalar_identities"] for r in certs)==762416, "Incomplete identity check")
    return {"policy":"deterministic; no language model or network call",
            "dispatcher":"moonshine.tools.manager.ToolManager.dispatch", "tool":NAME, **run}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="create a new JSON trace instead of comparing")
    dest = parser.parse_args().output
    trace = research()
    for turn in trace["history"]:
        r = turn["result"]
        print(turn["round"],r["grid"][0],r["boundary_levels"][0],r["status"],
              r["certified_upper"],r["maximizer"]["boundaries"])
    if dest is not None:
        with dest.open("x",encoding="utf8",newline="\n") as out:
            json.dump(trace,out,indent=2,ensure_ascii=False)
            out.write("\n")
    else:
        require(trace == json.loads((BASE/"results/balanced_trace.json").read_text("utf8")),
                "Reconstructed trace differs from archive")
        print("Verified six Moonshine calls and all 45,028 exact Bernstein row bounds.")


if __name__ == "__main__":
    main()
