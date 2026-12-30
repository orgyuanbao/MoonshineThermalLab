"""Native offline UI. One button means one actual, verified experiment."""
from __future__ import annotations
from pathlib import Path
from fractions import Fraction as F
import os
import tempfile
from datetime import datetime
from uuid import uuid4
import tkinter as tk
from tkinter import ttk
from runtime import ROOT,require
from thermal_agent import rational
from verify_proof import read,Q
from .words import WORLDS_ZH, POLICY_ZH, STATUS, amount, rule_words, trial_text, decision, outward
from .session import run
from .application import apply_case,grid
from .thermal_study import demonstration
from .cooperation import replay_panel

DATA=ROOT/"results"/"discovery"
FONT="Microsoft YaHei UI"
INK="#182B39"
MUTED="#506674"
ACCENT="#00675B"
WARM="#99431C"
BG="#F2F6F6"
PAPER="#FFFFFF"
RULE="#D7E1E2"


def label(parent, value, size=16, bold=False, color=INK, **kwargs):
    return tk.Label(parent,text=value,bg=parent.cget("background"),fg=color,anchor="w",justify="left",
                    font=(FONT,-size,"bold" if bold else "normal"),borderwidth=0,padx=0,pady=0,**kwargs)


def button(parent, value, action, main=False):
    return tk.Button(parent,text=value,command=action,cursor="hand2",bg=ACCENT if main else "#E0ECEB",
                     fg="white" if main else INK,activebackground="#D0E4DF",activeforeground=INK,
                     relief="flat",bd=0,highlightthickness=0,font=(FONT,-16,"bold" if main else "normal"),
                     padx=12,pady=7)


def field(parent, label_text, initial, values=None, editable=False):
    label(parent,label_text,15,True,MUTED).pack(fill="x",pady=(14,5))
    var=tk.StringVar(value=initial)
    if values:
        w=ttk.Combobox(parent,values=values,textvariable=var,state="normal" if editable else "readonly",
                       font=(FONT,-16))
    else:
        w=tk.Entry(parent,textvariable=var,bg="white",fg=INK,font=(FONT,-16),relief="flat",
                   highlightthickness=1,highlightbackground=RULE,highlightcolor=ACCENT)
    w.pack(fill="x",ipady=4)
    return var,w


def render(box, parts):
    box.config(state="normal")
    box.delete("1.0","end")
    for tag,line in parts:
        box.insert("end",line+"\n",tag)
    box.config(state="disabled")
    box.yview_moveto(0)


def choice(mapping,value):
    return next(k for k,name in mapping.items() if name==value)


