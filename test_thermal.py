"""Tests for exact optimization, PDE enclosures, independent verification and control flow."""
from __future__ import annotations

from copy import deepcopy
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from runtime import ROOT
from minimax import (WEAK,STRONG,beta,formula,balanced_h,optimize,inverse_grid,
                     continuous_two,boundary_diagonal,apply,oracle)
from verify_math import assemble,solve,matvec
from boundary import BoundaryCache,separable,kernel,np
from certificate import Q,IntegerVerifier,status
from proofs import export,locate,pointwise
from verify_proof import verify
from repair import robust_radius,refine_goals,plan
from thermal_agent import ThermalService,CASES,rational
from budget_lab import game
from controller import ResearchAgent


def source(n):
    result=[]
    for j in range(n):
        for i in range(n):
            value=F(0)
            for a,strength in [(1,1),(3,2)]:
                def width(x):
                    return max(F(0),min(F(x+1,n),F(a+1,5))-max(F(x,n),F(a,5)))
                value+=strength*width(i)*width(j)
            result.append(value)
    return result


class ExactMathematics(unittest.TestCase):
    def test_known_values(self):
        self.assertEqual(balanced_h(F(1)),F(5,13))
        self.assertEqual(balanced_h(F(1,2)),F(5,17))
        self.assertEqual(balanced_h(F(0)),F(1,5))
        for n in [3,4,24,48,96,100000]:
            self.assertEqual(formula(n,F(5,13),F(1)),F(50*n+5,26*n+5))
            self.assertEqual(formula(n,WEAK,F(1)),F(98*n+5,50*n+5))

    def test_continuous_two(self):
        self.assertEqual(inverse_grid(2,(WEAK,STRONG,WEAK,STRONG))[0],
                         [F(v,100192) for v in (68691,25137,25137,11907)])
        for t in [F(0),F(1,2),F(1)]:
            b,record=continuous_two(beta(2,WEAK),t)
            self.assertEqual(b,1+F(2352,3131)*t)
            self.assertEqual(record["control_matrices"],81)
            self.assertEqual(record["coefficients_verified"],2304)

    def test_exchange_matches_formula(self):
        for n,t in product([2,3,4],(F(0),F(1,5),F(1,2),F(1))):
            x=optimize(n,t,STRONG)
            self.assertTrue(x["proved"])
            target=WEAK if n==2 else balanced_h(t)
            self.assertEqual(F(x["reference_h"]),target)
            for entry in x["rounds"]:
                r=entry["query"]
                h=tuple(map(F,r["h"]))
                residual=list(map(F,r["residual"]))
                self.assertEqual(matvec(assemble(n,h),list(map(F,r["error"]))),residual)
                self.assertEqual(matvec(assemble(n,[F(r["reference_h"])]*4),
                                         list(map(F,r["field"]))),residual)

    def test_nonuniform_lower_witnesses(self):
        for n in (3,4):
            h0=(F(1,4),F(1,3),F(1,2),F(7,10))
            s=sum(beta(n,z) for z in h0)/4
            d=boundary_diagonal(n,[WEAK]*4)
            z=apply(inverse_grid(n,(WEAK,)*4),boundary_diagonal(n,h0))
            self.assertEqual(sum(q*v for q,v in zip(z,d))/sum(d),s/beta(n,WEAK))
            self.assertGreater(max(z),s/beta(n,WEAK))
            v=[-F(1,2)]*(n*n)
            v[n+1]=F(1)
            values=[]
            for _ in range(4):
                r=matvec(assemble(n,h0),v)
                values.append(apply(inverse_grid(n,(STRONG,)*4),r)[n+1])
                l,r,b,t=h0
                h0=(t,b,l,r)
            self.assertEqual(sum(values)/4,1+F(1,2)*(1-s/beta(n,STRONG)))

    def test_two_nonuniform_rotation(self):
        n=2
        for t in [F(0),F(3,7),F(1)]:
            h0=(F(3,10),F(2,5),F(1),F(2))
            s=sum(beta(n,z) for z in h0)/4
            v=[F(1),-t,-t,-t]
            y=[]
            for _ in range(4):
                y.append(apply(inverse_grid(2,(WEAK,STRONG,WEAK,STRONG)),matvec(assemble(2,h0),v))[0])
                a,b,c,d=h0
                h0=(d,c,a,b)
            self.assertEqual(sum(y)/4,1+F(2352,3131)*t+(s-beta(2,WEAK))*(68691-62181*t)/50096)

    def test_changed_denominator_cannot_claim_domination(self):
        n=3
        v=[-F(1)]*9
        v[4]=F(1)
        r=matvec(assemble(3,[WEAK]*4),v)
        z=apply(inverse_grid(n,(F(5,13),)*4),r)
        self.assertGreater(formula(n,F(5,13),F(1))*max(map(abs,z)),formula(n,WEAK,F(1)))

    def test_numpy_budget_large_integers(self):
        r,z=robust_radius([(np.int64(-2**62),np.int64(2**62))],[0],1)
        self.assertEqual((r,z),(2**62,[0]))

    def test_minimum_edit_formula(self):
        cells=[[-1,2,3],[0,0,2],[-4,4,0],[3,6,4],[0,9,12]]
        for row in product(cells,repeat=3):
            for k in range(4):
                answer=game(None,cells=row,budget=k)
                opt,z=robust_radius([a[:2] for a in row],[a[2] for a in row],k)
                self.assertEqual(opt,F(answer["radius"]))
                self.assertEqual(opt,max(max(abs(x-a[0]),abs(x-a[1])) for x,a in zip(z,row)))
                self.assertLessEqual(sum(x!=a[2] for x,a in zip(z,row)),k)


