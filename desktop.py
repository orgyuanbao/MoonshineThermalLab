"""Native, offline classroom interface. No account, network, browser or API key is required."""
from __future__ import annotations
import json
import sys
from pathlib import Path
import tempfile
from fractions import Fraction as F
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from runtime import ROOT, require
from thermal_agent import ThermalService, CASES, interval, decimal_out, rational, search, WORDS
from repair import refine_goals, temperature_box
from proofs import locate, save_proof
from certificate import Q
import numpy as np

NAVY="#112739"
TEXT="#192d3b"
SOFT="#546b7b"
LINE="#dbe3e8"
GREEN="#086954"
RED="#ab431e"
WHITE="#ffffff"
PAPER="#f4f7f8"
FONT="Microsoft YaHei UI"
MONO="Consolas"
W,H=1114,738


def text(parent,x,y,w,h,txt,size=15,weight=False,color=TEXT,bg=WHITE,mono=False,wrap=False):
    item=tk.Label(parent,text=txt,bg=bg,fg=color,anchor="w",justify="left",padx=0,pady=0,
                  font=(MONO if mono else FONT,-size,"bold" if weight else "normal"),
                  wraplength=w-2 if wrap else 0)
    item.place(x=x,y=y,width=w,height=h)
    return item


def button(frame,x,y,w,h,label,cmd,strong=False):
    normal=GREEN if strong else PAPER
    b=tk.Button(frame,text=label,relief="flat",borderwidth=0,highlightthickness=0,
                activebackground="#d6e8e2",activeforeground=TEXT,cursor="hand2",command=cmd,
                bg=normal,fg=WHITE if strong else TEXT,font=(FONT,-15,"bold" if strong else "normal"))
    b.place(x=x,y=y,width=w,height=h)
    return b


def line(parent,x,y,w,h=1):
    tk.Frame(parent,bg=LINE).place(x=x,y=y,width=w,height=h)


def entry(parent,x,y,w,val):
    e=tk.Entry(parent,font=(MONO,-16),relief="flat",borderwidth=3,highlightthickness=1,
               highlightbackground=LINE,highlightcolor=GREEN,fg=TEXT,bg=WHITE)
    e.place(x=x,y=y,width=w,height=31)
    e.insert(0,val)
    return e


def combo(parent,x,y,w,values,active=0,editable=False):
    c=ttk.Combobox(parent,values=values,font=(FONT,-15),state="normal" if editable else "readonly")
    c.place(x=x,y=y,width=w,height=33)
    c.current(active)
    return c


def output(parent,x,y,w,h):
    t=tk.Text(parent,wrap="char",bg=WHITE,fg=TEXT,borderwidth=0,padx=0,pady=0,
              highlightthickness=0,font=(FONT,-15),spacing1=2,spacing3=4)
    t.place(x=x,y=y,width=w-17,height=h)
    bar=ttk.Scrollbar(parent,command=t.yview,orient="vertical")
    bar.place(x=x+w-15,y=y,width=14,height=h)
    t.configure(yscrollcommand=bar.set)
    t.tag_configure("title",font=(FONT,-17,"bold"),foreground=NAVY,spacing1=7,spacing3=5)
    t.tag_configure("green",font=(FONT,-16,"bold"),foreground=GREEN)
    t.tag_configure("sub",font=(FONT,-14),foreground=SOFT)
    t.tag_configure("code",font=(MONO,-16),foreground=TEXT)
    return t


def replace(t,items):
    t.config(state="normal")
    t.delete("1.0","end")
    for val,tag in items:
        t.insert("end",str(val)+"\n",(tag,) if tag else ())
    t.config(state="disabled")
    t.yview_moveto(0)


