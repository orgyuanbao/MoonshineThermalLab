"""Deterministic, offline tests. No account, secret or external reference solve is required."""
from __future__ import annotations
from copy import deepcopy
from fractions import Fraction as F
from itertools import combinations_with_replacement, product
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from runtime import ROOT
from thermal_agent import ThermalService, CASES
from verify_proof import read, verify, Q
import numpy as np
from discovery.problems import Trial,designs,digest
from discovery.environment import WORLDS,measure,cartesian
from discovery.grammar import language,tabulate,predict
from discovery.planner import Planner,Library
from discovery.session import run,replay,Apparatus
from discovery.edits import analyze_box,check_plan,exact,check_application
from discovery.application import examples,apply_case
from discovery.cooperation import replay_panel,Panel
from discovery.tilt import bounded_run,slopes,templates
from discovery.thermal_study import demonstration
from discovery.words import outward,rule_words
from proofs import export

DATA=ROOT/"results"/"discovery"


class OracleTests(TestCase):
    def test_small_cartesian(self):
        cells=[(l,u,p) for l,u in combinations_with_replacement(range(-1,2),2) for p in (1,2)]
        tested=0
        for a,b in combinations_with_replacement(cells,2):
            for step,budget,world in product((1,2,3),range(5),WORLDS):
                t=Trial((a,b),step,budget)
                self.assertEqual(measure(t,world),cartesian(t,world))
                tested+=1
        self.assertEqual(tested,4680)

    def test_generalization(self):
        for t in designs(107,84)+designs(291,28,large=True):
            for world,(step,priced) in WORLDS.items():
                answer=analyze_box([(l,u) for l,u,_ in t.cells],[p if priced else 1 for _,_,p in t.cells],
                                   t.q if step else 0,t.budget,F(5,2))
                self.assertEqual(2*F(answer["robust"]),measure(t,world))

    def test_scalar_and_batch(self):
        cases=designs(320,5)
        m=tabulate(cases)
        self.assertEqual(m.shape,(7861,5))
        self.assertEqual(len({r.code for r in language()}),len(language()))
        for i in Random(84).sample(range(len(language())),60):
            self.assertEqual(m[i].tolist(),[predict(language()[i],c) for c in cases])

    def test_readable_expressions(self):
        for formula in language():
            s=rule_words(formula.code)
            self.assertFalse(any(t in s for t in ("peak(","rest(","max(","尚未登记")))
            self.assertTrue(any("一"<=c<="龥" for c in s))
        self.assertIn("预留",rule_words("max(peak((W+G)),rest(index,price))"))

    def test_hidden_rules(self):
        a=Trial(((1,1,1),),2,1)
        b=Trial(((1,1,2),),1,1)
        self.assertEqual(len({(measure(a,w),measure(b,w)) for w in WORLDS}),4)


class ResearchTests(TestCase):
    def test_feedback_changes_next_action(self):
        a,b=[run(w) for w in ("free","both")]
        self.assertEqual(a["history"][0],b["history"][0])
        self.assertEqual(a["history"][1]["index"],b["history"][1]["index"])
        self.assertNotEqual(a["history"][1]["observed2"],b["history"][1]["observed2"])
        self.assertNotEqual(a["history"][2]["index"],b["history"][2]["index"])

    def test_minimax(self):
        lib=Library(designs(801,73))
        p=Planner(lib)
        for _ in range(3):
            choices=p.choices()
            if not choices:
                break
            i=choices[0]
            worst=[max(np.bincount(lib.matrix[p.ids,k])) for k in range(len(lib.trials))]
            self.assertEqual(worst[i],min(worst))
            idx,c=p.propose(i)
            p.observe(idx,measure(lib.trials[i],"priced"),c)

    def test_unknown_loss_rejected(self):
        planner=Planner(Library(designs(76,15)))
        i,c=planner.propose(planner.choices()[0])
        with self.assertRaises(ValueError):
            planner.observe(i,7,"wrong")
        planner.observe(i,999,c)
        self.assertEqual(planner.finish()["status"],"refuted")
        self.assertIsNone(planner.winner())

    def test_single_use_and_no_uncommitted_measurements(self):
        p=Planner(Library(designs(26,40)))
        with TemporaryDirectory() as td:
            lab=Apparatus(p.lib.trials,"both",1,Path(td))
            with self.assertRaises(ValueError):
                lab.query(0,"*"*64)
            key=p.propose(p.choices()[0])
            lab.register(p.waiting[0])
            with self.assertRaises(ValueError):
                lab.query(key[0],"0"*64)
            p.observe(*lab.query(*key))
            with self.assertRaises(ValueError):
                lab.query(*key)
            p.propose(p.choices()[0])
            with self.assertRaises(ValueError):
                lab.register(p.waiting[0])

    def test_checkpoint_and_resume(self):
        with TemporaryDirectory() as td:
            f=Path(td)/"state.json"
            one=run("both",budget=1,checkpoint=f)
            self.assertEqual(one["result"]["status"],"budget")
            with self.assertRaises(ValueError):
                check_application("both",one["result"])
            for key in ("hash","result","pending","y"):
                changed=deepcopy(one)
                if key=="hash":
                    changed["run_hash"]="corrupt"
                elif key=="result":
                    changed["result"]["status"]="identified"
                elif key=="pending":
                    del changed["run_hash"],changed["result"]
                    changed.update(pending={},commitment=digest({}))
                else:
                    del changed["run_hash"],changed["result"]
                    changed["history"][0]["observed2"]+=2
                with self.assertRaises(ValueError):
                    run("both",budget=16,checkpoint=f,resume=changed)
                self.assertEqual(read(f),one)
            extended=run("both",budget=16,checkpoint=f,resume=one)
            self.assertEqual(extended,read(DATA/"both.json"))
            weird=deepcopy(extended)
            weird["settings"]["checkpoint"]=str(f)
            with self.assertRaises(ValueError):
                replay(weird)
            self.assertEqual(read(f),extended)

    def test_panel_scope_and_reproduction(self):
        claim=read(DATA/"panel.json")
        self.assertTrue(replay_panel(claim))
        changed=deepcopy(claim)
        changed["history"][0]["result"]["radius"]="0"
        changed["hash"]=digest({k:v for k,v in changed.items() if k!="hash"})
        with self.assertRaises(ValueError):
            replay_panel(changed)
        with TemporaryDirectory() as tmp:
            panel=Panel(Path(tmp),47,"both")
            for a in (dict(cells=[dict(l=31,u=32,w=1)],q=5,budget=2),
                      dict(cells=[dict(l=6,u=8,w=1)],q=16,budget=1),
                      dict(cells=[dict(l=1,u=3,w=11)],q=4,budget=2)):
                with self.assertRaises(ValueError):
                    panel.dispatch("propose_cells",a)
            with self.assertRaises(ValueError):
                panel.dispatch("read_runtime_file",{})


