"""Moonshine-backed mathematical searches. A live model suggests experiments only."""
from __future__ import annotations

import argparse
from fractions import Fraction as F
import json
from pathlib import Path
import tempfile

from runtime import ROOT, dump, require
from minimax import exchange
from factor_tool import make_manager

NAME = "search_reference"
RATIOS = ["0", "1/10", "1/5", "1/3", "1/2", "3/4", "1"]
SCHEMA = {"type":"object","additionalProperties":False,"required":["n","rho","start"],
          "properties":{"n":{"type":"integer","minimum":2,"maximum":4},
                        "rho":{"type":"string","enum":RATIOS},
                        "start":{"type":"string","enum":["1/5","1/3","1","5"]}}}
GOAL = """方板 n×n 四邻接图拉普拉斯 K，A(h)=K+diag(d)，实际四边 h 各在 [1/5,5]，每面贡献 β(h)=2h/(2n+h)，角格累加。
允许选一个固定的四边相同的参考 h0。v=A(h0)^{-1}r，实际误差 e=A(h)^{-1}r。
约束 v 正负两峰的较小幅值≤rho 倍的较大幅值，单号场也算。目标最小化最坏 ||e||∞/||v||∞。
工具用分数交换法精确优化实际 h 在强弱端点组合时的参考选择，返回最坏向量，line 是目标值关于 β(h0) 的截距和斜率。
请根据已有证据设计 4 到 6 次互不重复的实验，覆盖 n=2、3、4，包含 rho=1 和至少一个严格介于 0 与 1 的 rho。
比较网格与峰比的作用，寻找统一猜想并主动检验其例外，结束时提出连续区间证明思路。"""
SYSTEM = """只输出中文实验目的与一个工具调用，结束时只输出简短研究结论。工具由 Moonshine 分派。
不要运行本地命令或读任何文件。把工具给出的端点域数值、你作出的猜想和已证明的事实区分开。"""


def search(runtime, *, n, rho, start):
    require(type(n) is int and n in (2,3,4) and rho in RATIOS and
            start in SCHEMA["properties"]["start"]["enum"], "Invalid design")
    records=exchange(n,F(rho),F(start))
    last=records[-1]
    require(last["query"]["ratio"] == last["lower"], "The dual gap did not close")
    return {"domain":"16 endpoint tuples; continuous reference",
            "reference":last["query"]["reference_h"], "ratio":last["lower"], "cuts":records}


def manager_for(folder):
    manager = make_manager(folder)
    from moonshine.tools.registry import ToolDefinition
    manager.registry.register(ToolDefinition(
        name=NAME, description="Choose n,rho and starting h0; minimize the vertex worst case.",
        parameters=SCHEMA,handler=search,handler_name="lab.search",source="project",
        source_path=str(Path(__file__).resolve()),body="Return rational primal and lower witnesses."))
    return manager


def brief(rec):
    obs=rec["result"]
    return {"test":rec["arguments"], "optimal_vertex_h":obs["reference"],"minimax":obs["ratio"],
            "history":[{k:s["query"][k] for k in ("reference_h","ratio","line","h","field","target")}
                       for s in obs["cuts"]]}


def provider(folder,model):
    from integration.codex_provider import CodexCLIProvider

    class Planner(CodexCLIProvider):
        def _audit_events(self,events):
            clean=[]
            before=True
            notice=(f"Configured service tier `ultrafast` is not advertised as supported for model "
                    f"`{self.model}` and will be omitted from requests.")
            for event in events:
                if event.get("type")=="turn.started":
                    before=False
                item=event.get("item") or {}
                if (before and event.get("type")=="item.completed" and item.get("type")=="error"
                        and item.get("message")==notice):
                    continue
                clean.append(event)
            return super()._audit_events(clean)
    return Planner(evidence_root=folder, model=model,max_calls=7,timeout_seconds=200,role="anchor")


def experiment(mgr, args, history):
    require(set(args)=={"n","rho","start"}, "Unexpected experiment")
    require(all((r["arguments"]["n"],r["arguments"]["rho"])!=(args["n"],args["rho"]) for r in history),
            "Duplicate experiment")
    result=mgr.dispatch(NAME,args,{"mode":"research"})
    require(result.get("domain") and result.get("cuts"),"Missing tool receipt")
    return result


