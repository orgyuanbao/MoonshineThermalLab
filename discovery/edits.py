"""Exact real-domain theorem, used only AFTER the search. All arithmetic is rational."""
from __future__ import annotations
from dataclasses import dataclass
from fractions import Fraction as F
from math import floor, ceil
from operator import index
from verify_proof import verify, Q


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def exact(value):
    if type(value) not in (F, int):
        raise ValueError("use integer or Fraction")
    return F(index(value.numerator),index(value.denominator))


def signed_intervals(data):
    """Independently check the grid, reconstruct T bounds, then subtract exact binary P."""
    verify(data)
    n = data["n"]
    for i,p in enumerate(data["prediction"]):
        x,y=i%n,i//n
        phi = x*(n-1-x)+y*(n-1-y)
        lower=max(r["candidate"][i]-phi*r["curvatures"][0]+r["shifts"][0]
                  for r in data["witnesses"])
        upper=min(r["candidate"][i]+phi*r["curvatures"][1]+r["shifts"][1]
                  for r in data["witnesses"])
        require(lower<=upper,"empty intersection")
        yield F(lower,Q)-F.from_float(p), F(upper,Q)-F.from_float(p)


@dataclass(frozen=True)
class Cell:
    l: F
    u: F
    cost: int
    before_lo: F
    before_hi: F
    best_lo: F
    best_hi: F
    shift: F


def analyze(l, u, price, q):
    l,u,q=exact(l),exact(u),exact(q)
    require(l<=u and type(price) is int and price>0 and q>=0,"invalid interval, price or step")
    mid, width=(l+u)/2, (u-l)/2
    # Ties go toward the even multiple. Zero is always an allowed shift.
    shift=q*round(mid/q) if q else mid
    gap=abs(mid-shift)
    return Cell(l,u,price,max(F(0),l,-u),max(-l,u),max(F(0),gap-width),width+gap,shift)


def cutoff(rows, score, budget):
    remain=budget
    for i in sorted(range(len(rows)),key=lambda j:-score(rows[j])):
        if rows[i].cost>remain:
            return score(rows[i])
        remain-=rows[i].cost
    return F(0)


def analyze_box(intervals, prices, q, budget, tau):
    q,tau=exact(q),exact(tau)
    require(type(budget) is int and budget>=0 and tau>=0 and q>=0,"invalid budget or tolerance")
    rows=[analyze(l,u,c,q) for (l,u),c in zip(intervals,prices,strict=True)]
    require(rows,"no cells")
    optimistic=max(max(r.best_lo for r in rows),cutoff(rows,lambda r:r.before_lo,budget))
    robust=max(max(r.best_hi for r in rows),cutoff(rows,lambda r:r.before_hi,budget))
    certain=[i for i,r in enumerate(rows) if r.before_lo>tau]
    suspect=[i for i,r in enumerate(rows) if r.before_hi>tau]
    compulsory=sum(rows[i].cost for i in certain)
    safe_cost=sum(rows[i].cost for i in suspect)
    impossible=[i for i,r in enumerate(rows) if r.best_lo>tau]
    state="unresolved"
    reason="tighten_box"
    edits=[]
    if optimistic>tau:
        state="impossible"
        reason="step_gap" if impossible else "insufficient_budget"
    elif robust<=tau:
        state="certified"
        reason="minimum_cost_proved" if compulsory==safe_cost else "robust_only"
        edits=[[i,str(rows[i].shift)] for i in suspect]
    moves={i:F(z) for i,z in edits}
    achieved=max(max(r.u-moves.get(i,0),moves.get(i,0)-r.l) for i,r in enumerate(rows)) if state=="certified" else None
    obj={"achieved_upper":str(achieved) if achieved is not None else None, "step":str(q),"tolerance":str(tau),"budget":budget,"state":state,"reason":reason,
         "optimistic":str(optimistic),"robust":str(robust),"required_cost_lower":compulsory,
         "cost_of_suspects":safe_cost,"count_forced":len(certain),"count_suspect":len(suspect),
         "step_blocked":impossible,"shifts":edits}
    check_plan([(r.l,r.u) for r in rows], [r.cost for r in rows], obj)
    return obj


def intersects_grid(a,b,q,strict=False):
    if a>b or (strict and a==b):
        return False
    if not q:
        return True
    if strict:
        return floor(a/q)+1 <= ceil(b/q)-1
    return ceil(a/q)<=floor(b/q)


