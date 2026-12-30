"""Entry point. All commands except 'live' work without network, accounts or API keys."""
from __future__ import annotations
import argparse
from fractions import Fraction as F
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from runtime import ROOT, require, dump
from verify_proof import read, verify, Q
from discovery.problems import amount, digest
from discovery.words import rule_words, POLICY_ZH, WORLDS_ZH, STATUS, trial_text, decision, outward
from discovery.session import run, replay
from discovery.cooperation import live, replay_panel
from discovery.application import apply_case, examples, GRIDS
from discovery.edits import analyze_box
from discovery.thermal_study import demonstration
from thermal_agent import rational

RESULTS=ROOT/"results"/"discovery"
CHALLENGES=ROOT/"results"/"counterexample"


def explain_result(r):
    if r["status"]=="unique_class":
        print(f"锁定 1 条规律，保留 {r['remaining']} 种等价写法。")
        print(r["selected"])
        print(rule_words(r["selected"]))
    elif r["status"]=="refuted":
        print("观测与所有候选都冲突。请核实输入或扩充公式范围。")
    else:
        print(f"还有 {r['classes']} 条不同规律符合记录，暂不下结论。")


def show_new(report):
    if "before" in report:
        before=report["before"]
        print(f"初始题池共 {report['settings']['count']} 题，已实测 {len(report['history'])} 题。"
              f"剩下 {before['remaining']} 个表达式，共 {before['classes']} 条规律。")
        print("首选猜想",before["selected"])
    for row in report.get("probes",report["history"]):
        s=trial_text(row["trial"])
        print(f"第 {row['turn']} 问　{s}")
        if "conjectures" not in row:
            print(f"  实测 {amount(row['observed2'])}。表达式 {row['survivors_before']} → {row['survivors']}，"
                  f"剩余 {row['classes']} 条规律。")
            continue
        c=row["conjectures"]
        print(f"  两个候选分别预测 {amount(c[0]['prediction2'])} 和 {amount(c[1]['prediction2'])}。"
              f"实测 {amount(row['observed2'])}。规律数 {row['classes_before']} → {row['classes']}")
        if "probes" in report:
            from discovery.explain import explanation
            print("  一个最优方案　"+explanation(row,report["settings"]["world"]))
        if row.get("left_tree") and row["classes"]>1 and (row["turn"]<len(report["history"]) or report.get("pending")):
            print("  该结果超出四种已知工况，转入主动反例搜索。")
        if row["refuted_incumbent"]:
            print("  排除原首选", c[0]["formula"])
    explain_result(report["result"])
    if report.get("pending"):
        print("下一问　",trial_text(report["pending"]["trial"]))
        print("把这次测量值追加到 --answers 列表中即可继续。")
    elif report["result"]["status"]=="unresolved":
        option="--extra" if "probes" in report else "--budget"
        print(f"本次测量次数已用完。可增大 {option}，用相同条件重跑。")


def save_new(path,report):
    if path:
        require(path.suffix==".json" and not path.exists(),"请使用未占用的 .json 路径")
        dump(path,report)


def progress(row):
    q=row["conjectures"][0]
    print(f"第 {row['turn']} 轮    {trial_text(row['trial'])}")
    print(f"  当前猜想 {q['formula']} 预测 {amount(q['prediction2'])}，"
          f"实测 {amount(row['observed2'])}。候选 {row['survivors_before']} → {row['survivors']}",flush=True)


def summary(report):
    r=report["result"]
    print(STATUS[r["status"]],"  ",r["selected"] or "无")
    print(rule_words(r["selected"]))
    if r["status"]=="budget":
        print("这只是暂定公式。可增加 --budget 后用 --resume 继续。")