class Desk:
    def __init__(self, root, home):
        self.root,self.home=root,Path(home)
        self.previous=None
        self.run_path=None
        self.last_grid=None
        self.panel=read(DATA/"panel.json")
        self.scores=read(DATA/"scores.json")
        self.grid_scores=read(DATA/"grid_score.json")
        root.title("ThermalAgent  ·  跨问题数学实验")
        root.configure(bg=PAPER)
        width=min(1160,max(900,root.winfo_screenwidth()-60))
        height=min(792,max(640,root.winfo_screenheight()-85))
        root.geometry(f"{width}x{height}")
        root.minsize(900,640)
        style=ttk.Style(root)
        style.theme_use("clam")
        style.configure("TCombobox",padding=(7,2),bordercolor=RULE,fieldbackground=PAPER)
        style.map("TCombobox",fieldbackground=[("readonly",PAPER)],foreground=[("readonly",INK)])
        style.configure("Vertical.TScrollbar",background="#DFE9E9",bordercolor=PAPER,troughcolor=PAPER,
                        arrowsize=12)
        head=tk.Frame(root,bg=PAPER)
        head.pack(fill="x",padx=26,pady=(17,13))
        label(head,"ThermalAgent",26,True,INK).pack(side="left",padx=(0,26))
        self.tabs=[]
        for i,title in enumerate(("自主选题","模型协作","温度图实测","策略对照","反例与选题","跨问题")):
            b=button(head,title,lambda i=i:self.switch(i))
            b.config(font=(FONT,-16,"bold"),padx=8)
            b.pack(side="left",padx=2)
            self.tabs.append(b)
        label(head,"离线研究版",14,True,ACCENT).pack(side="right")
        tk.Frame(root,bg=RULE,height=1).pack(fill="x")
        footer=tk.Frame(root,bg=INK)
        footer.pack(fill="x",side="bottom")
        self.msg=label(footer,"",14,False,"#EEFAF9")
        self.msg.pack(fill="x",padx=22,pady=8)
        self.pages=[]
        for _ in self.tabs:
            page=tk.Frame(root,bg=PAPER)
            rail=tk.Frame(page,bg=BG,width=307)
            rail.pack(side="left",fill="y")
            rail.pack_propagate(False)
            side=tk.Frame(rail,bg=BG)
            side.pack(fill="both",expand=True,padx=22,pady=(20,10))
            right=tk.Frame(page,bg=PAPER)
            right.pack(expand=True,fill="both",padx=(26,10),pady=(17,12))
            self.pages.append((page,side,right))
        self.study_page()
        self.model_page()
        self.grid_page()
        self.strategy_page()
        self.challenge_page()
        from multilab.desktop import LabPage
        self.multi = LabPage(self)
        self.switch(5)

    def switch(self,index):
        for j,((frame,_,_),tab) in enumerate(zip(self.pages,self.tabs)):
            frame.pack_forget()
            tab.configure(bg="#E3F1EE" if j==index else PAPER,fg=ACCENT if j==index else MUTED)
        self.pages[index][0].pack(fill="both",expand=True)
        self.note(("点击“下一轮”逐题观察，或点“开始研究”一次跑完。输入相同的种子可复现实验。",
                   "这是存档回放。点击“重新验算”会调用本地数学工具，不发起模型请求。",
                   "所有误差都相对于离散导热方程的解。格子坐标从左下角开始。",
                   "同一批问题、同一套候选公式、同样的提问上限。比较选例策略。",
                   "默认种子 45。点击“寻找题池外的反例”，看程序如何把 15 条候选规律缩小到 1 条。",
                   "点击“下一轮”观察选题，也可以直接输入自己的数据。")[index])

    def note(self,txt,error=False):
        self.msg.config(text=txt,fg="#FFCAA4" if error else "#EEFAF9")

    def busy(self,txt,fn):
        self.note(txt)
        self.root.config(cursor="watch")
        self.root.update_idletasks()
        try:
            fn()
        except Exception as exc:
            self.note("操作未完成，请检查输入。"+str(exc)[:90],True)
        finally:
            self.root.config(cursor="")

    def article(self,parent):
        frame=tk.Frame(parent,bg=PAPER)
        frame.pack(expand=True,fill="both")
        box=tk.Text(frame,wrap="char",bg=PAPER,fg=INK,bd=0,highlightthickness=0,spacing1=2,spacing3=5,
                    selectbackground="#C2E4DC",font=(FONT,-17),cursor="arrow",width=1,height=1)
        scroll=ttk.Scrollbar(frame,command=box.yview)
        scroll.pack(fill="y",side="right")
        box.pack(expand=True,fill="both",padx=(0,11))
        box.config(yscrollcommand=scroll.set)
        for tag,size,bold,c,top,bottom in (
                ("h",25,True,INK,0,9),("big",24,True,ACCENT,3,9),("a",18,True,ACCENT,9,4),
                ("b",18,True,INK,9,4),("p",17,False,INK,2,6),("muted",15,False,MUTED,4,6),
                ("warn",18,True,WARM,8,3),("mono",17,True,INK,3,5)):
            box.tag_configure(tag,font=("Consolas" if tag=="mono" else FONT,-size,"bold" if bold else "normal"),
                              foreground=c,spacing1=top,spacing2=3,spacing3=bottom)
        return box

    def challenge_page(self):
        _,left,right=self.pages[4]
        label(left,"选择一次实验",20,True).pack(fill="x")
        self.cx_world,_=field(left,"隐藏的评分规则",WORLDS_ZH["both"],list(WORLDS_ZH.values()))
        self.cx_seed,_=field(left,"初始题池种子","45")
        self.cx_go=button(left,"寻找题池外的反例",self.challenge_demo,True)
        self.cx_go.pack(fill="x",pady=(14,4))
        from .schedule import STRATEGIES
        self.cx_method,_=field(left,"可用的实验条件",STRATEGIES["three"],list(STRATEGIES.values()))
        self.cx_grid=button(left,"按所选条件核验第 331 组",self.diagnose_grid)
        self.cx_grid.pack(fill="x",pady=4)
        self.cx_check=button(left,"验证最少提问次数",self.check_optimal)
        self.cx_check.pack(fill="x",pady=4)
        button(left,"打开实验记录",self.open_logs).pack(fill="x",pady=4)
        label(left,"种子仅用于寻找反例。",15,
              False,MUTED,wraplength=252).pack(fill="x",pady=(2,0))
        self.cx_log=self.article(right)
        self.cx_last=None
        render(self.cx_log,[
            ("h","几个公式都算对了，怎么知道该信哪一个？"),
            ("p","我们要修正一张温度图。每改一格需要付费，能改的幅度也可能受限。预算有限时，怎样让全图最大的误差尽量小？"),
            ("a","从一格开始"),
            ("p","假设真温度比预测低 2 度到高 1 度，只能按 2 度的整数倍调整。保持原样，最坏差 2 度。把预测调低 2 度，最坏反而差 3 度。能把误差降到零的猜想就被推翻了。"),
            ("b","自己找反例"),("p","保留左侧默认设置，点击“寻找题池外的反例”。程序先解一批小题，遇到难分高下的规律，再挑出最能区分它们的问题。"),
            ("b","根据回答换题"),("p","在“可用的实验条件”选择自适应四问，再核验第 331 组。切换评分规则，观察下一题怎样变化。若允许更大的题目，三道固定题就够用。"),
            ("muted","每次测量由本地穷举工具完成。界面显示实际误差单位，原始记录用两倍误差保存半整数。")])

    def save_counter(self,report):
        from runtime import dump
        name=datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid4().hex[:8]+".json"
        dump(self.home/name,report)
        self.cx_last=report
        self.note("记录已保存。点击“打开实验记录”查看 "+name+"，可用 replay 重算。")

    def challenge_demo(self):
        def action():
            from .challenge import run as experiment
            w=choice(WORLDS_ZH,self.cx_world.get())
            log=experiment(w,seed=int(self.cx_seed.get()))
            before=log["before"]
            n=len(log["history"])
            probes=log["probes"]
            count="   →   ".join([str(before["classes"])]+[str(p["classes"]) for p in probes])
            items=[("h","题池里的答案都一样，还能问什么？"),
                   ("p",f"从 32 道题中测了 {n} 道。剩下 {before['remaining']} 个表达式，代表 {before['classes']} 条规律。"),
                   ("big","剩余规律　"+count)]
            from .explain import explanation
            for p in probes:
                top=p["conjectures"][0]
                title="推翻原猜想" if p["refuted_incumbent"] else "排除其他猜想"
                items.extend([("b",f"第 {p['turn']} 道追加题　{title}"),("p",trial_text(p["trial"])),
                              ("warn" if p["refuted_incumbent"] else "a",
                               f"首选预测 {amount(top['prediction2'])}　　实测 {amount(p['observed2'])}"
                               f"　　还剩 {p['classes']} 条规律"),("p",explanation(p,w))])
            if log["result"]["status"]=="unique_class":
                items.append(("b","最后保留的规律"))
                items.append(("p",rule_words(log["result"]["selected"])))
            else:
                items.append(("warn","仍有分歧，暂时保留多种解释。"))
            render(self.cx_log,items)
            self.save_counter(log)
        self.busy("正在生成小题，比较不同规律的预测并调用穷举工具…",action)

    def diagnose_grid(self):
        def action():
            from .schedule import run as inspect,deploy,STRATEGIES
            w=choice(WORLDS_ZH,self.cx_world.get())
            selection=choice(STRATEGIES,self.cx_method.get())
            report=inspect(w,"full" if selection=="three" else "micro",selection=="seven")
            step=F(1,1000) if w in ("both","step") else F(0)
            price=2 if w in ("both","priced") else 1
            record=deploy(report,"331",step,price,price)["grid"]
            title,reason=decision(record["plan"],record["n"])
            description={"tree":"第一题固定。每次测量后，沿实测值对应的分支选下一题，再排除不相符的公式。",
                         "seven":"题面只含一格或两格，端点为 −2 到 2 的整数。所有题目必须在第一次测量前选定。",
                         "three":"允许扩大题目范围后，三道固定题就能排除全部错误公式。每题预算 2 点，区间后标明改格费用。"}
            items=[("h",f"{STRATEGIES[selection]}　核验 24 × 24 温度图"),("p",description[selection])]
            for p in report["history"]:
                items.extend([("a",f"第 {p['turn']} 问　　实测 {amount(p['observed2'])}"
                              f"　　表达式 {p['survivors_before']:,} → {p['survivors']:,}"
                              f"　　剩余规律 {p['classes']:,} 条"),("p",trial_text(p["trial"]))])
            items.extend([("b","识别结果　"+WORLDS_ZH[w]),
                          ("p",f"第 331 组，容差 0.001，"+("调温步长 0.001" if step else "可连续调温")
                           +f"，右上角费用 {price} 点，预算 {price} 点。"),
                          ("big",title),("p",reason)])
            render(self.cx_log,items)
            self.save_counter({"format":"thermal-certified-1","report":report,"item":record})
        self.busy("正在测量并用逐格可行性检查复核温度图…",action)

    def check_optimal(self):
        def action():
            from verify_questions import verify,verify_tree,verify_three
            folder=ROOT/"results"/"counterexample"
            wide=verify_three(read(folder/"three.json"))
            fixed=verify(read(folder/"seven.json"))
            adaptive=verify_tree(read(folder/"tree.json"))
            render(self.cx_log,[("h","怎样用最少的测量排除错误公式？"),
                ("big",f"固定 {fixed['minimum']} 题　自适应 {adaptive['minimum_depth']} 问　扩展后 {wide['minimum']} 题"),
                ("b","扩展题域为什么至少需要三题？"),
                ("p","把正确答案写成三个量的最大值。选三个错误公式，各漏掉一项。只有被漏掉的那项单独最大时，才会算错。一道题最多能揭穿其中一个。"),
                ("b","小题域为什么至少要七道固定题？"),
                ("p","在 11,025 道小题中，程序找到了七个特定的错误猜想与评分规则组合。任意一道最多能揭穿其中一个。找到的七题排除了全部错误组合。"),
                ("b","为什么看过回答后只需四问？"),
                ("p","每种评分规则都有四个必须分别检验的错误猜想。决策树从同一道题出发，按实测值选择后续题目，四条路径都在第四问完成。"),
                ("a","核验通过"),
                ("p",f"独立核验器区分了 {fixed['signature_count']:,} 条数学规律，并逐条复算四条路径。"),
                ("muted","小题域设计使用 44,100 个评分，三题方案另用 125,472 个。若只需辨认四个预设规则，两题就够了。")])
            self.note("已用标准库程序重算三份证书。最少题数限于本项目的小题范围和公式集合。")
        self.busy("正在枚举小题，核验三份证书…",action)

    def study_page(self):
        _,left,right=self.pages[0]
        label(left,"让程序自己选实验",20,True).pack(fill="x")
        self.world,_=field(left,"评分规则（对选题程序隐藏）",WORLDS_ZH["both"],list(WORLDS_ZH.values()))
        self.policy,_=field(left,"选题方式",POLICY_ZH["active"],list(POLICY_ZH.values()))
        self.seed,_=field(left,"题池种子", "47")
        bar=tk.Frame(left,bg=BG)
        bar.pack(fill="x",pady=(21,7))
        self.start_button=button(bar,"开始研究",lambda:self.go(False),True)
        self.start_button.pack(side="left",fill="x",expand=True,padx=(0,6))
        self.step_button=button(bar,"下一轮",lambda:self.go(True))
        self.step_button.pack(side="left",fill="x",expand=True)
        button(left,"重置本次研究",self.reset).pack(fill="x",pady=3)
        button(left,"打开实验记录文件夹",self.open_logs).pack(fill="x",pady=4)
        label(left,"一次最多测 16 题。每次都重新生成备选题，程序只能看到已测题的答案。",15,
              False,MUTED,wraplength=253).pack(fill="x",pady=(13,0))
        self.log=self.article(right)
        self.reset()

    def open_logs(self):
        self.home.mkdir(parents=True,exist_ok=True)
        if hasattr(os,"startfile"):
            os.startfile(str(self.home))
        else:
            self.note(str(self.home))

    def reset(self):
        self.previous=None
        self.run_path=None
        self.note("已重置。原有日志仍保存在本地。")
        render(self.log,[("h","一张温度图超标了，有限预算该怎么用？"),
            ("p","[8, 9] 表示真温度比预测高 8 到 9 个单位。把预测提高 8，误差就变成 [0, 1]。"),
            ("b","想找出什么规律？"),
            ("p","给定修改预算，怎样把整张图中最大的绝对误差压到最低？调温可能有步长限制，每格也可能收费不同。"),
            ("b","程序怎么研究？"),
            ("p","它会从区间宽度、中点、修改顺序等组件组合出 7,861 个表达式，先算出各自的预测，再优先挑选最能分出对错的题。"),
            ("a","试试点左侧的“下一轮”"),
            ("p","你会看到本轮的猜想、它预测的数值、穷举算出的结果，以及还剩下多少个候选。换一个评分规则，可以比较下一轮选题怎么变。"),
            ("muted","小例子使用便于手算的整数。“温度图实测”使用方板导热仿真数据。")])

    def go(self,once):
        def action():
            w=choice(WORLDS_ZH,self.world.get())
            p=choice(POLICY_ZH,self.policy.get())
            seed=int(self.seed.get())
            require(0<=seed<2**48,"请输入非负整数种子")
            old=self.previous if once else None
            if old and any(old["settings"][k]!=v for k,v in dict(seed=seed,policy=p,world=w).items()):
                old=None
            if old and (old["result"]["status"]!="budget" or old["settings"]["budget"]>=16):
                self.note("这次实验已结束。点击重置、换一套规则或更改种子即可开始新实验。")
                return
            if not old:
                tag=datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid4().hex[:6]
                self.run_path=self.home/(tag+".json")
            budget=(len(old["history"])+1 if old else 1) if once else 16
            log=run(w,seed=seed,policy=p,budget=budget,checkpoint=self.run_path,resume=old)
            self.previous=log
            rows=log["history"]
            row=rows[-1]
            chosen=row["conjectures"][0]
            count="   →   ".join([f"{log['candidates']:,}"]+[str(r["survivors"]) for r in rows])
            tested=amount(row["observed2"])
            items=[("h",f"第 {len(rows)} 轮　"+STATUS[log["result"]["status"]]),
                   ("big",count),
                   ("muted","上面是每轮剩下的表达式数量。相同的数学规律可能有不同写法。"),
                   ("b","这次测哪道题？"),
                   ("p",trial_text(row["trial"]))]
            if p=="active":
                items.append(("p",f"剩余公式给出 {len(row['votes2'])} 种答案。选这题，无论哪种答案成立，至多还剩 {row['worst_remaining']} 个候选。"))
            items.extend([("b","计算前的猜想"),("p",rule_words(chosen["formula"])),
                    ("warn" if row["refuted_incumbent"] else "a",
                     f"猜想预测 {amount(chosen['prediction2'])}，穷举结果 {tested}。"+
                     ("这个猜想被排除了。" if row["refuted_incumbent"] else "这个猜想暂时保留。")),
                    ])
            if row["refuted_incumbent"]:
                items.extend([("b","根据结果换一个猜想"),("p",rule_words(row["next_conjecture"]))])
            elif row["survivors"]==1:
                items.append(("muted","候选范围内只剩上面这个表达式。一般情形还可以用端点和预算不等式证明。"))
            if len(rows)>1:
                items.append(("b","已测的问题"))
                for r in rows:
                    items.append(("muted",f"第 {r['turn']} 轮　{trial_text(r['trial'])}　实测 {amount(r['observed2'])}"))
            render(self.log,items)
            self.note("记录已保存　"+self.run_path.name+"　　"+("点击“下一轮”继续" if budget<16 and log["result"]["status"]=="budget" else "可切换规则或种子重试"))
        self.busy("正在生成候选公式、比较预测并调用 Moonshine 数学工具…",action)

    def model_page(self):
        _,left,right=self.pages[1]
        label(left,"一次真实的协作记录",20,True).pack(fill="x")
        label(left,"GPT-6.3 Astra 提出两道题，Moonshine 调度工具。剩下的实验由程序继续选。",16,
              False,MUTED,wraplength=250).pack(fill="x",pady=(12,13))
        self.rounds=[]
        for i,title in enumerate(("1　模型检验修改费用","2　模型检验调温步长","3　程序选出四格题",
                                   "4　程序选出三格题","5　程序选出两格题","汇总　谁做了什么")):
            b=button(left,title,lambda i=i:self.select_turn(i))
            b.pack(fill="x",pady=3)
            self.rounds.append(b)
        self.replay_button=button(left,"重新验算这五轮",self.rerun_panel,True)
        self.replay_button.pack(fill="x",pady=(15,0))
        self.archive=self.article(right)
        self.select_turn(5)

    def select_turn(self,i):
        for j,b in enumerate(self.rounds):
            b.config(bg="#D4E8E4" if i==j else BG,fg=ACCENT if i==j else INK,anchor="w")
        panel=self.panel
        if i==5:
            stages=[row["result"] for row in panel["history"]]+panel["extra_queries"]
            chain="   →   ".join([f"{stages[0]['before']:,}"]+[str(r["remaining"]) for r in stages])
            render(self.archive,[("h","模型提出猜想，程序接着找反例"),("big",chain),
                ("b","我们编写的部分"),
                ("p","表达式生成器、提问策略、穷举验算工具和研究记录。每次实验后，程序淘汰预测错误的候选，再看哪道题最能分出剩余公式的差别。"),
                ("b","GPT-6.3 Astra 做了什么？"),
                ("p","它自己设计了两道题，推断出按价格扣费和固定步长两条规则，并提出一般公式。这时还有 18 个候选与观察一致。"),
                ("b","Moonshine 做了什么？"),
                ("p","把允许的工具及参数交给模型，校验并分派请求。实验值由 Python 穷举计算。"),
                ("a","本地程序独立追加了 3 次实验"),
                ("p","最后剩下的表达式与模型猜想一致。一般情形的依据是区间端点和预算约束的数学推导。"),
                ("muted","模型有 2 次出题、1 次总结。另有 1 次请求因断线被审计程序拒收，从断点恢复后才提交结论。")])
            return
        r=panel["history"][i]["result"] if i<2 else panel["extra_queries"][i-2]
        a=[("h",self.rounds[i].cget("text").strip()),("big",f"{r['before']:,}   →   {r['remaining']}  个候选"),
           ("b","本轮输入"),("p",trial_text(r["trial"]))]
        if i<2:
            a += [("b","模型先给的预测"),("p",panel["history"][i]["purpose"])]
        else:
            a += [("b","程序怎样选题？"),
                  ("p","用所有剩余公式预测备选题的答案，挑出最坏情况下也能排除最多候选的一题。模型已停止提问。")]
        a.append(("a","数学工具穷举得到 "+r["radius"]))
        comments=[
            "预算是 2 点。若每格收费 2 点，只能改一格。不改第一格，最坏误差为 16。改第一格，第二格仍有 12，结果正好是 12。这一题还不能判断步长限制。",
            "中点是 −22.5。允许任意偏移，最坏误差是 1.5。若只能取 15 的整数倍，最近是 −15 或 −30，两种选择的最坏误差都是 9。",
            "18 个候选给出 4、4.5、6、7、9 五个答案，分别有 4、4、4、4、2 票。第一格区间宽 8，怎么移动都会留下至少 4。实测是 4，淘汰 14 个候选。",
            "剩下 4 个猜想，两个预测 6，另两个分别预测 8 和 9。改前两格合计花 6 点，第三格保持原值，最坏误差是 6。若还想更低，三格都得改，预算就不够。",
            "按编号先给第一格预留 1 点，第二格就改不起，预测结果是 6。若先处理误差最大的第二格，用 2 点把它的预测调低 4，误差就变成 [−2, 1]。第一格不动，整图的最小上界是 2。穷举排除了按编号分配的猜想。"]
        a.extend([("p",comments[i]),("muted","这是历史实验。左侧按钮可以用原始输入重新验算。")])
        render(self.archive,a)

    def rerun_panel(self):
        def action():
            replay_panel(self.panel)
            self.note("五次实验及模型调用回执已核对，所有计算结果一致。本次没有联网。")
        self.busy("Moonshine 正在用原始输入重放工具调用…",action)

    def grid_page(self):
        _,left,right=self.pages[2]
        label(left,"温度图核验与改格",20,True).pack(fill="x")
        self.choices={"331":"第 331 组　24 × 24","518":"第 518 组　96 × 96","963":"四边全弱　96 × 96"}
        self.which,combo=field(left,"温度图工况",self.choices["331"],list(self.choices.values()))
        self.step,_=field(left,"调温步长（0 表示连续）","0.001",["0.001","0.003","0"],True)
        self.price,_=field(left,"右上格费用（其他格均为 1）","1")
        self.limit,_=field(left,"可用预算","1")
        def preset(event):
            self.limit.set({"331":"1","518":"0","963":"963"}[choice(self.choices,self.which.get())])
            self.price.set("1")
            self.step.set("0.001")
        combo.bind("<<ComboboxSelected>>",preset)
        self.grid_button=button(left,"核验并尝试修正",self.use_grid,True)
        self.grid_button.pack(fill="x",pady=(18,6))
        button(left,"另看第 165 组的上界",self.demo_tilt).pack(fill="x",pady=3)
        self.top=tk.Frame(right,bg=PAPER)
        self.top.pack(fill="x",pady=(0,10))
        self.image=label(self.top,"")
        self.image.pack(side="left",padx=(0,20))
        self.info=label(self.top,"",16,False,MUTED,wraplength=370)
        self.info.pack(side="left",expand=True,fill="x")
        self.out=self.article(right)
        render(self.out,[("h","已有温度图，能通过千分之一的要求吗？"),
               ("p","先用原导热方程核验每格温度范围，再计算哪些格子必须改，哪些允许不动。"),
               ("b","试验一　步长会改变结论吗？"),
               ("p","用第 331 组。先按 0.001 调温，再把步长改成 0.003，观察右上角的误差范围。"),
               ("b","试验二　预算够吗？"),
               ("p","用四边全弱的 96 × 96 网格。预算填 963，再改成 962。"),
               ("muted","固定步长和修改费用是本次提出的扩展条件。实际温度区间来自项目中的网格方程。")])

    def heatmap(self,case,n):
        _,intervals,_=grid(case)
        img=tk.PhotoImage(width=n,height=n)
        colors=[]
        for j in reversed(range(n)):
            row=[]
            for i in range(n):
                l,u=intervals[j*n+i]
                v=float(max(-l,u))*1000
                start=(233,245,243)
                end=(6,90,85)
                if v>1:
                    color=(195,77,23)
                else:
                    color=tuple(round(a+(b-a)*v) for a,b in zip(start,end))
                row.append("#%02x%02x%02x"%color)
            colors.append("{"+" ".join(row)+"}")
        img.put(" ".join(colors))
        self.map_img=img.zoom(192//n)
        self.image.config(image=self.map_img)
        self.info.configure(wraplength=max(280,self.root.winfo_width()-620))

    def use_grid(self):
        def action():
            key=choice(self.choices,self.which.get())
            q,price,b=rational(self.step.get()),int(self.price.get()),int(self.limit.get())
            require(0<=q<=1 and 1<=price<=100000 and 0<=b<=1000000,"请输入合理的非负步长和预算，费用至少为 1")
            w=("step" if q else "free") if price==1 else ("both" if q else "priced")
            r=run(w)
            rec=apply_case(key,r["result"],step=q,corner=price,budget=b)
            a=rec["plan"]
            n=rec["n"]
            title,desc=decision(a,n)
            self.heatmap(key,n)
            self.info.config(text=(f"{self.which.get()}\n原图每格的误差上界\n\n绿色越深，上界越大。\n橙色表示可能超标。\n"
                                   f"必改 {a['count_forced']:,} 格，可能超标 {a['count_suspect']:,} 格。"))
            p=[("h",title),("muted",f"本次设置　步长 {q if q else '连续'}　右上格费用 {price}　预算 {b}"),("p",desc)]
            if key=="331":
                l,u=map(F,rec["corner_interval"])
                p.append(("b",f"右上角原误差在 [{outward(l,False)}, {outward(u)}]"))
                if a["shifts"]:
                    z=F(a["shifts"][0][1])
                    p.append(("p",f"把该格预测提高约 {float(z):.9f}，新误差落在 [{outward(l-z,False)}, {outward(u-z)}]。"))
                elif a["reason"]=="step_gap" and q==F(3,1000):
                    p.append(("p","不调，误差比 0.001 大一点。调高 0.003 后又多调了接近 0.002。其他整数倍只会离目标更远。"))
            p.extend([("a","预算内能达到的最小最大误差"),
                      ("p",f"已证范围为 [{outward(a['optimistic'],False)}, {outward(a['robust'])}]。"),
                      ("muted","上面的方案以达到 0.001 并节约费用为目标。这里的范围衡量用完可用预算后能把误差压到多低。")])
            render(self.out,p)
            self.last_grid=rec
            self.note(f"已重算 {len(r['history'])} 轮公式实验，核验 {n*n:,} 个格子。所有偏移均按精确分数检查。")
        self.busy("正在重新选题、逐格核验证书、检查预算与步长…",action)

    def demo_tilt(self):
        def action():
            r=demonstration()
            self.image.config(image="")
            self.info.config(text="")
            render(self.out,[("h","第 165 组　同一张图，换一份证明"),
               ("p","误差小于或等于 0.001 就合格。边界迭代到第 4 步，旧证明还无法判定。"),
               ("big",f"{outward(F(r['before_hi'],Q),True,10)}    →    {outward(F(r['after_hi'],Q),True,10)}"),
               ("b","右上角最难判，程序怎样处理？"),
               ("p","程序尝试给辅助温度场加一个线性斜坡。线性函数在内点满足离散调和方程，所以只要从边界不等式里找可行的斜率。"),
               ("p","找到后，用原整数验证器逐格重查。温度预测本身没有修改，新上界已低于 0.001，可以直接通过。"),
               ("a","这条路什么时候有用？"),
               ("p","它能在不给求解器增加迭代步数的情况下继续找证明。若允许继续算，本次对照中多算一步通常更有效。")])
            self.note("已重算第 165 组，原独立验证器通过。边界迭代 4 步，证书核验 2 次，改格 0 个。")
        self.busy("正在计算原工况并搜索可验证的斜率…",action)

    def strategy_page(self):
        _,left,right=self.pages[3]
        label(left,"比较提问方式",20,True).pack(fill="x")
        self.turn,_=field(left,"最多能问几题？","6",["4","6","16"])
        self.subset,_=field(left,"选取哪组规则？","全部规则",["全部规则"]+list(WORLDS_ZH.values()))
        button(left,"查看对照结果",self.compare,True).pack(fill="x",pady=(20,6))
        label(left,"48 批独立生成的题池，每批 384 道题。四种环境共享同一批输入。",16,
              False,MUTED,wraplength=245).pack(fill="x",pady=(13,0))
        self.score=self.article(right)
        self.compare()

    def compare(self):
        key="all" if self.subset.get()=="全部规则" else choice(WORLDS_ZH,self.subset.get())
        items=self.scores["summary"][key]
        k=self.turn.get()
        a=[("h",f"最多问 {k} 题，多少场实验消除了分歧？"),
           ("p","下方统计已经消除分歧的场次。剩余表达式在本批 384 道题上的答案全部相同，记作一场达成一致。")]
        for strategy,title in POLICY_ZH.items():
            record=items[strategy]
            r=record["at"][k]
            a.extend([("a" if strategy=="active" else "b",
                       f"{title}　　{r['agreed']} / {record['runs']} 场达成一致"),
                      ("muted",f"首选表达式通过全部 1,024 道外测题的场次　{r['perfect']} / {record['runs']}")])
        a.extend([("b","达成一致与算对新题是两件事"),
                  ("p","选题时只见过 1 至 4 格的小题。先把每场的公式和记录保存下来，再用 5 至 8 格的题检验。一个首选公式可能已经算对所有新题，其他尚未被排除的候选仍有不同答案。"),
                  ("muted","所有策略使用同样的 7,861 个表达式。若事先只给四个正确公式供选择，两道精心设计的题已足够区分。")])
        render(self.score,a)


def self_check(ui):
    ui.root.update_idletasks()
    from multilab.desktop import self_check as check_multi
    check_multi(ui.multi)
    ui.switch(4)
    ui.cx_go.invoke()
    require(ui.cx_last and [e["classes"] for e in ui.cx_last["probes"]]==[3,1],"Active probes")
    from .schedule import STRATEGIES
    for key,expected in (("three",3),("tree",4),("seven",7)):
        ui.cx_method.set(STRATEGIES[key])
        ui.cx_grid.invoke()
        require(ui.cx_last["item"]["plan"]["state"]=="certified" and
                ui.cx_last["report"]["result"]["queries"]==expected,"Design deployment")
    ui.cx_check.invoke()
    require("最少题数" in ui.msg.cget("text"), "Optimality checks")
    ui.switch(0)
    ui.step_button.invoke()
    require(ui.previous and len(ui.previous["history"])==1,"First experiment failed")
    ui.step_button.invoke()
    require(len(ui.previous["history"])==2,"Resume failed")
    ui.start_button.invoke()
    require(ui.previous["result"]["status"]=="identified" and len(ui.previous["history"])==4,
            "Unexpected default search")
    ui.seed.set("824")
    ui.world.set(WORLDS_ZH["priced"])
    ui.start_button.invoke()
    require(ui.previous["settings"]["seed"]==824 and ui.previous["settings"]["world"]=="priced",
            "New selection failed")
    ui.switch(1)
    for i in range(6):
        ui.select_turn(i)
    ui.replay_button.invoke()
    require("结果一致" in ui.msg.cget("text"),"Model replay")
    ui.switch(2)
    for k,step,budget,state in [("331","0.001","1","certified"),("331","0.003","1","impossible"),
                                  ("518","0","0","certified"),("963","0.001","962","impossible")]:
        ui.which.set(ui.choices[k])
        ui.step.set(step)
        ui.limit.set(budget)
        ui.grid_button.invoke()
        require(ui.last_grid and ui.last_grid["case"]==k and ui.last_grid["plan"]["state"]==state,"Grid view")
    ui.demo_tilt()
    require("第 165 组" in ui.msg.cget("text"),"Additional certificate")
    ui.switch(3)
    for stage in ("4","6","16"):
        ui.turn.set(stage)
        ui.compare()
        require("主动选题" in ui.score.get("1.0","end"),"No comparison")
    ui.root.update_idletasks()


def launch(test=False):
    root=tk.Tk()
    root.withdraw()
    try:
        if test:
            with tempfile.TemporaryDirectory() as home:
                self_check(Desk(root,home))
            print("Passed UI: 4 cross-domain studies, custom tables, manual data, witnesses, challenge, adaptive deployment, optimality, real step, resume, new seed and rule, replay, four price/step cases, proof, comparisons")
        else:
            Desk(root,ROOT/"local-runs"/"research")
            root.deiconify()
            root.mainloop()
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
