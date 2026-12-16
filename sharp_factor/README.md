# 残差上界研究智能体 · Residual Bound Agent

给定一张快速预测的温度图，能在完整求解之前知道它最多会错多少吗？本项目用一个数学智能体搜索最坏情形，给出同一网格上快速预测与完整解之间的最大逐格误差上界。

[课程论文 PDF](paper/paper.pdf) · [LaTeX 源文件](paper/paper.tex) · [智能体控制器](https://github.com/orgyuanbao/MoonshineThermalLab/blob/main/MoonshineThermalLab/integration/bound_agent.py) · [五轮记录](results/agent_trace.json) · [零和搜索](results/balanced_trace.json) · [四批预测](results/projection_fixed.csv)

## 离线演示

推荐 Python 3.12。克隆全部仓库后进入 `sharp_factor` 目录，或完整解压独立包并进入解压目录。双击 Windows 的「课堂演示.cmd」，或在终端运行以下命令。

~~~console
python -B -X utf8 reproduce.py --demo
~~~

每按一次回车运行一轮。输入 A 走完剩余各轮。演示从 [模型原始回复](results/model_io) 读取下一项动作，经过 Moonshine 分派，现场重算分数并与记录逐项比对。演示只使用 Python 标准库，保留录制时的模型决策。查看原始请求与结果可打开 [第一轮](results/model_io/01-output.json) 和 [第二轮](results/model_io/02-output.json)。

~~~console
python -B -X utf8 reproduce.py --demo --auto
python -B -X utf8 reproduce.py
~~~

两条命令都离线运行。除五轮回放外，还会用确定性策略执行六轮零和搜索并核对四批预测数据。

我们实现了保存历史记录、校验参数、拦截重复请求和管理计算预算的控制器，以及 [有理数检验工具](factor_tool.py)。GPT-6.3 通过 Codex 接入，提出要试的网格、档位和倍数。Moonshine 的 ToolManager.dispatch 调用程序。程序对换算矩阵的各行求绝对值之和，给出最大值、所在格子和实现它的参考向量。

第一轮在四格网算出 5483/3131。第二轮模型拿这个分数测试九格，最大比值升至 299/155，最坏位置从角格移到中心格。前三轮扩大网格，后两轮补中间档。第六次回复归纳规律。早期的 [DeepSeek 4.1 两次调用](https://github.com/orgyuanbao/MoonshineThermalLab/blob/main/MoonshineThermalLab/residual_study/agent_extension/live_trace.json) 按预先规定的条件切换两条公式。四格反例见论文第 3 页，固定条纹残差的证明见第 9 页。

单独运行 `python -B -X utf8 balanced_agent.py`，本地策略通过 Moonshine 调用六次 `check_balanced_factor`。第一轮检查九格四边全强，第二轮检查 16 个端点，第三轮验证整个连续区间。随后在每边 2、4、5 格的网格上检验单强边猜想。第六轮的 `counterexample_found` 表示相邻双强边超过单强边的候选值。回执中 `attained_lower` 和 `certified_upper` 相等，给出了该网格的精确最优值。

[工具实现](balanced_agent.py)对四个归一化面系数做有理插值，用加权中位数检查 2,258 个控制矩阵的 45,028 行，并对矩阵多项式等式逐项验算。所有分母系数严格为正。推导见[论文式（8）至（9）及表 3](paper/paper.pdf#page=10)。这一阶段根据程序规则选择下一步，无需 API。

## 重新调用模型

使用已登录的 Codex CLI 和账号可用的模型。第一条命令发起新研究，使用模型额度，输出目录须为空。第二条命令复核生成的记录。私有日志保留在运行目录。

~~~console
python -B -X utf8 research_agent.py --live new_run --model gpt-6.3-astra
python -B -X utf8 research_agent.py --trace new_run/agent_trace.json
~~~

## 数值实验与复现

四边换热系数各在 0.2 到 5 之间，每条边取常数。将带符号的残差放进固定的最弱换热方程得到参考场。只知道它的最大绝对值时，所有网格共用的最小放大系数是 1.96。给定网格时的最小系数分别为 1（单格）、5483/3131（四格）和 (98n+5)/(50n+5)（每边 n≥3 格）。

对 n≥3，再记下参考场正峰和负峰幅值中较大的 M 和较小的 m。给定这两个峰的最小上界为 M + [48n/(50n+5)]m。取一个内格为绝对值较大的峰，整圈边格为另一峰，四边换热最强时恰好取等。论文第 6–8 页给出证明、九格图例和固定边界下的精确值。四格网的最优双峰界为 M + (2352/3131)m，见第 9 页。第 12–13 页说明何时双峰界可以省去重算，何时还要用边界修正量。

已验证的数值环境为 Python 3.12、NumPy 2.3.5 与 SciPy 1.18.1。以下命令先安装依赖，再从快照与参数重算论文的实验。四批共 3,072 个固定预测。前两批另有四种方法独立运行的 6,144 条更新记录。求解过程可以离线运行。

~~~console
python -m pip install -r requirements.txt
python -B -X utf8 reproduce.py --full
~~~

| 入口 | 校验内容 |
| --- | --- |
| research_agent.py | 五次模型提议和工具调用 |
| verify_math.py | 独立装配矩阵，核对 2557 行矩阵、四格极值与 8649 个有理数算例 |
| [paper_checks.py](paper_checks.py) | 用有理数检验 135 组固定边界算例和九格取等构造，核对图 4 的 256 个点和三批改判记录 |
| grid_study.py | 原来两批的 1536 个固定预测与 4608 条独立更新记录 |
| peak_study.py | 两批同条件下的双峰比较、1536 条独立更新及 48 个精确取等构造 |
| peak_extra.py | 新增 256 组散热条件，跨三个网格的 768 个固定预测 |
| [balanced_agent.py](balanced_agent.py) | 重新执行六轮零和约束检验、验证 762,416 个系数恒等式 |
| [projection_study.py](projection_study.py) | 原八维基、四批参数上的边界响应与投影，重新求解 3,072 个完整方程 |
| [verify_projection.py](verify_projection.py) | 只用标准库复核四格投影反例、九格和二十五格参考场、第四批第 66 组及表 6 |

已经达标却报警，记为误报。每批 256 组参数，在 24 × 24、48 × 48 和 96 × 96 三种网格上分别计算。比较使用同一八维基、同一张预测和同一容差 0.001。表中“实际超标”来自完整解，其余各列为误报次数。破折号表示第四批未运行早期分块方案。

| 批次 | 实际超标 | 原分块 | 倍数界 | 双峰界 | 原边界修正 | 无投影 | 加投影 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 历史批 | 19 | 749 | 158 | 77 | 74 | 39 | 16 |
| 原测试批 | 5 | 763 | 142 | 63 | 55 | 30 | 13 |
| 新增批 | 21 | 747 | 127 | 56 | 49 | 20 | 8 |
| 第四批 | 9 | — | 158 | 79 | 72 | 46 | 17 |

四批共 3,072 次预测，五种全程使用的判据均检出 54 次真实超标。相对于原边界修正，投影修正少误报 196 次，涉及 92 组不同的参数。最后两列都采用新旧上界中较小的一个。

[第四批的方案](projection_protocol.json)沿用前三批的采样规则，种子 271828。先用 [BoundaryResponse](projection_study.py) 根据预测量算出各上界和决定，随后才求完整解。输出存放在 [projection_fixed.csv](results/projection_fixed.csv) 和 [projection_summary.json](results/projection_summary.json)。`index` 从 0 起，第四批第 66 组是 `validation,48,65`。取小之前的修正分别保存在 `raw_plain`、`raw_projected`。表 6 和幻灯片采用 `safe_plain`、`safe_projected`。要在新目录保存复算结果，可运行 `python -B -X utf8 projection_study.py --output ../projection-run`。

新增批中双峰界减少的 71 次误报来自 36 组不同的散热参数。其中 13 组只在一种网格上改判，11 组在两种网格上改判，12 组在三种网格上都改判。运行 `python -B -X utf8 paper_checks.py` 可复核各批的分布。

原有两批保留 [原始方案](protocol.json)、[原始数据](results/fixed.csv) 和 [独立更新轨迹](results/adaptive.csv)。双峰界在同样工况上配对复算，见 [逐例记录](results/peak_fixed.csv) 和 [更新记录](results/peak_adaptive.csv)。[新增方案](peak_protocol.json) 使用固定种子 314159，保持预测器与阈值不变。历史批和原测试批的四种策略独立更新时，完整重算次数分别是 40、5、6、6 和 41、3、3、3。每次更新会改变后续预测，具体用时还取决于预处理和更新成本。

在此目录运行 `python -B build_bundle.py ../agent.zip` 可把源码、论文、输入、模型记录与所需的 Moonshine 文件一并打包。请指定尚不存在的 ZIP 文件。在另一台电脑上完整解压后即可从 `reproduce.py` 启动。

- [输入来源](inputs/provenance.json) 记录先前版本的文件与哈希。项目仓库为 [MoonshineThermalLab](https://github.com/orgyuanbao/MoonshineThermalLab)。
- [Moonshine](https://github.com/DeepMathLLM/Moonshine/tree/bb0e4aa025fdcc5297fff1025ab4876f120ed615) 的源码、版本与许可位于共享依赖目录的 `source/`、`source_manifest.json` 和 `source/LICENSE`。在 Git 仓库中共享目录是 `../MoonshineThermalLab/`，独立包中对应 `core/`。映射见 [resources.py](resources.py)。本项目许可见 [LICENSE](LICENSE)。
- 在 `paper` 文件夹中连续运行两次 `xelatex paper.tex`。使用 Windows 的宋体、华文中宋、微软雅黑、Times New Roman、Consolas，TeX 组件含 ctex、unicode-math、TikZ 和 STIX Two Math。图 2–4 由 LaTeX 直接绘制，运行 `python paper_checks.py --print-points` 可从逐例数据还原图 4 的坐标。plate.pdf 为论文图 1。图 1 对应 results/example.json 与 results/figure_data.npz，可按 requirements-plot.txt 准备依赖并运行 python plot_example.py figures。
