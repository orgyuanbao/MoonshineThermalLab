"""Check the course archive, re-run the model-led and deterministic tool calls, and audit the arithmetic."""
from __future__ import annotations

import argparse
import csv
from fractions import Fraction
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
from resources import resolve_input

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify_files():
    manifest = (HERE/"SHA256SUMS").read_text(encoding="utf-8").splitlines()
    seen = set()
    for record in manifest:
        key, name = record.split("  ", 1)
        relative = PurePosixPath(name)
        if name in seen or relative.is_absolute() or ".." in relative.parts or "\\" in name or ":" in name:
            raise ValueError("Invalid manifest entry")
        path = resolve_input(name)
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != key:
            raise ValueError("Missing or changed file: " + name)
        seen.add(name)
    if not {"results/agent_trace.json","results/fixed.csv","results/adaptive.csv","research_agent.py",
            "verify_math.py","paper_checks.py","paper/paper.tex","grid_study.py","inputs/frozen.npz","factor_tool.py",
            "balanced_agent.py","results/balanced_trace.json","projection_protocol.json",
            "projection_study.py","verify_projection.py","results/projection_fixed.csv",
            "results/projection_summary.json"}.issubset(seen):
        raise ValueError("Incomplete file list")
    return len(seen)


def run(entry, *, stdlib=True, capture=True):
    options = ["-S"] if stdlib else []
    return subprocess.run([sys.executable,*options,"-B","-X","utf8",str(HERE/entry)],cwd=HERE,
                          encoding="utf-8",stdout=subprocess.PIPE if capture else None,check=True).stdout


def verify_tables():
    protocol = load(HERE/"protocol.json")
    summary = load(RESULTS/"grid_summary.json")
    with (RESULTS/"fixed.csv").open(encoding="utf8",newline="") as f:
        fixed = list(csv.DictReader(f))
    with (RESULTS/"adaptive.csv").open(encoding="utf8",newline="") as f:
        adaptive = list(csv.DictReader(f))
    if (len(fixed),len(adaptive)) != (1536,4608):
        raise ArithmeticError("Unexpected table lengths")
    tau = protocol["threshold"]
    rows = {}
    for stream in ("original","holdout"):
        selected = [r for r in fixed if r["stream"]==stream]
        keys={(str(n),str(i)) for n in protocol["n"] for i in range(protocol[stream]["count"])}
        if len(selected)!=len(keys) or {(r["n"],r["index"]) for r in selected}!=keys:
            raise ValueError("Missing or duplicate fixed case")
        summary_rows = summary["totals"][stream]
        for method in protocol["independent_update"]:
            evaluated = [r for r in adaptive if r["stream"]==stream and r["method"]==method]
            if len(evaluated)!=len(keys) or {(r["n"],r["index"]) for r in evaluated}!=keys:
                raise ValueError("Missing or duplicate adaptive case")
            if any((float(r["estimate"])>tau)!=bool(int(r["fallback"])) for r in evaluated):
                raise ValueError("Recorded decision does not follow its tolerance")
            alarms=sum(float(r[method])>tau for r in selected)
            exceeded=sum(float(r["error"])>tau for r in selected)
            missed=sum(float(r[method])<=tau<float(r["error"]) for r in selected)
            false_alarms=sum(float(r["error"])<=tau<float(r[method]) for r in selected)
            fallbacks=sum(int(r["fallback"]) for r in evaluated)
            results = dict(alarms=alarms,exceedances=exceeded,missed=missed,false_alarms=false_alarms)
            if (any(summary_rows["fixed"][method][k]!=v for k,v in results.items())
                or summary_rows["adaptive"][method]["fallbacks"]!=fallbacks
                or missed or alarms!=false_alarms+exceeded
                or any(float(r["returned_error"])>tau for r in evaluated)):
                raise ArithmeticError("Table summary mismatch")
            rows[stream,method]=(alarms,exceeded,false_alarms,fallbacks)
    return rows


