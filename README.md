# Moonshine Thermal Lab

[![自动检查](https://github.com/orgyuanbao/MoonshineThermalLab/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/orgyuanbao/MoonshineThermalLab/actions/workflows/tests.yml)
[![Python](https://img.shields.io/badge/Python-3.12-326a98)](sharp_factor/README.md)

**一张温度图，最多会错多少？** 这个项目用数学智能体研究离散导热方程的误差上界。给定快速预测的温度图，程序根据热量收支的偏差，判断每个格子的温升误差能否控制在指定容差内。

[运行智能体](#运行智能体) · [五轮检验](sharp_factor/results/agent_trace.json) · [论文 PDF](sharp_factor/paper/paper.pdf) · [汇报 PPT](MoonshineThermalLab/classroom/Moonshine热仿真课堂汇报.pptx) · [逐字稿](MoonshineThermalLab/classroom/Moonshine课堂汇报_逐字稿.docx) · [逐页对照](MoonshineThermalLab/classroom/上台对照稿_投影片与逐字稿.pdf)

| 快速预测 | 同网格完整解 | 逐格绝对误差 |
| :---: | :---: | :---: |
| ![八维降阶模型的温升预测](docs/figures/map0.png) | ![完整计算的温升分布](docs/figures/map1.png) | ![右上角的误差超过容差](docs/figures/map2.png) |
| 最高温升 0.13182 | 最高温升 0.13197 | 最大误差 0.00221 |

前两张图的最高温升只差 **0.000147**，但右上角有 **38 格**的误差超过 **0.001**。只比较最高值会漏掉这片区域。三张图来自同一个 [48 × 48 网格算例](sharp_factor/results/example.json)，前两张共用色标，第三张的等值线标出了容差。[绘图程序](sharp_factor/plot_example.py)

## 运行智能体

安装 Python 3.12 后，[下载并解压仓库](https://github.com/orgyuanbao/MoonshineThermalLab/archive/refs/heads/main.zip)，双击 `sharp_factor/课堂演示.cmd`。也可以从终端运行以下命令。

~~~console
git clone https://github.com/orgyuanbao/MoonshineThermalLab.git thermal-lab
cd thermal-lab/sharp_factor
python -B -X utf8 reproduce.py --demo
~~~

回车推进一轮，输入 `A` 连续运行。**演示可离线运行，无需密钥**。程序读取已保存的模型决策，调用 Moonshine 分派工具，现场用分数重新计算每个结果。想让模型选择下一次实验，可按[在线研究说明](sharp_factor/README.md#重新调用模型)启动新会话。

| 你想做什么 | 在 `sharp_factor` 目录中运行 |
| --- | --- |
| 连续复核五轮检验 | `python -B -X utf8 reproduce.py --demo --auto` |
| 检查文件、数学算例和三批结果 | `python -B -X utf8 reproduce.py` |
| 重算三种网格的预测和独立更新 | `python -m pip install -r requirements.txt`，随后执行 `python -B -X utf8 reproduce.py --full` |
| 生成含智能体、运行依赖、论文和原始数据的独立包 | `python -B build_bundle.py ../agent.zip`，输出文件须为新文件 |

## 智能体怎样寻找反例

第一轮，模型选择了四格方板。程序算出最坏情形下，参考误差需要放大 **5483/3131** 倍。第二轮，模型把这个分数拿到九格方板上检验。最坏位置从角格移到中心格，所需倍数升到 **299/155**。这说明四格网的最优倍数不能直接推广到更大的网格。[第二轮请求](sharp_factor/results/model_io/02-output.json) · [五轮精确结果](sharp_factor/results/agent_trace.json) · [第六次回复提出的猜想](sharp_factor/results/model_io/06-output.json)

| 组件 | 具体分工 |
| --- | --- |
| 自研[研究控制器](MoonshineThermalLab/integration/bound_agent.py)和[模型接口](sharp_factor/research_agent.py) | 保存历史结果，校验参数，拦截重复请求，控制轮数，把每轮结果交给模型。 |
| GPT-6.3 | 通过 Codex CLI 请求 `gpt-6.3-astra`，根据上轮结果选择网格、换热系数档位和待检倍数。 |
| [Moonshine](https://github.com/DeepMathLLM/Moonshine/tree/bb0e4aa025fdcc5297fff1025ab4876f120ed615) | 通过 `ToolManager.dispatch` 把模型提出的工具调用交给本地程序。 |
| 自研[有理数检验器](sharp_factor/factor_tool.py) | 精确求矩阵的最大绝对行和，返回最坏比值、对应格子和达到该值的参考场。 |

[早期的两轮 DeepSeek 4.1 Flash 实验](MoonshineThermalLab/residual_study/agent_extension/live_trace.json)按事先约定的条件切换公式，第 90 组给出了条纹残差反例。后续五轮检验提供了推导线索，连续换热参数下的证明见[论文第 4、5 页](sharp_factor/paper/paper.pdf)。

## 从一个倍数到正负两峰

把快速预测代回方程，得到带正负号的残差 $r$。设 $e=A_\mu^{-1}r$ 为预测与同网格完整解之间的误差，$v=A_{\mathrm{w}}^{-1}r$ 为四边换热系数都取 0.2 时的参考误差场。

**只保留最大绝对值。** 对所有允许的换热系数和残差，最小的统一放大倍数为 **1.96**。如果已知每边的格数 $n$，还可以用更小的系数。

$$
\lVert e\rVert_\infty \le C_n \lVert v\rVert_\infty,\qquad
C_n=\begin{cases}
1 & n=1,\\
5483/3131 & n=2,\\
(98n+5)/(50n+5) & n\ge 3.
\end{cases}
$$

**再保留另一侧的峰值。** 记 $p=\max(0,\max_i v_i)$，$q=\max(0,-\min_i v_i)$，令 $M=\max(p,q)$、$m=\min(p,q)$。当每边至少有三格时，给定这两个峰值的最小上界为

$$
\lVert e\rVert_\infty \le M+\frac{48n}{50n+5}m .
$$

在[原测试批第 38 组](sharp_factor/results/peak_fixed.csv)的 48 × 48 网格上，把容差记作 1，倍数界是 **1.237**，双峰界降到 **0.844**。程序因此可以直接接受这张预测图。事后完整求解得到的实际误差为 **0.576**。

上述结论针对单位方板上的四邻接有限体积模型。四条边各取一个独立的常数换热系数 $h\in[0.2,5]$，边界面系数为 $2h/(2n+h)$，角格累加。证明用到离散最大值原理、行和估计和取等构造。[LaTeX 源码](sharp_factor/paper/paper.tex) · [精确算例](sharp_factor/verify_math.py) · [双峰界实现](sharp_factor/peak_study.py)

## 三批实验减少了多少误报

每批取 256 组散热条件，每组在 24 × 24、48 × 48、96 × 96 三种网格上各算一次，共 768 次预测。四种方法判断的是同一批预测。上界超过 0.001，而实际最大误差仍在容差内，记一次误报。

| 批次 | 实际超标 | 原分块界误报 | 倍数界误报 | 双峰界误报 | 边界修正界误报 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 历史批 | 19 | 749 | 158 | 77 | 74 |
| 原测试批 | 5 | 763 | 142 | 63 | 55 |
| 新增批 | 21 | 747 | 127 | 56 | 49 |

新增批中，双峰界比倍数界少报了 **71 次**，进一步利用边界信息又少报 **7 次**。三批共 2,304 个预测，四种方法均检出了全部 45 个超标组合。[前两批逐例数据](sharp_factor/results/peak_fixed.csv) · [新增批逐例数据](sharp_factor/results/peak_extra.csv) · [新增实验方案](sharp_factor/peak_protocol.json)

独立更新实验另行比较每次重算后更新预测模型的效果。四种策略在原测试批分别重算 **41、3、3、3** 次。更新会改变后续预测，重算次数与固定预测中的误报数分别统计。[原有三种策略](sharp_factor/results/adaptive.csv) · [双峰策略](sharp_factor/results/peak_adaptive.csv)

## 资料与复现

- [论文与汇报合订版](MoonshineThermalLab/classroom/课堂汇报与论文.pdf) · [投影 PDF](MoonshineThermalLab/classroom/Moonshine热仿真课堂汇报.pdf) · [打印逐字稿](MoonshineThermalLab/classroom/Moonshine课堂汇报_逐字稿.pdf) · [逐页索引](MoonshineThermalLab/classroom/)
- [复现指南](START_HERE.md) · [智能体代码](sharp_factor/) · [自动检查](.github/workflows/tests.yml) · [材料和数据核验程序](tools/verify_release.py)
- [工程问题背景](MoonshineThermalLab/thermal/problem.md) · [热仿真与报告技能](MoonshineThermalLab/) · [前期分块误差界研究](MoonshineThermalLab/course_paper/)

徐楷沅 · 同济大学《人工智能与数学》。项目代码与材料的使用范围见 [LICENSE](LICENSE)。上游 Moonshine 保留其[原始许可](MoonshineThermalLab/source/LICENSE)。
