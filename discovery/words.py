"""Short classroom explanations shared by the offline viewer and CLI."""
from fractions import Fraction as F
from functools import lru_cache
from .problems import amount

WORLDS_ZH={"both":"固定步长，按价格扣费", "free":"连续调温，每格 1 点",
           "priced":"连续调温，按价格扣费", "step":"固定步长，每格 1 点"}
POLICY_ZH={"active":"主动选题","random_dispute":"分歧中随机","fixed":"固定顺序","random":"完全随机"}
STATUS={"identified":"只剩一个表达式","pool_agreement":"剩余表达式在题池中一致",
        "budget":"本轮预算已用完，仍有分歧","refuted":"全部猜想被否决，请扩展候选范围",
        "searching":"正在研究"}

NAMES={"W":"区间半宽","C":"中点到零的距离","D":"原误差上界","L":"左端点绝对值","U":"右端点绝对值",
       "G":"中点到最近可用步长倍数的距离","GL":"左端点到步长倍数的距离",
       "GU":"右端点到步长倍数的距离","Q":"一半步长","D/price":"原误差上界除以费用",
       "-D":"原误差上界从小到大","-price":"价格从低到高","price":"价格从高到低","index":"格子编号"}


@lru_cache(maxsize=1)
def _rule_index():
    from .grammar import language
    return {r.code:r for r in language()}


def _explain(code):
    from .grammar import TERMS,RANKS
    rule=_rule_index().get(code)
    if rule is None:
        return "候选式尚未登记。"
    x,op,y=TERMS[rule.term]
    order,payment=RANKS[rule.rank]
    parts=[]
    def combine(action,a,b):
        if action=="+":
            return f"{a}与{b}之和"
        if action=="|-|":
            return f"{a}与{b}相减后的绝对值"
        return f"{a}和{b}中较大的值"
    if rule.term:
        local=combine(op,NAMES[x],NAMES[y]) if op else NAMES[x]
        parts.append(f"逐格计算{local}，取整张图的最大值。")
    if rule.rank:
        order_words=NAMES[order] if order in ("price","-price","-D","index") else NAMES[order]+"从大到小"
        charge="每格预留 1 点" if payment=="unit" else "按标价预留费用"
        parts.append(f"按{order_words}排列，{charge}。遇到付不起的格子就停下，取余下格子的最大原误差上界。若全部付得起，记 0。")
    if len(parts)==2:
        parts.append({"max":"以上两项取较大值。","+":"以上两项相加。","|-|":"以上两项相减后取绝对值。"}[rule.op])
    return "".join(parts)


def rule_words(code):
    if not code:
        return "还没有与证据相符的公式。"
    if code.startswith("max(peak(") and code.endswith("))") and ",rest(D," in code:
        inner=code[9:code.index("),rest(")]
        if inner in ("W","(W+G)","|C-D|"):
            m="每格区间半宽" if inner!="(W+G)" else "每格区间半宽加上中点到最近可用步长倍数的距离"
            cost="按价格" if ",price)" in code else "每改一格花 1 点，"
            return (f"先算{m}，取其中最大值。再把原误差上界从大到小排，{cost}依次扣费，"
                    "记下第一个付不起的格子的原误差上界。全部付得起就记 0。两者取较大值。")
    if code=="peak((W+G))":
        return "只看各格单独修改后的最低误差上界，取其中最大值。"
    if code in ("rest(D,unit)","rest(D,price)"):
        charge="每格扣 1 点" if "unit" in code else "每格按标价扣费"
        return f"按原误差上界从大到小排列，{charge}。只看第一个付不起的格子，全部付得起就记 0。"
    if code.startswith("peak(") and code[5:-1] in NAMES:
        return "取所有格子的"+NAMES[code[5:-1]]+"的最大值。"
    return _explain(code)


def trial_text(t):
    rows="   ".join(f"[{l}, {u}] 费用 {w}" for l,u,w in t["cells"])
    return rows+f"    步长 {t['q']}    预算 {t['budget']}"


def outward(value,up=True,places=9):
    x=F(value)
    a=(x.numerator*10**places)//x.denominator
    if up and F(a,10**places)<x:
        a+=1
    sign="−" if a<0 else ""
    return f"{sign}{abs(a)//10**places}.{abs(a)%10**places:0{places}d}"


def decision(a,n):
    if a["state"]=="impossible":
        if a["reason"]=="step_gap":
            i=a["step_blocked"][0]
            return "步长过大",f"第 {i%n+1} 列、第 {i//n+1} 行找不到合格的步长倍数。增加预算也无效。"
        return "预算不足",f"已证明至少需要 {a['required_cost_lower']} 点，当前只有 {a['budget']} 点。"
    if a["state"]=="unresolved":
        return "仍需缩小区间","目前的信息不足以保证合格，也不足以证明无法修改。"
    k=len(a["shifts"])
    msg="最少费用已证实" if a["reason"]=="minimum_cost_proved" else "此方案可行，最少费用待证"
    return ("原图通过" if not k else f"改 {k} 格后通过",
            f"实际方案花费 {a['cost_of_suspects']} 点，整图最大绝对误差不超过 {outward(a['achieved_upper'])}。{msg}。")
