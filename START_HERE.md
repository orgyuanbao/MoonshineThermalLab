# 从这里开始

《人工智能与数学》 · 徐楷沅 · 2352163

**[打开汇报与论文合订版](MoonshineThermalLab/classroom/课堂汇报与论文.pdf)**　前 11 页为课堂汇报，后 8 页为论文。可通过 PDF 书签直接跳到任一章。

| 想看什么 | 文件 |
| --- | --- |
| 研究问题、数学方法与证明 | [论文 PDF](sharp_factor/paper/paper.pdf) · [可编辑 LaTeX](sharp_factor/paper/paper.tex) · [论文插图](sharp_factor/paper/plate.pdf) |
| 上台演示 | [带逐页备注的 PPTX](MoonshineThermalLab/classroom/Moonshine热仿真课堂汇报.pptx) · [只读 PDF](MoonshineThermalLab/classroom/Moonshine热仿真课堂汇报.pdf) |
| 对着投影讲解 | [Word 逐字稿](MoonshineThermalLab/classroom/Moonshine课堂汇报_逐字稿.docx) · [打印版 PDF](MoonshineThermalLab/classroom/Moonshine课堂汇报_逐字稿.pdf) · [逐页文本](MoonshineThermalLab/classroom/script.json) |
| 看模型实际选了什么 | [六次回复原文](sharp_factor/results/model_io/) · [五次检验和精确返回值](sharp_factor/results/agent_trace.json) |
| 看程序怎样验证猜想 | [模型请求](sharp_factor/research_agent.py) · [研究控制器](MoonshineThermalLab/integration/bound_agent.py) · [分数求解器](sharp_factor/factor_tool.py) · [独立核验](sharp_factor/verify_math.py) |
| 复核第 9 页反例 | [早期 DeepSeek 两轮调用记录](MoonshineThermalLab/residual_study/agent_extension/live_trace.json)与论文第 5 节 |
| 复核第 10 页数据 | [三种网格的汇总](sharp_factor/results/grid_summary.json)中查看 `totals.holdout`。前三列对应 `fixed`，重算列对应 `adaptive`。 |

## 怎样运行

1. 用 GitHub 页面上的 **Code → Download ZIP** 下载整个仓库并解压，或按[项目首页](README.md)的命令克隆。保留 `sharp_factor` 和 `MoonshineThermalLab` 的相对位置。
2. 安装 Python 3.12 后进入 [sharp_factor](sharp_factor/) 目录。Windows 双击 **课堂演示.cmd**，每次按回车推进一轮。也可以在终端运行 `python -B -X utf8 reproduce.py --demo --auto`。
3. 在最后的汇总里核对五次检验，以及新参数上 **768、147、60** 次报警和 **41、3、3** 次独立更新后的重算。前者固定预测，后者让各策略独立更新。
4. 如需重新解三个网格，按[完整复现实验](sharp_factor/README.md#重新求解全部网格)安装数值依赖并运行 `python -B -X utf8 reproduce.py --full`。首次下载依赖需要联网。

离线演示会读取保存的模型选择并重新计算数学结果。若要用新会话继续研究，请看[模型调用说明](sharp_factor/README.md#想重新调用模型时)。新会话可能消耗额度，私有日志请保留在本地。

## 版本说明

本版论文研究最优放大系数和边界修正界，代码位于 [sharp_factor](sharp_factor/)。原有 [MoonshineThermalLab](MoonshineThermalLab/) 目录继续提供工具管理器、研究控制器、热仿真程序和早期的报告技能。旧启动器的菜单 7 生成[早期分块误差界论文](MoonshineThermalLab/course_paper/)，菜单 8 演示原来的四格检验。新论文需要在 `sharp_factor/paper` 下用 XeLaTeX 编译两次 `paper.tex`。

## 自动检查

在项目根目录安装 `python -m pip install pypdf==6.21.4` 后，执行 `python -B -X utf8 tools/verify_release.py` 可检查文件校验值、PPT 备注、逐字稿、表格与合订版。它负责比对提交材料，数值复算由 [reproduce.py](sharp_factor/reproduce.py) 完成。GitHub 上的两类检查见 [Actions](https://github.com/orgyuanbao/MoonshineThermalLab/actions/workflows/tests.yml)。

维护仓库时，先逐项暂存要发布的文件，再运行 `python -B tools/git_manifest.py --write`，检查并单独暂存 `SHA256SUMS.txt`。根目录清单从 Git 暂存区生成，不读取未跟踪的本地文件。`sharp_factor/SHA256SUMS` 单独记录正式实验依赖及其证据，不随此操作改写。