class CertificateTests(TestCase):
    def test_tie_and_insufficient_information(self):
        data=analyze_box([(1,3)],[1],4,1,1)
        self.assertEqual(data["state"],"unresolved")
        self.assertEqual((data["optimistic"],data["robust"]),("1","3"))
        self.assertEqual(data["shifts"],[])
        self.assertEqual(analyze_box([(3,3)],[2],2,2,1)["state"],"certified")
        self.assertEqual(analyze_box([(3,3)],[2],2,1,1)["reason"],"insufficient_budget")
        self.assertEqual(analyze_box([(3,3)],[2],2,2,F(9,10))["reason"],"step_gap")

    def test_minimum_cost_and_smallest_radius_differ(self):
        p=analyze_box([(2,2),(1,1)],[1,1],0,2,1)
        self.assertEqual(p["shifts"],[[0,"2"]])
        self.assertEqual((p["robust"],p["achieved_upper"]),("0","1"))
        for bad in (dict(achieved_upper="0"),dict(shifts=[[False,"2"]]),dict(robust=True),
                    dict(cost_of_suspects=False),dict(shifts=[[0,"1/2"]])):
            with self.assertRaises(ValueError):
                check_plan([(2,2),(1,1)],[1,1],{**p,**bad})

    def test_large_fraction_and_signed_rounding(self):
        def f(a,b):
            return F(np.int64(a),np.int64(b))
        t=analyze_box([(f(1,3),f(2**32,3))],[1],f(2**52+1,2**52),1,f(3,2**52))
        self.assertEqual((t["optimistic"],t["state"]),("0","unresolved"))
        self.assertIs(type(exact(f(2,3)).numerator),int)
        self.assertEqual(outward("-1/3",True,3),"−0.333")
        self.assertEqual(outward("-1/3",False,3),"−0.334")

    def test_slope_intersections(self):
        rng=Random(3)
        for _ in range(95):
            psi=[rng.randint(-7,7) for _ in range(4)]
            flux=[rng.randint(-9,9) for _ in range(4)]
            rows=[(i,rng.randint(1,7),rng.randint(1,8),rng.randint(-80,80)) for i in range(4)]
            B=rng.randint(-4,4)
            good=[k for k in range(-60,61) if all(
                k*(den*flux[i]+num*(psi[i]-psi[1]))>=rhs-num*B for i,num,den,rhs in rows)]
            self.assertEqual(slopes(rows,psi,flux,1,B,60),(good[0],good[-1]) if good else None)

    def test_original_grids(self):
        report=read(DATA/"step.json")
        success=apply_case("331",report["result"])
        failed=apply_case("331",report["result"],step=F(3,1000))
        self.assertEqual(success["plan"]["shifts"],[[575,"1/1000"]])
        self.assertEqual(failed["plan"]["step_blocked"],[575])
        self.assertEqual(failed["plan"]["state"],"impossible")

    def test_alternative_proof(self):
        d=demonstration()
        self.assertTrue(d["after_hi"]*1000<=Q<d["before_hi"]*1000)
        proof=read(DATA/"tilt165.json.gz")
        self.assertEqual(verify(proof)["status"],"accept")
        proof["witnesses"][-1]["candidate"][95]+=Q
        with self.assertRaises(ValueError):
            verify(proof)

    def test_no_budget_no_false_decision(self):
        _,n,h=CASES["refine"]
        with TemporaryDirectory() as td:
            svc=ThermalService(Path(td))
            t=bounded_run(svc,n,h,initial=4,allow_tilt=False)
            self.assertEqual(verify(export(t))["status"],"unresolved")
            self.assertFalse(t.used_dense)


if __name__=="__main__":
    main()
