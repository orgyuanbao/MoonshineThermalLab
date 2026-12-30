"""Standard-library-only checker. Run with python -I -S verify_questions.py FILE.

This independent implementation imports no project modules. It evaluates the
published grammar using elementary scalar operations and enumerates the actual
offset vectors on the micro-domain. It does not need to trust the optimizer.
"""
from collections import Counter
from fractions import Fraction
from functools import lru_cache
from itertools import combinations, combinations_with_replacement, product
import hashlib
import json
from pathlib import Path
import sys


def expect(ok, reason):
    if not ok:
        raise ValueError(reason)


def canonical(data):
    return json.dumps(data,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(",",":"))


def fingerprint(data):
    return hashlib.sha256(canonical(data).encode("utf8")).hexdigest()


WORLDS=("free","priced","step","both")
ATOM="W C D L U Q G GL GU".split()
ORDER="D C W L U G D/price price -price -D index".split()
FUN=("+","|-|","max")


def questions():
    cells=tuple((l,u,w) for l,u in combinations_with_replacement(range(-2,3),2) for w in [1,2])
    for n in [1,2]:
        for cc in product(cells,repeat=n):
            for q in range(1,4):
                for b in range(sum(p for _,_,p in cc)+1):
                    yield cc,q,b


def record(t):
    cc,q,b=t
    return {"cells":[list(c) for c in cc],"q":q,"budget":b}


def spelling(op,a,b):
    if op=="max":
        return f"max({a},{b})"
    if op=="+":
        return f"({a}+{b})"
    return f"|{a}-{b}|"


def value(op,a,b):
    return max(a,b) if op=="max" else a+b if op=="+" else abs(a-b)


def all_rules():
    peaks=[(x,(x,None,None)) for x in ATOM]
    peaks+=[(spelling(op,x,y),(x,op,y)) for x,y in combinations(ATOM,2) for op in FUN]
    tails=[(f"rest({order},{pay})",(order,pay)) for order in ORDER for pay in ("unit","price")]
    rules={}
    for label,term in peaks:
        peak=f"peak({label})"
        rules[peak]=(term,None,None)
        for tail,policy in tails:
            for op in FUN:
                rules[spelling(op,peak,tail)]=(term,op,policy)
    for tail,policy in tails:
        rules[tail]=(None,None,policy)
    expect(len(rules)==7861,"Wrong grammar size")
    return rules


@lru_cache(None)
def atoms(l,u,w,q):
    def gap(v):
        k=v//(2*q)
        return min(abs(v-2*q*j) for j in (k,k+1))
    return dict(W=u-l,C=abs(u+l),D=2*max(abs(u),abs(l)),L=abs(2*l),U=abs(2*u),
                Q=q,G=gap(l+u),GL=gap(2*l),GU=gap(2*u),price=w,
                **{"D/price":Fraction(2*max(abs(l),abs(u)),w),"-price":-w,
                   "-D":-2*max(abs(l),abs(u))})


def predictions(t,rules):
    cc,q,b=t
    rows=[atoms(*c,q) for c in cc]
    peak={}
    tail={}
    ans={}
    for label,(item,op,ordering) in rules.items():
        if item and item not in peak:
            x,f,y=item
            peak[item]=max(value(f,a[x],a[y]) if f else a[x] for a in rows)
        if ordering and ordering not in tail:
            key,payment=ordering
            order=list(range(len(rows)))
            if key!="index":
                order.sort(key=lambda i:(-rows[i][key],i))
            spent=0
            remaining=[]
            for i in order:
                spent+=rows[i]["price"] if payment=="price" else 1
                if spent>b:
                    remaining.append(rows[i]["D"])
            tail[ordering]=max(remaining,default=0)
        ans[label]=(value(op,peak[item],tail[ordering]) if op else peak[item] if item else tail[ordering])
    return ans


