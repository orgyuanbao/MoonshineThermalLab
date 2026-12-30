"""Optional bounded model experiments. No model code, command or file tool is executed."""
from __future__ import annotations
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from runtime import dump, require
from factor_tool import make_manager
from lab import provider, check_call
from .problems import Trial, designs, amount, digest
from .planner import Library, Planner
from .grammar import tabulate
from .environment import measure, WORLDS

SYSTEM = """你是数学实验的提议者。只使用下列数学实验工具，每轮至多调用一个，或直接提交最终猜想。请勿访问文件、命令行、网络或其他工具。先用一句中文说明本轮想检验的命题与预测，再提交实验。无需书写思考过程。"""
TASK = """热仿真给出每格有符号误差 T-P 所在区间 [l,u]。修改预测 P 加上偏移 s 后误差区间变成 [l-s,u-s]。黑箱返回预算内能达到的最小整图最坏绝对误差，每格真值可取区间任一点。非零修改可能每格消耗 1，或按给出的价格 w 扣费。偏移可能为任意实数，或只能是给定 q 的整数倍。两条规则固定但未告知你，P 不需要输入。请自行设计小实验推断规则，并给出任意格数的公式猜想和可检验的依据。你可自己出题，也可让选例程序测试一次候选表达式分歧较大的样例。回执中的候选数只表示程序的有限搜索范围。没有最低调用次数。最终只答简明中文结论，不调用工具。"""
NUMBER = lambda l,u: {"type":"integer","minimum":l,"maximum":u}
CELL = {"type":"object", "additionalProperties":False, "required":["l","u","w"],
        "properties":{"l":NUMBER(-30,30),"u":NUMBER(-30,30),"w":NUMBER(1,10)}}
TOOLS = {
    "propose_cells": ("自行设计 1 至 5 格实验。每格 l≤u，w 是价格，budget 是预算。",
                      {"cells":{"type":"array","minItems":1,"maxItems":5,"items":CELL},
                       "q":NUMBER(1,15),"budget":NUMBER(0,50)}),
    "test_disagreement": ("用当前尚存的公式自动挑一个实验。若已经达成一致则不测。",
                          {}),
}


class Panel:
    def __init__(self, folder, seed, world):
        require(world in WORLDS,"Bad environment")
        self.world = world
        self.mind = Planner(Library(designs(seed,384)))
        self.cache = {}
        self.manager = make_manager(folder)
        from moonshine.tools.registry import ToolDefinition
        for name,(text,props) in TOOLS.items():
            self.manager.registry.register(ToolDefinition(name=name, description=text,
                parameters={"type":"object","additionalProperties":False,"properties":props,
                            "required":list(props)},
                handler=getattr(self,name),handler_name="Panel."+name,source="project",
                source_path=str(Path(__file__).resolve()),body="Run one finite mathematical experiment."))
        self.schemas = self.manager.schemas(mode="research",include=list(TOOLS))
        require({s["name"] for s in self.schemas}==set(TOOLS),"Tool visibility")

    def _measure(self, t):
        if t in self.cache:
            return {"repeat": True, "trial": t.record(), "radius": self.cache[t],
                    "remaining": len(self.mind.ids)}
        prior = len(self.mind.ids)
        outputs = tabulate([t])[self.mind.ids,0]
        observed = measure(t,self.world)
        self.mind.ids = self.mind.ids[outputs==observed]
        self.cache[t] = amount(observed)
        return {"trial": t.record(),"radius":amount(observed),"before":prior,"remaining":len(self.mind.ids)}

    def propose_cells(self,runtime,*,cells,q,budget):
        t = Trial(tuple((c["l"],c["u"],c["w"]) for c in cells), q, budget)
        require(1<=len(t.cells)<=5 and t.q<=15 and t.budget<=50 and
                all(-30<=l<=u<=30 and 1<=w<=10 for l,u,w in t.cells),"Experiment exceeds tool limits")
        return self._measure(t)

    def test_disagreement(self,runtime):
        choices = self.mind.choices()
        if not choices:
            return {"status":self.mind.status, "remaining":len(self.mind.ids)}
        return self._measure(self.mind.lib.trials[choices[0]])

    def dispatch(self, name, args):
        require(name in TOOLS, "Unknown experiment")
        return self.manager.dispatch(name,args,{"mode":"research"})

    def close(self):
        # Model is finished. The symbolic planner may need more measurements.
        continuation = []
        for _ in range(16):
            row = self.dispatch("test_disagreement",{})
            if "radius" not in row:
                break
            continuation.append(row)
        return {"extra_queries":continuation, "symbolic_result":self.mind.finish()}


def brief(rows):
    return [{k:r[k] for k in ("tool","arguments","result","purpose")} for r in rows]


def _fail(meta):
    msg=meta.get("error","").lower()
    require(meta["status"]=="failed" and any(token in msg for token in
            ("stream disconnected","request exceeded","timed out","connection closed","reconnecting")),
            "Non-transient error, do not reuse this run")
    return {"call_number":meta["call_number"],"status":"failed","kind":"transport",
            "model":meta["model"],"created_at":meta["created_at"]}


