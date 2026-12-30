"""Finite families, proof conditions, feedback and tamper-resistant local replay."""
from copy import deepcopy
from itertools import combinations_with_replacement, product
from tempfile import TemporaryDirectory
import json
import unittest

from runtime import ROOT
from discovery.problems import digest
from discovery.edits import analyze_box
from multilab.solvers import solve, check_menu, threshold
from multilab.tasks import TASKS, SAMPLE, guess, pool
from multilab.controller import Controller
from multilab.session import Study, run, instance, check_case, replay, parse_table
from multilab.distill import replay_witness
from multilab.console import SAMPLES
from multilab.desktop import encode, decode

RESULTS = ROOT / "results" / "multilab"


def saved(name):
    return json.loads((RESULTS / (name+".json")).read_bytes())


class SolverTests(unittest.TestCase):
    def test_examples(self):
        for kind, score in zip(TASKS, (6, 9, 5, 2), strict=True):
            report = instance(kind, SAMPLE[kind])
            self.assertEqual(report["plan"]["value"]/report["scale"], score)
        self.assertEqual(solve("menu", SAMPLE["menu"]),
                         dict(value=5, choices=[2, 3, 1], cost=5, cost_below=9))

    def test_menu_exhaustive(self):
        # 45 menus per object, including repeated actions, ties and infeasibility.
        menus = list(combinations_with_replacement(product(range(3), repeat=2), 2))
        n, extra = 0, 0
        for a, b, budget in product(menus, menus, range(5)):
            x = dict(options=[[list(t) for t in row] for row in (a, b)], budget=budget)
            exact = check_case("menu", x)
            greedy = guess("menu", x, "peak")
            self.assertEqual(greedy["value"], exact["value"])
            extra += int(greedy.get("cost", 0) > exact.get("cost", 0))
            n += 1
        self.assertEqual((n, extra), (10125, 588))

    def test_old_box_reduction(self):
        from discovery.edits import analyze
        from fractions import Fraction as F
        intervals = list(combinations_with_replacement(range(-2, 3), 2))
        n = 0
        for a, b, q, cap in product(intervals, intervals, range(3), range(4)):
            rows = []
            for c, w in zip((a, b), (1, 2)):
                cell = analyze(*c, w, q)
                rows.append([[0, 2*cell.before_hi], [w, 2*cell.best_hi]])
            old = analyze_box([a,b], [1,2], q, cap, 1)
            self.assertEqual(threshold(rows, cap)["value"], 2*F(old["robust"]))
            n += 1
        self.assertEqual(n, 2700)

    def test_infeasible_and_tied(self):
        x = dict(options=[[[3, 1]], [[3, 1]]], budget=5)
        self.assertIsNone(check_case("menu", x)["value"])
        x = dict(options=[[[2, 4], [0, 5], [2, 1]], [[0, 3]]], budget=2)
        self.assertEqual(guess("menu", x, "peak")["value"], 3)
        self.assertIsNone(check_case("menu", x)["cost_below"])

    def test_reject_false_certificate(self):
        x = SAMPLE["menu"]
        correct = solve("menu", x)
        for field, bad in [("value", 4), ("cost", 4), ("choices", [0,1,1]),
                           ("cost_below", 8), ("value", True), ("choices", [2,3,True])]:
            with self.assertRaises(ValueError):
                check_menu(x, {**correct, field: bad})

    def test_independent_small_solutions(self):
        for k in TASKS:
            for x in pool(k, 234, 40):
                p = check_case(k, x)
                if k in ("knapsack", "schedule"):
                    r = [x[TASKS[k].field][i-1] for i in p["picks"]]
                    self.assertEqual(sum(row[-1] for row in r), p["value"])
                    self.assertEqual(len(p["picks"]), len(set(p["picks"])))
                    if k == "knapsack":
                        self.assertLessEqual(sum(t[0] for t in r), x["capacity"])
                    else:
                        self.assertTrue(all(a[1] <= b[0] for a, b in zip(r, r[1:])))

    def test_no_reuse_and_half_open(self):
        self.assertEqual(solve("knapsack", dict(items=[[1,4]], capacity=4))["value"], 4)
        self.assertEqual(solve("knapsack", dict(items=[[1,4]], capacity=0))["value"], 0)
        self.assertEqual(solve("schedule", dict(jobs=[[1,2,3],[2,4,6],[1,4,8]]))["value"], 9)
        self.assertEqual(instance("schedule", dict(jobs=[[0,1,1]]*13))["cross_check"], "solver_only")

    def test_bad_inputs(self):
        for k, x in [("knapsack", dict(items=[[1,1]], capacity=True)),
                     ("menu", dict(options=[[]], budget=5)),
                     ("menu", dict(SAMPLE["menu"], shared_machine=True)),
                     ("thermal", dict(SAMPLE["thermal"], q=0)),
                     ("schedule", dict(jobs=[[1,1,3]])), ("schedule", dict(jobs=[[1,2,1.1]]))]:
            with self.assertRaises(ValueError):
                solve(k, x)