def check_plan(intervals,prices,out):
    """Independent proof by feasibility at R and infeasibility strictly below R.

    No midpoint, sorting or formula is used by this checker.
    """
    require(all(type(out[k]) is str for k in ("step","tolerance","optimistic","robust")) and
            (out["achieved_upper"] is None or type(out["achieved_upper"]) is str),
            "Certificate rational fields must be strings")
    q,tau,B=F(out["step"]),F(out["tolerance"]),out["budget"]
    require(type(B) is int and B>=0 and q>=0 and tau>=0,"invalid certificate settings")
    data=[(exact(l),exact(u),w) for (l,u),w in zip(intervals,prices,strict=True)]
    require(all(type(out[key]) is int for key in
                ("required_cost_lower","cost_of_suspects","count_forced","count_suspect")) and
            all(type(i) is int for i in out["step_blocked"]) and
            all(type(i) is int and type(z) is str for i,z in out["shifts"]),"Non-integer index or count")
    require(data and all(l<=u and type(w) is int and w>=1 for l,u,w in data),"invalid data")

    def valid(r, robust, strict):
        if r<0 or (strict and not r):
            return False
        paid=0
        for l,u,w in data:
            # Intersection for one uniform action, union for a favorable truth.
            a,b=(u-r,l+r) if robust else (l-r,u+r)
            no_change = (a<0<b) if strict else (a<=0<=b)
            if no_change:
                continue
            if not intersects_grid(a,b,q,strict):
                return False
            paid+=w
            if paid>B:
                return False
        return True

    lo,hi=F(out["optimistic"]),F(out["robust"])
    require(0<=lo<=hi,"crossed optimal radii")
    for val, robust in ((lo,False),(hi,True)):
        require(valid(val,robust,False) and not valid(val,robust,True),"invalid extremal radius")
    forced={i for i,(l,u,w) in enumerate(data) if l>tau or u < -tau}
    suspect={i for i,(l,u,w) in enumerate(data) if u>tau or l < -tau}
    blocked=[i for i,(l,u,w) in enumerate(data) if not intersects_grid(l-tau,u+tau,q)]
    require(out["count_forced"]==len(forced) and out["count_suspect"]==len(suspect)
            and out["step_blocked"]==blocked,"incorrect positions")
    low_cost=sum(data[i][2] for i in forced)
    up_cost=sum(data[i][2] for i in suspect)
    require(low_cost==out["required_cost_lower"] and up_cost==out["cost_of_suspects"],"incorrect cost")
    if hi>tau:
        require(out["achieved_upper"] is None,"No plan is certified")
    if hi<=tau:
        require(out["state"]=="certified" and up_cost<=B,"wrong conclusion")
        require(out["reason"]==("minimum_cost_proved" if forced==suspect else "robust_only"),"minimality")
        actions={i:F(s) for i,s in out["shifts"]}
        require(set(actions)==suspect and len(actions)==len(out["shifts"]),"wrong support")
        actual=max(max(u-actions.get(i,0),actions.get(i,0)-l) for i,(l,u,_) in enumerate(data))
        require(hi<=F(out["achieved_upper"])==actual<=tau,"Wrong plan-specific upper bound")
        for i,s in actions.items():
            l,u,_=data[i]
            require(s!=0 and (not q or (s/q).denominator==1) and u-tau<=s<=l+tau,
                    "illegal or unsafe shift")
    elif lo>tau:
        require(out["state"]=="impossible" and not out["shifts"] and
                out["reason"]==("step_gap" if blocked else "insufficient_budget"),"wrong failure")
    else:
        require(out["state"]=="unresolved" and out["reason"]=="tighten_box" and
                not out["shifts"],"unsupported claim")
    return True


def reviewed_expression(world):
    # Link the fitted expression to a proved implementation. Never fed back to the learner.
    proved = {"free":"max(peak(W),rest(D,unit))","priced":"max(peak(W),rest(D,price))",
              "step":"max(peak((W+G)),rest(D,unit))","both":"max(peak((W+G)),rest(D,price))"}
    return proved[world]


def check_application(world, result):
    require((result["status"] in ("identified","pool_agreement") or
             (result["status"]=="unique_class" and result["classes"]==1)) and
            result["selected"]==reviewed_expression(world),"The candidate has no matching reviewed proof")
    return True
