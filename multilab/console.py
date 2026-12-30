"""Shared descriptions for the CLI and the offline desktop."""
from __future__ import annotations

import json
from pathlib import Path

from .session import METHODS, instance, run
from .solvers import need
from .tasks import SAMPLE, TASKS, label

NAMES = {**{k: v.title for k, v in TASKS.items()}, "table": "自定义预测表"}
SAMPLES = {**SAMPLE, "table": {
    "rules": ["正方形数量 n²", "三角数 n(n+1)/2", "两倍长度 2n"],
    "rows": [{"id": "n=1", "predictions": [1, 1, 2], "actual": 1},
             {"id": "n=2", "predictions": [4, 3, 4], "actual": 3},
             {"id": "n=3", "predictions": [9, 6, 6], "actual": 6},
             {"id": "n=4", "predictions": [16, 10, 8], "actual": 10}]}}
PHASES = {"minimax_split": "主动挑选分歧题", "random_split": "随机挑选分歧题",
          "audit": "候选意见一致，再抽查一道", "dominated": "旧策略有更好的可行方案"}
STOPS = {"waiting": "等待这道题的实测值", "refuted": "全部候选已被反例否定", "paused": "还可以继续下一轮",
         "budget": "已用完核验次数", "pool_checked": "已核验本批全部题目"}
HINTS = {"knapsack": "容量给定，每件只选一次。每行是重量、价值，求最高总价值。",
         "schedule": "每行是开始、结束、收益。允许首尾相接，求最大总收益。",
         "menu": "每个对象选一档，每档是费用、损失。在总预算内尽量降低最大损失。",
         "thermal": "每格给出误差下端、上端、修改费。按固定步长调整，尽量降低最大误差。",
         "table": "填写策略名、各题的预测和实测值。程序先看预测，选定题目后再读取该行答案。"}


def show(x, scale):
    if x is None:
        return "无法达到"
    return str(x) if scale == 1 else f"{x/scale:g}"


def desc(kind, x):
    if kind == "table":
        return x["id"]
    if kind == "menu":
        return "预算 {}，各对象的（费用，损失）\n".format(x["budget"]) + "\n".join(
            f"{i}  "+"  ".join(f"({p}, {loss})" for p, loss in row)
            for i, row in enumerate(x["options"], 1))
    if kind == "knapsack":
        return "容量 {}，物品（重量，价值）\n".format(x["capacity"])+"   ".join(
            f"{i}号 ({w}, {v})" for i, (w, v) in enumerate(x["items"], 1))
    if kind == "schedule":
        return "   ".join(f"{i}号 [{a}, {b}) 收益 {v}"
                          for i, (a, b, v) in enumerate(x["jobs"], 1))
    return f"步长 {x['q']}，预算 {x['budget']}，"+"   ".join(
        f"[{a}, {b}] 费用 {w}" for a, b, w in x["cells"])


def plan_text(kind, plan):
    if kind == "table":
        return "实测值 "+str(plan["value"])
    if plan["value"] is None:
        return f"预算不足。每个对象选最便宜的一档也需要 {plan['minimum_cost']}。"
    text = "最优值 "+show(plan["value"], TASKS[kind].scale)
    if kind in ("knapsack", "schedule"):
        text += "，选择 "+("、".join(str(i)+"号" for i in plan["picks"]) or "空集")
        if kind == "knapsack":
            text += f"，总重量 {plan['weight']}"
    else:
        if kind == "thermal":
            text += f"，各格调整量 {plan['shifts']}"
        else:
            text += f"，各对象所选档位 {plan['choices']}"
        text += f"，总费用 {plan['cost']}。"
        below = plan["cost_below"]
        text += "至少有一项无法再降。" if below is None else f"要更好至少花费 {below}。"
    return text


def lines(r, *, newest=False):
    kind, scale = r["settings"]["kind"], r["scale"]
    z = r["result"]
    yield "h", f"{NAMES[kind]}　{z['questions']} 轮核验"
    yield "p", f"题目 {r['settings']['count']} 道，初始候选 {r['initial']:,} 条。" + HINTS[kind]
    if newest:
        yield from outcome(r)
    if r.get("pending"):
        q = r["pending"]["question"]
        yield "a", f"下一题　{q['case']['id']}　{PHASES[q['reason']]}"
        if q["predictions"]:
            yield "p", "　".join(f"{k} 预测 {y}" for k,y in q["predictions"].items())
        yield "p", "本题只需一个实测值。"+("点击“下一轮”填写。" if newest else "有记录时用 ask --resume 记录文件 --answers 实测值 继续。")
    for row in (reversed(r["history"]) if newest else r["history"]):
        q, a, u = row["question"], row["answer"], row["update"]
        yield "b", f"第 {q['turn']} 轮　{PHASES[q['reason']]}，第 {q['index']+1} 题"
        yield "p", desc(kind, q["case"])
        if q["predictions"]:
            items = list(q["predictions"].items())
            if kind in ("knapsack", "menu", "schedule") and len(items) > 1:
                yield "muted", f"预测分成 {len(q['buckets'])} 组，最大的一组有 {q['worst']} 条。"
                for name, value in items:
                    mark = "符合" if value == a["value"] else "排除"
                    yield "p", f"{mark}　 {show(value,scale)}　 {label(kind, name)}"
            else:
                yield "p", "　".join(f"{label(kind,k)} {show(y,scale)}" for k,y in items)
        else:
            yield "p", f"{len(q['buckets'])} 种预测，最大一组有 {q['worst']} 条。"
        if q.get("challenger"):
            c = q["challenger"]
            yield "p", f"已淘汰的“{label(kind,c['rule'])}”在本题能做到 {c['value']}。"
        yield "a", plan_text(kind, a)
        yield "p", f"当轮排除 {u['rejected_count']} 条，尝试改写 {len(u['proposed'])} 条，更新后保留 {u['after']} 条。"
        if u["proposed"]:
            live = [label(kind, p["rule"]) for p in u["proposed"] if not p["failed_indices"]]
            if live:
                yield "b", "对答错的策略，依次换一个起点，取最好的结果再复查。"
                for p in u["proposed"]:
                    if not p["failed_indices"]:
                        yield "a", f"保留　{label(kind,p['rule'])}，本题得到 {p['prediction']}。"
            else:
                yield "muted", "新改法在已测题中都存在反例。"
    if not newest:
        yield from outcome(r)


