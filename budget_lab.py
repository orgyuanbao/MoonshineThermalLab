"""Moonshine counterexample lab for the K-cell correction problem."""
from __future__ import annotations
from itertools import combinations
from fractions import Fraction as F
import argparse
import json
from pathlib import Path
import tempfile
from runtime import ROOT,dump,require
from factor_tool import make_manager
from lab import SYSTEM,provider,check_call

TOOL="edit_game"
TRIPLE={"type":"array","minItems":3,"maxItems":3,
        "items":{"type":"integer","minimum":-20,"maximum":20}}
SCHEMA={"type":"object","required":["cells","budget"],"additionalProperties":False,
        "properties":{"cells":{"type":"array","minItems":2,"maxItems":6,"items":TRIPLE},
                      "budget":{"type":"integer","minimum":0,"maximum":6}}}
QUESTION="""已知每格真值只在区间 [l_i,u_i] 内，原有预测 P_i。允许任意改动至多 K 格，其余保留。
我们希望把对所有区间真值保证的最大逐格绝对误差降到最低，称此最优值 R_K。
候选猜想是原预测各格最坏偏差降序的第 K+1 项，若 K=N 则补零。
请设计 3 至 5 个不同的例子，至少一个在 0<K<N 时能推翻这个猜想。根据看到的反例猜出正确的一般公式，尝试检验不同机制和边界。每次只调用一次 edit_game，cells 的每行均为三个整数 [l,u,P]，l≤u；budget 为 K 且 K≤格数。工具枚举所有改动子集和各格的半整数候选值。最后给出任意实数区间下的公式和简短证明，并说如何在给定容差时改动最少的格子。"""


def game(runtime, *,cells,budget):
    require(type(budget) is int and 0<=budget<=len(cells)<=6 and len(cells)>=2,"Bad edit game")
    require(all(len(c)==3 and c[0]<=c[1] and all(type(z) is int and abs(z)<=20 for z in c)
                for c in cells),"Invalid intervals")
    n=len(cells)
    # Enumeration on the half grid is exact for integer endpoints: each
    # absolute-deviation V-shape has its minimum on this grid.
    old=[2*max(u-p,p-l) for l,u,p in cells]
    local=[min((max(2*u-z,z-2*l),z) for z in range(-40,41)) for l,u,p in cells]
    options=[]
    for k in range(budget+1):
        for ids in combinations(range(n),k):
            res=max(local[j][0] if j in ids else old[j] for j in range(n))
            z=tuple(local[j][1] if j in ids else 2*cells[j][2] for j in range(n))
            options.append((res,k,ids,z))
    best,k,ids,field=min(options)
    guess=(sorted(old,reverse=True)+[0])[budget]
    return {"subsets":len(options),"trial_values_per_cell":81,"radius":str(F(best,2)),
            "original_guess":str(F(guess,2)),"counterexample":guess!=best,
            "edited_indices_zero_based":list(ids),"one_output":[str(F(z,2)) for z in field]}


def setup(path):
    m=make_manager(path)
    from moonshine.tools.registry import ToolDefinition
    m.registry.register(ToolDefinition(name=TOOL,description="Check a finite interval-edit game by enumeration.",
        parameters=SCHEMA,handler=game,handler_name="budget_lab.game",source="project",
        source_path=str(Path(__file__).resolve()),body="Each row is [lower,upper,prediction]."))
    return m


def coverage(history):
    require(3<=len(history)<=5,"Incomplete interaction")
    require(any(0<r["arguments"]["budget"]<len(r["arguments"]["cells"]) and
                r["result"]["counterexample"] for r in history),"Missing interior counterexample")


def live(folder,model):
    folder=folder.resolve()
    folder.mkdir(parents=True,exist_ok=True)
    require(not any(folder.iterdir()),"Use a fresh folder")
    m=setup(folder/"temp-home")
    planner=provider(folder/"private",model)
    schema=m.schemas(mode="research",include=[TOOL])
    report={"task":QUESTION,"system":SYSTEM,"requested_model":model,"history":[]}
    history=report["history"]
    for k in range(6):
        evidence=[{"test":r["arguments"],"result":r["result"]} for r in history]
        text=QUESTION+"\n当前证据\n"+json.dumps(evidence)
        if k==5:
            text+="\n本轮只给最终结论。"
        reply=planner.generate(system_prompt=SYSTEM,messages=[{"role":"user","content":text}],
                               tool_schemas=schema if k<5 else [])
        raw=reply.raw_payload
        meta={key:raw.get(key) for key in ("call_number","model","status","usage","created_at",
                                           "elapsed_seconds","native_tool_audit","parsed_result")}
        if not reply.tool_calls:
            coverage(history)
            report.update(conclusion=reply.content,final_call=meta)
            dump(folder/"session.json",report)
            print("Completed",len(history),flush=True)
            return
        require(len(reply.tool_calls)==1 and reply.tool_calls[0].name==TOOL, "Unexpected game action")
        args=reply.tool_calls[0].arguments
        require(not any(row["arguments"]==args for row in history),"Repeated game")
        answer=m.dispatch(TOOL,args,{"mode":"research"})
        history.append({"arguments":args,"intention":reply.content,"result":answer,"call":meta})
        print(args,answer["radius"],answer["counterexample"],flush=True)
        dump(folder/"ongoing.json",report)
    raise RuntimeError("Session did not close")


def replay(path):
    from repair import robust_radius
    r=json.loads(Path(path).read_text(encoding="utf8"))
    require(r["system"]==SYSTEM and r["task"]==QUESTION,"Game task changed")
    coverage(r["history"])
    with tempfile.TemporaryDirectory() as temp:
        m=setup(Path(temp))
        for i,row in enumerate(r["history"],1):
            check_call(row["call"],r["requested_model"],i)
            args=row["arguments"]
            p=row["call"]["parsed_result"]
            require(len(p["tool_calls"])==1 and p["tool_calls"][0]["name"]==TOOL and
                    p["tool_calls"][0]["arguments"]==args and row["intention"]==p["content"],
                    "Unexpected model decision")
            answer=m.dispatch(TOOL,args,{"mode":"research"})
            require(answer==row["result"],"Game result changed")
            value,_=robust_radius([c[:2] for c in args["cells"]],[c[2] for c in args["cells"]],args["budget"])
            require(F(answer["radius"])==value,"Theorem failed")
            print(i,args,"候选",answer["original_guess"],"枚举",answer["radius"],"公式",str(value))
    check_call(r["final_call"],r["requested_model"],len(r["history"])+1)
    final=r["final_call"]["parsed_result"]
    require(not final["tool_calls"] and final["content"]==r["conclusion"],"Conclusion changed")
    print(r["conclusion"])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live",type=Path)
    p.add_argument("--model",default="gpt-6.3-astra")
    p.add_argument("--replay",type=Path,default=ROOT/"results/edit_session.json")
    args=p.parse_args()
    if args.live:
        live(args.live,args.model)
    else:
        replay(args.replay)