def verify_peaks():
    """Read all three batches using only the standard library, checking the two-peak formula."""
    def read(name):
        with (RESULTS/name).open(encoding="utf8",newline="") as f:
            return list(csv.DictReader(f))
    peak_rows = read("peak_fixed.csv") + read("peak_extra.csv")
    adaptive = read("peak_adaptive.csv")
    protocol=load(HERE/"peak_protocol.json")
    stats=load(RESULTS/"peak_summary.json")
    extra=load(RESULTS/"peak_extra.json")
    want={(str(n),str(i)) for n in protocol["n"] for i in range(protocol["count"])}
    tau=protocol["threshold"]
    totals={"updated":{}}
    if len(peak_rows)!=2304 or len(adaptive)!=1536:
        raise ArithmeticError("Wrong number of observations")
    for stream in ("original","holdout","extension"):
        obs=[r for r in peak_rows if r["stream"]==stream]
        if len(obs)!=len(want) or {(r["n"],r["index"]) for r in obs}!=want:
            raise ArithmeticError("Missing or duplicate combinations")
        for row in obs:
            n=int(row["n"])
            p,q=float(row["pos"]),float(row["neg"])
            upper=max(p,q)+48*n/(50*n+5)*min(p,q)
            if (abs(upper-float(row["two_peak"]))>1e-12
                or upper>float(row["sharp_factor"])+1e-10
                or upper+1e-10<float(row["boundary_range"])):
                raise ArithmeticError("Peak-bound mismatch")
        summary=extra["all"] if stream=="extension" else stats[stream]["all"]["fixed"]
        exceeded=sum(float(r["error"])>tau for r in obs)
        false=[]
        for k in protocol["fixed"]:
            count=sum(float(r[k])>tau and float(r["error"])<=tau for r in obs)
            if (summary[k]["false_alarms"]!=count or summary[k]["exceedances"]!=exceeded or
                any(float(r[k])<=tau<float(r["error"]) for r in obs)):
                raise ArithmeticError("Incorrect classification or summary")
            false.append(count)
        totals[stream]=[exceeded]+false
        if stream!="extension":
            cases=[r for r in adaptive if r["stream"]==stream]
            updates=sum(int(r["fallback"]) for r in cases)
            if (len(cases)!=len(want) or {(r["n"],r["index"]) for r in cases}!=want
                or stats[stream]["all"]["adaptive"]["fallbacks"]!=updates or
                any(int(r["fallback"])!=int(float(r["estimate"])>tau) or float(r["returned_error"])>tau for r in cases)):
                raise ArithmeticError("Independent updates do not match")
            totals["updated"][stream]=updates
    return totals


def wait_for_next(stepping):
    if stepping:
        try:
            if input("按回车继续，输入 A 后直接看完。  ").strip().lower()=="a":
                return False
        except EOFError:
            return False
    return stepping


