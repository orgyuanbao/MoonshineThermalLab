# ThermalAgent（人工智能课程大作业）

**[课程论文 PDF](paper/paper.pdf)　·　[课堂汇报 PPTX](docs/presentation.pptx)　·　[在线预览幻灯片](docs/slides.pdf)　·　[汇报与论文合订版](docs/course.pdf)**

[![自动检查](https://github.com/orgyuanbao/MoonshineThermalLab/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/orgyuanbao/MoonshineThermalLab/actions/workflows/tests.yml)　[下载源码](https://github.com/orgyuanbao/MoonshineThermalLab/archive/refs/heads/main.zip)　[下载 PPT](https://github.com/orgyuanbao/MoonshineThermalLab/raw/refs/heads/main/docs/presentation.pptx)　[论文 LaTeX 源文件](paper/paper.tex)　[实验附录](docs/research.pdf)

**温度图误差核验与多类优化问题的反例搜索**

同济大学《人工智能与数学》 · 徐楷沅 2352163

两张温度图的最高温度很接近，每一格就都算准了吗？在[一块 48 × 48 的方板](docs/guide.md)上，快速预测和完整求解得到的最高温升只差 0.000147，逐格比较却有 38 格的误差超过 0.001。这个例子来自我们对华为 EDA 专题第四期第 4 题《热仿真加速》的研究。我们想知道，怎样判断一张预测图能否使用，超标时最少要改哪几格。

我们开发了 **ThermalAgent**，让它挑选最能区分几种解法的题，调用数学工具核对答案，再用反例检验修改后的解法。这套选题程序也能研究预算分配、背包选物和排班。

## 试一次反例搜索

在项目根目录使用 Python 3.12 运行以下命令。装好依赖后，[智能体](research_agent.py)可离线运行。Windows 用户也可以双击 [`research.cmd`](research.cmd)，在「跨问题」中选择「背包选物」，保留种子 45，点击「下一轮」。图形界面需要 Tk。

```bash
python -m pip install -r requirements.txt
python research_agent.py explore knapsack --seed 45
python research_agent.py witness results/multilab/knapsack.json --turn 1 --rule ratio
```

**装背包时，总是先拿单位重量价值最高的物品，能保证总价值最大吗？**

第一轮，智能体从 64 道题里挑出第 5 题。六种选法分别得到 53、66、59、58、66、52。最多只有两种选法给出相同答案，核验一次就能排除至少四种。动态规划和穷举都得到 66，按单位重量价值选只能得到 59。

程序换了一种做法。它试遍第一件物品的选法，每次都按原规则继续装，最后取价值最高的方案。这个改法在前三轮都算对了，第四轮只得到 36，最优值却是 41。程序还把第一道反例从六件物品缩到四件。在这道可以手算的小题里，原规则得到 52，最优值为 58。[八轮实验记录](results/multilab/knapsack.json) · [四件物品的反例](results/multilab/knapsack_witness.json)

![背包实验首轮的六种预测、最优方案和策略更新](docs/multilab.png)

## 智能体怎样做实验

我们写了[选题和策略更新程序](multilab/controller.py)、[求解器](multilab/solvers.py)和[独立穷举程序](multilab/oracles.py)。选题程序先登记每种解法的预测，[Moonshine](legacy/core/source/tools/registry.py) 再把请求交给相应的数学工具。背包、排班和多档选择中的每条初始策略都有一次改写机会。改写后的策略必须通过所有已测题。

在研究调温步长和修改费的[五轮实验](results/discovery/panel.json)中，GPT-6.3 Astra 设计了前两题，本地程序根据剩余公式的分歧选出后三题。下面的跨问题对照实验全程由本地程序选题和验算。

| 要研究的问题 | 求解方法 | 示例和结果 |
| --- | --- | --- |
| 给定温度区间，怎样控制最坏误差？ | 将区间中点与可用步长比较，计算达标费用 | [输入](examples/multilab/thermal.json) · [实验](results/multilab/thermal.json) |
| 每项都有几个可选档位，怎样在预算内压低最大损失？ | 按损失从低到高扫描，逐项计算达标的最低费用 | [输入](examples/multilab/menu.json) · [实验](results/multilab/menu.json) |
| 背包容量有限，怎样装入价值最高的一组物品？ | 按容量做动态规划 | [输入](examples/multilab/knapsack.json) · [实验](results/multilab/knapsack.json) |
| 时间重叠的工作只能选一项，怎样安排总收益最高？ | 按结束时间排序，比较接受和跳过每项工作的收益 | [输入](examples/multilab/schedule.json) · [实验](results/multilab/schedule.json) |

还可以提供一张[自定义预测表](examples/multilab/ask.json)，由智能体决定下一次测什么。运行 `python research_agent.py ask` 就能看到第一题。[查看输入格式与操作示例](docs/multilab.md)

## 实验结果

**温度图。** 在 3 × 3 及以上的方板网格上，四边换热系数可在 [1/5, 5] 内独立变化。考虑所有非零残差时，四边统一取 5/13 作参考能使最坏误差放大倍数最小。实际核验时，程序把温度代回热平衡方程，逐格计算误差上下界。

| 实验 | 核验的图数 | 超标图数 | 最少改动的总格数 |
| --- | ---: | ---: | ---: |
| [比较核验方法并定位超标格](results/repair_summary.json) | 6,144 | 155 | 3,521 |
| [固定修正规则后，另取工况检验](results/challenge_summary.json) | 2,352 | 159 | 15,914 |

**多档选择。** 给定损失上限，先为每项找出达标的最便宜档位。各项可独立选择且只共享总预算时，这些费用之和就是最低总费用。论文第 12 页的例子中，最大损失降到 5 只需花 5，降到 4 至少花 9，因此预算为 5 时最优值恰好是 5。

**主动选题。** 背包、排班和多档选择各有 32 批题。每批用同样的 64 道题和 6 条初始策略，分别主动选题和随机选题。我们统计每批有几条初始策略被反例推翻，同一条策略在不同批次分别计数。两种方法各有 576 条次。前两轮主动选题多排除 104 条次，到第八轮两种方法持平。

| 累计排除的初始策略数 | 前 2 轮 | 前 4 轮 | 前 8 轮 |
| --- | ---: | ---: | ---: |
| 主动选题 | 525 | 544 | 544 |
| 在有分歧的题中随机抽取 | 421 | 527 | 544 |

用下列命令重放五轮温度实验、复算 96 组配对实验和 384 道规模更大的测试题，或核验第 331 组温度图。

```bash
python research_agent.py replay results/discovery/panel.json
python -m multilab.benchmark
python research_agent.py certify --case 331 --budget 2
```

[温度图核验手册](docs/guide.md) · [选题实验与证明](docs/discovery.md) · [配对实验明细](results/multilab/benchmark.json) · [复现与文件核对](docs/reproduce.md)

[`legacy/`](legacy/) 保存复算所需的 Moonshine 源码、方板求解器和基准数据。[项目许可](LICENSE) · [Moonshine 版本](legacy/core/source_manifest.json) · [上游许可](legacy/core/source/LICENSE)
