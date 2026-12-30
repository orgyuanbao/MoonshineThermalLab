"""Offline Tk interface. Typed examples can be edited without touching any file."""
from __future__ import annotations

import csv
import io
import re
from uuid import uuid4

from runtime import dump
from .console import (HINTS, NAMES, SAMPLES, lines, read_input, solution_lines,
                      witness_lines)
from .distill import distill
from .field import VERSION, ask, resume
from .session import Study, instance, replay, run
from .solvers import need
from .tasks import TASKS

HELP = {
    "knapsack": "首行填写背包容量。下方每行一件物品，依次填重量、价值，用空格隔开。",
    "schedule": "每行一项任务，依次填开始时间、结束时间、收益，用空格隔开。可以首尾相接。",
    "thermal": "首行填步长、预算。下方每行一个格子，依次填误差下端、上端、费用。",
    "menu": "首行填总预算。下方每行一个对象，用斜线区分档位。每档填费用、损失。",
    "table": "首行填写策略名，用逗号分开。下面每行依次填题号、各策略的预测值、实测值。未知填 ?。示例中 1 表示是，0 表示否。"
}


def encode(kind, x):
    if kind == "table":
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(x["rules"])
        for r in x["rows"]:
            writer.writerow([r["id"], *r["predictions"], "?" if r["actual"] is None else r["actual"]])
        return buffer.getvalue().strip()
    first = {"knapsack": [x.get("capacity")], "schedule": [], "menu": [x.get("budget")],
             "thermal": [x.get("q"), x.get("budget")]}[kind]
    rows = [" ".join(map(str, first))] if first else []
    for obj in x[TASKS[kind].field]:
        rows.append(" / ".join(" ".join(map(str, r)) for r in (obj if kind == "menu" else [obj])))
    return "\n".join(rows)


def decode(kind, raw):
    need(len(raw) <= 100000, "请使用更短的例题")
    data = [s.strip() for s in raw.splitlines() if s.strip()]
    need(data, "请填写题目")
    if kind == "table":
        head, *rows = list(csv.reader([s.replace("，", ",") for s in data], strict=True))
        need(rows and all(len(row) == len(head)+2 for row in rows), "每行按题号、各策略预测、实测值填写")
        return dict(rules=[r.strip() for r in head], rows=[
            dict(id=t[0].strip(), predictions=list(map(int, t[1:-1])),
                 actual=None if t[-1].strip() in ("", "?", "？") else int(t[-1])) for t in rows])

    def numbers(s):
        try:
            return list(map(int, re.split(r"[\s,，]+", s.strip())))
        except ValueError:
            raise ValueError("请用整数填写，用空格分隔") from None

    if kind == "schedule":
        return dict(jobs=list(map(numbers, data)))
    first = numbers(data[0])
    need(len(first) == (2 if kind == "thermal" else 1), "请检查首行参数")
    if kind == "thermal":
        return dict(q=first[0], budget=first[1], cells=list(map(numbers, data[1:])))
    if kind == "menu":
        return dict(budget=first[0], options=[[numbers(v) for v in s.split("/")] for s in data[1:]])
    return dict(capacity=first[0], items=list(map(numbers, data[1:])))