def show_demo(stepping):
    import research_agent as agent
    trace = load(RESULTS/"agent_trace.json")
    manager = agent.make_manager(RESULTS/"offline_home")
    print("\n人工智能与数学  /  残差上界研究智能体")
    print("这是一场离线复演。读取已保存的模型提议，现场重算每个分数，不发起网络请求。")
    print("原始模型请求为",trace["requested_model"],"。四条边依次为左、右、下、上。")
    print("任务是给最弱散热模型算出的参考误差乘一个安全倍数。倍数过小会低估真实误差。")
    for step in trace["outcome"]["history"]:
        stepping=wait_for_next(stepping)
        print("\n第",step["round"],"轮   模型的检验计划")
        print(step["reason"],flush=True)
        a=step["arguments"]
        print("Moonshine 调用",agent.NAME,"  n =",a["n"],"  候选倍数 =",a["scale"],flush=True)
        result=agent.dispatch(manager,a)
        if result!=step["result"]:
            raise ArithmeticError("Live local calculation disagrees with the recorded tool result")
        best=Fraction(result["max_ratio_on_grid"])
        point=result["maximizer"]
        row,col=divmod(point["target_zero_based"],a["n"])
        relation = "低估" if best>Fraction(a["scale"]) else "取等" if best==Fraction(a["scale"]) else "保守"
        print("程序精算",result["total_cases"],"组边界，最大误差比",str(best),f"≈ {float(best):.6f}。本轮{relation}。")
        print("一组最坏边界为",", ".join(point["boundaries"]),"。目标格从左下角数起，横向第",col+1,"格，纵向第",row+1,"格。")
    print("\n五轮检验覆盖了有限组散热系数。论文第 3 节给出连续区间上的证明。")
    print("每边至少三格时，最优倍数为 (98n+5)/(50n+5)。全部方格网共用的最小安全倍数为 1.96。")


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--full",action="store_true",help="also recompute all three grid sizes using NumPy/SciPy")
    cli.add_argument("--demo",action="store_true",help="show the recorded model choices and re-evaluate them interactively in Chinese")
    cli.add_argument("--auto",action="store_true",help="run the demo without waiting for Enter")
    args=cli.parse_args()
    if args.auto and not args.demo:
        cli.error("--auto needs --demo")
    print("已核对",verify_files(),"个文件的 SHA-256 校验值。",flush=True)
    if args.demo:
        show_demo(not args.auto)
    print("正在逐轮核对模型输入、输出和本地工具的计算结果。",flush=True)
    run("research_agent.py")
    exact=json.loads(run("verify_math.py"))
    if exact!=load(RESULTS/"exact_checks.json"):
        raise ArithmeticError("Independent exact arithmetic did not reproduce the archive")
    print("五次工具检验已复算。独立核对",exact["independent_row_evaluations"],"行矩阵，完成",exact["exact_range_tests"],"个补充算例。")
    print("早期两轮记录已复核。第一式在第 90 组失效，分块式通过指定的 1296 组检验。")
    print("正在通过 Moonshine 运行六轮确定性搜索，并逐项核对零和残差的连续参数证明。",flush=True)
    run("balanced_agent.py",capture=False)
    projected = json.loads(run("verify_projection.py"))
    print("四批共",projected["cases"],"个预测，边界估计与投影修正的误报分别为",
          projected["boundary_range"]["false"],"和",projected["safe_projected"]["false"],"次。")
    batches = load(RESULTS/"projection_summary.json")["batches"]
    fourth = batches["validation"]["all"]
    print(f"第四批 {fourth['cases']} 次预测中，{fourth['actual']} 次实际超标均被检出。"
          f"原边界误报 {fourth['boundary_range']['false']} 次，"
          f"多算一次边界响应后为 {fourth['safe_plain']['false']} 次，"
          f"加上投影后为 {fourth['safe_projected']['false']} 次。")
    rows=verify_tables()
    added = verify_peaks()
    study = json.loads(run("paper_checks.py"))
    extension = study["batches"]["extension"]
    print("已核对", study["fixed_boundary_checks"], "组固定边界算例、九格取等构造和图 4 的 256 个点。")
    print("新增批改用双峰界后减少", extension["changed_predictions"], "次误报，涉及",
          extension["changed_conditions"], "组不同的散热条件。")
    print("\n每批 256 组条件，每组在三种网格上预测。实际超标来自完整解，右侧六列为误报数。")
    print("批次       实际超标   分块界   倍数界   双峰界   原边界   无投影   加投影")
    methods = ("sharp_factor", "two_peak", "boundary_range", "safe_plain", "safe_projected")
    for key,zh in (("original","历史批  "), ("holdout","原测试批"), ("extension","新增批  "),
                   ("validation","第四批  ")):
        stats = batches[key]["all"]
        values = [stats[m]["false"] for m in methods]
        if key in added and (added[key][0] != stats["actual"] or list(added[key][2:]) != values[:3]):
            raise ArithmeticError("Recomputed and archived alarm tables disagree")
        early = added[key][1] if key in added else "-"
        print(zh, " ".join(f"{x:>8}" for x in (stats["actual"], early, *values)))
    print("第四批未运行早期分块方案。无投影和加投影两列均取新旧上界中较小的值。")
    print("原测试批独立更新重算次数依次为",rows["holdout","two_endpoint"][3],
          rows["holdout","sharp_factor"][3],added["updated"]["holdout"],
          rows["holdout","boundary_range"][3])
    if args.full:
        print("\n正在从训练快照与参数复算大网格的完整解、预测、上界及更新轨迹。",flush=True)
        run("grid_study.py",stdlib=False,capture=False)
        run("peak_study.py",stdlib=False,capture=False)
        run("peak_extra.py",stdlib=False,capture=False)
        run("projection_study.py",stdlib=False,capture=False)
    else:
        print("\n本次汇总读取了大网格的 CSV。加 --full 可重新求解全部大网格算例。")
    print("复核通过。全程未请求新的语言模型。")


if __name__=="__main__":
    main()
