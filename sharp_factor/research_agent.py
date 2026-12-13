"""Run the course controller with a live Codex policy, or replay its recorded calls offline."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

from factor_tool import BASE, NAME, make_manager
from resources import CORE
from integration.bound_agent import run_agent

GOAL = """研究方板四邻接网格上 ||A(h)^(-1) r||∞ ≤ C_n ||A_w^(-1)r||∞ 的最小安全系数。
A=K+diag(d)，K 是 n×n 网格的图拉普拉斯，每条边共用一个 h∈[1/5,5]，每个接触面贡献 β=2h/(2n+h)，角点累加。w 为四边全弱。已知 n=2 时直接取 C=1 会失败。
请用工具检验 n=2、3 和 4；根据每次返回的最坏行及见证选择下一组参数与倍数，至少有一次尝试加入中间散热档。用 3 至 5 次调用判断从小网格外推是否可靠。最后简要提出连续参数下的猜想、可检验的证明思路及枚举的限制。"""
SYSTEM = """你是自研残差上界研究智能体的模型决策模块。每轮只提议调用一次已注册的精确检验工具，或在证据足够时零次调用并结束。工具由外部 Moonshine 调度。每次 content 用中文写一句实验目的或最终可核实的数学小结。禁止虚构结果。初次不要复述任务。"""

def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf8")
    tmp.replace(path)


def dispatch(manager, args):
    result = manager.dispatch(NAME, args, {"mode": "research"})
    if result.get("candidate") != "weak_solution_factor":
        raise RuntimeError("Tool execution failed: " + str(result))
    return result


def run_live(out, model):
    if out.exists() and any(out.iterdir()):
        raise ValueError("Supply a new output directory to preserve previous research.")
    out.mkdir(parents=True,exist_ok=True)
    manager = make_manager(out / "home")
    from moonshine.model_tools import collect_tool_schemas
    from integration.codex_provider import CodexCLIProvider
    import run_moonshine
    class ResearchProvider(CodexCLIProvider):
        """Recognize the CLI's pre-turn tier notice. All other events use the original audit."""
        def _audit_events(self, events):
            self.transport_notices = []
            before_turn = True
            audited = []
            notice = (f"Configured service tier `ultrafast` is not advertised as supported for model "
                      f"`{self.model}` and will be omitted from requests.")
            for event in events:
                if event.get("type") == "turn.started":
                    before_turn = False
                item = event.get("item") or {}
                if (before_turn and event.get("type") == "item.completed" and
                        item.get("type") == "error" and item.get("message") == notice):
                    self.transport_notices.append(notice)
                    continue
                audited.append(event)
            return super()._audit_events(audited)

    schemas = collect_tool_schemas(manager, mode="research", include=[NAME])
    provider = ResearchProvider(evidence_root=out/"private", model=model,
                                max_calls=6, timeout_seconds=300, role="factor")
    calls = []
    def policy(goal, history):
        user = goal + "\n本次已完成的实验（按时间顺序）\n" + json.dumps(history, ensure_ascii=False)
        if len(history) == 5:
            user += "\n本轮须结束，按要求报告结果及局限。"
        response = provider.generate(system_prompt=SYSTEM, messages=[{"role":"user","content": user}],
                                     tool_schemas=schemas if len(history) < 5 else [])
        raw = response.raw_payload
        item = {key:raw[key] for key in ("call_number","model","status","native_tool_audit",
                "transport","usage","adapter_sha256","created_at","elapsed_seconds","parsed_result")}
        for label in ("output.json","prompt.json"):
            item[label+"_sha256"] = hashlib.sha256((provider.last_evidence/label).read_bytes()).hexdigest()
            evidence = out/"model_io"
            evidence.mkdir(exist_ok=True)
            shutil.copyfile(provider.last_evidence/label, evidence/f"{len(calls)+1:02d}-{label}")
        item["transport_notices"] = provider.transport_notices
        calls.append(item)
        write_json(out/"progress.json", {"calls":calls,"history":history})
        if len(response.tool_calls)>1:
            raise ValueError("The policy must act sequentially")
        if not response.tool_calls:
            return {"action":"finish","reason":response.content}
        call, = response.tool_calls
        if call.name != NAME:
            raise ValueError("Unregistered tool")
        print("Proposed",call.arguments,flush=True)
        return {"action":"check","arguments":call.arguments,"reason":response.content}

    result = run_agent(policy, lambda args:dispatch(manager,args), goal=GOAL, max_rounds=5)
    if result["status"] not in {"finite_search_completed","counterexample_found"}:
        print(result["status"],str(result["reason"])[:700],file=sys.stderr)
        raise SystemExit(1)
    trace = {"mode":"live_codex_policy","requested_model":model,
             "moonshine_commit":run_moonshine.source_identity()["commit"],
             "dispatcher":"moonshine.tools.manager.ToolManager.dispatch",
             "controller":"integration.bound_agent.run_agent","tool":NAME,
             "system_prompt":SYSTEM,"goal":GOAL,"calls":calls,"outcome":result}
    write_json(out/"agent_trace.json",trace)
    print(result["reason"],flush=True)


