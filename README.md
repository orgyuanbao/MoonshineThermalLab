# Moonshine Thermal Lab

[![自动检查](https://github.com/orgyuanbao/MoonshineThermalLab/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/orgyuanbao/MoonshineThermalLab/actions/workflows/tests.yml)
[![Python](https://img.shields.io/badge/Python-3.12-326a98)](sharp_factor/README.md)

**快速算出一张温度图，怎样判断每一格的误差都在容差内？** 我们开发了 **ResidualBoundAgent**，用它研究离散导热方程的误差上界。智能体改变网格和散热条件，通过 Moonshine 调用精确计算工具，寻找让候选公式失效的反例。我们由此推导出双峰界，在 3,072 次固定预测中比较了不同上界的误报次数。

[运行智能体](#运行智能体) · [复现指南](START_HERE.md) · [五轮模型检验](sharp_factor/results/agent_trace.json) · [六轮零和搜索](sharp_factor/results/balanced_trace.json) · [论文 PDF](sharp_factor/paper/paper.pdf)

[汇报与论文合订版](MoonshineThermalLab/classroom/人工智能与数学_汇报与课程论文_徐楷沅_2352163.pdf) · [PPT](MoonshineThermalLab/classroom/人工智能与数学第一次汇报_徐楷沅_2352163.pptx) · [投影 PDF](MoonshineThermalLab/classroom/人工智能与数学_投影版.pdf) · [逐页讲稿 Word](MoonshineThermalLab/classroom/人工智能与数学_逐页讲稿.docx) · [讲稿 PDF](MoonshineThermalLab/classroom/人工智能与数学_逐页讲稿.pdf)

| 快速预测 | 同网格完整解 | 逐格绝对误差 |
| :---: | :---: | :---: |
| ![八维降阶模型的温升预测](docs/figures/map0.png) | ![完整计算的温升分布](docs/figures/map1.png) | ![右上角的误差超过容差](docs/figures/map2.png) |
| 最高温升 0.13182 | 最高温升 0.13197 | 最大误差 0.00221 |

前两张图的最高温升只差 **0.000147**，整张图却有 **38 格**的误差超过 **0.001**，偏差最大的格子在右上角。三张图来自同一个 [48 × 48 网格算例](sharp_factor/results/example.json)，前两张共用色标，第三张的等值线标出了容差。[绘图程序](sharp_factor/plot_example.py)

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
| 用本地规则和 Moonshine 搜索零和残差的最坏情形 | `python -B -X utf8 balanced_agent.py` |
| 连续回放五轮模型决策，并执行六轮本地搜索 | `python -B -X utf8 reproduce.py --demo --auto` |
| 检查文件、数学算例和四批结果 | `python -B -X utf8 reproduce.py` |
| 重算三种网格的预测和独立更新 | `python -m pip install -r requirements.txt`，随后执行 `python -B -X utf8 reproduce.py --full` |
| 生成含智能体、运行依赖、论文和原始数据的独立包 | `python -B build_bundle.py ../agent.zip`，输出文件须为新文件 |

第一轮在四格网上算出的最优倍数为 **5483/3131**。第二轮，模型用这个分数测试九格网。最坏位置从角格移到中心格，所需倍数升至 **299/155**。这个反例提示我们考察内格。[第二轮请求](sharp_factor/results/model_io/02-output.json) · [五轮精确结果](sharp_factor/results/agent_trace.json) · [第六次回复提出的猜想](sharp_factor/results/model_io/06-output.json)

| 组件 | 具体分工 |
| --- | --- |
| 自研[研究控制器](MoonshineThermalLab/integration/bound_agent.py)和[模型接口](sharp_factor/research_agent.py) | 保存历史结果，校验参数，拦截重复请求，控制轮数，把结果反馈给模型或本地策略。 |
| [DeepSeek 4.1](MoonshineThermalLab/residual_study/agent_extension/live_trace.json) | 早期两轮按预设条件选择公式。第一轮出现反例后，第二轮改验分块双端点界。 |
| GPT-6.3 | 通过 Codex CLI 请求 `gpt-6.3-astra`，根据上轮结果选择网格、换热系数档位和待检倍数。 |
| [Moonshine](https://github.com/DeepMathLLM/Moonshine/tree/bb0e4aa025fdcc5297fff1025ab4876f120ed615) | 通过 `ToolManager.dispatch` 把模型或策略提交的请求交给已注册的数学工具。 |
| 自研[有理数检验器](sharp_factor/factor_tool.py) | 精确求矩阵的最大绝对行和，返回最坏比值、对应格子和达到该值的参考场。 |
| 自研[零和检验器与决策规则](sharp_factor/balanced_agent.py) | 比较端点与连续区间，检验单强边猜想，并保存六轮最坏情形与精确分数。 |
| 自研[报告技能](MoonshineThermalLab/project_skills/latex-research-report/SKILL.md) | 将单轮研究记录、计算结果和证据来源整理成 LaTeX 报告。 |

早期实验在第 90 组找到条纹残差反例，改用分块双端点界后，指定的 1,296 组算例全部通过。后续五轮检验给出了九格网的最坏排列，连续换热参数下的推导见[论文第 3 节](sharp_factor/paper/paper.pdf#page=6)。

## 两个峰能告诉我们什么

取一张九格参考图，中心为 +10，外圈为 −2。假设允许误差为 12。只看最大幅值，统一上界为 **1.96 × 10 = 19.60**，需要重算。分别记录正负两峰，简式给出 **10 + 0.96 × 2 = 11.92**，这张图就可以通过。代入九格网的精确系数，上界为 **1838/155 ≈ 11.86**。四边换热系数都取 5 时，中心误差恰好达到这个值。

把快速预测代回方程，得到带正负号的残差 $r$。设 $e=A_\mu^{-1}r$ 为预测与同网格完整解之间的误差，$v=A_{\mathrm{w}}^{-1}r$ 为四边换热系数都取 0.2 时的参考误差场。

只知道参考场的最大绝对值时，所有网格共用的最小放大倍数为 **1.96**。已知每边的格数 $n$，还可以用更小的系数。

$$
\lVert e\rVert_\infty \le C_n \lVert v\rVert_\infty,\qquad
C_n=\begin{cases}
1 & n=1,\\
5483/3131 & n=2,\\
(98n+5)/(50n+5) & n\ge 3.
\end{cases}
$$

若同时保留正峰和负峰幅值，记 $p=\max(0,\max_i v_i)$，$q=\max(0,-\min_i v_i)$，令 $M=\max(p,q)$、$m=\min(p,q)$。给定这两个峰值和网格大小，所有允许的散热条件下都成立的最小上界为

$$
\lVert e\rVert_\infty \le M+(C_n-1)m,\qquad n\ge 2.
$$

四格网的较小峰系数为 $2352/3131$。每边至少三格时，这个系数为 $48n/(50n+5)$。若再给定四边的换热系数，还能逐行计算该组边界下的精确上界。[推导与取等算例](sharp_factor/paper/paper.pdf#page=7) · [用有理数复核](sharp_factor/paper_checks.py)

在[原测试批第 38 组](sharp_factor/results/peak_fixed.csv)的 48 × 48 网格上，把容差记作 1，倍数界是 **1.237**，双峰界降到 **0.844**。程序因此可以直接接受这张预测图。事后完整求解得到的实际误差为 **0.576**。

上述结论针对单位方板上的四邻接有限体积模型。四条边各取一个独立的常数换热系数 $h\in[0.2,5]$，边界面系数为 $2h/(2n+h)$，角格累加。证明用到离散最大值原理、行和估计和取等构造。[LaTeX 源码](sharp_factor/paper/paper.tex) · [精确算例](sharp_factor/verify_math.py) · [双峰界实现](sharp_factor/peak_study.py)

## 总残差为零时，哪几条边最坏

原来的最坏排列允许整个外圈同号。加上总残差为零的条件，每格的符号需要相互平衡。我们用加权中位数算出固定边界下的最大比值，再把四个连续变化的边界系数写成 Bernstein 多项式，逐项证明上界。四格网的新系数恰为 **437/269**，第 90 组取等。

每边 2 至 4 格时，一条边最强、其余三条最弱就是最坏组合。每边 5 格时，单强边算出 **1.765930**，相邻两条强边达到 **1.770368**。第六轮返回了推翻单强边猜想的方板。[复算六轮](sharp_factor/balanced_agent.py) · [查看原始向量](sharp_factor/results/balanced_trace.json) · [推导与四个精确值](sharp_factor/paper/paper.pdf#page=10)

## 投影修正怎样减少误报

八维降阶预测满足残差与基空间正交。对参考场做一次能量投影，重新估计剩下的误差。第四批第 66 组的 48 × 48 网格上，以容差为 1，原边界上界是 **1.586**，多算一次边界影响降到 **1.275**，加投影后为 **0.831**。这时就能接受预测。随后核对完整方程，实际误差是 **0.621**。

上界超过容差，而完整解表明预测已经达标，记为一次误报。每批 256 组参数，在 24 × 24、48 × 48 和 96 × 96 三种网格上分别计算。比较使用同一八维基、同一张预测和同一容差 0.001。表中“实际超标”来自完整解，其余各列为误报次数。破折号表示第四批未运行早期分块方案。

| 批次 | 实际超标 | 原分块 | 倍数界 | 双峰界 | 原边界修正 | 无投影 | 加投影 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 历史批 | 19 | 749 | 158 | 77 | 74 | 39 | 16 |
| 原测试批 | 5 | 763 | 142 | 63 | 55 | 30 | 13 |
| 新增批 | 21 | 747 | 127 | 56 | 49 | 20 | 8 |
| 第四批 | 9 | — | 158 | 79 | 72 | 46 | 17 |

四批共 3,072 次预测，五种全程使用的判据均检出 54 次真实超标。相对于原边界修正，投影修正少误报 196 次，涉及 92 组不同的参数。最后两列都采用新旧上界中较小的一个。

第四批新抽的 256 组条件中，原边界修正误报 72 次，投影修正剩 17 次。少报的 55 次涉及 26 组条件，9 次真实超标来自 3 组条件。每个网格要预存 4n−4 个边界响应列，计算和存储开销见[论文表 6 及讨论](sharp_factor/paper/paper.pdf#page=16)。

[实验方案](sharp_factor/projection_protocol.json) · [逐例 CSV](sharp_factor/results/projection_fixed.csv) · [按批次及网格汇总](sharp_factor/results/projection_summary.json) · [投影算法](sharp_factor/projection_study.py)

独立更新实验另行比较每次重算后更新预测模型的效果。分块、倍数、双峰、原边界修正四种策略在原测试批分别重算 **41、3、3、3** 次。更新会改变后续预测，重算次数与固定预测中的误报数分别统计。[原有三种策略](sharp_factor/results/adaptive.csv) · [双峰策略](sharp_factor/results/peak_adaptive.csv)

[复现指南](START_HERE.md) · [研究代码与数据](sharp_factor/) · [智能体与报告技能](MoonshineThermalLab/) · [汇报与打印材料](MoonshineThermalLab/classroom/) · [自动检查](.github/workflows/tests.yml)

徐楷沅 · 同济大学《人工智能与数学》 · [项目许可](LICENSE) · [Moonshine 许可](MoonshineThermalLab/source/LICENSE)