@lru_cache(None)
def options(l,u,price,step):
    # Doubled offsets. Outside twice the largest absolute endpoint,
    # zero is at least as good. The range scales with the experiment.
    radius=4*max(abs(l),abs(u))
    return [(price if k else 0,max(abs(2*l-k),abs(2*u-k)))
            for k in range(-radius,radius+1) if not k % step]


def truth(t,world):
    cc,q,b=t
    inc=2*q if world in ("step","both") else 1
    menus=[options(l,u,w if world in ("priced","both") else 1,inc) for l,u,w in cc]
    if len(cc)==1:
        return min(v for cost,v in menus[0] if cost<=b)
    if len(cc)==2:
        return min(max(e1,e2) for c1,e1 in menus[0] for c2,e2 in menus[1] if c1+c2<=b)
    return min(max(x[1] for x in row) for row in product(*menus) if sum(x[0] for x in row)<=b)


def correct_forms(world):
    # Mathematical equivalence follows from D=W+C, not a numerical tolerance.
    pay="price" if world in ("priced","both") else "unit"
    potentials=["(W+G)"] if world in ("step","both") else ["W","|C-D|"]
    return {f"max(peak({x}),rest(D,{pay}))" for x in potentials}


def verify(data):
    expect(data["format"]=="thermal-shared-panel-1","Unknown certificate")
    expect(fingerprint({k:v for k,v in data.items() if k!="digest"})==data["digest"],"Modified receipt")
    domain=list(questions())
    lookup={canonical(record(t)):t for t in domain}
    expect(len(lookup)==data["domain_size"]==11025 and data["offline_evaluations"]==44100,"Domain size")
    expect(data["distinct_refutation_sets"]==23107 and data["inclusion_minimal_sets"]==1718,
           "Design metadata changed")
    rules=all_rules()
    part=data["partition"]
    witnesses=part["witnesses"]
    expect(1<=len(witnesses)<=200 and all(len(s["cells"])==2 for s in witnesses),"Witness count")
    columns=[list(predictions(lookup[canonical(r)],rules).values()) for r in witnesses]
    counts=Counter(zip(*columns,strict=True))
    multiplicity={str(k):v for k,v in Counter(counts.values()).items()}
    expect(len(counts)==part["classes"]==6432 and part["expressions"]==7861 and
           multiplicity==part["multiplicity"],"Insufficient separating inputs")
    chosen=data["tests"]
    lower=data["disjoint"]
    expect(len(chosen)==len(lower)==data["minimum"]==7,"Upper and lower bounds do not match")
    ids=[r["id"] for r in chosen]
    expect(len(set(ids))==7 and all(type(j) is int and 0<=j<len(domain) for j in ids),"Test indexing")
    compatible={world:set(rules) for world in WORLDS}
    for r in chosen:
        t=domain[r["id"]]
        expect(canonical(record(t))==canonical(r["trial"]),"Question mismatch")
        answers={world:truth(t,world) for world in WORLDS}
        expect(canonical(r["answers2"])==canonical(answers),"Bad Cartesian answer")
        scores=predictions(t,rules)
        for world in WORLDS:
            compatible[world]={name for name in compatible[world] if scores[name]==answers[world]}
    for world in WORLDS:
        expect(compatible[world]==correct_forms(world)==set(data["survivors"][world]),
               "A wrong rule survives in "+world)
    expect(data["incorrect_pairs"]==sum(len(rules)-len(c) for c in compatible.values())==31438,
           "Wrong number of exclusions")
    # Lower bound: no allowed input is able to refute two of the seven pairs.
    subset={e["formula"]:rules[e["formula"]] for e in lower}
    misses=[set() for e in lower]
    for j,t in enumerate(domain):
        vals=predictions(t,subset)
        seen=False
        cache={}
        for k,entry in enumerate(lower):
            w=entry["world"]
            expect(w in WORLDS,"Bad witness world")
            if w not in cache:
                cache[w]=truth(t,w)
            if vals[entry["formula"]]!=cache[w]:
                expect(not seen,"Disjointness fails at "+str(j))
                seen=True
                misses[k].add(j)
    for e,hit in zip(lower,misses,strict=True):
        expect(len(hit)==e["count"]>0 and hit.intersection(ids)=={e["hit"]},
               "Unverified lower-bound witness")
    return dict(verified=True,domain=len(domain),signature_count=len(counts),excluded=data["incorrect_pairs"],
                tests=len(chosen),minimum=len(lower),disjoint_sizes=list(map(len,misses)))


