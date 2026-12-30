"""Offline CLI for deciding thermal error, locating a peak and researching a minimax bound."""
from __future__ import annotations
import argparse
from fractions import Fraction as F
import json
from pathlib import Path
import tempfile
from runtime import ROOT, require
from boundary import BoundaryCache, kernel
from controller import dispatcher, ResearchAgent, DEFAULT_TAU, LIMIT
from certificate import Q
from proofs import locate, save_proof
from repair import refine_goals
from projection_study import samples
from minimax import optimize

CASES={
    "accept":("新样本第 518 组",96,[0.30003016622038614,0.5849754029259447,0.6424560721634134,0.3101887769901761]),
    "exceed":("新样本第 331 组",24,[0.3432904678870714,0.2156347371289296,1.5341253208733558,0.21250227202320043]),
    "refine":("原始样本第 165 组",96,[1.4359211965276741,4.896166458922575,1.8428514498900939,4.038370939563764])
}
WORDS={"accept":"通过","exceed":"超标","unresolved":"未判定"}


def rational(token):
    if not 1<=len(token)<=32 or not set(token)<=set("-+0123456789eE./"):
        raise ValueError("请填写十进制数或分数")
    if "e" in token.lower() and abs(int(token.lower().split("e")[-1]))>100:
        raise ValueError("指数超出范围")
    return F(token)


def decimal_out(k, up=False, places=12):
    scale=10**places
    value=(int(k)*scale+(Q-1 if up else 0))//Q
    return f"{value//scale}.{value%scale:0{places}d}"


def interval(a,b,places=12):
    return f"[{decimal_out(a,False,places)}, {decimal_out(b,True,places)}]"


class ThermalService:
    """Independent sessions sharing read-only grid caches. Live LLM access is separate."""
    def __init__(self,home):
        self.mgr=dispatcher(home)
        self.data=samples()
        self.agents={}

    def run(self, n, h, tau=DEFAULT_TAU, budget=LIMIT, target=None, dense=True):
        require(type(n) is int and n in (24,48,96),"网格边长请选择 24、48 或 96")
        if n not in self.agents:
            cache=BoundaryCache(kernel.Geometry(n),self.data[f"V{n}"])
            self.agents[n]=ResearchAgent(self.mgr,cache,"trace")
        return self.agents[n].solve(h,tau=tau,budget=budget,target=target,
                                    allow_dense=dense,store=True)


def explain(t):
    r=t.point()
    lines=[f"网格 {r['n']} × {r['n']}    容差 {r['tau']}    参考系数 {r['reference']}"]
    k=0
    for e in r["actions"]:
        if e["kind"]=="trace":
            l,u=e["estimate"]
            lines.append(f"第 {k} 步的边界估计   [{l:.10f}, {u:.10f}]    仅用于选下一步")
        elif e["kind"]=="pcg":
            k+=e["steps"]
        elif e["kind"]=="dense":
            lines.append("切换到边界矩阵直接求解")
        elif e["kind"]=="certify":
            lines.append(f"第 {k} 步的核验区间   {interval(e['lo'],e['hi'])}    "+WORDS[e["state"]])
    lines.append(f"结论    {WORDS[t.state]}    边界迭代 {t.s.steps} 步    整数核验 {t.checks} 次")
    if not t.ready():
        lines.append("尚未达到目标。请提高迭代预算或复核临界工况。")
    loc=locate(t)
    if loc["unique"]:
        sign="低估" if loc["sign"]>0 else "高估"
        lines.append(f"最大绝对误差唯一落在第 {loc['x']} 列、第 {loc['y']} 行（从左下角起算），预测{sign}。")
    else:
        lines.append(f"最大绝对误差仍有 {loc['possible_count']} 个候选格。可选择精细模式继续缩小范围。")
    return "\n".join(lines)