def verify_release(full=False):
    from discovery.benchmark import grade, reproduce
    from discovery.thermal_study import assess
    from discovery.challenge_study import verify as verify_study
    from discovery.diagnose import replay as replay_diagnosis
    from verify_questions import verify_tree
    from discovery.schedule import verify_designs
    print("正在核验三题、四问、七题与反例实验。",flush=True)
    verify_designs(full)
    verify_tree(read(CHALLENGES/"tree.json"))
    paths=read(CHALLENGES/"paths.json")
    require(set(paths)==set(WORLDS_ZH),"Missing world")
    for w,r in paths.items():
        require(r["settings"]["world"]==w and replay_diagnosis(r),"Adaptive path mismatch")
    verify_study(CHALLENGES,full)
    if full:
        from discovery.tree import construct
        require(construct()==read(CHALLENGES/"tree.json"),"Updated adaptive policy")
    print("三种最少题数的证据和 256 场配对结果通过。",flush=True)
    reports={}
    for w in WORLDS_ZH:
        reports[w]=read(RESULTS/(w+".json"))
        replay(reports[w])
    print("四个环境的选题、回执和候选变化全部重现。",flush=True)
    panel=read(RESULTS/"panel.json")
    replay_panel(panel)
    print("已复核模型记录和程序追加的每个实验，未发起新请求。",flush=True)
    require(examples(reports)==read(RESULTS/"grids.json"),"Changed application results")
    require(verify(read(RESULTS/"tilt165.json.gz"))["status"]=="accept","Invalid original grid proof")
    demo=demonstration()
    require(demo["checked_after"]=="accept" and demo["edits"]==0,"Changed decision")
    print("九组改格方案及 96 × 96 临界工况证书通过。",flush=True)
    with TemporaryDirectory() as temp:
        loc=Path(temp)
        for f in ("plan","lock","fitted"):
            (loc/(f+".json")).write_bytes((RESULTS/(f+".json")).read_bytes())
        require(grade(loc)==read(RESULTS/"scores.json"),"Stored score mismatch")
        require(digest(read(RESULTS/"grid_trials.json"))==read(RESULTS/"grid_score.json")["records_hash"],
                "Changed thermal diagnostic")
        print("已重算外测 1,024 组输入在四种规则下的全部 4,096 个标签。",flush=True)
        if full:
            print("开始重跑 768 场对照实验和 1,536 组导热实验。",flush=True)
            reproduce(RESULTS)
            new=assess(loc)
            old=read(RESULTS/"grid_score.json")
            require(new["by_n"]==old["by_n"],"Changed distribution of decisions")
            print("全部重跑通过。")


