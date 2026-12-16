# ResidualBoundAgent 与 Moonshine

[数学问题](thermal/problem.md) · [运行实验](../START_HERE.md) · [课堂汇报](classroom/) · [研究记录](../sharp_factor/results/agent_trace.json)

GPT-6.3 从前几轮结果中选出网格、换热档位和待检倍数。[控制器](integration/bound_agent.py)校验参数、拒绝重复请求并记录剩余轮数。Moonshine 通过 `ToolManager.dispatch` 调用[有理数检验程序](../sharp_factor/factor_tool.py)，把最大比值、所在格子和达到该值的参考场送回控制器。

在[第二轮请求](../sharp_factor/results/model_io/02-output.json)中，模型把四格网的 5483/3131 用于九格网。工具返回 299/155，最坏位置是中心格。[模型接口](../sharp_factor/research_agent.py)保存了每轮输入、输出和最后一次归纳。

在仓库根目录运行 `python -B -X utf8 sharp_factor/reproduce.py --demo`。复现使用已保存的模型选择。重新请求模型见[在线研究说明](../sharp_factor/README.md#重新调用模型)。

[零和约束下的新检验](../sharp_factor/balanced_agent.py)复用控制器和工具注册机制。调用 `python -B -X utf8 sharp_factor/balanced_agent.py`，程序按回执自动执行六轮，无需密钥。第六轮返回 5 × 5 网格的相邻双强边反例和最优值，详见[六轮原始记录](../sharp_factor/results/balanced_trace.json)。[投影修正实验](../sharp_factor/projection_study.py)另用实际八维降阶基进行四批配对比较。

[Moonshine 启动器](run_moonshine.py)读取[方板问题](thermal/problem.md)，项目名为 `thermal-rom`。运行 `python -B -X utf8 MoonshineThermalLab/run_moonshine.py status` 查看本机进度。`check` 会核对工具注册。调用 `run` 需要已登录的 Codex CLI 和可用模型。运行记录保存在 `thermal/local_home/`。

[四格检验器](integration/residual_tool.py)枚举边界和残差。DeepSeek 4.1 按预设条件在第二轮改验分块界。[两次请求和结果](residual_study/agent_extension/live_trace.json)记录了切换依据。[LaTeX 报告技能](project_skills/latex-research-report/SKILL.md)用于整理单轮研究证据。[课程论文](../sharp_factor/paper/paper.tex)汇总了证明、多轮检验和大网格实验。

[Moonshine 上游](https://github.com/DeepMathLLM/Moonshine/tree/bb0e4aa025fdcc5297fff1025ab4876f120ed615)的[原始清单](source_manifest.json)记录 163 个文件。仓库保留 159 个运行与许可文件，省去 4 份无关的示例文档。[完整性检查](integration/source_integrity.py)逐项核对文件路径和哈希。[上游许可](source/LICENSE)
