"""Task adapters supply unlabeled examples and a small language of competing policies."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
from random import Random

from discovery.problems import designs, digest
from .solvers import need


@dataclass(frozen=True)
class Task:
    title: str
    field: str
    rules: dict
    generator: object
    policy: object
    scale: int = 1
    maximize: bool = True


def pack_case(rng, n):
    rows = [[rng.randint(1, 12), rng.randint(1, 24)] for _ in range(n)]
    return dict(items=rows, capacity=rng.randint(max(w for w, _ in rows),
                                                   sum(w for w, _ in rows)*2//3 + max(w for w, _ in rows)//3))


def job_case(rng, n):
    jobs = []
    for _ in range(n):
        start = rng.randint(0, n*2)
        jobs.append([start, start+rng.randint(1, 8), rng.randint(1, 20)])
    return dict(jobs=jobs)


def menu_case(rng, n):
    rows = []
    for _ in range(n):
        height = rng.randint(4, 20)
        row = [[0, height]]
        for cost in sorted(rng.sample(range(1, 10), rng.randint(1, 3))):
            row.append([cost, rng.randrange(height)])
        rows.append(row)
    return dict(options=rows, budget=rng.randint(1, sum(row[-1][0] for row in rows)))


def pool(kind, seed, count):
    if kind == "thermal":
        return [t.record() for t in designs(seed, count)]
    rng, unique = Random(seed), {}
    while len(unique) < count:
        case = TASKS[kind].generator(rng, rng.randint(3, 6 if kind == "menu" else 8))
        unique[digest(case)] = case
    return list(unique.values())


def pack_rule(x, rule, branch):
    items, cap = x["items"], x["capacity"]

    def key(i):
        w, v = items[i]
        return {"light": w, "value": -v, "ratio": -F(v, w),
                "heavy": -w, "gain": w-v, "input": i}[rule]

    order = sorted(range(len(items)), key=key)
    plans = []
    for first in [None]+(order if branch else []):
        rest, total, picks = cap, 0, []
        for i in ([first] if first is not None else [])+order:
            w, v = items[i]
            if w <= rest and i not in picks:
                picks.append(i)
                total += v
                rest -= w
        plans.append(dict(value=total, picks=[i+1 for i in picks], weight=cap-rest))
    return max(plans, key=lambda r: r["value"])


def job_rule(x, rule, branch):
    jobs = x["jobs"]

    def key(i):
        a, b, v = jobs[i]
        return {"end": b, "start": a, "short": b-a, "value": -v,
                "ratio": -F(v, b-a), "late": -a}[rule]

    order = sorted(range(len(jobs)), key=key)
    plans = []
    for first in [None]+(order if branch else []):
        total, picks = 0, []
        for i in ([first] if first is not None else [])+order:
            a, b, v = jobs[i]
            if all(b <= jobs[j][0] or jobs[j][1] <= a for j in picks):
                picks.append(i)
                total += v
        plans.append(dict(value=total, picks=[i+1 for i in picks]))
    return max(plans, key=lambda r: r["value"])


def menu_rule(x, rule, branch):
    options, budget = x["options"], x["budget"]
    init = [min(range(len(row)), key=row.__getitem__) for row in options]
    left = budget-sum(row[k][0] for row, k in zip(options, init))
    if left < 0:
        return dict(value=None, choices=[])

    def moves(choice, cash):
        for i, row in enumerate(options):
            old_price, old_loss = row[choice[i]]
            for j, (p, loss) in enumerate(row):
                delta, drop = p-old_price, old_loss-loss
                if not (drop > 0 and 0 < delta <= cash):
                    continue
                score = {"peak": (-old_loss, delta, loss), "low": (loss,), "drop": (-drop,),
                         "cheap": (delta,), "ratio": (-F(drop, delta),), "input": (i,)}[rule]
                yield score, i, j, delta

    plans = []
    for first in [None]+(list(moves(init, left)) if branch else []):
        cash, pick = left, init.copy()
        step = first or min(moves(pick, cash), default=None)
        while step is not None:
            _, i, j, delta = step
            pick[i], cash = j, cash-delta
            step = min(moves(pick, cash), default=None)
        plans.append(dict(value=max(row[k][1] for row, k in zip(options, pick)),
                          choices=[k+1 for k in pick], cost=budget-cash))
    return min(plans, key=lambda r: r["value"])


TASKS = {
    "knapsack": Task("背包选物", "items", dict(light="最轻优先", value="最高价值优先",
                     ratio="单位重量价值最高优先", heavy="最重优先", gain="价值减重量最大优先",
                     input="输入顺序"), pack_case, pack_rule),
    "schedule": Task("带权排班", "jobs", dict(end="最早结束优先", start="最早开始优先",
                     short="最短优先", value="最高收益优先", ratio="单位时间收益最高优先",
                     late="最晚开始优先"), job_case, job_rule),
    "menu": Task("多档预算分配", "options", dict(peak="当前损失最大优先", low="升级后损失最低优先",
                 drop="降幅最大优先", cheap="增量最便宜优先", ratio="单位费用降幅最大优先",
                 input="输入顺序"), menu_case, menu_rule, maximize=False),
    "thermal": Task("温度区间修正", "cells", {}, None, None, scale=2, maximize=False),
}

SAMPLE = {
    "knapsack": dict(capacity=4, items=[[1, 2], [2, 3], [3, 4], [4, 5]]),
    "schedule": dict(jobs=[[0, 4, 4], [4, 7, 5], [1, 6, 7], [1, 2, 2]]),
    "menu": dict(budget=5, options=[[[0, 9], [2, 5], [4, 2]],
                                  [[0, 8], [2, 6], [3, 4]], [[0, 5], [2, 3]]]),
    "thermal": dict(cells=[[-2, 1, 1], [4, 5, 2], [11, 12, 1]], q=1, budget=3),
}


def guess(kind, case, name):
    spec = TASKS[kind]
    key = name.removeprefix("try:")
    need(key in spec.rules and name in (key, "try:"+key), "不支持这条策略")
    return spec.policy(case, key, name != key)


def label(kind, name):
    if kind not in TASKS or kind == "thermal":
        return name
    prefix = "试遍首选后按" if name.startswith("try:") else ""
    return prefix + TASKS[kind].rules[name.removeprefix("try:")]
