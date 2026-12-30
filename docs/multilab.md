# 跨问题实验指南

[项目主页](../README.md) · [例题目录](../examples/multilab) · [研究记录](../results/multilab) · [温度专用实验](discovery.md)

## 先试一遍背包实验

Windows 上打开 `research.cmd`。离线包也能双击外层的 `启动研究版.cmd`。在“跨问题”页选择“背包选物”，保留种子 45，点 **下一轮**。

首轮会选第 5 题，容量 31。六条原策略的预测分别是 53、66、59、58、66、52。相同答案最多出现两次。无论核验结果是什么，这一题至少能排除四条原策略。独立穷举与容量递推都得到 66，最优方案装入第 1、3、5、6 件。两条原策略留下，四条改法中又有一条留下，所以下一轮从三条策略开始。

点 **缩小一个反例**。只保留原物品 2、3、4、5，按原顺序重新编号为 1、2、3、4。现在只需手算四件就能看出，先装单位重量价值最高的物品会拿到 52，换掉其中一件可以拿到 58。程序按保留件数从少到多查了 52 个非空子集，包括所有不超过三件的子集。这是固定原题容量与原顺序后，删除物品能得到的最小规模。

点 **跑完实验** 继续同一题池。第 4 轮，被保留的那条改法给出 36，精确值为 41。程序将其淘汰。若想检查排班，切换题型后重新开始。界面中的“下一轮”每次核验一道题。题池种子改变时启动一场新实验，旧记录仍保留在 `local-runs/research`。

```bash
python research_agent.py explore knapsack --seed 45 --count 64 --budget 8 --log local-runs/pack.json
python research_agent.py replay local-runs/pack.json
python research_agent.py witness local-runs/pack.json --turn 1 --rule ratio --log local-runs/small.json
python research_agent.py replay local-runs/small.json
```

`--budget` 在 `explore` 中表示最多问几道题，单题内的容量或费用另行给定。CLI 输出记录时请用新的 `.json` 文件名。Windows 可把 `python research_agent.py` 换成 `.\research.cmd`。界面和 CLI 都按 1 开始编号。日志里 `question.index`、`failed_indices` 是从 0 开始的题池索引，`turn`、`picks`、`choices` 和 `kept` 从 1 开始。

## 换成自己的问题

已有具体题目时，点击 **输入自己的题目**。直接编辑数字，或打开下面的 JSON 示例。每种问题都显示最优值和实现该值的可行方案。

| 类型 | 窗口中怎样填 | 小题独立核验范围 |
| --- | --- | --- |
| [背包](../examples/multilab/knapsack.json) | 首行容量，下面每行写重量、价值 | 最多 12 件 |
| [带权排班](../examples/multilab/schedule.json) | 每行写开始、结束、收益，允许首尾相接 | 最多 12 项 |
| [多档选择](../examples/multilab/menu.json) | 首行预算，每行一个对象，同一行用斜线分隔不同的“费用 损失” | 最多 7 项，各不超过 4 档 |
| [温度区间](../examples/multilab/thermal.json) | 首行写步长与预算，每行再写误差下端、上端和修改费 | 最多 10 格，误差端点绝对值不超过 100 |

```bash
python research_agent.py solve knapsack examples/multilab/knapsack.json
python research_agent.py solve schedule examples/multilab/schedule.json
python research_agent.py solve menu examples/multilab/menu.json
python research_agent.py solve thermal examples/multilab/thermal.json
```

接口接收整数。背包的重量和价值为正，容量至多 20,000，物品至多 500，递推表状态不超过 200 万。排班要求非负起点、结束晚于开始、收益为正，至多 20,000 项。多档选择要求费用和损失非负，至多 20,000 项，每项至多 1,000 档。超出小题独立核验范围时只运行专用求解器，并将 `cross_check` 记作 `solver_only`。温度区间接口采用正整数步长、正整数修改费和非负预算。温度日志的 `scale=2`，损失值除以 2 即为显示值，温度改变量和费用保持原单位。分数端点和连续调整请使用[温度实验的 box 接口](discovery.md)。

若研究问题尚无内置求解器，可以使用 **自定义预测表**。每列是一条能够给出明确整数预测的猜想，每行是可以实测的实验。允许 1 至 64 个不同名称、1 至 512 道不同编号的题目，数值范围为正负十亿以内的整数。小数问题可以统一乘以同一个倍数。实测值只按精确相等比较，有噪声的数据需先确定适当的判定标准。