def outcome(r):
    z, kind = r["result"], r["settings"]["kind"]
    yield "big", f"{STOPS[z['stop']]}，剩余 {z['remaining']} 条"
    if z["survivors"] and z["stop"] != "paused":
        yield "p", "暂时保留　"+"、".join(label(kind, n) for n in z["survivors"][:3])+(
            "等" if z["remaining"] > 3 else "")+"。结论限于已核验的题目。"


def solution_lines(r):
    kind, case = r["kind"], r["case"]
    yield "h", NAMES[kind]+"　单题求解"
    yield "p", HINTS[kind]
    yield "b", desc(kind, case)
    yield "big", plan_text(kind, r["plan"])
    yield "p", ("实例超出小题穷举范围，已运行专用求解器。" if r["cross_check"] == "solver_only"
                else "专用求解器和独立穷举得到相同的最优值。编号从 1 开始。")
    if kind in ("knapsack", "schedule", "menu") and r["cross_check"] != "solver_only" and r["plan"]["value"] is not None:
        from .tasks import guess
        yield "b", "同一道题，不同选法"
        for rule, name in TASKS[kind].rules.items():
            direct, revised = (guess(kind, case, t)["value"] for t in (rule, "try:"+rule))
            yield "p", f"{name}　{direct}　　试遍第一步后　{revised}"


def witness_lines(r):
    kind = r["kind"]
    yield "h", "把反例缩小到能手算"
    yield "p", f"第 {r['turn']} 轮的“{label(kind,r['rule'])}”在原题算错了。保留原题中的 {r['kept']} 号，其他对象删掉。"
    yield "b", desc(kind, r["case"])
    yield "muted", "下方按删减后的新编号比较两种方案。"
    if "picks" in r["heuristic"]:
        yield "warn", f"原策略选 {r['heuristic']['picks']} 号，得到 {r['heuristic']['value']}。"
    else:
        yield "warn", f"原策略按 {r['heuristic']['choices']} 选档，最大损失为 {r['heuristic']['value']}。"
    yield "big", plan_text(kind, r["optimum"])
    yield "p", f"额外检验 {r['checks']} 个子集。只允许删对象，保持其他条件不变，再少留一个就不能推翻这条策略。"


def read_input(path):
    need(path.is_file() and path.stat().st_size <= 6_000_000, "请选择不超过 6 MB 的 JSON 文件")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def add_commands(sub):
    p = sub.add_parser("ask", help="实测值暂缺时，先选题再按次补充")
    source = p.add_mutually_exclusive_group()
    source.add_argument("--data", type=Path, help="在预测表中把未知实测值写成 null")
    source.add_argument("--resume", type=Path, help="从逐题日志核对并继续")
    p.add_argument("--answers", type=int, nargs="*", default=[], help="按系统提问顺序填写")
    p.add_argument("--log", type=Path)
    p = sub.add_parser("explore", help="跨问题选题、核验、修正策略")
    p.add_argument("kind", choices=METHODS)
    p.add_argument("--seed", type=int, default=45)
    p.add_argument("--count", type=int, default=64)
    p.add_argument("--budget", type=int, default=8, help="最多核验几道题")
    p.add_argument("--policy", choices=("active", "random"), default="active")
    p.add_argument("--data", type=Path, help="自定义预测表的 JSON 文件")
    p.add_argument("--log", type=Path)
    p = sub.add_parser("solve", help="求解一份 JSON 输入或内置示例")
    p.add_argument("kind", choices=TASKS)
    p.add_argument("file", nargs="?", type=Path)
    p.add_argument("--log", type=Path)
    p = sub.add_parser("witness", help="保留条件，删去反例中多余的对象")
    p.add_argument("file", type=Path)
    p.add_argument("--turn", type=int, default=1)
    p.add_argument("--rule", default="ratio")
    p.add_argument("--log", type=Path)


def command(a):
    if a.mode == "ask":
        from .field import ask, resume
        if a.resume:
            r = resume(read_input(a.resume), a.answers)
        else:
            from runtime import ROOT
            r = ask(read_input(a.data or ROOT/"examples"/"multilab"/"ask.json"), a.answers)
        return r, lines(r, newest=False)
    if a.mode == "explore":
        table = read_input(a.data) if a.data else (SAMPLES["table"] if a.kind == "table" else None)
        r = run(kind=a.kind, seed=a.seed, count=a.count, budget=a.budget, policy=a.policy, table=table)
        return r, lines(r)
    if a.mode == "solve":
        r = instance(a.kind, read_input(a.file) if a.file else SAMPLE[a.kind])
        return r, solution_lines(r)
    from .distill import distill
    r = distill(read_input(a.file), a.turn, a.rule)
    return r, witness_lines(r)
