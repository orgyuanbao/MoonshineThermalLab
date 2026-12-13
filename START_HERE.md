# 下载、运行与核对

[项目首页](README.md) · [课堂材料](MoonshineThermalLab/classroom/) · [论文与演示合订版](MoonshineThermalLab/classroom/课堂汇报与论文.pdf) · [智能体说明](sharp_factor/README.md)

## 离线运行

1. [下载完整仓库](https://github.com/orgyuanbao/MoonshineThermalLab/archive/refs/heads/main.zip)并解压。保留 `sharp_factor` 和 `MoonshineThermalLab` 的相对位置。
2. 安装 Python 3.12，进入 `sharp_factor`，双击 Windows 下的 `课堂演示.cmd`，或在终端运行 `python -B -X utf8 reproduce.py --demo`。
3. 按回车推进一轮，输入 `A` 继续到结束。前两轮最大比值依次为 **5483/3131** 和 **299/155**。五轮结束后会核对历史批、原测试批和新增批。

演示读取归档的模型决策，调用本地检验程序重算五轮结果，再核验大网格的逐例记录。安装数值依赖后，可从快照和散热参数重算全套大网格实验。

~~~console
python -m pip install -r requirements.txt
python -B -X utf8 reproduce.py --demo --auto --full
~~~

如需让模型重新选择实验，参照[在线研究说明](sharp_factor/README.md#重新调用模型)。在线调用可能消耗账号额度。

## 怎样核对结果

| 要核对的内容 | 对应文件与做法 |
| --- | --- |
| 历史批第 123 组的 38 个超标格 | [温度图算例](sharp_factor/results/example.json)中的 `exceeding_cells`，网格为 48 × 48。 |
| 模型怎样选择下一步 | 看[六次原始回复](sharp_factor/results/model_io/)和[五次工具记录](sharp_factor/results/agent_trace.json)，核对上一轮的最大比值和下一轮的 `scale`。 |
| 四格网第 90 组反例 | 看[早期两轮记录](MoonshineThermalLab/residual_study/agent_extension/live_trace.json)和[论文](sharp_factor/paper/paper.pdf)第 5 页的连续参数证明。 |
| PPT 第 8 页 | 在[双峰逐例数据](sharp_factor/results/peak_fixed.csv)中取 `stream=holdout, n=48, index=37`。把三种上界和实际误差分别除以 0.001，得到 1.237、0.844、0.757、0.576。 |
| PPT 第 10 页 | 读取[原测试批汇总](sharp_factor/results/peak_summary.json)的 `holdout.all.fixed` 和[新增批汇总](sharp_factor/results/peak_extra.json)的 `all`。依次取 `sharp_factor`、`two_peak`、`boundary_range` 下的 `false_alarms`。 |
| 更新预测模型后重算几次 | [三种基准策略](sharp_factor/results/adaptive.csv)和[双峰策略](sharp_factor/results/peak_adaptive.csv)按批次、方法汇总 `fallback`。只对前两批运行独立更新。 |

## 文件结构

- [sharp_factor](sharp_factor/) 包含五轮研究、独立核验、数值实验和[论文源文件](sharp_factor/paper/)。在 `paper` 目录中用 XeLaTeX 连续编译两次 `paper.tex`，字体和依赖见[说明](sharp_factor/README.md)。
- [MoonshineThermalLab](MoonshineThermalLab/) 提供工具管理器、研究控制器、热仿真程序和前期报告技能。旧菜单 7 生成前期的[分块误差界论文](MoonshineThermalLab/course_paper/)，菜单 8 演示四格检验。
- 在 `sharp_factor` 目录下运行 `python -B build_bundle.py ../agent.zip` 可导出独立包。目标文件须为新文件。独立包把共享依赖收进 `core/`，讲稿中提到的 `core/integration`、`core/residual_study` 分别对应仓库中的 [integration](MoonshineThermalLab/integration/) 和 [residual_study](MoonshineThermalLab/residual_study/)。两个求解内核的映射见 [resources.py](sharp_factor/resources.py)。

## 自动检查

[GitHub Actions](https://github.com/orgyuanbao/MoonshineThermalLab/actions/workflows/tests.yml) 分两项运行。第一项重放前期热仿真、反例工具和报告技能，第二项核对新版材料、重算三批实验并解压测试独立包。

在仓库根目录运行下列命令，可核对已跟踪文件、文档链接、PPT 备注和逐字稿、图表数据与论文表格。

~~~console
python -m pip install pypdf==6.21.4
python -B -X utf8 tools/verify_release.py
~~~

维护时先更新 `sharp_factor/SHA256SUMS` 中涉及的实验文件校验值，逐项暂存要提交的文件，再用 `python -B tools/git_manifest.py --write` 从 Git 暂存区生成根清单。复核并单独暂存 `SHA256SUMS.txt`，最后运行上面的检查。
