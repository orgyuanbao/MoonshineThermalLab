"""A second Moonshine experiment: compare operational policies without test labels."""
from __future__ import annotations
import argparse
from fractions import Fraction as F
import json
from pathlib import Path
import tempfile

from runtime import ROOT, require, dump
from controller import dispatcher, POLICIES, ResearchAgent
from boundary import BoundaryCache, kernel
from projection_study import samples
from lab import provider, SYSTEM, check_call

TOOL = "evaluate_policy"
DESIGN = {"type":"object","additionalProperties":False,
          "properties":{"policy":{"type":"string","enum":list(POLICIES)}},"required":["policy"]}
TASK = """请为一套误差认证程序选择起步策略。所有策略最终都要取得整数区间证明。每个候选先在开发集 original 的 256 个工况、三档网格上检验，工具只看认证记录，不能读取真值或新测试集。参考系数均为 5/13。
reference 立即认证；project 在常数与八个降阶基的边界空间投影后认证；cg1 或 cg2 固定迭代一或两步后认证；trace 先看边界近似区间，跨阈值才走一步，最多四步后必须认证；project_trace 先投影再做 trace。之后若区间仍跨阈值就按宽度迭代。
约束为零未决、无边界直接求解，平均每个预测至多半步 PCG。可行者先最小化总认证次数，再最小化 PCG 总步数，然后少投影，最后按名称升序。此为工作量目标，不代表墙钟时间。
请选择 4 到 6 个不同的策略实测，至少包含 reference、project 和 trace。每次结合前一回执更新下一步选择。最后说出建议及一个值得注意的失败，不要杜撰提速。"""
GRIDS = (24,48,96)


def evaluate(runtime, *, policy):
    require(policy in POLICIES,"Unknown policy")
    out = []
    for n,cache in runtime["caches"].items():
        agent=ResearchAgent(runtime["mgr"],cache,policy)
        steps,checks,unknown,dense,project,first_unknown,exceed=0,0,0,0,0,0,0
        for h in runtime["batch"]:
            t=agent.solve(h)
            steps += t.s.steps
            checks += t.checks
            unknown += int(t.state=="unresolved")
            dense += int(t.used_dense)
            project += int(t.projected)
            exceed += int(t.state=="exceed")
            first_unknown += int(next(e["state"] for e in t.log if e["kind"]=="certify")=="unresolved")
        out.append({"n":n,"cases":len(runtime["batch"]),"pcg":steps,"checks":checks,
                    "unknown":unknown,"dense":dense,"project":project,
                    "first_unresolved":first_unknown,"exceed":exceed})
    total = {k:sum(row[k] for row in out) for k in out[0] if k!="n"}
    total["eligible"]=total["unknown"]==total["dense"]==0 and 2*total["pcg"]<=total["cases"]
    return {"policy":policy,"per_grid":out,"total":total}


def setup(path):
    manager=dispatcher(path)
    data=samples()
    from moonshine.tools.registry import ToolDefinition
    manager.registry.register(ToolDefinition(name=TOOL,description="Run a policy on the old development inputs.",
        parameters=DESIGN,handler=evaluate,handler_name="policy_lab.evaluate",source="project",
        source_path=str(Path(__file__).resolve()),body="Measure integer checks and PCG steps without true labels."))
    return manager, {"mgr":manager, "mode":"research","batch":data["original"],
                "caches":{n:BoundaryCache(kernel.Geometry(n),data[f"V{n}"]) for n in GRIDS}}


def select(receipts):
    require(len(receipts)==len({r["policy"] for r in receipts}),"Duplicate policies")
    eligible = [r for r in receipts if r["total"]["eligible"]]
    def key(r):
        return (*(r["total"][k] for k in ("checks","pcg","project")),r["policy"])
    return min(eligible,key=key)["policy"]