def parser():
    p=argparse.ArgumentParser(description="ThermalAgent 研究版。只有 live 命令会使用在线模型。")
    p.add_argument("--self-test",action="store_true",help="自检桌面交互")
    sub=p.add_subparsers(dest="mode")
    from multilab.console import add_commands
    add_commands(sub)
    q=sub.add_parser("challenge",help="在原题池之外主动构造反例")
    q.add_argument("--world",choices=WORLDS_ZH,default="both")
    q.add_argument("--seed",type=int,default=45)
    q.add_argument("--count",type=int,default=32)
    q.add_argument("--budget",type=int,default=16)
    q.add_argument("--extra",type=int,default=7,help="追加测量上限")
    q.add_argument("--policy",choices=("balanced","random","raw","joint"),default="balanced")
    q.add_argument("--log",type=Path)
    q=sub.add_parser("inspect",help="按反馈选题，验证四问策略")
    source=q.add_mutually_exclusive_group()
    source.add_argument("--world",choices=WORLDS_ZH)
    source.add_argument("--answers",nargs="*",type=F,help="自行提供响应，按顺序输入半整数最优值。留空查看第一题")
    q.add_argument("--budget",type=int,default=12,help="最多询问次数")
    q.add_argument("--log",type=Path)
    q=sub.add_parser("design",help="在指定的题目范围和反馈条件下选择最短的实验方案")
    q.add_argument("--world",choices=WORLDS_ZH,default="both")
    q.add_argument("--scope",choices=("full","micro"),default="full",help="完整题域或单格双格小题域")
    q.add_argument("--batch",action="store_true",help="第一次提问前必须确定整份题单")
    q.add_argument("--log",type=Path)
    q=sub.add_parser("certify",help="先识别规则，再将已证明的规则用于实际温度图")
    q.add_argument("--scope",choices=("full","micro"),default="full")
    q.add_argument("--batch",action="store_true")
    q.add_argument("--case",choices=GRIDS,default="331")
    q.add_argument("--step",type=rational,default=F(1,1000))
    q.add_argument("--corner",type=int,default=2)
    q.add_argument("--budget",type=int,default=2,help="用于修改温度的费用上限")
    q.add_argument("--log",type=Path)
    study=sub.add_parser("study",help="离线选择实验、淘汰猜想，并输出每轮记录")
    study.add_argument("--world",choices=WORLDS_ZH,default="both")
    study.add_argument("--seed",type=int,default=47)
    study.add_argument("--count",type=int,default=384)
    study.add_argument("--budget",type=int,default=16)
    study.add_argument("--policy",choices=POLICY_ZH,default="active")
    study.add_argument("--log",type=Path)
    study.add_argument("--resume",type=Path,help="从此前记录恢复，沿用原题池和选题策略")
    q=sub.add_parser("grid",help="用核验过的热仿真区间检查实际修改")
    q.add_argument("--case",choices=GRIDS,default="331")
    q.add_argument("--step",type=rational,default=F(1,1000))
    q.add_argument("--budget",type=int,default=1)
    q.add_argument("--corner",type=int,default=1)
    q.add_argument("--json",action="store_true")
    q=sub.add_parser("box",help="自定义误差区间和价格，用分数核验")
    q.add_argument("--cell",type=str,action="append",required=True,help="下端点,上端点,费用。负数可写为 --cell=-3,1,2")
    q.add_argument("--step",type=rational,default=F(0))
    q.add_argument("--tau",type=rational,required=True)
    q.add_argument("--budget",type=int,required=True)
    sub.add_parser("proof",help="当场搜索第 165 组的另一份误差证明")
    z=sub.add_parser("verify",help="核验本地资料与公式")
    z.add_argument("--full",action="store_true")
    z=sub.add_parser("replay",help="重放一个自研智能体日志或模型协作记录")
    z.add_argument("file",type=Path)
    z=sub.add_parser("live",help="显式发起有上限的在线 Codex CLI 模型协作实验")
    z.add_argument("--world",choices=WORLDS_ZH,default="both")
    z.add_argument("--seed",type=int,default=47)
    z.add_argument("--model",default="gpt-6.3-astra")
    z.add_argument("--resume",action="store_true")
    z.add_argument("--limit",type=int,default=4)
    z.add_argument("--out",type=Path,required=True)
    return p