class PDE(unittest.TestCase):
    def test_exact_signed_enclosures(self):
        rng=np.random.default_rng(9301)
        for n in (3,4,5):
            g=kernel.Geometry(n)
            cert=IntegerVerifier(g)
            for h in ([.2]*4,[5.]*4,[.2,5.,1.,1.75],rng.uniform(.2,5,4)):
                h=list(map(float,h))
                a=assemble(n,list(map(F.from_float,h)))
                sol=solve(a,source(n))
                self.assertEqual(sum(source(n)),F(3,25))
                p=rng.normal(0,.02,n*n)
                exact=max(abs(z-F.from_float(float(v))) for z,v in zip(sol,p))
                for x in [rng.normal(0,.002,n*n),np.array(list(map(float,sol)))]:
                    check=cert.enclose(h,p,x)
                    self.assertLessEqual(F(check.lo,Q),exact)
                    self.assertGreaterEqual(F(check.hi,Q),exact)
                    a0,b0=check.curvature_lower,check.curvature_upper
                    for i,v in enumerate(sol):
                        base=round(F.from_float(float(x[i]))*Q)
                        self.assertLessEqual(base+check.shift_lower-a0*int(cert.phi[i]),v*Q)
                        self.assertGreaterEqual(base+check.shift_upper+b0*int(cert.phi[i]),v*Q)

    def test_exact_threshold_and_numpy_scalars(self):
        self.assertEqual(status(1,Q//8,F(1,8)),"accept")
        self.assertEqual(status(Q//8,Q//8+1,F(1,8)),"unresolved")
        self.assertEqual(status(Q//8+1,Q,F(1,8)),"exceed")
        t=F(np.int64(1),np.int64(1000))
        self.assertEqual(status(np.int64(3*Q),np.int64(3*Q),t),"exceed")
        self.assertEqual(status(0,Q//1000,t),"accept")
        self.assertRaises(ValueError,status,3,2,t)
        self.assertRaises(ValueError,rational,"1e999")

    def test_harmonic_lift_and_schur(self):
        rng=np.random.default_rng(424)
        for n in (3,4,9,24,48,96,100):
            g=kernel.Geometry(n)
            basis=rng.normal(size=(n*n,3))
            c=BoundaryCache(g,basis)
            a=rng.normal(size=4*n-4)
            x=c.extend(a)
            h=[5/13]*4
            y=g.action(h,x)
            self.assertLess(np.max(abs(y[c.B]-c.S@a)),2e-11)
            self.assertLess(np.max(abs(y.reshape(n,n)[1:-1,1:-1])),2e-11)
            self.assertLess(np.max(abs(c.G@(c.S@a)-a)),5e-11)
            real=[.2,2.376,5.,1.]
            s=c.state(real)
            s.direct()
            sol=kernel.full_solve(g,real)[0]
            self.assertLess(np.max(abs(sol-s.candidate())),1e-9)
            self.assertLess(np.max(abs(sol-separable(g,real))),1e-9)

    def test_custom_reference_regression(self):
        g=kernel.Geometry(3)
        c=BoundaryCache(g,np.eye(9)[:,:1],F(5))
        s=c.state([.2]*4)
        err=max(abs(kernel.full_solve(g,s.h)[0]-s.pred))
        self.assertGreater(err,.16)
        self.assertGreaterEqual(s.norm_factor(),err)

    def test_controlled_overflow_guard(self):
        g=kernel.Geometry(24)
        z=np.zeros(24**2)
        self.assertRaises(ValueError,IntegerVerifier(g).enclose,[1.]*4,z,z+17.)
        self.assertRaises(ValueError,IntegerVerifier(g).enclose,[1.]*4,z,(-1.)**np.arange(z.size)*16)
        self.assertRaises(ValueError,IntegerVerifier(g).enclose,[.1]*4,z,z)


class Interaction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.api=ThermalService(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_no_online_full_solve(self):
        for case,(_,n,h) in CASES.items():
            with patch.object(kernel,"full_solve",side_effect=AssertionError("answer leaked")):
                t=self.api.run(n,h)
                self.assertEqual(t.state,"exceed" if case=="exceed" else "accept")
                self.assertTrue(t.ready())
                self.assertLessEqual(t.s.steps,24)
                self.assertFalse(t.used_dense)

    def test_proof_is_portable_and_rejects_damage(self):
        _,n,h=CASES["exceed"]
        t=self.api.run(n,h)
        p,loc=refine_goals(self.api.agents[n],t,want_peak=True)
        self.assertEqual((loc["x"],loc["y"]),(24,24))
        self.assertEqual(p.forced,len(p.edits))
        self.assertEqual(len(p.edits),1)
        obj=json.loads(json.dumps(export(t,p)))
        self.assertEqual(verify(obj)["status"],"exceed")
        for change in ("candidate","peak","repair","upper","status"):
            bad=deepcopy(obj)
            if change=="candidate":
                bad["witnesses"][0]["candidate"][23]+=Q
            elif change=="peak":
                bad["location"]["x"]=1
            elif change=="repair":
                bad["repair"]["edits"][0][1]=0
            elif change=="upper":
                bad["hi"]-=2
            else:
                bad["status"]="accept"
            self.assertRaises(ValueError,verify,bad)

    def test_forged_counts_and_precision(self):
        _,n,h=CASES["exceed"]
        t=self.api.run(n,h)
        p=plan(t)
        correct=export(t,p)
        for mode in ("unchanged","negative","target","overcount"):
            fake=deepcopy(correct)
            fake["repair"]["state"]="sufficient"
            if mode=="unchanged":
                fake["repair"]["edits"].append([47,int(fake["prediction"][47]*Q)])
                fake["repair"]["possible"]+=1
            elif mode=="negative":
                fake["repair"]["forced"]=-1
            elif mode=="target":
                fake["target"]="-1"
                fake["goal_met"]=False
            else:
                fake["repair"]["possible"]+=3
            self.assertRaises(ValueError,verify,fake)

    def test_budget_and_dense(self):
        _,n,h=CASES["refine"]
        a=self.api.run(n,h,budget=0,dense=False)
        self.assertEqual(a.state,"unresolved")
        self.assertFalse(a.used_dense)
        b=self.api.run(n,h,budget=0,dense=True)
        self.assertTrue(b.used_dense)
        self.assertEqual(b.state,"accept")
        c=self.api.run(n,h,budget=0,target=F(1,10**17))
        self.assertFalse(c.ready())
        self.assertTrue(c.used_dense)
        self.assertRaises(ValueError,self.api.run,n,h,F(1,1000),99)

    def test_precision_monotonicity(self):
        for _,n,h in CASES.values():
            t=self.api.run(n,h,target=F(1,10**8))
            certs=[r for r in t.log if r["kind"]=="certify"]
            self.assertTrue(t.ready())
            self.assertTrue(all(a["lo"]<=b["lo"]<=b["hi"]<=a["hi"] for a,b in zip(certs,certs[1:])))
            self.assertLessEqual((t.hi-t.lo)*10**8,Q)

    def test_ambiguous_peak(self):
        n=96
        t=self.api.run(n,self.api.data["original"][117],target=F(1,10**8))
        self.assertEqual(locate(t)["possible_count"],2)
        _,z=refine_goals(self.api.agents[n],t,want_peak=True,want_edits=False)
        self.assertTrue(z["unique"])
        self.assertGreater(z["gap"],0)
        self.assertEqual((z["x"],z["y"]),(96,27))

    def test_domain_guards(self):
        for h in ([.2]*3,[.2,1,2,6],[np.nan]*4,[np.inf]*4):
            self.assertRaises(ValueError,self.api.run,24,h)
        self.assertRaises(ValueError,self.api.run,32,[1.]*4)
        self.assertRaises(ValueError,robust_radius,[(4,1)],[5],0)


if __name__=="__main__":
    unittest.main(verbosity=2)