def replay(path):
    trace = json.loads(path.read_text(encoding="utf8"))
    manager = make_manager(BASE/"results"/"offline_home")
    from integration.residual_tool import completed_search
    import run_moonshine
    if trace["moonshine_commit"] != run_moonshine.source_identity()["commit"]:
        raise ValueError("Different Moonshine version")
    calls = trace["calls"]
    if (trace["goal"] != GOAL or trace["system_prompt"] != SYSTEM or trace["tool"] != NAME
            or trace["mode"] != "live_codex_policy"
            or trace["dispatcher"] != "moonshine.tools.manager.ToolManager.dispatch"
            or trace["controller"] != "integration.bound_agent.run_agent"):
        raise ValueError("Different goal, instructions or execution route")
    adapter_sha = hashlib.sha256((CORE/"integration"/"codex_provider.py").read_bytes()).hexdigest()
    if len(calls) != len(trace["outcome"]["history"])+1:
        raise ValueError("Trace has missing or extra calls")
    def replay_policy(goal,history):
        item = calls[len(history)]
        if (item["status"]!="accepted" or item["model"]!=trace["requested_model"]
                or item["native_tool_audit"]!="passed" or item["call_number"]!=len(history)+1
                or item["adapter_sha256"]!=adapter_sha or item["transport"]!="official-codex-cli"):
            raise ValueError("Inconsistent model receipt")
        output = item["parsed_result"]
        data = {}
        for label in ("output.json","prompt.json"):
            raw = (path.parent/"model_io"/f"{len(history)+1:02d}-{label}").read_bytes()
            if hashlib.sha256(raw).hexdigest()!=item[label+"_sha256"]:
                raise ValueError("Different model input or output")
            data[label]=json.loads(raw)
        prompt = data["prompt.json"]
        message = prompt["messages"][0]["content"]
        if (prompt["system_prompt"]!=SYSTEM or not message.startswith(goal)
                or json.dumps(history,ensure_ascii=False) not in message):
            raise ValueError("The previous receipt was not in the next prompt")
        reply = data["output.json"]
        expected_calls = [(call["name"],json.loads(call["arguments_json"])) for call in reply["tool_calls"]]
        observed_calls = [(call["name"],call["arguments"]) for call in output["tool_calls"]]
        if reply["content"]!=output["content"] or expected_calls!=observed_calls:
            raise ValueError("Trace and actual model output differ")
        if not output["tool_calls"]:
            return {"action":"finish","reason":output["content"]}
        call, = output["tool_calls"]
        if call["name"]!=NAME:
            raise ValueError("Wrong tool identifier")
        return {"action":"check","arguments":call["arguments"],"reason":output["content"]}
    computed = run_agent(replay_policy, lambda args:dispatch(manager,args), goal=trace["goal"], max_rounds=5)
    if computed!=trace["outcome"] or not all(completed_search(step["result"]) for step in computed["history"]):
        raise ArithmeticError("Offline tool results differ from the recorded trace")
    print("Replayed",len(computed["history"]),"registered tool calls, using zero external model requests.")
    for item in computed["history"]:
        r=item["result"]
        print("n:",r["grid"][0],"boundary tuples:",r["total_cases"],"exact max:",r["max_ratio_on_grid"])

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live",type=Path,metavar="NEW_FOLDER", help="Opt in to a fresh model run using the signed-in Codex CLI.")
    ap.add_argument("--model",default="gpt-6.3-astra")
    ap.add_argument("--trace",type=Path,default=BASE/"results/agent_trace.json")
    args=ap.parse_args()
    if args.live:
        run_live(args.live.resolve(),args.model)
    else:
        replay(args.trace)