def live(dest,model):
    dest=dest.resolve()
    dest.mkdir(parents=True,exist_ok=True)
    require(not any(dest.iterdir()),"Use a fresh result folder")
    manager=manager_for(dest/"temp-home")
    planner=provider(dest/"private",model)
    schema=manager.schemas(mode="research",include=[NAME])
    require([s["name"] for s in schema]==[NAME],"Tool registration")
    report={"requested_model":model,"system":SYSTEM,"task":GOAL,"transport":"CodexCLIProvider",
            "dispatcher":"Moonshine ToolManager.dispatch", "history":[]}
    history=report["history"]
    for k in range(7):
        query = GOAL+"\n本次已核实的回执\n"+json.dumps([brief(r) for r in history],ensure_ascii=False)
        if k==6:
            query+="\n已用完工具预算，本轮只给结论。"
        reply=planner.generate(system_prompt=SYSTEM,messages=[{"role":"user","content":query}],
                               tool_schemas=schema if k<6 else [])
        raw=reply.raw_payload
        meta={key:raw.get(key) for key in ("call_number","model","status","usage","created_at",
                                           "elapsed_seconds","native_tool_audit","parsed_result")}
        if not reply.tool_calls:
            valid_design(history)
            report.update(conclusion=reply.content,final_call=meta)
            dump(dest/"session.json",report)
            print("Completed",len(history),"experiments",flush=True)
            return
        require(len(reply.tool_calls)==1 and reply.tool_calls[0].name==NAME,"Unexpected tool")
        args=reply.tool_calls[0].arguments
        result=experiment(manager,args,history)
        history.append({"arguments":args,"intention":reply.content,"result":result,"call":meta})
        dump(dest/"ongoing.json",report)
        print(args,result["reference"],result["ratio"],flush=True)
    raise RuntimeError("No final response")


def check_call(meta,model,k):
    require(meta["model"]==model and meta["status"]=="accepted" and
            meta["native_tool_audit"]=="passed" and meta["call_number"]==k,
            "Missing successful model-only call receipt")


def valid_design(history):
    tests=[r["arguments"] for r in history]
    require(4<=len(tests)<=6 and {r["n"] for r in tests}=={2,3,4} and
            any(r["rho"]=="1" for r in tests) and any(0<F(r["rho"])<1 for r in tests),
            "Coverage requirements not met")


def replay(path):
    report=json.loads(Path(path).read_text(encoding="utf8"))
    require((report["task"],report["system"])==(GOAL,SYSTEM),"Different research task")
    with tempfile.TemporaryDirectory() as temp:
        manager=manager_for(Path(temp))
        history=[]
        for index,row in enumerate(report["history"],1):
            check_call(row["call"],report["requested_model"],index)
            action=row["call"]["parsed_result"]
            require(row["call"]["call_number"]==index and action["content"]==row["intention"] and
                    len(action["tool_calls"])==1 and action["tool_calls"][0]["name"]==NAME and
                    action["tool_calls"][0]["arguments"]==row["arguments"], "Changed model selection")
            result=experiment(manager,row["arguments"],history)
            require(result==row["result"], "Changed witness")
            history.append(row)
            print(index, row["intention"], flush=True)
            print("  h0 =",result["reference"],"最坏倍数 =", result["ratio"], flush=True)
        check_call(report["final_call"],report["requested_model"],len(history)+1)
        final=report["final_call"]["parsed_result"]
        require(not final["tool_calls"] and final["content"]==report["conclusion"],"Wrong conclusion")
        valid_design(history)
        print("模型的端点实验小结",final["content"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",type=Path,help="New session directory for a live, authenticated CLI call")
    parser.add_argument("--model",default="gpt-6.3-astra")
    parser.add_argument("--replay",type=Path,default=ROOT/"results/model_session.json")
    args=parser.parse_args()
    if args.live:
        live(args.live,args.model)
    else:
        replay(args.replay)
