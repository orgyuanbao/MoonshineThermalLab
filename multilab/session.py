"""Moonshine-mediated blind trials, bounded replay and single-instance solutions."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from runtime import ROOT  # register the bundled Moonshine version before importing factor_tool
from factor_tool import make_manager
from discovery.problems import digest
from .controller import Controller
from .oracles import enumerate_answer
from .solvers import array, integer, need, solve, validate
from .tasks import TASKS, pool

TRIAL = "measure_finite_problem"
FORMAT = "finite-study-1"
METHODS = {"thermal": "offsets_and_supports", "menu": "cartesian_product",
           "knapsack": "all_subsets", "schedule": "all_subsets", "table": "provided_labels"}


def check_case(kind, case):
    """Used for bounded trials. Recompute all feasible small choices independently."""
    validate(kind, case, small=True)
    plan = solve(kind, case)
    answer = enumerate_answer(kind, case)
    need(plan["value"] == answer, "精确算法与独立穷举的答案不一致")
    return plan


def instance(kind, case):
    validate(kind, case)
    try:
        validate(kind, case, small=True)
    except ValueError:
        plan, source = solve(kind, case), "solver_only"
    else:
        plan, source = check_case(kind, case), METHODS[kind]
    return dict(format="finite-solve-1", kind=kind, case=case, scale=TASKS[kind].scale,
                cross_check=source, plan=plan)


def _name(x):
    return type(x) is str and 1 <= len(x) <= 64 and x.isprintable() and x.strip() == x


def parse_table(data, *, allow_unknown=False):
    """No code, expressions or file paths in input are executed."""
    need(type(data) is dict and set(data) == {"rules", "rows"}, "请提供 rules 和 rows")
    rules, rows = data["rules"], data["rows"]
    need(array(rules, 1, 64) and all(_name(s) for s in rules) and len(set(rules)) == len(rules)
         and array(rows, 1, 512), "策略名须唯一，限 64 条策略和 512 行")
    cases, labels, columns = [], [], []
    for row in rows:
        need(type(row) is dict and set(row) == {"id", "predictions", "actual"} and _name(row["id"])
             and array(row["predictions"], len(rules), len(rules))
             and all(integer(t, -10**9) for t in row["predictions"])
             and (integer(row["actual"], -10**9) or (allow_unknown and row["actual"] is None)),
             "请检查每行的名称、整数预测和实测值。实测值未知时，请用 ask 逐题核验")
        cases.append(dict(id=row["id"]))
        columns.append(row["predictions"])
        labels.append(row["actual"])
    need(len({c["id"] for c in cases}) == len(cases), "题号重复")
    return cases, (rules.copy(), np.array(columns, dtype=np.int64).T), labels


class Gate:
    def __init__(self, home, kind, cases, labels, budget):
        self.kind, self.cases, self.labels = kind, deepcopy(cases), labels
        self.budget, self.used, self.pending = budget, set(), None
        self.manager = make_manager(home)
        from moonshine.tools.registry import ToolDefinition
        self.manager.registry.register(ToolDefinition(
            name=TRIAL, description="Check exactly one precommitted finite experiment.",
            parameters={"type": "object", "additionalProperties": False,
                        "required": ["index", "commitment"],
                        "properties": {"index": {"type": "integer", "minimum": 0, "maximum": 511},
                                       "commitment": {"type": "string"}}},
            handler=self._answer, handler_name="multilab.measure", source="project",
            source_path=str(Path(__file__).resolve()), body="One observation per commitment."))

    def register(self, question):
        i = question["index"]
        need(self.pending is None and integer(i, 0, len(self.cases)-1)
             and i not in self.used and len(self.used) < self.budget
             and question["turn"] == 1+len(self.used)
             and digest(self.cases[i]) == digest(question["case"]), "题目重复、越界或超预算")
        self.pending = (i, digest(question))

    def _answer(self, runtime, *, index, commitment):
        need(type(index) is int and type(commitment) is str and self.pending == (index, commitment)
             and index not in self.used and len(self.used) < self.budget, "没有这道待核验的题目")
        if self.kind == "table":
            need(integer(self.labels[index], -10**9), "请先补充已选题目的实测值")
        plan = (dict(value=self.labels[index]) if self.kind == "table"
                else check_case(self.kind, self.cases[index]))
        self.used.add(index)
        self.pending = None
        return index, plan, commitment

    def query(self, index, commitment):
        return self.manager.dispatch(TRIAL, dict(index=index, commitment=commitment),
                                     {"mode": "research"})


class Study:
    def __init__(self, home, kind="knapsack", seed=45, count=64, budget=8, policy="active", table=None):
        need(kind in METHODS and policy in ("active", "random") and integer(seed, 0, 2**32-1)
             and integer(count, 1, 512) and integer(budget, 1, 64), "请检查问题类型、种子、题数或预算")
        labels, matrix = None, None
        if kind == "table":
            cases, matrix, labels = parse_table(table)
            count = len(cases)
        else:
            need(table is None, "内置问题不接受数据表")
            cases = pool(kind, seed, count)
            for x in cases:
                validate(kind, x, small=True)
        self.controller = Controller(kind, cases, policy, seed, matrix)
        self.gate = Gate(home, kind, cases, labels, budget)
        self.settings = dict(kind=kind, seed=seed, count=count, budget=budget, policy=policy)
        if kind == "table":
            self.settings["table"] = deepcopy(table)
        self.meta = dict(format=FORMAT, settings=self.settings, cases_digest=digest(cases),
                         initial=len(self.controller.names), rules_digest=digest(self.controller.names),
                         scale=1 if kind == "table" else TASKS[kind].scale, tool=TRIAL,
                         dispatcher="Moonshine ToolManager.dispatch", evidence=METHODS[kind])
        self.history = []

    @property
    def ready(self):
        return bool(self.controller.names and
                    len(self.history) < min(self.settings["count"], self.settings["budget"]))

    def step(self):
        need(self.ready, "本次实验已结束")
        q = self.controller.propose()
        self.gate.register(q)
        token = digest(q)
        i, plan, receipt = self.gate.query(q["index"], token)
        update = self.controller.observe(i, plan["value"], receipt)
        row = dict(question=q, commitment=token, answer=plan, update=update)
        self.history.append(row)
        return deepcopy(row)

    def report(self):
        data = dict(**deepcopy(self.meta), history=deepcopy(self.history), result=self.controller.result())
        if self.ready:
            data["result"]["stop"] = "paused"
        need(len(self.history) == len(self.gate.used), "观测与记录不一致")
        data["digest"] = digest(data)
        return data


def run(**settings):
    with TemporaryDirectory() as folder:
        session = Study(Path(folder), **settings)
        while session.ready:
            session.step()
        return session.report()


def replay(report):
    need(type(report) is dict and report.get("format") == FORMAT, "未知记录格式")
    settings = report["settings"]
    need(type(settings) is dict and set(settings) in
         ({"kind", "seed", "count", "budget", "policy"},
          {"kind", "seed", "count", "budget", "policy", "table"})
         and array(report["history"], 0, 64), "实验参数错误")
    with TemporaryDirectory() as folder:
        session = Study(Path(folder), **settings)
        for row in report["history"]:
            need(digest(session.step()) == digest(row), "选题、证据或策略更新不匹配")
        need(digest(session.report()) == digest(report), "实验记录与重放不匹配")
    return True