def search(n,t,start):
    result=optimize(n,t,start)
    require(result["proved"],"Rational gap did not close")
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    s=sub.add_parser("search",help="Exact reference search")
    s.add_argument("--n",type=int,choices=(2,3,4),default=3)
    s.add_argument("--rho",type=rational,default=F(1))
    s.add_argument("--start",type=rational,default=F(1))
    s.add_argument("--json",action="store_true")
    c=sub.add_parser("check",help="Certify a prediction and locate the peak error")
    choice=c.add_mutually_exclusive_group()
    choice.add_argument("--case",choices=list(CASES),default="accept")
    choice.add_argument("--h",type=float,nargs=4,metavar=("LEFT","RIGHT","BOTTOM","TOP"))
    c.add_argument("--n",type=int,choices=(24,48,96))
    c.add_argument("--tau",type=rational,default=DEFAULT_TAU)
    c.add_argument("--budget",type=int,default=LIMIT)
    c.add_argument("--no-dense",action="store_true")
    c.add_argument("--width",type=rational,help="Optional maximum error-interval width, e.g. 1e-8")
    c.add_argument("--proof",type=Path,help="New output path ending in .json or .json.gz")
    c.add_argument("--repair",action="store_true",help="Certify and correct a minimum number of cells")
    c.add_argument("--locate",action="store_true",help="Continue until the peak is unique or the budget ends")
    c.add_argument("--field",type=Path,help="Save the corrected field as a new CSV, first row is the bottom")
    c.add_argument("--json",action="store_true")
    args=p.parse_args()
    if args.mode=="search":
        x=search(args.n,args.rho,args.start)
        if args.json:
            print(json.dumps(x,ensure_ascii=False))
        else:
            for i,z in enumerate(x["rounds"],1):
                a=z["query"]
                print(f"第 {i} 轮    参考 h = {a['reference_h']}    端点最坏倍数 {a['ratio']}    已知下界 {z['lower']}")
            print("最优参考",x["reference_h"],"连续区间最坏倍数",x["upper"])
        return
    _,n,h=CASES[args.case]
    if args.proof and args.proof.exists():
        p.error("证书路径已存在，请另选一个文件名")
    with tempfile.TemporaryDirectory() as temp:
        if args.field and (not args.repair or args.field.exists() or args.field.suffix.lower()!=".csv"):
            p.error("导出修正场需要 --repair 和一个新的 .csv 文件名")
        service=ThermalService(Path(temp))
        t=service.run(args.n or n,args.h if args.h is not None else h,
                      args.tau,args.budget,args.width,not args.no_dense)
        fix=None
        if args.locate or args.repair:
            fix,_=refine_goals(service.agents[t.s.cache.n],t,want_peak=args.locate,want_edits=args.repair)
        valid=fix is not None and fix.state!="unresolved"
        if args.proof:
            save_proof(args.proof,t,fix if valid else None)
        if args.field:
            if not valid:
                p.error("尚未得到满足容差的修正场")
            from boundary import np
            args.field.parent.mkdir(parents=True,exist_ok=True)
            np.savetxt(args.field,fix.field(t).reshape(t.s.cache.n,-1),delimiter=",",fmt="%.17g")
        if args.json:
            print(json.dumps({**t.point(),"location":locate(t),"repair":fix.record() if fix else None},ensure_ascii=False,allow_nan=False))
        else:
            print(explain(t))
            if valid:
                tag="已证明最少" if fix.state=="minimum" else "已证可行，最少数量待定"
                print(f"修正 {len(fix.edits)} 格（{tag}），修正后最大误差 ≤ {decimal_out(fix.max_error_units,True)}")
            elif fix:
                print("现有区间不能保证修正结果，未输出修正场。")
            if args.proof:
                print("已核验证书",args.proof.resolve())


if __name__=="__main__":
    try:
        main()
    except (ValueError,ArithmeticError,ZeroDivisionError) as error:
        raise SystemExit(str(error))
