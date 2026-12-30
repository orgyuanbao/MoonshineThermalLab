"""Regression tests for active counterexamples, exact designs and deployment."""
from fractions import Fraction as F
from pathlib import Path
import tempfile
import unittest
import numpy as np

from runtime import ROOT
from verify_proof import read
from verify_questions import verify, verify_tree, verify_three, fingerprint, atoms, predictions, all_rules
from discovery import challenge, diagnose, schedule
from discovery.challenger import Challenger
from discovery.challenge_study import grade
from discovery.problems import Trial, designs
from discovery.grammar import language, predict, tabulate
from discovery.semantics import groups, representatives, canonical_map, micro_domain, micro_predictions
from discovery.environment import WORLDS, cartesian, measure
from discovery.explain import witness, explanation
from discovery.session import run as fixed_pool
from discovery.edits import reviewed_expression

DATA=ROOT/"results"/"counterexample"


def load(name):
    return read(DATA/(name+".json"))


def sign(obj):
    obj["digest"]=fingerprint({k:v for k,v in obj.items() if k!="digest"})
    return obj


class SmallInputs(unittest.TestCase):
    def test_semantic_partition(self):
        self.assertEqual((len(language()),len(groups())),(7861,6432))
        c=canonical_map()
        self.assertFalse(c.flags.writeable)
        self.assertTrue(np.array_equal(c,c[c]))
        matrix=tabulate(designs(9754,192,large=True))
        self.assertTrue(np.array_equal(matrix,matrix[c]))

    def test_domain_and_invariance(self):
        pool=micro_domain()
        self.assertEqual(len(pool),len(set(pool)))
        self.assertEqual(sum(len(t.cells)==1 for t in pool),225)
        a=micro_predictions()
        self.assertEqual(a.shape,(7861,11025))
        self.assertFalse(a.flags.writeable)
        for i in range(0,len(a),256):
            self.assertTrue(np.array_equal(a[i:i+256],a[canonical_map()[i:i+256]]))

    def test_step_three_matters(self):
        by_name={r.code:r for r in language()}
        x,y=[by_name["peak(|G-"+e+"|)"] for e in ("GL","GU")]
        t=Trial(((0,2,1),),3,1)
        self.assertEqual((predict(x,t),predict(y,t)),(2,0))
        for q in (1,2):
            t=Trial(((0,2,1),),q,1)
            self.assertEqual(predict(x,t),predict(y,t))

    def test_measure_twice(self):
        for t in micro_domain():
            for w in WORLDS:
                self.assertEqual(measure(t,w),cartesian(t,w))

    def test_same_pool_new_input(self):
        old=fixed_pool("both",seed=45,count=32)
        demo=load("demo")
        self.assertEqual(old["history"],demo["history"])
        self.assertEqual(old["result"]["status"],"pool_agreement")
        self.assertEqual([r["survivors"] for r in old["history"]],[536,88,30,18,15])
        winner=next(r for r in language() if r.code==old["result"]["selected"])
        t=Trial(((-1,0,1),),1,1)
        self.assertEqual((predict(winner,t),measure(t,"both")),(0,2))

    def test_real_probes(self):
        demo=load("demo")
        self.assertTrue(challenge.replay(demo))
        p,q=demo["probes"]
        self.assertEqual(p["class_votes2"],{str(k):3 for k in range(5)})
        self.assertEqual((p["classes"],q["classes"]),(3,1))
        self.assertEqual([witness(e,"both")["shifts2"] for e in (p,q)],[(0,),(0,-2)])
        self.assertTrue("下调" in explanation(q,"both"))
        self.assertEqual(demo["result"]["selected"],reviewed_expression("both"))
        p["conjectures"][0]["prediction2"]=p["observed2"]
        with self.assertRaises(ValueError):
            challenge.replay(demo)

    def test_budget_and_missing_class(self):
        self.assertEqual(challenge.run(extra=0)["result"]["status"],"unresolved")
        self.assertEqual(challenge.run(extra=1)["result"]["classes"],3)
        with self.assertRaises(ValueError):
            challenge.run(extra=-1)
        learner=Challenger([0,1,2,3],"origin")
        ix,key=learner.propose()
        with self.assertRaises(ValueError):
            learner.propose()
        for wrong in ((ix,1,"0"*64),(ix+1,2,key),(ix,True,key)):
            with self.assertRaises(ValueError):
                learner.observe(*wrong)
        learner.observe(ix,100,key)
        self.assertEqual(learner.result()["status"],"refuted")
        with self.assertRaises(ValueError):
            learner.observe(ix,100,key)

    def test_identical_formulas_do_not_vote_twice(self):
        same=next(ids for ids in groups() if len(ids)>10)
        a=Challenger(same,"root")
        self.assertEqual(a.status(),"unique_class")
        self.assertEqual(len(representatives(a.ids)),1)
        with self.assertRaises(ValueError):
            a.propose()

    def test_all_strategies_share_prefix(self):
        demo=load("demo")
        for policy in ("balanced","raw","random","joint"):
            r=challenge.run(policy=policy)
            self.assertEqual(r["history"],demo["history"])
            self.assertEqual(r["result"]["classes"],1)

    def test_tool_rejects_uncommitted_or_repeated_use(self):
        with tempfile.TemporaryDirectory() as td:
            lab=challenge.MicroLab("both",1,Path(td))
            nav=diagnose.Navigator(diagnose.policy_tree())
            idx,key=nav.propose()
            with self.assertRaises(ValueError):
                lab.query(idx,key)
            lab.register(nav.waiting[0])
            with self.assertRaises(ValueError):
                lab.query(idx,"a"*64)
            nav.observe(*lab.query(idx,key))
            with self.assertRaises(ValueError):
                lab.query(idx,key)
            nav.propose()
            with self.assertRaises(ValueError):
                lab.register(nav.waiting[0])


