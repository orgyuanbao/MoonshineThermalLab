# 残差上界研究智能体 · Residual Bound Agent

一块方板的散热条件改变后，怎样在完整求解之前，给每一个网格单元的温升误差提供保证？这个程序让模型选择下一次实验，由 Moonshine 分派请求，再用分数运算检验猜想。附有五次工具调用的模型输入、输出、最坏边界和等号样本。

## 一分钟看懂结果

设 $e=A_{\mu}^{-1}r$ 为真实离散误差，$v=A_{\mathrm w}^{-1}r$ 为四边散热最弱时的参考场。对同一份带符号残差，项目研究保证 $\|e\|_\infty\leq C_n\|v\|_\infty$ 的最小系数。

| 每边格数 | 对所有允许的边界和实残差都安全的最小系数 |
| --- | --- |
| 1 | 1 |
| 2 | 5483/3131，约 1.7512 |
| 至少 3 | (98n + 5)/(50n + 5) |
| 所有方格网共用一个常数 | 49/25 = 1.96 |

假设为单位正方形上的稳态四邻接有限体积模型。四条边各有独立的常数换热系数，取值在 0.2 到 5 之间，面系数为 2h/(2n+h)，角格累加。结论控制与同网格完整解的最大逐格偏差。具体证明见 [论文源文件](paper/paper.tex) 第 4、5 节。也可以直接阅读 [论文 PDF](paper/paper.pdf)。

## 不联网看五次检验

完整解压 ZIP，或克隆整个仓库并进入 sharp_factor 目录。电脑已安装 Python 3.12 或兼容版本时，Windows 可双击 **课堂演示.cmd**，每按一次回车推进一轮，输入 A 可播放剩余部分。模型的实验计划来自保存的原始回复，数值结果由本机重新计算。压缩包和仓库都包含所需的 Moonshine 代码，无需另行安装或填写密钥。

在此目录打开终端也可以运行以下任意一条命令。若 Windows 中的 python 只是应用商店入口，可将命令开头的 python 换为 py。课堂演示入口会自动选择可用的解释器。

~~~console
python -B -X utf8 reproduce.py --demo
python -B -X utf8 reproduce.py --demo --auto
python -B -X utf8 reproduce.py
~~~

第三条命令跳过讲解，核对文件哈希、模型提议和工具计算，独立复算 2557 行矩阵，核对 8649 个有理数算例，再从逐例记录汇总大网格表格。上述命令只需要 Python 标准库。SHA256SUMS 用于发现复制或解压时的变化。编辑程序后可直接运行各研究入口，无需改动原始记录。

## 重新求解全部网格

实测环境为 Windows、Python 3.12.16、NumPy 2.3.5、SciPy 1.18.1。建议使用新的虚拟环境。首次安装依赖需要访问软件包源。计算阶段无需模型和网络。

~~~console
python -m pip install -r requirements.txt
python -B -X utf8 reproduce.py --full
~~~

程序重新解训练工况并检查八维投影子空间，再使用冻结的输入基底。比较 1536 个固定预测和 4608 行独立更新记录。整数与决策逐项比对，浮点值允许舍入差异。若要把程序、输入、原始回执、论文和已核验的 Moonshine 依赖打进独立压缩包，运行 `python -B build_bundle.py ../agent.zip`，目标路径须为新文件。只想把新结果另存到空目录时运行 `python -B grid_study.py --output rerun`。图 1 的数据已在 [example.json](results/example.json) 和 [figure_data.npz](results/figure_data.npz) 中。重新绘图可安装 `python -m pip install -r requirements-plot.txt`，再执行 `python -B plot_example.py figures`。

## 谁决定下一步

1. 项目给出四边换热模型、检验任务、允许的调用和计算预算。项目自研的研究控制器（`integration/bound_agent.py`）记录历史、防止重复请求并处理停止条件。[模型接口](research_agent.py) 把已核算的结果交给决策模型。
2. 正式实验通过 Codex CLI 请求 `gpt-6.3-astra`。任务要求覆盖 2、3、4 三种边长，至少用一次中间档，并允许 3 至 5 次检验。具体顺序和分数由模型选择。前五次回复各提议一次检验，第六次回复总结结果。
3. Moonshine 的 `ToolManager.dispatch` 把调用交给本项目注册的 [check_operator_factor](factor_tool.py)。对每个边界组合，工具精确计算矩阵 $A_{\mu}^{-1}A_{\mathrm w}$ 的最大绝对行和，并构造达到该值的带符号向量。这样覆盖了该边界下的全部实残差。
4. 有限次检验提示有内格和无内格两种情形。连续参数的证明需要非负逆矩阵、行和比较、等号构造和四格邻接比较。程序的独立检查见 [verify_math.py](verify_math.py)。这一步和模型的猜想在论文中分开记录。