def main():
    a=parser().parse_args()
    if a.mode is None:
        from discovery.desktop import launch
        launch(a.self_test)
    elif a.mode in ("explore","solve","witness","ask"):
        from multilab.console import command
        report, output = command(a)
        save_new(a.log, report)
        for _, line in output:
            print(line)
    elif a.mode=="challenge":
        from discovery.challenge import run as challenge
        report=challenge(**{key:getattr(a,key) for key in ("world","seed","count","budget","extra","policy")})
        save_new(a.log,report)
        show_new(report)
    elif a.mode=="inspect":
        from discovery.diagnose import run as inspect
        if a.answers is not None:
            require(all(0<=v and (2*v).denominator==1 for v in a.answers),"请输入非负整数或半整数")
            report=inspect(None,answers2=[int(2*v) for v in a.answers],budget=a.budget)
        else:
            report=inspect(a.world or "both",budget=a.budget)
        save_new(a.log,report)
        show_new(report)
    elif a.mode=="design":
        from discovery.schedule import run as scheduled, strategy, STRATEGIES
        print(STRATEGIES[strategy(a.scope,a.batch)])
        report=scheduled(a.world,a.scope,a.batch)
        save_new(a.log,report)
        show_new(report)
    elif a.mode=="certify":
        from discovery.schedule import run as scheduled, deploy, strategy, STRATEGIES
        print(STRATEGIES[strategy(a.scope,a.batch)])
        w=("step" if a.step else "free") if a.corner==1 else ("both" if a.step else "priced")
        report=scheduled(w,a.scope,a.batch)
        item=deploy(report,a.case,a.step,a.corner,a.budget)["grid"]
        save_new(a.log,{"format":"thermal-certified-1","report":report,"item":item})
        show_new(report)
        print(f"温度图 {a.case}　{item['n']} × {item['n']}　容差 0.001")
        print(*decision(item["plan"],item["n"]),sep="\n")
    elif a.mode=="study":
        opts={key:getattr(a,key) for key in ("world","seed","count","budget","policy")}
        prior=read(a.resume) if a.resume else None
        if prior:
            opts={**{k:prior["settings"][k] for k in opts},"budget":a.budget}
        if a.log:
            require(a.log.suffix==".json" and (not a.log.exists() or
                    (a.resume and a.resume.resolve()==a.log.resolve())), "请使用全新的 .json 路径或原断点文件")
        report=run(**opts,on_event=progress,checkpoint=a.log,resume=prior)
        summary(report)
    elif a.mode=="grid":
        w=("step" if a.step else "free") if a.corner==1 else ("both" if a.step else "priced")
        report=run(w)
        item=apply_case(a.case,report["result"],step=a.step,corner=a.corner,budget=a.budget)
        if a.json:
            print(json.dumps(item,indent=2))
        else:
            print(*decision(item["plan"],item["n"]),sep="\n")
            print("最优误差的可证范围",outward(item["plan"]["optimistic"],False),"至",outward(item["plan"]["robust"]))
    elif a.mode=="box":
        points=[entry.split(",") for entry in a.cell]
        intervals=[(rational(l),rational(u)) for l,u,_ in points]
        print(json.dumps(analyze_box(intervals,[int(c) for _,_,c in points],a.step,a.budget,a.tau),indent=2))
    elif a.mode=="proof":
        z=demonstration()
        print(f"原上界 {z['before_hi']/Q:.12f}，新上界 {z['after_hi']/Q:.12f}，预测图未变。")
        print("边界迭代仍为 4 步，追加 1 次整数核验，最少改 0 格。")
    elif a.mode=="verify":
        verify_release(a.full)
    elif a.mode=="replay":
        log=read(a.file)
        if log["format"]=="finite-ask-1":
            from multilab.field import resume as check_ask
            check_ask(log)
        elif log["format"]=="finite-study-1":
            from multilab.session import replay as replay_multi
            from multilab.console import outcome
            replay_multi(log)
            for _, line in outcome(log):
                print(line)
        elif log["format"]=="finite-witness-1":
            from multilab.distill import replay_witness
            replay_witness(log)
        elif log["format"]=="finite-solve-1":
            from multilab.session import instance
            require(digest(instance(log["kind"], log["case"]))==digest(log),"单题复算未通过")
        elif log["format"]=="thermal-challenge-1":
            from discovery.challenge import replay as replay_challenge
            replay_challenge(log)
            show_new(log)
        elif log["format"] in ("thermal-inspection-1","thermal-fixed-1"):
            from discovery.schedule import replay as replay_inspect
            replay_inspect(log)
            show_new(log)
        elif log["format"]=="thermal-certified-1":
            from discovery.schedule import deploy
            item=log["item"]
            expected=deploy(log["report"],item["case"],F(item["plan"]["step"]),
                            item["corner_price"],item["plan"]["budget"])
            require(digest(expected["grid"])==digest(item),"Changed grid deployment")
            print(*decision(item["plan"],item["n"]),sep="\n")
        elif log["format"]=="thermal-model-panel-1":
            replay_panel(log)
            print(log["model_conjecture"])
        else:
            replay(log)
            summary(log)
        print("记录核验通过。")
    elif a.mode=="live":
        print("将使用已登录的 Codex CLI 发起有上限的模型请求。原始回执只存放在输出目录的 private 子目录中。",flush=True)
        r=live(a.out,world=a.world,seed=a.seed,model=a.model,limit=a.limit,resume=a.resume)
        replay_panel(r)
        print(r["model_conjecture"])


if __name__=="__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, RuntimeError, TypeError, ZeroDivisionError) as exc:
        print("操作未完成。",str(exc),file=sys.stderr)
        raise SystemExit(1)