def verify_tree(data):
    """Certify the actual adaptive policy, not four separately chosen panels."""
    expect(data["format"]=="thermal-adaptive-tree-1","Unknown adaptive certificate")
    expect(fingerprint({k:v for k,v in data.items() if k!="digest"})==data["digest"],"Modified receipt")
    domain=list(questions())
    rules=all_rules()
    depth=data["minimum_depth"]
    expect(type(depth) is int and depth==4 and set(data["worlds"])==set(WORLDS),"Target set or depth")
    expect(data["domain_size"]==len(domain)==11025 and data["offline_evaluations"]==44100,
           "Wrong domain or calibration count")
    candidate_sets={w:set(rules) for w in WORLDS}
    visited={w:[] for w in WORLDS}

    def walk(node, worlds, level):
        if level==depth:
            expect(node=={}, "Tree exceeds depth limit")
            for w in worlds:
                group=data["worlds"][w]
                expect(candidate_sets[w]==correct_forms(w)==set(group["survivors"]),
                       "Alternative not eliminated in "+w)
                expect(canonical(visited[w])==canonical(group["path"]), "Trajectory disagrees with tree")
            return
        expect(set(node)=={"index","next2"} and type(node["index"]) is int
               and 0<=node["index"]<len(domain),"Unexpected question")
        k=node["index"]
        t=domain[k]
        values=predictions(t,rules)
        next_worlds={}
        for w in worlds:
            answer=truth(t,w)
            next_worlds.setdefault(str(answer),[]).append(w)
            candidate_sets[w]={name for name in candidate_sets[w] if values[name]==answer}
            visited[w].append({"index":k,"trial":record(t),"observed2":answer,
                               "survivors":len(candidate_sets[w])})
        expect(set(next_worlds)==set(node["next2"]),"Missing or unreachable branch")
        for value,group in next_worlds.items():
            walk(node["next2"][value],group,level+1)

    walk(data["tree"],WORLDS,0)
    # Even an adaptive policy has a single realized path for each target.
    # Every such path must hit each one of that target's disjoint error sets.
    for w in WORLDS:
        disjoint=data["worlds"][w]["disjoint"]
        expect(len(disjoint)==depth,"Missing lower bound witnesses")
        subset={e["formula"]:rules[e["formula"]] for e in disjoint}
        expect(len(subset)==depth,"Repeated witness")
        sizes=Counter()
        for j,t in enumerate(domain):
            y=truth(t,w)
            mismatch=[code for code,value in predictions(t,subset).items() if value!=y]
            expect(len(mismatch)<=1,"Can refute multiple witnesses at "+str(j))
            sizes.update(mismatch)
        expect(all(sizes[e["formula"]]==e["count"]>0 for e in disjoint),"Incorrect witness sizes")
    return dict(verified=True,domain=len(domain),minimum_depth=depth,
                paths={w:[r["index"] for r in path] for w,path in visited.items()})


