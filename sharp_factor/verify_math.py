"""Independent exact checks for the proof and both archived rounds; standard library only."""
from __future__ import annotations

from fractions import Fraction as F
import itertools
import json
from pathlib import Path
import random

from factor_tool import BASE, WEAK, STRONG, make_manager
from integration.residual_tool import register_residual_tool, TOOL_NAME
from resources import CORE


def require(condition, message):
    if not condition:
        raise ArithmeticError(message)


def assemble(n, h):
    """Build the stencil from fluxes without reusing the tool's inverse routine."""
    if n < 1 or len(h)!=4 or not all(WEAK<=t<=STRONG for t in h):
        raise ValueError("Outside the physical parameter interval")
    A = [[F(0)]*(n*n) for _ in range(n*n)]
    for row in range(n):
        for col in range(n):
            i = row*n+col
            for j in ([i+1] if col+1<n else [])+([i+n] if row+1<n else []):
                A[i][i] += 1
                A[j][j] += 1
                A[i][j] -= 1
                A[j][i] -= 1
            for touches, value in zip((col==0,col==n-1,row==0,row==n-1),h):
                if touches:
                    A[i][i] += 1/(n/value+F(1,2))
    return A


def matvec(A,x):
    return [sum(a*b for a,b in zip(row,x)) for row in A]


def solve(A,b):
    """Forward elimination and back substitution over rational numbers."""
    m=len(b)
    rows=[list(row)+[rhs] for row,rhs in zip(A,b)]
    for k in range(m):
        pivot = rows[k][k]
        require(pivot>0,"Expected positive pivot")
        for i in range(k+1,m):
            if not rows[i][k]:
                continue
            factor=rows[i][k]/pivot
            for j in range(k,m+1):
                rows[i][j] -= factor*rows[k][j]
    x=[F(0)]*m
    for i in range(m-1,-1,-1):
        x[i]=(rows[i][-1]-sum(rows[i][k]*x[k] for k in range(i+1,m)))/rows[i][i]
    require(matvec(A,x)==list(b),"Nonzero equation defect")
    return x


def norm(x):
    return max(map(abs,x))


def exact_proof_data():
    L,H=WEAK,STRONG
    weak=assemble(2,[L]*4)
    C2=F(5483,3131)
    x=[1,-1,-1,-1]
    rhs=matvec(weak,x)
    y=solve(assemble(2,[L,H,L,H]),rhs)
    require(y==[C2,F(-555,3131),F(-555,3131),F(-2829,21917)],"Bad 2x2 extremizer")
    neighbor_ratio=2+2*F(10,9)
    require(y[0]+neighbor_ratio*y[1]>0 and y[3]<0,"Corner comparison failed")
    stripe=[-1,-1,1,1]
    e=solve(assemble(2,[L,L,L,H]),stripe)
    v=solve(weak,stripe)
    require(norm(v)==F(21,46) and e==[F(-399,538)]*2+[F(63,538)]*2,"Case 90 mismatch")
    require(-e[0]-neighbor_ratio*e[2]>0,"Shared-side comparison failed")
    # A separate direction demonstrates why checking only 16 corners cannot prove a
    # statement about the maximum for an arbitrary fixed signed residual.
    signed=[-6,0,-1,6]
    corners=max(norm(solve(assemble(2,h),signed)) for h in itertools.product([L,H],repeat=4))
    noncorner=norm(solve(assemble(2,[L,F(1),L,L]),signed))
    require(corners==F(32319,8096) and noncorner==F(38686977,9625120)>corners,
            "Interior-face counterexample failed")
    ratios={}
    for n in range(1,8):
        if n==2:
            ratios[str(n)]=str(C2)
            continue
        m=n*n
        target=0 if n==1 else n+1
        x=[1 if i==target else -1 for i in range(m)]
        h=[L]*4 if n==1 else [H]*4
        y=solve(assemble(n,h),matvec(assemble(n,[L]*4),x))
        exact=F(1) if n==1 else F(98*n+5,50*n+5)
        require(y[target]==norm(y)==exact,f"Sharpness mismatch at n={n}")
        ratios[str(n)]=str(exact)
    return {"corner_rhs":list(map(str,rhs)),"corner_solution":list(map(str,solve(assemble(2,[L,H,L,H]),rhs))),
            "neighbor_factor":str(neighbor_ratio),"stripe_actual":str(norm(e)),"stripe_weak":str(norm(v)),
            "stripe_factor_bound":str(C2*norm(v)),"corner_only_max":str(corners),
            "noncorner_value":str(noncorner),"attained_factors":ratios}


