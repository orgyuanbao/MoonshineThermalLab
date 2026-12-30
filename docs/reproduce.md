# 复现实验与核对文件

[课程论文](../paper/paper.pdf) · [课堂汇报](presentation.pptx) · [实验附录](research.pdf) · [合订版](course.pdf)

在项目根目录使用 Python 3.12。安装依赖后，下列命令均可离线运行。`pypdf` 用于检查论文和合订版。

```bash
python -m pip install -r requirements.txt pypdf==6.21.4
python tools/verify_release.py
```

## 从结果找到实验

| 论文或汇报中的问题 | 复现命令 | 核对结果 |
| --- | --- | --- |
| PPT 第 2、6 页的方板为什么要改 38 格？ | `python tools/check_examples.py` | [源工况和修正步骤](guide.md) |
| 论文第 2、3 页为什么取 5/13？ | `python thermal_agent.py search --n 3 --rho 1` | [参考系数搜索记录](../results/model_session.json) |
| 第 8 页的模型和本地程序分别选了哪些题？ | `python research_agent.py replay results/discovery/panel.json` | [前两轮由模型出题，后三轮由程序补测](../results/discovery/panel.json) |
| 第 9 至 11 页的温度图如何判定、定位和修正？ | `python audit.py --full` | [6,144 张预测图](../results/repair_summary.json) · [另测 2,352 张](../results/challenge_summary.json) |
| 第 12、13 页预算为 5 时，能否把最大损失降到 4？ | `python research_agent.py solve menu` | [三项任务的费用和损失](../examples/multilab/menu.json) |
| 第 14 页的背包反例如何从六件物品减到四件？ | `python research_agent.py witness results/multilab/knapsack.json --turn 1 --rule ratio` | [保留的物品和两种装法](../results/multilab/knapsack_witness.json) |
| 第 15 页主动选题与随机选题的差距有多大？ | `python -m multilab.benchmark` | [96 组配对实验与 384 道外测题](../results/multilab/benchmark.json) |
| 附录第 6 至 8 页的三题、四问和七题如何验证？ | `python research_agent.py verify --full` | [选题范围与证明](discovery.md) |

重放模型协作时，程序从记录中读取当时的提议，重新调用数学工具，把计算结果与回执对照。若要逐题查看，可以在桌面窗口打开「模型协作」。温度图核验和跨问题实验的详细操作分别见[温度图手册](guide.md)和[跨问题指南](multilab.md)。

## 重新生成合订版

论文和附录各自有独立的 XeLaTeX 源文件。编译环境使用 Windows 中文字体、Times New Roman、Consolas 和 STIX Two Math。从项目根目录运行以下命令，读者可以在 `local-runs` 中生成副本，不会覆盖仓库中的论文。

```bash
python -c "from pathlib import Path; Path('local-runs').mkdir(exist_ok=True)"
xelatex -output-directory=local-runs paper/paper.tex
xelatex -output-directory=local-runs paper/paper.tex
xelatex -output-directory=local-runs docs/research.tex
xelatex -output-directory=local-runs docs/research.tex
```

[合订脚本](../tools/build_course.py)默认读取[15 页投影稿](slides.pdf)和[15 页论文](../paper/paper.pdf)。若想合订自己编译的论文，使用 `--paper local-runs/paper.pdf` 指定文件。PowerPoint 中的 23 张备查页保留在可编辑文件里。合订版用幻灯片右上角校徽链接到相应的论文页，封面点击标题，在论文中点击页脚即可返回汇报。幻灯片第 5、9、13 页左上角的栏目名还可以跳到补充推导。合订脚本只创建新文件，重复运行时请换一个输出文件名。

```bash
python tools/build_course.py local-runs/course.pdf
python tools/build_course.py local-runs/rebuilt.pdf --paper local-runs/paper.pdf
```

若需要只含公开文件的源码包，在项目根目录运行 `python tools/verify_release.py --zip ../ThermalAgent.zip`，输出路径须在项目外且为新文件。[自动检查](../.github/workflows/tests.yml)在 Linux 和 Windows 上验证材料、重放实验并检查打包结果。