class LabPage:
    def __init__(self, ui):
        import tkinter as tk
        from discovery.desktop import button, field, label, MUTED
        self.ui, self.study, self.current = ui, None, None
        self.path, self.snapshot = None, None
        _, side, right = ui.pages[5]
        label(side, "跨问题实验", 23, True).pack(fill="x")
        self.selector, combo = field(side, "研究哪类问题", NAMES["knapsack"], list(NAMES.values()))
        combo.bind("<<ComboboxSelected>>", lambda _e: self.reset())
        self.seed, self.seed_entry = field(side, "题池种子", "45")
        self.panel = ui.article(right)
        controls = tk.Frame(side, bg=side.cget("background"))
        controls.pack(fill="x", pady=(16, 0))
        self.step = button(controls, "下一轮", lambda: self.play(False), True)
        self.step.pack(side="left", fill="x", expand=True)
        self.all = button(controls, "跑完实验", lambda: self.play(True))
        self.all.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.mini = button(side, "缩小一个反例", self.minimize)
        self.mini.pack(fill="x", pady=(9, 0))
        self.edit = button(side, "输入自己的题目", self.dialog)
        self.edit.pack(fill="x", pady=(9, 0))
        controls = tk.Frame(side, bg=side.cget("background"))
        controls.pack(fill="x", pady=(9, 0))
        button(controls, "重置", self.reset).pack(side="left", fill="x", expand=True)
        button(controls, "打开记录", ui.open_logs).pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.help = label(side, "", 15, False, MUTED, wraplength=258)
        self.help.pack(fill="x", pady=(14, 0))
        self.reset()

    def kind(self):
        return next(k for k, text in NAMES.items() if text == self.selector.get())

    def render(self, fields):
        from discovery.desktop import render
        render(self.panel, fields)

    def reset(self):
        k = self.kind()
        self.study, self.current, self.path = None, None, None
        self.mini.configure(state="disabled")
        self.edit.configure(text="填写预测与实测值" if k == "table" else "输入自己的题目")
        self.help.config(text=("示例表有 4 行。可换成自己的数据，程序只向选题器返回已选行的实测值。"
                               if k == "table" else "每批 64 道题，最多核验 8 轮。\n也可以直接输入一道题求解。"))
        a = [("h", NAMES[k]), ("p", HINTS[k]), ("a", "下一轮"),
             ("p", "先看候选的预测如何分组，选题后再让 Moonshine 调用核验工具。")]
        if k not in ("thermal", "table"):
            a += [("a", "策略出错以后"),
                  ("p", "换一个起点再做。程序依次尝试每种第一步，保留最好的结果，再拿它复查所有旧题。"),
                  ("a", "缩小一个反例"),
                  ("p", "把干扰判断的对象逐个删掉，找到原题中足以说明问题的一组。")]
        if k == "thermal":
            a += [("a", "温度修正"), ("p", "沿用原来的 7,861 个表达式。每个格子有自己的改动费用，调整量必须是步长的整数倍。")]
        a += [("a", self.edit.cget("text")), ("p", HELP[k])]
        self.render(a)
        self.ui.note("点击“下一轮”观察选题，也可以直接输入自己的数据。")

    def reply(self, answer):
        new = resume(self.current, [answer])
        dump(self.path, new)
        self.current = new
        self.render(lines(new, newest=True))

    def prompt(self, finish):
        from tkinter import simpledialog
        while self.current["pending"]:
            q = self.current["pending"]["question"]
            answer = simpledialog.askinteger("填写实测值", "题目  "+q["case"]["id"]+
                    "\n请填写整数。取消可保留进度。", parent=self.ui.root,
                    minvalue=-10**9, maxvalue=10**9)
            if answer is None:
                self.ui.note("已保留问题。取得实测值后点“下一轮”继续。")
                return
            self.reply(answer)
            if not finish:
                break
        self.ui.note("记录已保存。"+("点击“下一轮”继续填写。" if self.current["pending"]
                    else "实验已结束。打开记录查看详情，或点击“重置”重新开始。"))

    def play(self, finish):
        def fn():
            if self.current and self.current["format"] == VERSION:
                self.prompt(finish)
                return
            kind, seed = self.kind(), int(self.seed.get())
            if self.study is None or self.snapshot != (kind, seed):
                table = SAMPLES["table"] if kind == "table" else None
                new = Study(self.ui.home/"tools", kind=kind, seed=seed, table=table)
                self.study, self.snapshot = new, (kind, seed)
                self.path = self.ui.home/(kind+"-"+uuid4().hex[:10]+".json")
            if not self.study.ready:
                self.ui.note("这批实验已结束。更改种子或点击“重置”可重新开始。")
                return
            while self.study.ready:
                self.study.step()
                if not finish:
                    break
            self.current = self.study.report()
            dump(self.path, self.current)
            self.render(lines(self.current, newest=True))
            self.mini.config(state="normal" if self.target() else "disabled")
            self.ui.note(f"已保存 {self.path.name}。最新一轮在上方，向下滚动可看前几轮。")
        self.ui.busy("正在生成预测并核验实验…", fn)

    def target(self):
        if self.current is None or self.current.get("format") != "finite-study-1":
            return None
        k = self.current["settings"]["kind"]
        if k in ("thermal", "table"):
            return None
        for row in self.current["history"]:
            rejected = row["update"]["rejected"]
            if rejected:
                preferred = "cheap" if k == "menu" else "ratio"
                return row["question"]["turn"], preferred if preferred in rejected else rejected[0]
        return None

    def minimize(self):
        def fn():
            target = self.target()
            need(target, "请先完成一轮有反例的实验")
            self.small = distill(self.current, *target)
            dump(self.path.with_name(self.path.stem+"-witness.json"), self.small)
            self.render(witness_lines(self.small))
            self.ui.note("已另存缩小后的反例。删减核验次数单独计算。")
        self.ui.busy("正在按对象个数从少到多检查原题子集…", fn)

    def submit(self, kind, raw):
        x = decode(kind, raw)
        if kind == "table":
            if any(row["actual"] is None for row in x["rows"]):
                result = ask(x)
                text = lines(result, newest=True)
            else:
                result = run(kind=kind, table=x, budget=min(64, len(x["rows"])), seed=int(self.seed.get()))
                text = lines(result)
        else:
            result = instance(kind, x)
            text = solution_lines(result)
        self.path = self.ui.home/("input-"+uuid4().hex[:10]+".json")
        dump(self.path, result)
        self.study, self.current = None, result
        self.mini.config(state="disabled")
        self.render(text)
        if result.get("pending"):
            self.ui.note("已选好问题，点击“下一轮”填写实测值。进度会自动保存到本地。")
        else:
            self.ui.note("结果已保存在 "+self.path.name+"。")

    def dialog(self):
        import tkinter as tk
        from tkinter import filedialog
        from discovery.desktop import button, label, INK, PAPER, WARM, FONT
        k, root = self.kind(), self.ui.root
        popup = tk.Toplevel(root, bg=PAPER)
        popup.title(NAMES[k]+" · 输入数据")
        popup.transient(root)
        popup.geometry(f"660x470+{root.winfo_x()+60}+{root.winfo_y()+60}")
        label(popup, HELP[k], 17, True, INK, wraplength=604).pack(fill="x", padx=22, pady=(20, 10))
        body = tk.Text(popup, font=(FONT, -18), height=9, wrap="none", undo=True)
        body.pack(fill="both", expand=True, padx=22)
        if k == "table":
            from runtime import ROOT
            body.insert("1.0", encode(k, read_input(ROOT/"examples"/"multilab"/"ask.json")))
        else:
            body.insert("1.0", encode(k, SAMPLES[k]))
        err = label(popup, "", 15, True, WARM, wraplength=608)
        err.pack(fill="x", padx=22, pady=(8, 4))

        def call(action):
            try:
                action()
            except (ValueError, OSError, csv.Error, TypeError, KeyError) as exc:
                err.config(text="请检查数据。"+str(exc)[:90])

        def submit():
            self.submit(k, body.get("1.0", "end"))
            popup.destroy()

        def load():
            path = filedialog.askopenfilename(parent=popup, filetypes=[("JSON", "*.json")])
            if path:
                from pathlib import Path
                from .session import parse_table
                from .solvers import validate
                x = read_input(Path(path))
                if k == "table":
                    need(type(x) is dict, "需要一张预测表或实测记录")
                    if x.get("format") == VERSION:
                        self.current = resume(x)
                        self.study = None
                        self.path = self.ui.home/("resumed-"+uuid4().hex[:10]+".json")
                        dump(self.path, self.current)
                        self.render(lines(self.current, newest=True))
                        self.ui.note("已核对先前记录。点“下一轮”继续填写。")
                        popup.destroy()
                        return
                    parse_table(x, allow_unknown=True)
                else:
                    validate(k, x)
                prepared = encode(k, x)
                body.delete("1.0", "end")
                body.insert("1.0", prepared)

        button(popup, "打开 JSON", lambda: call(load)).pack(side="left", padx=22, pady=(5, 17))
        button(popup, "开始核验" if k == "table" else "求最优解",
               lambda: call(submit), True).pack(side="right", padx=22, pady=(5, 17))
        popup.grab_set()
        body.focus_set()


def self_check(lab):
    for k in NAMES:
        lab.selector.set(NAMES[k])
        lab.reset()
        lab.step.invoke()
        need(lab.current and len(lab.current["history"]) == 1, "新实验首页失败")
        lab.all.invoke()
        need(lab.current["result"]["stop"] != "paused", "实验未结束")
        replay(lab.current)
        if k not in ("thermal", "table"):
            lab.mini.invoke()
            need(lab.small["kind"] == k and lab.small["checks"] > 0, "缩小反例失败")
        lab.submit(k, encode(k, SAMPLES[k]))
        need(lab.path.exists(), "缺少本地记录")
    import json
    from runtime import ROOT
    open_table = json.loads((ROOT/"examples"/"multilab"/"ask.json").read_bytes())
    lab.submit("table", encode("table", open_table))
    need(lab.current["pending"]["question"]["case"]["id"] == "n=4", "未选中未知实验")
    lab.reply(1)
    need(lab.current["result"]["remaining"] == 2 and lab.current["pending"]["question"]["case"]["id"] == "n=8", "反馈没有生效")