def recover_early_run():
    path=CORE/"residual_study/agent_extension/live_trace.json"
    trace=json.loads(path.read_text(encoding="utf8"))
    registry=make_manager(BASE/"results"/"offline_home")
    register_residual_tool(registry)
    counts=[]
    for step in trace["steps"]:
        answer=registry.dispatch(TOOL_NAME,step["arguments"],{"mode":"research"})
        require(answer==step["result"],"Different old checker receipt")
        counts.append(answer["checked_cases"])
    require(counts==[90,1296],"Wrong archived history")
    return counts


def extra_checks():
    """Test all exact ternary loads on 2x2, then non-endpoint rational data on three grids."""
    L,H=WEAK,STRONG
    rng=random.Random(20261213)
    checked=0
    for n in (2,3,4):
        weak=assemble(n,[L]*4)
        constant=F(5483,3131) if n==2 else F(98*n+5,50*n+5)
        levels=list(itertools.product([L,F(1),H],repeat=4)) if n==2 else []
        levels.extend([tuple(F(rng.randrange(2,51),10) for _ in range(4)) for _ in range(24)])
        for h in levels:
            actual=assemble(n,h)
            d=matvec(actual,[F(1)]*(n*n))
            dw=matvec(weak,[F(1)]*(n*n))
            if n==2:
                vectors=itertools.product((-1,0,1),repeat=4)
            else:
                vectors=[[rng.randrange(-9,10) for _ in d] for _ in range(3)]
            for v in vectors:
                e=solve(actual,matvec(weak,v))
                z=[(1-dw[j]/d[j])*v[j] for j in range(n*n) if d[j]]
                enclosure=max(max(v)-min(z), max(z)-min(v))
                require(all(min(z)<=x-y<=max(z) for x,y in zip(v,e)),"Convex hull failed")
                require(norm(e)<=min(enclosure,constant*norm(v)),"Bound failed")
                if n>=3:
                    require(enclosure<=constant*norm(v),"Range ordering failed")
                checked+=1
    return checked


def verify_trace_from_scratch():
    trace=json.loads((BASE/"results/agent_trace.json").read_text(encoding="utf8"))
    total=0
    for row in trace["outcome"]["history"]:
        record=row["result"]
        n=record["grid"][0]
        levels=list(map(F,record["boundary_levels"]))
        expected=F(record["max_ratio_on_grid"])
        require(record["checked_cases"]==len(levels)**4,"Incomplete boundary sweep")
        weak=assemble(n,[WEAK]*4)
        witness=record["maximizer"]
        rhs=matvec(weak,witness["weak_solution"])
        error=solve(assemble(n,list(map(F,witness["boundaries"]))),rhs)
        require(list(map(str,rhs))==witness["residual"] and list(map(str,error))==witness["error"],
                "Witness does not solve the claimed system")
        best=F(0)
        # Symmetry of A: row i of A^{-1}A_w is the transpose of A_w A^{-1}e_i.
        for h in itertools.product(levels,repeat=4):
            A=assemble(n,h)
            for i in range(n*n):
                column=solve(A,[F(i==j) for j in range(n*n)])
                best=max(best,sum(map(abs,matvec(weak,column))))
                total+=1
        require(best==expected==norm(error),"Independent maximum differs")
    return total


if __name__=="__main__":
    report=exact_proof_data()
    report["archived_old_counts"]=recover_early_run()
    report["exact_range_tests"]=extra_checks()
    report["independent_row_evaluations"]=verify_trace_from_scratch()
    print(json.dumps(report,ensure_ascii=False,indent=2))
