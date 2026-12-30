"""Post-hoc optimal edit witnesses for one- and two-cell experiments."""
from itertools import product
from .environment import menu, WORLDS
from .problems import Trial, amount


def witness(event, world):
    t = Trial.load(event["trial"])
    if len(t.cells)>2 or max(abs(z) for c in t.cells for z in c[:2])>2:
        raise ValueError("Expected a micro experiment")
    stepped,priced = WORLDS[world]
    candidates = []
    for shifts in product(*(menu(c,t.q,stepped) for c in t.cells)):
        cost = sum((w if priced else 1) for (_,_,w),s in zip(t.cells,shifts) if s)
        if cost>t.budget:
            continue
        boxes = tuple((2*l-s,2*u-s) for (l,u,_),s in zip(t.cells,shifts))
        loss = max(abs(x) for box in boxes for x in box)
        candidates.append((loss, cost, sum(abs(s) for s in shifts), shifts, boxes))
    value, cost, _, shifts, boxes = min(candidates)
    if value != event["observed2"]:
        raise ValueError("Inconsistent optimum for displayed experiment")
    return dict(value2=value, cost=cost, shifts2=shifts, boxes2=boxes)


def explanation(event, world):
    solution = witness(event, world)
    def signed(k):
        return ("−" if k<0 else "") + amount(abs(k))
    text = []
    for i,(s,(a,b)) in enumerate(zip(solution["shifts2"],solution["boxes2"]),1):
        move = "不动" if not s else ("上调" if s>0 else "下调")+amount(abs(s))
        text.append(f"第 {i} 格{move}，误差为 [{signed(a)}, {signed(b)}]")
    return "。".join(text)+"。"