class Desktop:
    def __init__(self,root,home):
        self.root,self.home=root,Path(home)
        root.title("ThermalAgent   ·   热仿真误差研究智能体")
        root.tk.call("tk","scaling",96/72)
        root.configure(bg=WHITE)
        sw,sh=root.winfo_screenwidth(),root.winfo_screenheight()
        root.geometry(f"{W}x{H}+{max(0,(sw-W)//2)}+{max(0,(sh-H)//2-18)}")
        root.resizable(False,False)
        style=ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TCombobox",fieldbackground=WHITE,background=WHITE,
                        foreground=TEXT,arrowcolor=TEXT,bordercolor=LINE,padding=3)
        style.map("TCombobox",fieldbackground=[("readonly",WHITE)],selectbackground=[("readonly",WHITE)],
                  selectforeground=[("readonly",TEXT)])
        root.option_add("*TCombobox*Listbox.font",(FONT,-15))
        self.service=ThermalService(self.home/"checks")
        self.last=None
        self.forms=[]
        self.nav=[]
        text(root,27,12,355,39,"ThermalAgent   /   热仿真误差研究",21,True,NAVY)
        for i,title in enumerate(["温度核验","数学搜索","研究回放"]):
            b=button(root,405+i*130,12,119,39,title,lambda i=i:self.select(i))
            self.nav.append(b)
            f=tk.Frame(root,bg=WHITE)
            self.forms.append(f)
        text(root,877,17,210,28,"离线运行    ·    Moonshine",15,True,SOFT)
        line(root,0,64,W)
        self.check_screen()
        self.search_screen()
        self.history_screen()
        self.select(0)
        self.load_case()

    def select(self,index):
        for i,(frame,nav) in enumerate(zip(self.forms,self.nav)):
            nav.config(bg=NAVY if i==index else WHITE,fg=WHITE if i==index else SOFT)
            frame.place_forget()
        self.forms[index].place(x=0,y=65,width=W,height=H-65)

    def check_screen(self):
        f=self.forms[0]
        line(f,305,24,1,616)
        text(f,27,20,250,32,"选择工况",18,True)
        self.casekeys=("exceed","accept","refine")
        self.case=combo(f,27,62,250,["超标案例    ·    新样本 331","临界通过    ·    新样本 518",
                                          "继续迭代    ·    原样本 165","自定参数"])
        self.case.bind("<<ComboboxSelected>>",lambda e:self.load_case())
        text(f,27,114,120,25,"网格边长",14,True,SOFT)
        text(f,157,114,120,25,"误差容差",14,True,SOFT)
        self.n=combo(f,27,145,112,["24","48","96"])
        self.tau=entry(f,157,146,120,"0.001")
        text(f,27,195,250,26,"四边换热系数   0.2 – 5",15,True)
        self.inputs=[]
        for i,title in enumerate(["左","右","下","上"]):
            y=234+42*i
            text(f,27,y,28,31,title,16,False,SOFT)
            self.inputs.append(entry(f,59,y,218,""))
        self.precise=tk.BooleanVar(value=False)
        tk.Checkbutton(f,text="精细模式   ·   宽度 ≤ 10⁻⁸",variable=self.precise,command=self.calculate,anchor="w",bg=WHITE,
                       fg=TEXT,font=(FONT,-15),activebackground=WHITE,highlightthickness=0).place(
                          x=24,y=407,width=255,height=32)
        button(f,27,455,250,47,"核验并修正",self.calculate,True)
        button(f,27,514,119,38,"保存证书",self.save)
        button(f,154,514,123,38,"导出温度表",self.csv)
        self.note=text(f,27,563,251,74,"",14,False,SOFT,wrap=True)
        for e in self.inputs+[self.tau]:
            e.bind("<KeyRelease>",self.dirty)
            e.bind("<Return>",lambda event:self.calculate())
        self.n.bind("<<ComboboxSelected>>",self.dirty)
        self.verdict=text(f,335,16,746,46,"",25,True)
        self.bound=text(f,336,67,756,32,"",17,False,SOFT)
        line(f,336,115,748)
        text(f,336,134,360,30,"修正前的误差分布",18,True)
        self.map=tk.Canvas(f,bg=WHITE,bd=0,highlightthickness=0,cursor="crosshair")
        self.map.place(x=336,y=178,width=336,height=336)
        self.map.bind("<Motion>",self.hover)
        self.map.bind("<Leave>",lambda event:self.hover(None))
        self.maplabel=text(f,336,524,357,26,"",14,True)
        text(f,336,551,342,25,"蓝色为预测偏高，橙色为预测偏低。",14,False,SOFT)
        text(f,336,577,350,26,"颜色取误差区间中点，黑框标出修正格。",14,False,SOFT)
        self.inspect=text(f,336,604,355,28,"",14,False,SOFT)
        text(f,709,134,367,30,"智能体如何判断",18,True)
        self.trace=output(f,709,175,376,452)

    def dirty(self,event=None):
        if event and event.keysym=="Return":
            return
        self.case.current(3)
        self.last=None
        self.note.config(text="参数已变更。请点击“核验并修正”刷新右侧结果。",fg=RED)
        self.verdict.config(text="待核验    ·    右侧暂留上次结果",fg=SOFT)

    def load_case(self):
        i=self.case.current()
        if i==3:
            self.dirty()
            return
        _,n,h=CASES[self.casekeys[i]]
        self.n.set(str(n))
        for e,v in zip(self.inputs+[self.tau],h+[.001]):
            e.delete(0,"end")
            e.insert(0,str(v))
        self.calculate()

    def calculate(self):
        try:
            h=[float(e.get()) for e in self.inputs]
            n=int(self.n.get())
            target=F(1,10**8) if self.precise.get() else None
            task=self.service.run(n,h,rational(self.tau.get()),target=target)
            fix,pos=refine_goals(self.service.agents[n],task,want_peak=True,want_edits=True)
            self.last=task,fix,pos
            self.show_task()
        except Exception as err:
            self.dirty()
            messagebox.showerror("本次未能核验",str(err),parent=self.root)

    def show_task(self):
        t,fix,pos=self.last
        n=t.s.cache.n
        if t.state=="accept":
            headline="全部通过，保留原温度图"
        elif fix.state=="minimum":
            headline=f"原预测超标，最少修正 {len(fix.edits)} 格即可通过"
        elif fix.state=="sufficient":
            headline=f"修正 {len(fix.edits)} 格可通过，最少数量仍待核验"
        else:
            headline="目前无法保证修正后通过"
        self.verdict.config(text=headline,fg=GREEN if fix.state=="minimum" else RED)
        self.bound.config(text=f"原图最大误差   {interval(t.lo,t.hi,10)}      容差   {float(t.tau):.8g}")
        self.note.config(text=f"本次计算在 {4*n-4} 个边格上迭代 {t.s.steps} 步，核验全图 {t.checks} 次。"
                         +("精细目标未达到。" if t.target and not t.ready() else ""),fg=SOFT)
        l,u=temperature_box(t)
        err=(l.astype(float)+u)/(2*Q)-t.s.pred
        self.mid=err.reshape(n,n)
        self.draw_map(fix)
        if pos["unique"]:
            self.maplabel.config(text=f"最大误差在第 {pos['x']} 列、第 {pos['y']} 行（从左下起）")
        else:
            self.maplabel.config(text=f"最大误差还可能出现在 {pos['possible_count']} 格")
        self.hover(None)
        log=[]
        k=0
        for r in t.log:
            if r["kind"]=="trace":
                a,b=r["estimate"]
                label="边界估计跨过容差" if a<=float(t.tau)<b else "转入全图核验"
                if k==3 and a<=float(t.tau)<b:
                    label="再走一步，核验全图"
                log.extend([(f"第 {k} 步    {label}","sub"),(f"[{a:.9f}, {b:.9f}]","code")])
            elif r["kind"]=="pcg":
                k+=r["steps"]
            elif r["kind"]=="dense":
                log.append(("直接求解边界方程","sub"))
            elif r["kind"]=="certify":
                log.extend([(f"第 {k} 步    整数核验 · "+WORDS[r["state"]],"title"),
                            (interval(r["lo"],r["hi"],10),"code")])
        if fix.state!="unresolved" and fix.edits:
            log.append((f"修正后最大误差 ≤ {decimal_out(fix.max_error_units,True,9)}","green"))
            if len(fix.edits)==1:
                j,z=fix.edits[0]
                log.append((f"第 {j%n+1} 列、第 {j//n+1} 行的温度","sub"))
                log.append((f"{t.s.pred[j]:.9f}  →  {z/Q:.9f}",""))
            log.append((f"至少 {fix.forced} 格超标，已改 {len(fix.edits)} 格。其余格保留原预测。",""))
        elif t.state=="accept":
            log.append(("上界不超过容差，原预测可以使用。","green"))
        else:
            log.append(("区间仍不足以确定安全修正值。","sub"))
        replace(self.trace,log)
        if t.checks>2:
            self.trace.yview_moveto(1)

    def draw_map(self,fix):
        a=self.mid[::-1]
        n=len(a)
        v=(a/max(1e-20,float(abs(a).max())))[:,:,None]
        colors=np.array([247.,247.,241.])+np.maximum(0,v)*np.array([-51,-170,-205])+np.minimum(0,v)*np.array([213,146,82])
        pixels=np.repeat(np.repeat(colors.astype(np.uint8),384//n,axis=0),384//n,axis=1)
        # Sample exact cell colors to the fixed display size. No graphical interpolation.
        idx=(np.arange(336)*384//336).astype(int)
        data=pixels[idx][:,idx].tobytes()
        self.img=tk.PhotoImage(data=b"P6\n336 336\n255\n"+data,format="PPM")
        self.map.delete("all")
        self.map.create_image(0,0,image=self.img,anchor="nw")
        step=336/n
        for j,z in fix.edits:
            x,y=j%n,n-1-j//n
            self.map.create_rectangle(x*step+0.5,y*step+0.5,(x+1)*step-1,(y+1)*step-1,
                                      outline="#101e24",width=2 if n<48 else 1)

    def hover(self,event):
        if event is None:
            self.inspect.config(text="移动鼠标可查看各格的误差估计。")
        elif self.last:
            n=len(self.mid)
            x,y=min(n-1,max(0,event.x*n//336)),n-1-min(n-1,max(0,event.y*n//336))
            self.inspect.config(text=f"第 {x+1} 列  第 {y+1} 行    误差约 {self.mid[y,x]:+.8f}")

    def save(self):
        if not self.last:
            return
        path=filedialog.asksaveasfilename(parent=self.root,title="保存可独立核验的证书",
                    defaultextension=".json.gz",initialfile="thermal-proof.json.gz",
                    filetypes=[("压缩证书","*.json.gz"),("JSON","*.json")])
        if path:
            t,f,_=self.last
            try:
                save_proof(path,t,None if f.state=="unresolved" else f)
                self.note.config(text="已保存证书，并按原始方程逐格验算。",fg=GREEN)
            except Exception as err:
                messagebox.showerror("导出失败",str(err),parent=self.root)

    def csv(self):
        if not self.last:
            return
        t,f,_=self.last
        if f.state=="unresolved":
            return messagebox.showwarning("未判定","尚无可靠的修正温度场。",parent=self.root)
        path=filedialog.asksaveasfilename(parent=self.root,title="导出温度场（首行为最下行）",
                    defaultextension=".csv",initialfile="temperature.csv",filetypes=[("CSV","*.csv")])
        if path:
            try:
                np.savetxt(path,f.field(t).reshape(t.s.cache.n,-1),delimiter=",",fmt="%.17g")
                self.note.config(text="保存完成。CSV 首行对应方板底边。",fg=GREEN)
            except Exception as err:
                messagebox.showerror("导出失败",str(err),parent=self.root)

    def search_screen(self):
        f=self.forms[1]
        text(f,30,20,1045,46,"哪一种参考散热条件，能把最坏误差倍数压到最低？",23,True)
        text(f,30,75,1028,29,"设置一个小网格，让智能体逐轮找出最坏的参考误差排列，再用分数计算确定最优值。",16,False,SOFT)
        line(f,30,123,1052)
        text(f,30,149,240,25,"网格边长",15,True)
        self.sn=combo(f,30,184,220,["2","3","4"],1)
        text(f,30,240,240,25,"小峰与大峰的幅值比上限",15,True)
        self.rho=combo(f,30,274,220,["1","1/2","1/5","0"],0,True)
        text(f,30,330,240,25,"起始换热系数",15,True)
        self.start=combo(f,30,365,220,["1","1/5","1/3","5"])
        button(f,30,427,220,47,"运行精确搜索",self.find,True)
        text(f,30,494,238,124,"试试选用四格方板。它没有内部格，最坏排列和最优参考值会一起改变。",15,False,SOFT,wrap=True)
        line(f,283,148,1,475)
        self.answer=text(f,320,138,755,42,"",21,True,GREEN)
        self.history=output(f,320,195,756,427)
        self.find()

    def find(self):
        try:
            n=int(self.sn.get())
            rho=rational(self.rho.get())
            x=search(n,rho,rational(self.start.get()))
            self.answer.config(text=f"最优参考  {x['reference_h']}      最坏放大倍数  {x['upper']} ≈ {float(F(x['upper'])):.6f}")
            items=[]
            for i,row in enumerate(x["rounds"],1):
                a=row["query"]
                k=a["target"]
                items.extend([(f"第 {i} 轮    参考值 {a['reference_h']}","title"),
                              ("最坏工况（左、右、下、上）    "+"   ".join(a["h"]),""),
                              (f"最坏倍数  {a['ratio']}      当前下界  {row['lower']}      目标格  ({k%n+1}, {k//n+1})","")])
            items.append(("最后一轮的参考误差排列，首行为方板上缘","title"))
            field=x["rounds"][-1]["query"]["field"]
            for r in reversed(range(n)):
                items.append(("   ".join(f"{v:>7}" for v in field[r*n:r*n+n]),"code"))
            msg="四个角都接触外边界，目标角两面弱散热时达到最坏值。" if n==2 else (
                "当峰比为零时，全弱散热给出最优值 1。" if rho==0 else
                "全弱散热和全强散热分别给出一升一降的两条直线，交点就是最优值。")
            items.extend([("数值下界与连续区间上界相等。","green"),(msg,"sub")])
            replace(self.history,items)
        except Exception as err:
            messagebox.showerror("请检查搜索参数",str(err),parent=self.root)

    def history_screen(self):
        f=self.forms[2]
        text(f,30,20,1052,42,"模型选了什么实验，程序算出了什么？",23,True)
        text(f,30,69,1064,34,"回放已保存的 GPT-6.3 Astra 实验记录。点击“重算本轮”，由 Moonshine 调用本地工具重新验证结果。",16,False,SOFT)
        line(f,30,121,1053)
        self.sel=combo(f,30,146,266,["实验一   ·   最优参考值","实验二   ·   迭代策略","实验三   ·   最少改几格"],2)
        self.sel.bind("<<ComboboxSelected>>",lambda e:self.load_session())
        self.rounds=tk.Listbox(f,activestyle="none",exportselection=False,font=(FONT,-16),
                               bg=PAPER,fg=TEXT,selectbackground=NAVY,selectforeground=WHITE,
                               highlightthickness=0,borderwidth=0,relief="flat")
        self.rounds.place(x=30,y=205,width=266,height=235)
        self.rounds.bind("<<ListboxSelect>>",lambda e:self.preview())
        button(f,30,465,266,46,"重算本轮",self.redo,True)
        self.replayed=text(f,30,524,266,80,"",15,True,GREEN,wrap=True)
        self.story=output(f,337,145,741,472)
        self.load_session()

    def load_session(self):
        file=("model_session","policy_session","edit_session")[self.sel.current()]
        self.session=json.loads((ROOT/"results"/(file+".json")).read_text(encoding="utf8"))
        self.rounds.delete(0,"end")
        for i,r in enumerate(self.session["history"],1):
            a=r["arguments"]
            detail=(f"n = {a['n']}    ρ = {a['rho']}" if "rho" in a else
                    a.get("policy") or f"{len(a['cells'])} 格，改 {a['budget']} 格")
            self.rounds.insert("end",f"  第 {i} 轮     {detail}")
        self.rounds.selection_set(0)
        self.preview()

    def current_record(self):
        return self.session["history"][(self.rounds.curselection() or (0,))[0]]

    def preview(self):
        r=self.current_record()
        z=r["result"]
        a=r["arguments"]
        items=[("模型选择","title"),(r["intention"],""),("程序回执","title")]
        if "cells" in a:
            for i,(l,u,p) in enumerate(a["cells"],1):
                items.append((f"第 {i} 格    真值在 [{l}, {u}] 内，原预测为 {p}",""))
            items.append((f"最多修改 {a['budget']} 格。原猜想为 {z['original_guess']}，穷举结果为 {z['radius']}。","green"))
        elif "policy" in a:
            b=z["total"]
            items.extend([(f"策略 {a['policy']}  ·  {b['cases']} 次预测，{b['checks']} 次核验，{b['pcg']} 步迭代。",""),
                          ("满足预算" if b["eligible"] else "超过预算","green")])
        else:
            items.append((f"最优参考为 {z['reference']}，端点最坏倍数为 {z['ratio']}。","green"))
        items.extend([("本组实验完成后的模型小结","title"),(self.session["conclusion"],"sub")])
        replace(self.story,items)
        self.replayed.config(text="只重算选中的工具调用，回放时不请求在线模型。",fg=SOFT)

    def redo(self):
        row=self.current_record()
        a=row["arguments"]
        self.replayed.config(text="正在重算…",fg=SOFT)
        self.root.update_idletasks()
        try:
            if "policy" in a:
                import policy_lab as module
                mgr,rt=module.setup(self.home/"policies")
                key=module.TOOL
            elif "cells" in a:
                import budget_lab as module
                mgr=module.setup(self.home/"edits")
                key,rt=module.TOOL,{"mode":"research"}
            else:
                import lab as module
                mgr=module.manager_for(self.home/"anchors")
                key,rt=module.NAME,{"mode":"research"}
            answer=mgr.dispatch(key,a,rt)
            require(answer==row["result"],"本轮结果与原记录存在差异")
            self.replayed.config(text="重算完成，结果与原始回执一致。",fg=GREEN)
        except Exception as err:
            self.replayed.config(text=str(err),fg=RED)


def self_check(app):
    for i in range(3):
        app.case.current(i)
        app.load_case()
        require(app.last is not None,"Missing scenario")
        task,fix,pos=app.last
        require(fix.state=="minimum" and pos["unique"] and len(fix.edits)==(1 if i==0 else 0),"Scenario mismatch")
    for n in [2,3,4]:
        app.sn.set(str(n))
        app.find()
        require(("1/5" if n==2 else "5/13") in app.answer["text"],"Search view")
    for sel in range(3):
        app.sel.current(sel)
        app.load_session()
        app.redo()
        require("一致" in app.replayed["text"],"Replay button failed")
    app.root.update_idletasks()


def main():
    root=tk.Tk()
    root.withdraw()
    with tempfile.TemporaryDirectory() as folder:
        ui=Desktop(root,folder)
        if "--self-test" in sys.argv:
            self_check(ui)
            print("Three scenarios, searches and Moonshine replay groups passed")
            root.destroy()
        else:
            root.deiconify()
            root.mainloop()


if __name__=="__main__":
    main()