- [完整预测表](../examples/multilab/table.json)已有全部实测值。程序选题后按行读取答案，适合重放有对照值的实验。
- [逐题问答](../examples/multilab/ask.json)让你只补充程序选中的那一题。界面中将未知值写为 `?`，JSON 中填 `null`。每次按 **下一轮** 填一个实测值。若暂时没有答案，可取消，之后通过 **填写预测与实测值 → 打开 JSON** 读回 `finite-ask-1` 进度记录。手动模式最多核验 64 道题，含已知答案的题目。

以一个返回 0 或 1 的未知判定规则为例。你怀疑它判断的是偶数、3 的倍数、完全平方数或素数。对 4 作一次试验就能把四个猜想分成两组。若返回 1，偶数与完全平方数留下，两者对 8 的预测不同。若返回 0，3 的倍数与素数留下，下一题会问 5。

```bash
python research_agent.py ask --data examples/multilab/ask.json --log local-runs/first.json
python research_agent.py ask --resume local-runs/first.json --answers 1 --log local-runs/yes.json
python research_agent.py ask --resume local-runs/first.json --answers 0 --log local-runs/no.json
python research_agent.py replay local-runs/yes.json
```

回放时，程序根据表里的实测值重新选题，核对作答顺序和待测题。实测值的准确性取决于数据来源。日志包含输入的表格，适合保存在 Git 已忽略的 `local-runs` 目录。

## 一次实验如何推进

[题目与策略](../multilab/tasks.py)生成无答案的题池。[控制器](../multilab/controller.py)把当前题目的预测按数值分组，优先选最大组人数最小的题。打平时先比较组大小的平方和，再看题号。随机对照只改变这一步，在有分歧的未测题中等概率取一道。

预测和题号登记后，[实验接口](../multilab/session.py)调用 Moonshine 的 `ToolManager.dispatch`。处理函数拒绝超预算、未登记或重复的请求。内置小题由[求解器](../multilab/solvers.py)给出方案，[穷举器](../multilab/oracles.py)独立计算最优值，两者一致才返回。回答后才更新候选。对同一批数据做核验时，模型不会参与裁决。

| 问题 | 六条初始策略 |
| --- | --- |
| 背包 | 最轻、最高价值、最大价值重量比、最重、价值减重量最大、输入顺序 |
| 带权排班 | 最早结束、最早开始、最短、最高收益、最大收益时长比、最晚开始 |
| 多档选择 | 当前损失最大、升级后损失最低、降幅最大、增量费用最小、单位费用降幅最大、输入顺序 |

在这三类问题中，初始策略首次失败时，程序试遍可行的第一步，随后继续执行该策略，把结果和原方案比较。背包和排班取最大收益，多档选择取最小最大损失。以 `try:` 开头的新策略必须通过当前题及所有旧题。每条初始策略最多改写一次。温度区间从 7,861 个表达式中筛选，自定义预测表从输入的列中筛选。两者都沿用给定的候选集合。

预测一致时，三类优化实验会检查已被否定的原策略是否在某道未测题上给出了更好的可行方案。若有，就核验改善幅度最大的题。否则继续抽查第一道未测题。候选全部失败、题池耗尽或达到核验上限时停止。只剩一条策略也会继续抽查。例如，背包实验里通过前三轮的改法在第四轮被推翻。

## 复算公开结果

```bash
python test_multilab.py
python -m multilab.benchmark
python research_agent.py replay results/multilab/menu_witness.json
python research_agent.py replay results/multilab/thermal.json
```

第一条检查 22 个测试，含两对象各两档的 10,125 个实例、原温度区间的 2,700 个缩约实例、答案篡改和反馈分支。第二条在本机重新生成所有演示、反例和配对实验，与 [已保存的结果](../results/multilab/benchmark.json)逐项比较。每个方法每批最多八题，提前停止的批次沿用停止时的计数。外测在配对记录固定后生成，每类各 128 题，样本规模大于选题池。每次统计的单位是一个批次中的一条原策略，改写后的策略另记。缩小反例所需的核验次数另行统计。

若要增加一种有专用求解器的任务，可参照背包样例，在 [tasks.py](../multilab/tasks.py) 注册数据生成器与候选策略，在 [solvers.py](../multilab/solvers.py) 约束输入并求解，在 [oracles.py](../multilab/oracles.py) 实现独立核验，再在 [session.py](../multilab/session.py) 标明证据类型。当前自动改写器适用于能从指定第一步继续求解的策略。其他形式的猜想可先通过预测表接入。