| 轮次 | 网格 | 每边取值 | 待检验倍数 | 程序算出的最大误差比 |
| --- | --- | --- | --- | --- |
| 1 | 2 × 2 | 0.2、5 | 1 | 5483/3131 |
| 2 | 3 × 3 | 0.2、5 | 5483/3131 | 299/155 |
| 3 | 4 × 4 | 0.2、1、5 | 299/155 | 397/205 |
| 4 | 2 × 2 | 0.2、1、5 | 5483/3131 | 5483/3131 |
| 5 | 3 × 3 | 0.2、1、5 | 299/155 | 299/155 |

[正式实验记录](results/agent_trace.json) 包含动作、分数结果和提示记录。每次 [模型输入与输出](results/model_io) 均可逐一核对。首次预试时，接口将 CLI 启动前的服务档位提示判定为错误，未执行数学工具。新适配器仅识别这条特定的回合前提示，仍保留其记录。离线复演只核验存档和本地算法，不会重新向模型服务端鉴别身份。

早期 DeepSeek 两轮记录（`residual_study/agent_extension/live_trace.json`）用于复查旧猜想。两种候选式及切换条件当时已规定好。第 90 组给出 21/46 小于 399/538，第二个公式通过了指定的 1296 组检验。这两轮与新的五次自适应检验分开统计。

## 大网格结果

[实验设置](protocol.json) 固定阈值 0.001。每批有 256 个不同的四边参数，在三个网格上各算一遍。下表只列新抽取的参数流，随机种子为 20261213。

| 方法 | [固定八维预测报警](results/fixed.csv) | 误报 | 漏报 | [独立更新后完整重算](results/adaptive.csv) |
| --- | ---: | ---: | ---: | ---: |
| 原分块双端点界 | 768 | 763 | 0 | 41 |
| 最优倍数界 | 147 | 142 | 0 | 3 |
| 边界修正界 | 60 | 55 | 0 | 3 |

固定预测中共有 5 例超标。独立更新实验每次重算后都会把新解加入该方法的基底，后续预测也相应改变。历史批次的重算次数依次为 40、5、6。界在同一预测上更紧，不保证整条运行路径的重算次数更少。实验未据此声称总耗时加速。

## 想重新调用模型时

只有显式添加 `--live` 才会发起新的模型请求。需要本机已登录的 Codex CLI 和可访问的模型，可能使用账号额度。不要把登录凭据写进项目。首次运行请使用不存在或为空的目录。

~~~console
python -B -X utf8 research_agent.py --live new_run --model gpt-6.3-astra
python -B -X utf8 research_agent.py --trace new_run/agent_trace.json
~~~

模型可选择不同顺序或提前停止。新会话的 `private/` 目录包含原始运行日志，请留在本机。公开前单独检查新增内容。整个复核程序默认读取 `results/` 的正式实验，新的目录不会覆盖它。

## 来源与论文

- [inputs/provenance.json](inputs/provenance.json) 记录早期 [MoonshineThermalLab](https://github.com/orgyuanbao/MoonshineThermalLab/tree/6a5d3b5407bb247be366d3b30a0f52eeeebb410f) 的输入文件、源程序及哈希。原项目代码许可见 [LICENSE](LICENSE)。
- Git 仓库的 `MoonshineThermalLab/` 与独立压缩包的 `core/` 提供相同的已验证依赖。`source/` 保留 [DeepMathLLM/Moonshine](https://github.com/DeepMathLLM/Moonshine/tree/bb0e4aa025fdcc5297fff1025ab4876f120ed615) 的固定版本及其许可（`source/LICENSE`）。按原始清单（`source_manifest.json`）校验全部 163 个上游文件，其中包括上游示例。课堂实验仅使用已注册的数学工具。
- 在 `paper` 目录中用 XeLaTeX 连续编译两次 `paper.tex`。该源稿使用 Windows 中文字体、ctex、华文中宋、微软雅黑和随附的 `plate.pdf`。