class AgentTests(unittest.TestCase):
    def test_agreement_can_be_wrong(self):
        table = dict(rules=["a", "b"], rows=[dict(id="x", predictions=[1,1], actual=2)])
        r = run(kind="table", table=table)
        self.assertEqual(r["history"][0]["question"]["reason"], "audit")
        self.assertEqual(r["result"]["stop"], "refuted")

    def test_first_query_blind(self):
        table = deepcopy(SAMPLES["table"])
        a = run(kind="table", table=table)
        table["rows"][3]["actual"] = 16
        b = run(kind="table", table=table)
        self.assertEqual(a["history"][0]["commitment"], b["history"][0]["commitment"])
        self.assertNotEqual(a["history"][0]["update"], b["history"][0]["update"])
        table["rows"][0]["actual"] = False
        with self.assertRaises(ValueError):
            parse_table(table)

    def test_feedback_replans(self):
        rows = [[0,0,1],[0,1,1],[1,1,0],[1,1,1]]
        # First answer retains A,B or C,D. Those pairs disagree on different columns.
        def choose(y):
            import numpy as np
            c = Controller("table", [dict(id=i) for i in range(3)], "active", 1,
                           (list("ABCD"), np.array(rows)))
            q = c.propose()
            self.assertEqual(q["index"], 0)
            c.observe(0, y, digest(q))
            return c.propose()["index"]
        self.assertEqual([choose(0), choose(1)], [1, 2])

    def test_revised_policy_checks_all_old_cases(self):
        r = saved("knapsack")
        seen = []
        for event in r["history"]:
            seen.append((event["question"], event["answer"]["value"]))
            for change in event["update"]["proposed"]:
                wrong = [q["index"] for q,v in seen
                         if guess("knapsack", q["case"], change["rule"])["value"] != v]
                self.assertEqual(change["failed_indices"], wrong)
                self.assertEqual(change["rule"] in event["update"]["active"], not wrong)
        self.assertTrue(any(event["update"]["proposed"] for event in r["history"]))

    def test_one_use_dispatch(self):
        with TemporaryDirectory() as d:
            s = Study(d, budget=1)
            q = s.controller.propose()
            i, token = q["index"], digest(q)
            with self.assertRaises(ValueError):
                s.gate.query(i, token)
            s.gate.register(q)
            with self.assertRaises(ValueError):
                s.gate.query(i, "0"*64)
            self.assertEqual(len(s.gate.used), 0)
            s.gate.query(i, token)
            with self.assertRaises(ValueError):
                s.gate.query(i, token)
            self.assertEqual(len(s.gate.used), 1)

    def test_session_isolation_and_pause(self):
        with TemporaryDirectory() as d:
            s = Study(d)
            e = s.step()
            r = s.report()
            self.assertTrue(replay(r))
            r["settings"]["budget"] = 1
            e["answer"]["value"] = -1
            self.assertTrue(s.ready)
            self.assertEqual(s.history[0]["answer"]["value"], 66)
            s.step()
            self.assertEqual(len(s.history), 2)

    def test_replay_rejects_tamper_even_with_new_digest(self):
        r = saved("schedule")
        r["history"][0]["answer"]["value"] += 1
        del r["digest"]
        r["digest"] = digest(r)
        with self.assertRaises(ValueError):
            replay(r)
        r = saved("schedule_witness")
        r["checks"] -= 1
        with self.assertRaises(ValueError):
            replay_witness(r)

    def test_published_examples_and_smallest_witness(self):
        for k in TASKS:
            self.assertTrue(replay(saved(k)))
        for k, size in (("knapsack",4), ("schedule",2), ("menu",5)):
            z = saved(k+"_witness")
            self.assertTrue(replay_witness(z))
            self.assertEqual(len(z["kept"]), size)
            self.assertNotEqual(z["heuristic"]["value"], z["optimum"]["value"])

    def test_same_problem_pool(self):
        d = saved("benchmark")
        self.assertEqual(len(d["pairs"]), 96)
        for row in d["pairs"]:
            self.assertEqual(row["active"]["pool"], row["random"]["pool"])
        for name, totals in [("active",[525,544,544]), ("random",[421,527,544])]:
            self.assertEqual([sum(k[name]["rejections"][t]["direct"] for k in d["summary"].values())
                              for t in ("2","4","8")], totals)

    def test_missing_labels_are_requested_after_selection(self):
        from multilab.field import ask, resume
        spec = json.loads((ROOT/"examples"/"multilab"/"ask.json").read_bytes())
        self.assertEqual(decode("table", encode("table", spec)), spec)
        first = ask(spec)
        self.assertEqual(first["history"], [])
        self.assertEqual(first["pending"]["question"]["case"]["id"], "n=4")
        answered = resume(first, [1])
        self.assertEqual(answered["history"][0]["commitment"], first["pending"]["commitment"])
        self.assertEqual(answered["result"]["remaining"], 2)
        self.assertEqual(answered["pending"]["question"]["case"]["id"], "n=8")
        self.assertEqual(resume(first, [0])["pending"]["question"]["case"]["id"], "n=5")
        self.assertEqual(resume(answered, [0,0,1])["result"]["stop"], "pool_checked")

    def test_adaptive_manual_branches(self):
        from multilab.field import ask, resume
        spec = dict(rules=["a","b","c","d"], rows=[dict(id=str(i), predictions=v, actual=None)
                    for i,v in enumerate([[0,0,1,1],[0,1,1,1],[1,1,0,1]])])
        request = ask(spec)
        self.assertEqual(resume(request, [0])["pending"]["question"]["index"], 1)
        self.assertEqual(resume(request, [1])["pending"]["question"]["index"], 2)
        self.assertEqual(resume(request, [7])["result"]["stop"], "refuted")

    def test_mixed_manual_and_supplied_answers(self):
        from multilab.field import ask, resume
        spec = deepcopy(SAMPLES["table"])
        spec["rows"][0]["actual"] = None
        d = ask(spec)
        self.assertEqual(d["history"][0]["source"], "table")
        self.assertEqual(d["pending"]["question"]["case"]["id"], "n=1")
        self.assertEqual(resume(d, [1])["result"]["questions"], 4)
        with self.assertRaises(ValueError):
            resume(d, [1,1])

    def test_changed_question_or_invalid_answer(self):
        from multilab.field import ask, resume
        spec = json.loads((ROOT/"examples"/"multilab"/"ask.json").read_bytes())
        f = ask(spec)
        f["pending"]["question"]["index"] += 1
        with self.assertRaises(ValueError):
            resume(f, [1])
        with self.assertRaises(ValueError):
            ask(spec, [False])
        with self.assertRaises(ValueError):
            run(kind="table", table=spec)

    def test_custom_editor_roundtrip(self):
        for k, x in SAMPLES.items():
            self.assertEqual(decode(k, encode(k, x)), x)
            self.assertEqual(json.loads((ROOT/"examples"/"multilab"/(k+".json")).read_bytes()), x)


if __name__ == "__main__":
    unittest.main()