class Certification(unittest.TestCase):
    def test_standard_library_certificates(self):
        self.assertEqual(verify(load("seven"))["minimum"],7)
        self.assertEqual(verify_tree(load("tree"))["minimum_depth"],4)

    def test_rehashed_false_proof(self):
        proof=load("seven")
        proof["tests"][0]["answers2"]["both"]+=1
        with self.assertRaises(ValueError):
            verify(sign(proof))
        tree=load("tree")
        tree["tree"]["next2"]["0"]={}
        with self.assertRaises(ValueError):
            verify_tree(sign(tree))
        tree=load("tree")
        tree["worlds"]["free"]["disjoint"][0]["count"]+=1
        with self.assertRaises(ValueError):
            verify_tree(sign(tree))

    def test_same_root_real_branches(self):
        paths=load("paths")
        self.assertEqual(set(paths),set(WORLDS))
        second=set()
        for w,r in paths.items():
            self.assertTrue(diagnose.replay(r))
            self.assertEqual(r["settings"]["world"],w)
            self.assertEqual(r["result"]["queries"],4)
            self.assertEqual(r["result"]["selected"],reviewed_expression(w))
            self.assertEqual(r["history"][0]["index"],4837)
            self.assertEqual(r["result"]["classes"],1)
            second.add(r["history"][1]["index"])
            manual=diagnose.run(None,answers2=[e["observed2"] for e in r["history"]])
            self.assertEqual(manual["history"],r["history"])
        self.assertEqual(len(second),3)

    def test_accept_human_or_disagreement(self):
        r=diagnose.run(None,answers2=[4,4,2])
        self.assertEqual(r["pending"]["index"],4067)
        self.assertIsNone(r["tool"])
        self.assertEqual(r["result"]["status"],"unresolved")
        r=diagnose.run(None,answers2=[0])
        self.assertTrue(r["history"][0]["left_tree"])
        self.assertEqual(r["pending"]["method"],"fallback")
        r=diagnose.run(None,answers2=[200])
        self.assertEqual(r["result"]["status"],"refuted")
        self.assertIsNone(r["result"]["selected"])
        for args in ([4,4,2,2,2],[True],[-1]):
            with self.assertRaises(ValueError):
                diagnose.run(None,answers2=args)

    def test_certification_only_after_review(self):
        r=load("paths")["both"]
        for step,b,state in ((1,1,"impossible"),(1,2,"certified"),(3,2,"impossible")):
            item=schedule.deploy(r,"331",F(step,1000),2,b)["grid"]
            self.assertEqual(item["plan"]["state"],state)
        for trial in [diagnose.run(budget=2),load("paths")["priced"]]:
            with self.assertRaises(ValueError):
                schedule.deploy(trial,"331",F(1,1000),2,2)
        r["history"][0]["observed2"]=0
        with self.assertRaises(ValueError):
            schedule.deploy(r,"331",F(1,1000),2,2)

    def test_large_design_and_independent_predictor(self):
        wide=load("three")
        self.assertEqual(verify_three(wide)["unique_omissions"],[0,1,2])
        self.assertEqual(atoms(4,4,1,1)["GL"],0)
        trials=schedule.fixed_trials("three")
        table=tabulate(trials)
        rules=all_rules()
        for i,t in enumerate(trials):
            values=predictions((t.cells,t.q,t.budget),rules)
            self.assertEqual([values[r.code] for r in language()],table[:,i].tolist())
        damaged=load("three")
        damaged["design_count"]=damaged["offline_evaluations"]=1
        with self.assertRaises(ValueError):
            verify_three(sign(damaged))
        wide["tests"][1]["answers2"]["step"]+=1
        with self.assertRaises(ValueError):
            verify_three(sign(wide))

    def test_global_lower_bound_identities(self):
        for l in range(-100,101):
            for u in range(l,101):
                left=abs(abs(l+u)-abs(2*l))
                right=abs(abs(l+u)-abs(2*u))
                self.assertEqual(max(left,right),u-l)

    def test_select_plan_under_constraints(self):
        for scope,batch,name,count in [("micro",True,"seven",7),("micro",False,"tree",4),
                                      ("full",True,"three",3),("full",False,"three",3)]:
            self.assertEqual(schedule.strategy(scope,batch),name)
            report=schedule.run("both",scope,batch)
            self.assertTrue(schedule.replay(report))
            self.assertEqual(report["result"]["queries"],count)
            self.assertEqual(report["result"]["classes"],1)
            self.assertEqual(report["result"]["selected"],reviewed_expression("both"))
            case=schedule.deploy(report,"331",F(1,1000),2,2)["grid"]
            self.assertEqual(case["plan"]["state"],"certified")
            self.assertEqual(case["plan"]["shifts"],[[575,"1/1000"]])
        with self.assertRaises(ValueError):
            schedule.strategy("elsewhere",True)

    def test_fixed_questions_do_not_use_answers(self):
        reports=[schedule.run(w) for w in WORLDS]
        self.assertEqual(len(set(r["fixed_before_first_query"] for r in reports)),1)
        for w,report in zip(WORLDS,reports):
            self.assertEqual(report["result"]["selected"],reviewed_expression(w))
            self.assertEqual(report["result"]["classes"],1)
        reports[0]["history"][0]["observed2"]=0
        with self.assertRaises(ValueError):
            schedule.replay(reports[0])

    def test_recompute_paired_scores(self):
        result=grade(DATA)
        self.assertEqual(result,load("score"))
        self.assertEqual(result["pairs"],256)
        self.assertEqual(result["by_budget"]["joint"]["3"]["identified"],256)
        self.assertEqual(result["by_budget"]["balanced"]["0"]["perfect"],254)


if __name__=="__main__":
    unittest.main(verbosity=2)