def experiment(dest, model):
    dest=dest.resolve()
    dest.mkdir(parents=True,exist_ok=True)
    require(not any(dest.iterdir()),"Use a fresh output directory")
    mgr,rt=setup(dest/"temp-home")
    agent=provider(dest/"private",model)
    schema=mgr.schemas(mode="research",include=[TOOL])
    require([s["name"] for s in schema]==[TOOL],"Policy schema")
    report={"task":TASK,"system":SYSTEM,"requested_model":model,"history":[]}
    hist=report["history"]
    for k in range(7):
        obs=[r["result"] for r in hist]
        query=TASK+"\n已有实验\n"+json.dumps(obs,ensure_ascii=False)
        if k==6:
            query+="\n实验预算已用完，只输出总结。"
        reply=agent.generate(system_prompt=SYSTEM,messages=[{"role":"user","content":query}],
                             tool_schemas=schema if k<6 else [])
        raw=reply.raw_payload
        meta={key:raw.get(key) for key in ("call_number","model","status","usage","created_at",
                                          "elapsed_seconds","native_tool_audit","parsed_result")}
        if not reply.tool_calls:
            require(4<=len(hist)<=6 and {"reference","project","trace"}<={z["policy"] for z in obs},
                    "Incomplete policy experiment")
            report.update(selected=select(obs),conclusion=reply.content,final_call=meta)
            dump(dest/"session.json",report)
            print("Completed",len(hist),report["selected"],flush=True)
            return
        require(len(reply.tool_calls)==1 and reply.tool_calls[0].name==TOOL,"Invalid action")
        args=reply.tool_calls[0].arguments
        require(args["policy"] not in [x["policy"] for x in obs],"Duplicate policy")
        result=mgr.dispatch(TOOL,args,rt)
        hist.append({"arguments":args,"call":meta,"intention":reply.content,"result":result})
        dump(dest/"ongoing.json",report)
        print(args,result["total"],flush=True)
    raise RuntimeError("No final answer")


def replay(path):
    report=json.loads(Path(path).read_text(encoding="utf8"))
    require(report["task"]==TASK and report["system"]==SYSTEM,"Task mismatch")
    with tempfile.TemporaryDirectory() as temp:
        mgr,rt=setup(Path(temp))
        all_results = {}
        for i,row in enumerate(report["history"],1):
            check_call(row["call"],report["requested_model"],i)
            a=row["call"]["parsed_result"]
            require(row["call"]["call_number"]==i and a["content"]==row["intention"] and
                    len(a["tool_calls"])==1 and a["tool_calls"][0]["arguments"]==row["arguments"] and
                    a["tool_calls"][0]["name"]==TOOL, "Call record mismatch")
            res=mgr.dispatch(TOOL,row["arguments"],rt)
            require(row["result"]==res,"Policy result changed: "+res["policy"])
            require(res["policy"] not in all_results,"Duplicate")
            all_results[res["policy"]]=res
            print(res["policy"],res["total"],flush=True)
        require(4<=len(all_results)<=6 and {"project","reference","trace"}<=set(all_results),
                "Missing experiment")
        require(select(list(all_results.values()))==report["selected"],"Selection mismatch")
        check_call(report["final_call"],report["requested_model"],len(all_results)+1)
        require(report["final_call"]["parsed_result"]["content"]==report["conclusion"] and
                not report["final_call"]["parsed_result"]["tool_calls"],"Conclusion mismatch")
        print("模型建议",report["conclusion"],flush=True)
        # Complete the comparison if the model elected to stop early.
        for name in POLICIES:
            if name not in all_results:
                all_results[name]=mgr.dispatch(TOOL,{"policy":name},rt)
        require(select(list(all_results.values()))==report["selected"],"Untried policy wins")
    return list(all_results.values())


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",type=Path)
    parser.add_argument("--model",default="gpt-6.3-astra")
    parser.add_argument("--replay",type=Path,default=ROOT/"results/policy_session.json")
    args=parser.parse_args()
    if args.live:
        experiment(args.live,args.model)
    else:
        print("完整对照", select(replay(args.replay)))