def _restore(dest,header,panel):
    private=dest/"private"
    monitor=private/"monitor.json"
    report=json.loads(monitor.read_bytes()) if monitor.exists() else header.copy()
    require(all(report[key]==val for key,val in header.items() if key not in ("history","failures")),
            "Incompatible session")
    ledger=json.loads((private/"budget.json").read_bytes())
    require(ledger["max_calls"]==7,"Bad call budget")
    accepted=0
    report["failures"]=[]
    for number in range(1,ledger["reserved_calls"]+1):
        paths=list(private.glob(f"call-{number:03d}-*/result.json"))
        require(len(paths)==1,"Missing model receipt")
        meta=json.loads(paths[0].read_bytes())
        require(meta["model"]==header["model"] and meta["call_number"]==number,"Mixed models")
        if meta["status"]=="failed":
            report["failures"].append(_fail(meta))
            continue
        require(accepted<len(report["history"]),"Uncommitted previous tool action")
        row=report["history"][accepted]
        check_call(meta,header["model"],number)
        require(all(row["receipt"].get(k)==meta.get(k) for k in
                    ("call_number","model","status","native_tool_audit","created_at","parsed_result","usage")),
                "Receipt mismatch")
        parsed=meta["parsed_result"]
        calls=parsed["tool_calls"]
        require(parsed["content"]==row["purpose"] and len(calls)==1 and calls[0]["name"]==row["tool"] and
                calls[0]["arguments"]==row["arguments"],"Prior call was changed")
        require(panel.dispatch(row["tool"],row["arguments"])==row["result"],"Replay failed")
        accepted+=1
    require(accepted==len(report["history"]) and ledger["reserved_calls"]<7,"No budget left")
    return report


def live(dest, world="both", seed=47, model="gpt-6.3-astra", limit=4, resume=False):
    dest=Path(dest).resolve()
    require(type(limit) is int and 1<=limit<=6 and world in WORLDS,"Bad model budget")
    dest.mkdir(parents=True,exist_ok=True)
    require((not any(dest.iterdir()) and not resume) or (resume and not (dest/"panel.json").exists()),
            "Use an empty folder for a new session or an unfinished run to resume")
    panel = Panel(dest/"private"/"home",seed,world)
    agent = provider(dest/"private",model)
    report = dict(format="thermal-model-panel-1", model=model, world=world, seed=seed, limit=limit,
                  system=SYSTEM, task=TASK, schema_hash=digest(panel.schemas),history=[],failures=[])
    if resume:
        report=_restore(dest,report,panel)
    for k in range(len(report["history"]),limit+1):
        number=k+len(report["failures"])+1
        require(number<=7,"Model budget exhausted")
        remaining = min(limit-k,7-number)
        question = TASK + "\n已有实验 " + json.dumps(brief(report["history"]),ensure_ascii=False)
        question += f"\n还可测 {remaining} 次。" if remaining else "\n预算用完，请直接给出最终猜想。"
        reply=agent.generate(system_prompt=SYSTEM,messages=[{"role":"user","content":question}],
                             tool_schemas=panel.schemas if remaining else [])
        meta = {key:reply.raw_payload.get(key) for key in
                ("model","status","native_tool_audit","call_number","created_at","parsed_result","usage")}
        check_call(meta,model,number)
        if not reply.tool_calls:
            report.update(model_conjecture=reply.content, final_call=meta, **panel.close())
            report["hash"] = digest(report)
            dump(dest/"panel.json",report)
            print("Model requests",number,"extra symbolic probes",len(report["extra_queries"]),flush=True)
            return report
        require(len(reply.tool_calls)==1 and remaining,"One experiment at a time")
        call=reply.tool_calls[0]
        result=panel.dispatch(call.name,call.arguments)
        report["history"].append(dict(tool=call.name,arguments=call.arguments,purpose=reply.content,
                                      result=result,receipt=meta))
        dump(dest/"private"/"monitor.json",report)
        print(call.name, result, flush=True)
    raise RuntimeError("Unexpected request beyond budget")


def replay_panel(report):
    require(report["hash"]==digest({k:v for k,v in report.items() if k!="hash"}),"Changed record")
    require(report["format"]=="thermal-model-panel-1" and report["task"]==TASK and
            report["system"]==SYSTEM and type(report["limit"]) is int and
            1<=report["limit"]<=6 and len(report["history"])<=report["limit"],"Invalid settings")
    with TemporaryDirectory() as home:
        panel=Panel(Path(home),report["seed"],report["world"])
        require(digest(panel.schemas)==report["schema_hash"],"Changed tool descriptions")
        skipped=report["failures"]
        require(all(s["status"]=="failed" and s["kind"]=="transport" and s["model"]==report["model"] for s in skipped),
                "Unexpected rejected request")
        call_count=len(report["history"])+1+len(skipped)
        omitted={s["call_number"] for s in skipped}
        numbers=[i for i in range(1,call_count+1) if i not in omitted]
        require(call_count<=7 and len(numbers)==len(report["history"])+1 and numbers[-1]==call_count,
                "Invalid provider ledger")
        for i,r in zip(numbers[:-1],report["history"],strict=True):
            meta=r["receipt"]
            check_call(meta,report["model"],i)
            p=meta["parsed_result"]
            calls=p["tool_calls"]
            require(p["content"]==r["purpose"] and len(calls)==1 and calls[0]["name"]==r["tool"]
                    and calls[0]["arguments"]==r["arguments"],"Inconsistent proposal")
            require(panel.dispatch(r["tool"],r["arguments"])==r["result"],"Incorrect experiment")
        check_call(report["final_call"],report["model"],numbers[-1])
        last=report["final_call"]["parsed_result"]
        require(not last["tool_calls"] and report["model_conjecture"]==last["content"],"Changed answer")
        for key,val in panel.close().items():
            require(report[key]==val,"Changed symbolic continuation")
    return True
