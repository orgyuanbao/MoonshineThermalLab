# Moonshine Thermal Lab

[![自动检查](https://github.com/orgyuanbao/MoonshineThermalLab/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/orgyuanbao/MoonshineThermalLab/actions/workflows/tests.yml)
[![Python](https://img.shields.io/badge/Python-3.12-326a98)](sharp_factor/README.md)

**用残差判断一张近似温度图能不能用。** 本项目提供一个数学研究智能体。给它一个候选误差上界，它可以选择网格、寻找反例、记录最坏的散热条件，再根据反馈检验修正后的公式。你可以离线重算全部结果，也可以接入模型发起新的检验。

[运行智能体](sharp_factor/) · [五轮实验记录](sharp_factor/results/agent_trace.json) · [数学证明](sharp_factor/paper/paper.pdf) · [课堂汇报与论文](MoonshineThermalLab/classroom/课堂汇报与论文.pdf) · [下载与复现指南](START_HERE.md)

| 快速预测 | 同网格完整解 | 逐格绝对误差 |
| :---: | :---: | :---: |
| ![八维降阶模型的温度图](docs/figures/map0.png) | ![同网格的完整温度图](docs/figures/map1.png) | ![右上角有一片误差超过千分之一的区域](docs/figures/map2.png) |
| 最高值 0.13182 | 最高值 0.13197 | 最大误差 0.00221 |

两张图的最高值只差 **0.000147**，但右上角有 **38 格**的误差超过 **0.001**。只比较峰值会漏掉这一片区域。图来自 [48 × 48 网格的第 123 个历史算例](sharp_factor/results/example.json)，前两图共用色标，右图的深色线标出容差。[重新绘制](sharp_factor/plot_example.py)

## 本地运行

使用 Python 3.12。以下命令只需要 Python 标准库，下载完成后即可断网运行，无需密钥。

~~~console
git clone https://github.com/orgyuanbao/MoonshineThermalLab.git thermal-lab
cd thermal-lab/sharp_factor
python -B -X utf8 reproduce.py --demo
~~~

每按一次回车推进一次实验。Windows 也可双击 [课堂演示.cmd](sharp_factor/课堂演示.cmd)。程序读取归档的模型提议，现场用分数重新计算每次的最大误差比，并核对记录。

| 目的 | 在 `sharp_factor` 目录下运行 |
| --- | --- |
| 连续播放五轮检验 | `python -B -X utf8 reproduce.py --demo --auto` |
| 直接核对调用记录、精确算例和实验汇总 | `python -B -X utf8 reproduce.py` |
| 重新求解三种网格 | `python -m pip install -r requirements.txt`，再运行 `python -B -X utf8 reproduce.py --full` |
| 导出含源码、依赖、输入与论文的独立压缩包 | `python -B build_bundle.py ../agent.zip`，目标文件须不存在 |
| 用新模型会话选择检验 | 参见[在线实验与本地凭据](sharp_factor/README.md)，显式使用 `--live` 才会发起新的模型请求 |

## 智能体怎样改变下一次实验

第一轮，模型提出检验四格方板上“直接采用参考误差”的猜想。程序算出最坏情形需要放大 **5483/3131** 倍。第二轮，模型把这个分数作为候选值，换到九格方板。中心格把比值推到 **299/155**，四格的最优倍数随即失效。[第二轮模型回复](sharp_factor/results/model_io/02-output.json) · [工具回执与等号样本](sharp_factor/results/agent_trace.json)

| 组件 | 分工 |
| --- | --- |
| [自研研究控制器](MoonshineThermalLab/integration/bound_agent.py)与[模型接口](sharp_factor/research_agent.py) | 管理实验历史、参数校验、调用预算与停止条件，把已核算的结果交给模型。 |
| GPT-6.3 | 经 Codex CLI 请求 `gpt-6.3-astra`。在给定范围内选择网格、边界取值和候选倍数，五次提议后用第六次回复归纳结果。 |
| [Moonshine](https://github.com/DeepMathLLM/Moonshine/tree/bb0e4aa025fdcc5297fff1025ab4876f120ed615) | 提供工具注册和分派机制，由 `ToolManager.dispatch` 把请求交给项目的检验工具。 |
| [自研有理数检验器](sharp_factor/factor_tool.py) | 对每组边界精确计算矩阵的最大绝对行和，返回最坏比值、位置和取等向量。 |

[早期的两轮 DeepSeek 4.1 Flash 实验](MoonshineThermalLab/residual_study/agent_extension/live_trace.json)检验了两个预设公式，第 90 组给出条纹残差反例。这里的五轮实验进一步追问，参考误差至少要放大多少倍才能保证安全。

## 数学结果

设 $r$ 为带符号残差，$e=A_\mu^{-1}r$ 为实际边界下的离散误差，$v=A_{\rm w}^{-1}r$ 为四边散热最弱时的参考误差。求对所有允许的边界和所有非零残差都成立的最小系数。

$$
\|e\|_\infty \leq C_n\|v\|_\infty,\qquad
C_n=\begin{cases}
1 & n=1,\\
5483/3131 & n=2,\\
(98n+5)/(50n+5) & n\ge 3.
\end{cases}
$$

**所有方格网共用的最小安全倍数是 1.96。** 这里采用单位方板上的四邻接有限体积模型，每边有 $n$ 格，四条边的换热系数各自为常数，独立取自 $[0.2,5]$，面系数为 $2h/(2n+h)$，角格累加。结论控制的是与同一网格完整解的差。五轮检验覆盖有限的边界组合，连续区间上的证明用到了离散最大值原理、行和估计和等号构造。[证明与适用条件](sharp_factor/paper/paper.tex) · [独立有理数核验](sharp_factor/verify_math.py)

## 知道实际散热条件后，误报能减少多少？

在 [256 组新参数](sharp_factor/protocol.json)上分别计算 24 × 24、48 × 48、96 × 96 三种网格。对同一批 768 个固定预测，容差取 0.001，实际超标 5 例。用实际边界给修正量加上下限，误报从 142 次降至 55 次。

| 判据 | 固定预测报警 | 误报 | 漏报 | 各自更新模型后的重算次数 |
| --- | ---: | ---: | ---: | ---: |
| 原分块双端点界 | 768 | 763 | 0 | 41 |
| 最优倍数界 | 147 | 142 | 0 | 3 |
| 边界修正界 | 60 | 55 | 0 | 3 |

最后一列来自另一项实验。每次重算都会更新降阶基，后续预测随之变化。报警减少并不保证总用时缩短，构造参考解和更新模型都需要计算。[固定预测数据](sharp_factor/results/fixed.csv) · [独立更新数据](sharp_factor/results/adaptive.csv) · [分网格汇总](sharp_factor/results/grid_summary.json)

## 项目资料

- **研究**　[论文 PDF](sharp_factor/paper/paper.pdf) · [LaTeX 源码](sharp_factor/paper/paper.tex) · [实验协议](sharp_factor/protocol.json) · [模型输入和回复](sharp_factor/results/model_io/)
- **汇报**　[可编辑 PPTX](MoonshineThermalLab/classroom/Moonshine热仿真课堂汇报.pptx) · [演示 PDF](MoonshineThermalLab/classroom/Moonshine热仿真课堂汇报.pdf) · [逐字稿 Word](MoonshineThermalLab/classroom/Moonshine课堂汇报_逐字稿.docx) · [逐字稿 PDF](MoonshineThermalLab/classroom/Moonshine课堂汇报_逐字稿.pdf)
- **工程背景**　[简化模型与题意](MoonshineThermalLab/thermal/problem.md) · [原始求解器、Moonshine 接入和报告技能](MoonshineThermalLab/) · [前期分块误差界](MoonshineThermalLab/course_paper/)
- **复现**　[自动检查](.github/workflows/tests.yml) · [材料与数据一致性检查](tools/verify_release.py) · [文件校验清单](SHA256SUMS.txt)

本项目由徐楷沅开发，用于同济大学《人工智能与数学》课程。原创程序的许可和材料使用范围见 [LICENSE](LICENSE)，上游 Moonshine 保留其[原始许可](MoonshineThermalLab/source/LICENSE)。
