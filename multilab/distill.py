"""Smallest deletion-only witness for one rejected heuristic, with a checkable search log."""
from __future__ import annotations

from itertools import combinations

from discovery.problems import digest
from .session import check_case, replay
from .solvers import need
from .tasks import TASKS, guess


def distill(study, turn, rule):
    """Search proper sublists in cardinality order. Never change prices or capacity."""
    replay(study)
    kind = study["settings"]["kind"]
    need(kind in TASKS and kind != "thermal", "本功能需要背包、排班或多档选择的记录")
    need(type(turn) is int and 1 <= turn <= len(study["history"]), "请填写实际轮次")
    event = study["history"][turn-1]
    need(rule in event["update"]["rejected"], "该轮没有否定这条策略")
    case = event["question"]["case"]
    field = TASKS[kind].field
    objects = case[field]
    checked = []
    for size in range(1, len(objects)+1):
        for group in combinations(range(len(objects)), size):
            sub = dict(case, **{field: [objects[i] for i in group]})
            shortcut = guess(kind, sub, rule)
            exact = check_case(kind, sub)
            ids = [i+1 for i in group]
            checked.append([ids, shortcut["value"], exact["value"]])
            if shortcut["value"] != exact["value"]:
                return dict(format="finite-witness-1", study_digest=study["digest"],
                            settings=study["settings"].copy(), completed=len(study["history"]),
                            kind=kind, turn=turn, rule=rule, kept=ids,
                            original=len(objects), case=sub, heuristic=shortcut, optimum=exact,
                            checks=len(checked), transcript_digest=digest(checked))
    raise ValueError("原题未复现反例")


def replay_witness(record):
    from tempfile import TemporaryDirectory
    from .session import Study
    settings = record["settings"]
    need(type(settings) is dict and set(settings) == {"kind", "seed", "count", "budget", "policy"}
         and settings["kind"] in ("menu", "schedule", "knapsack")
         and type(record["completed"]) is int and 1 <= record["completed"] <= 64, "反例参数不符")
    with TemporaryDirectory() as home:
        trial = Study(home, **settings)
        for _ in range(record["completed"]):
            trial.step()
        rebuilt = distill(trial.report(), record["turn"], record["rule"])
        need(digest(rebuilt) == digest(record), "反例与源实验重算结果不匹配")
    return True