def verify_three(data):
    """Upper bound by Cartesian search. The universal lower bound is analytic.

    For one cell, both |C-L| and |C-U| are at most W by the reverse
    triangle inequality. One equals W since max(L,U)=W+C. The target
    is the maximum of three scalars. Each rival omits exactly one scalar.
    A test can expose only a unique strict maximum, ties included below.
    """
    expect(data["format"]=="thermal-three-1" and type(data["minimum"]) is int and
           data["minimum"]==len(data["tests"])==3,"Wrong problem size")
    expect(fingerprint({k:v for k,v in data.items() if k!="digest"})==data["digest"],"Modified receipt")
    # Recount the structured trial domain from scalar necessary conditions.
    intervals=list(combinations_with_replacement(range(-4,5),2))
    counts=[0,0,0]
    for n in (2,3):
        for cc in product(intervals,repeat=n):
            raw=[max(abs(l),abs(u)) for l,u in cc]
            span=max(u-l for l,u in cc)
            if n==3 and len(set(raw))==3 and raw[-1]==max(raw) and 2*min(raw)>span:
                counts[0]+=1
            if n==3 and 2*min(raw)>=span:
                continue
            # All widest intervals must strictly cross zero with like-signed
            # nonzero midpoint; otherwise neither endpoint rival is exposed.
            signs={1 if -l<u else -1 if -l>u else 0 for l,u in cc if u-l==span}
            if signs in ({1},{-1}) and all(l<0<u for l,u in cc if u-l==span):
                counts[1 if n==3 else 2]+=1
    expect(counts==[1408,29124,836] and data["design_count"]==sum(counts)
           and data["offline_evaluations"]==4*sum(counts),"Design size changed")
    expect(data["lower_target"]=="free" and data["lower_rivals"]==[
        "peak(W)","max(peak(|C-L|),rest(D,unit))","max(peak(|C-U|),rest(D,unit))"],
        "Incorrect lower-bound rivals")
    # Rank patterns of three numbers, including all possible equality cases.
    for a,b,r in product(range(3),repeat=3):
        truth_value=max(a,b,r)
        expect(sum(x!=truth_value for x in (max(a,b),max(a,r),max(b,r)))<=1,
               "Lower-bound logic")
    rules=all_rules()
    compatible={w:set(rules) for w in WORLDS}
    history={w:[] for w in WORLDS}
    hit=[]
    for row in data["tests"]:
        rec=row["trial"]
        cells=tuple(tuple(c) for c in rec["cells"])
        q,b=rec["q"],rec["budget"]
        expect(1<=len(cells)<=3 and type(q) is int and 1<=q<=4 and type(b) is int and b==2
               and all(len(c)==3 and all(type(x) is int for x in c) and
                       -4<=c[0]<=c[1]<=4 and c[2] in (1,2) for c in cells),"Illegal large trial")
        t=cells,q,b
        expect(record(t)==rec,"Unexpected input data")
        y={w:truth(t,w) for w in WORLDS}
        expect(canonical(y)==canonical(row["answers2"]),"Wrong label")
        scores=predictions(t,rules)
        caught=[k for k,r in enumerate(data["lower_rivals"]) if scores[r]!=y["free"]]
        expect(len(caught)==1,"Missing lower witness")
        hit.extend(caught)
        for w in WORLDS:
            compatible[w]={r for r in compatible[w] if scores[r]==y[w]}
            history[w].append(len(compatible[w]))
    expect(sorted(hit)==[0,1,2] and set(data["worlds"])==set(WORLDS),"Missing evidence")
    for w in WORLDS:
        expect(compatible[w]==correct_forms(w)==set(data["worlds"][w]["survivors"]) and
               history[w]==data["worlds"][w]["remaining"],"Wrong remaining expressions")
    return dict(verified=True,minimum=3,remaining=history,unique_omissions=hit)


if __name__=="__main__":
    if len(sys.argv)<2:
        raise SystemExit("Usage: python -I -S verify_questions.py [seven.json] [tree.json] [three.json]")
    for filename in sys.argv[1:]:
        doc=json.loads(Path(filename).read_bytes())
        check={"thermal-three-1":verify_three,"thermal-adaptive-tree-1":verify_tree,
               "thermal-shared-panel-1":verify}[doc["format"]]
        print(json.dumps(check(doc),ensure_ascii=False))
