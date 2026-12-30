"""Fast exact solvers. The active learner is never given their results.

Objects, jobs, items and local actions are numbered from one in all public plans.
A value of None for a price means infinity (some object cannot meet the target).
"""
from __future__ import annotations

from bisect import bisect_right
from itertools import groupby
from operator import itemgetter


def need(ok, message):
    if not ok:
        raise ValueError(message)


def integer(x, lo=0, hi=10**9):
    return type(x) is int and lo <= x <= hi


def array(x, lo, hi):
    return type(x) is list and lo <= len(x) <= hi


def validate(kind, x, *, small=False):
    """Reject booleans, overflow-sized designs and undeclared constraints."""
    need(type(x) is dict, "题目必须是 JSON 对象")
    if kind == "knapsack":
        need(set(x) == {"capacity", "items"} and integer(x["capacity"], 0, 20000)
             and array(x["items"], 1, 12 if small else 500)
             and (x["capacity"]+1)*len(x["items"]) <= 2_000_000, "请检查背包容量和物品数量")
        for pair in x["items"]:
            need(array(pair, 2, 2) and all(integer(t, 1) for t in pair), "每件物品用 [正整数重量, 正整数价值]")
    elif kind == "schedule":
        need(set(x) == {"jobs"} and array(x["jobs"], 1, 12 if small else 20000), "请检查任务数量")
        for row in x["jobs"]:
            need(array(row, 3, 3) and all(integer(z) for z in row)
                 and row[0] < row[1] and row[2] > 0, "每项任务用 [开始, 结束, 正收益]，结束须晚于开始")
    elif kind == "menu":
        need(set(x) == {"budget", "options"} and integer(x["budget"])
             and array(x["options"], 1, 7 if small else 20000), "请检查费用预算和对象数量")
        for actions in x["options"]:
            need(array(actions, 1, 4 if small else 1000), "每个对象至少要有一个可选档位")
            for pair in actions:
                need(array(pair, 2, 2) and all(integer(t) for t in pair),
                     "每档用 [费用, 损失]，两者均为非负整数")
    elif kind == "thermal":
        from discovery.problems import Trial
        need(set(x) == {"cells", "q", "budget"} and array(x["cells"], 1, 10)
             and all(array(row, 3, 3) for row in x["cells"]), "请检查误差区间、步长和预算")
        Trial.load(x)
    else:
        raise ValueError("未注册的优化问题")
    return x


def min_cost(options, target, *, strict=False):
    """Independent certificate scan. Strict means 'every loss below target'."""
    total = 0
    for row in options:
        price = min((p for p, loss in row if loss < target or (loss == target and not strict)),
                    default=None)
        if price is None:
            return None
        total += price
    return total


def threshold(options, budget):
    """Sort all M actions once. Equal losses enter the sweep as a block."""
    events = sorted((loss, p, i, j) for i, row in enumerate(options)
                    for j, (p, loss) in enumerate(row))
    best = [None]*len(options)
    total, missing = 0, len(options)
    for target, block in groupby(events, key=itemgetter(0)):
        lower = None if missing else total
        for _, p, i, j in block:
            if best[i] is None:
                missing -= 1
            elif best[i] <= (p, j):
                continue
            else:
                total -= best[i][0]
            best[i] = (p, j)
            total += p
        if not missing and total <= budget:
            return dict(value=target, cost=total, choices=[j+1 for _, j in best],
                        cost_below=lower)
    return dict(value=None, minimum_cost=total, choices=[])


def check_menu(x, plan):
    """A feasible witness plus the minimum price for a strictly better result."""
    rows, budget = x["options"], x["budget"]
    need(type(plan) is dict, "缺少多档方案")
    value = plan.get("value")
    if value is None:
        floor = sum(min(p for p, loss in row) for row in rows)
        need(floor > budget and plan == dict(value=None, minimum_cost=floor, choices=[])
             and integer(plan["minimum_cost"], 0, 10**15), "最低费用证明有误")
        return
    need(set(plan) == {"value", "cost", "choices", "cost_below"}
         and integer(value) and integer(plan["cost"], 0, 10**15)
         and array(plan["choices"], len(rows), len(rows))
         and all(integer(j, 1, len(row)) for j, row in zip(plan["choices"], rows)),
         "方案编号或费用不合法")
    chosen = [row[j-1] for row, j in zip(rows, plan["choices"])]
    need(max(a[1] for a in chosen) == value
         and sum(a[0] for a in chosen) == plan["cost"] == min_cost(rows, value) <= budget, "达标方案有误")
    lower = min_cost(rows, value, strict=True)
    need((lower is None or lower > budget) and type(plan["cost_below"]) is type(lower)
         and lower == plan["cost_below"], "存在更优方案或严格下界有误")


def knapsack(items, capacity):
    """Descending capacity prevents reuse. Each trace row stores take/skip bits."""
    best = [0]*(capacity+1)
    take = []
    for w, v in items:
        bits = bytearray(capacity+1)
        for b in range(capacity, w-1, -1):
            nxt = best[b-w]+v
            if nxt > best[b]:
                best[b] = nxt
                bits[b] = 1
        take.append(bits)
    picks, b = [], capacity
    for i in range(len(items)-1, -1, -1):
        if take[i][b]:
            picks.append(i+1)
            b -= items[i][0]
    return dict(value=best[capacity], picks=picks[::-1], weight=capacity-b)


def schedule(jobs):
    """The previous job may end exactly when the next one starts."""
    order = sorted(range(len(jobs)), key=lambda i: (jobs[i][1], i))
    ends = [jobs[i][1] for i in order]
    values, prev = [0], []
    for k, i in enumerate(order):
        start, _, gain = jobs[i]
        pred = bisect_right(ends, start, 0, k)
        prev.append(pred)
        values.append(max(values[k], values[pred]+gain))
    k, picks = len(order), []
    while k:
        if values[k] == values[k-1]:
            k -= 1
        else:
            picks.append(order[k-1]+1)
            k = prev[k-1]
    return dict(value=values[-1], picks=picks[::-1])


def thermal(x):
    """Convert integer-temperature intervals to two actions in half units."""
    from discovery.edits import analyze
    changes, rows = [], []
    for left, right, price in x["cells"]:
        cell = analyze(left, right, price, x["q"])
        changes.append(int(cell.shift))
        rows.append([[0, int(2*cell.before_hi)], [price, int(2*cell.best_hi)]])
    plan = threshold(rows, x["budget"])
    check_menu(dict(options=rows, budget=x["budget"]), plan)
    plan["shifts"] = [s if action == 2 else 0 for s, action in zip(changes, plan["choices"])]
    return plan


def solve(kind, x):
    validate(kind, x)
    if kind == "knapsack":
        return knapsack(**x)
    if kind == "schedule":
        return schedule(**x)
    if kind == "thermal":
        return thermal(x)
    plan = threshold(**x)
    check_menu(x, plan)
    return plan
