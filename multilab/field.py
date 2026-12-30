"""Ask for one missing observation at a time. The controller sees only predictions."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from discovery.problems import digest
from .controller import Controller
from .session import Gate, TRIAL, parse_table
from .solvers import array, integer, need

VERSION = "finite-ask-1"


def ask(table, answers=()):
    """Regenerate the entire adaptive path. Known rows do not consume human answers."""
    need(type(answers) in (list, tuple) and len(answers) <= 64
         and all(integer(y, -10**9) for y in answers), "每次实测请输入一个绝对值不超过十亿的整数")
    cases, matrix, labels = parse_table(table, allow_unknown=True)
    budget = min(len(cases), 64)
    c = Controller("table", cases, "active", 0, matrix)
    used, events, pending = 0, [], None
    with TemporaryDirectory() as directory:
        gate = Gate(Path(directory), "table", cases, labels, budget)
        while c.names and len(events) < budget:
            outcome = c.result()
            q = c.propose()
            gate.register(q)
            idx, token = q["index"], digest(q)
            supplied = labels[idx] is None
            if supplied and used == len(answers):
                pending = dict(question=q, commitment=token)
                outcome["stop"] = "waiting"
                break
            if supplied:
                labels[idx] = answers[used]
                used += 1
            j, plan, receipt = gate.query(idx, token)
            update = c.observe(j, plan["value"], receipt)
            events.append(dict(question=q, commitment=token, answer=plan, update=update,
                               source="manual" if supplied else "table"))
        else:
            outcome = c.result()
        need(len(events) == len(gate.used), "已使用的测量与记录数量不符")
    need(used == len(answers), "多给了实测值。请只回答程序选中的未知题目")
    data = dict(format=VERSION, settings=dict(kind="table", table=deepcopy(table),
                                             count=len(cases), budget=budget),
                initial=len(table["rules"]), scale=1, answers=list(answers),
                tool=TRIAL, pending=pending, history=events, result=outcome)
    data["digest"] = digest(data)
    return data


def resume(report, answers=()):
    need(type(report) is dict and report.get("format") == VERSION and
         array(report.get("answers"), 0, 64), "请选择逐题核验记录")
    data = report["settings"]["table"]
    checked = ask(data, report["answers"])
    need(digest(checked) == digest(report), "历史题目、已给答案或待核验请求已被更改")
    if not answers:
        return checked
    return ask(data, [*report["answers"], *answers])
