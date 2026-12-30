# ThermalAgent 温度实验复现指南

[课程论文](../paper/paper.pdf)第 8 页介绍智能体如何选题。这里用温度修正问题复现它从预测到反例的每一步。背包、排班和多档选择的操作见[跨问题实验指南](multilab.md)。

使用源码时，安装 Python 3.12、Tk 及 `requirements.txt` 中的依赖。Windows 用户双击 **research.cmd** 做实验，双击 **start.cmd** 核验温度图和搜索最优参考值。下文命令均在项目根目录运行。Windows 离线包解压后可直接打开，命令中的 `python` 换成 `.\_runtime\python.exe -B -E -s -X utf8`。

[实验附录](research.pdf)第 1 页给出五轮实验，第 2 至 5 页记录策略对照和反例，第 6 至 8 页证明最少提问次数。[附录 LaTeX 源文件](research.tex)用 XeLaTeX 编译两次。

## 从反例到实验设计

打开“反例与选题”。按默认种子 45 点击 **寻找题池外的反例**，每次初始测量会先冻结猜想，再让 Moonshine 分派工具。五次后还剩 15 个表达式，在原来的 32 题上给出的答案完全一样。程序在一格、两格的小题域继续找分歧，追加的两题分别把候选减到 3 个和 1 个。点“打开实验记录”可找到本机保存的 JSON。

```powershell
.\research.cmd challenge --world both --seed 45 --log local-runs/demo.json
.\research.cmd replay local-runs/demo.json
.\research.cmd challenge --world both --seed 45 --policy joint --extra 2
```

- `balanced` 优先选单格题，单格无法区分时才用两格。按不同规律计票，使最坏情况下剩余的票数尽量少。`raw` 用不同写法计票。`random` 在同尺寸有分歧的题中随机挑选。`joint` 放在一起比较两种尺寸。
- 默认原题池最多测 16 题，额外最多测 7 题。提问额度用完仍有多种解释会返回 `unresolved`。实测排除全部候选则返回 `refuted`。`unique_class` 表示现有表达式集合只剩一条规律。
- 日志的 `observed2`、`prediction2` 等量保存两倍误差，避免半整数舍入。界面和命令显示还原后的数值。记录摘要和回放用于发现改动，无须在任何脚本中填写密钥。

[对照实验](../results/counterexample/score.json)使用 64 批种子 940100 至 940163，每批 32 道题、四种评分规则，共 256 个共同起点。初始 1,417 条回执在四个策略间共享。追加两问时，`balanced`、`raw`、`random`、`joint` 分别有 234、234、215、245 场锁定一条规律。前两者的所有提问都相同。外测用另一个种子 809541 生成 1,024 道 5 至 8 格题。初始 254 场首选公式算对了全部外测，追加一问后为 256 场。候选计数和外测是两个独立指标。

**题目范围如何影响提问次数？** 设计时，程序已知四种可能的评分规则。实际提问时，它要根据答案判断当前是哪种规则，并排除候选库里所有会给出错误结果的表达式。默认 `design` 允许完整输入范围，选用三道预先设计好的固定题。改为 `--scope micro`，则只用一两格、端点在 −2 到 2 之间、价格为 1 或 2、步长 1 至 3、预算不超过标价之和的题目。这时看着答案继续选题要四问，预先提交整个题单要七题。

```powershell
.\research.cmd design
.\research.cmd design --scope micro
.\research.cmd design --scope micro --batch
.\research.cmd certify --case 331 --step 0.001 --corner 2 --budget 2
.\research.cmd certify --case 331 --step 0.003 --corner 2 --budget 2
```

[三题方案](../results/counterexample/three.json)从 31,368 道备选题的 125,472 个目标评分中构造。[七题方案](../results/counterexample/seven.json)和[四问决策树](../results/counterexample/tree.json)各自重新计算相同的 44,100 个小题评分。完整重建两者共计算 88,200 次，只有 44,100 个不同的题目与规则组合。这些计算在设计阶段完成。`design` 的运行次数只计算调用已设计方案时的测量。

![根据反馈走过的四次测量](adaptive.png)

**自行提供测量值。** `inspect --answers` 不调用评分工具。空列表显示起始题，每次将新的最优保证值按顺序追加到已有列表中。输入物理数值，例如 0.5 或 1。手动路径的重放只检查输入、选题和推论是否一致，不证明外部测量正确。

```powershell
.\research.cmd inspect --answers
.\research.cmd inspect --answers 2
.\research.cmd inspect --answers 2 2 1
.\research.cmd inspect --answers 2 2 1 1
```

如果反馈不在决策树里，程序会检查仍符合观测的候选，并在有多条规律时回到主动找反例。此时没有四问的保证。若只需在四种已知规则中辨认收费方式和步长限制，两道单格题就够了。附录中的三题、四问和七题还要排除其余表达式。

[原始观测](../results/counterexample/runs.json)中 `base` 每行记录题号和两倍观测值，`initial` 记录首选编号、表达式数和规律数。`arms` 的每个 `path` 依次记录追加题号、两倍观测值、首选编号、剩余表达式数和规律数。编号从零开始。`plan.json` 冻结输入和源码，`lock.json` 标识整组选择。以下命令从头生成另一份对照记录，输出目录请选新路径。

```powershell
python -m discovery.challenge_study local-runs/comparison
python -I -S verify_questions.py results/counterexample/three.json results/counterexample/tree.json results/counterexample/seven.json
```

## 模型协作与初始选题

1. 在“模型协作”先看第 1、2 轮。GPT-6.3 Astra 设计了这两道题。第一次返回 12，只能推断出按标价扣费。第二次让预算刚好够用，单独检验步长，实测得到 9。
2. 点第 5 轮。两个格子的误差区间是 [−1,0] 和 [−6,−3]，改一次分别收 1、2 点。总预算只有 2 点，步长为 4。按编号预留预算会让最坏误差停在 6。先把第二格预测调低 4，误差区间就成了 [−2,1]，整张图只剩 2。程序挑中了这道题，正好排除一个错误公式。
3. 在“自主选题”保持默认值，连按四次“下一轮”。这一组由程序独立选题。候选数从 7,861 减为 617、74、3、1。把评分规则换成“连续调温，每格 1 点”，仍用种子 47。第二题回执改变，接下来的选题也改变。这里的四次观测单独记录，便于和前面的五轮协作比较。
4. 切到“温度图实测”。第 331 组步长 0.001 时只改右上角即可，换成 0.003 后，无论怎样增减整数步都无法达标。四边全弱工况可对比 962 和 963 点预算。
5. “策略对照”把提问上限选为 6，比较主动选题和在分歧中随机挑题。若预先只给四个正确公式，两个专门构造的实验就能辨认这四种规则。这里考察的是更大的一组表达式在给定题池中何时消除分歧。

## 自己换输入

```powershell
.\research.cmd study --world both --seed 824 --budget 3 --log local-runs/short.json
.\research.cmd study --resume local-runs/short.json --budget 16 --log local-runs/full.json
.\research.cmd replay local-runs/full.json
.\research.cmd box --cell=-1,0,1 --cell=-6,-3,2 --step 4 --tau 2 --budget 2
.\research.cmd grid --case 331 --step 0.001 --corner 2 --budget 1 --json
.\research.cmd grid --case 963 --step 0.001 --budget 963
.\research.cmd proof
```

已有日志默认保留。再次运行请选择新的文件名。恢复时先重算已提交的观测，检查顺序、承诺摘要和计算值，再继续。界面记录自动保存在 `local-runs/research/`。种子相同会重建相同的备选题。固定题池中有 384 个互不重复的小例，提问预算与题面给的修改预算是两个量。

- `--world` 支持 free、priced、step、both，依次为连续调温统一收费、连续调温按标价收费、固定步长统一收费、固定步长按标价收费。
- `--policy` 支持 active、random_dispute、fixed、random。依次为主动选题、只在分歧中随机、按初始分数固定排序、从剩余题随机。
- `--cell` 依次给出误差区间下端点、上端点、正整数费用。负端点用等号传参。费用在偏移非零时按格扣一次。步长限制的是预测值的增量。步长为 0 表示任意连续偏移。
- `--case 963` 是四边全弱工况的简写，963 指最少改动格数。第 331 和 518 组按论文中复验组的工况顺序从 1 开始编号。

`optimistic` 是允许挑最有利真值时的最小误差，`robust` 是用同一方案覆盖整盒时的最小保证值。若前者已经超标，则实际无法满足要求。若后者达标，则能提供方案。中间情况返回 `unresolved`。返回的 `shifts` 以达标并节约修改费为目的，坐标为从零开始的扁平索引，`achieved_upper` 才是该方案自身的可证误差上界。所有偏移用精确分数表达，若另行四舍五入，需重新核验。

## 模型与程序各负责什么

| 环节 | 实际职责 | 文件 |
| --- | --- | --- |
| GPT-6.3 Astra | 通过本机已登录的 Codex CLI 提出测试和一般公式猜想 | [实测回执](../results/discovery/panel.json) |
| Moonshine | 注册工具、检查参数、调用对应函数。数学工具进一步检查取值范围 | [工具注册器](../legacy/core/source/tools/registry.py) |
| 自研选题程序 | 组合公式，记录实验前的预测，选择最坏情况下剩余候选最少的题，根据结果淘汰公式 | [公式生成器](../discovery/grammar.py) · [选题程序](../discovery/planner.py) |
| 自研实验工具 | 在小规模输入上枚举可用偏移和可负担的格子组合，不调用候选公式求标签 | [实验工具](../discovery/environment.py) |
| 推广与核验 | 冻结实验选择后测试更大输入，再用一般数学推导及独立可行性检查接入导热问题 | [对照实验](../discovery/benchmark.py) · [分数核验](../discovery/edits.py) |
| 上界搜索 | 按当前最难判的格子在九个调和模板上找一条合法整数斜率，交给原验证器逐格核验 | [斜率搜索](../discovery/tilt.py) |

我们预先写好四种评分规则和生成表达式的组件。选题与评分在同一进程内使用不同接口。程序先登记预测，收到实测值后才能更新候选。模型只提交工具名和参数，程序将其作为数据读取。复算时会重新核对日志摘要。应用到温度图前，还要检查选出的公式是否与数学证明一致。

[五轮协作记录](../results/discovery/panel.json)里，模型在前两次测量前写下预期结果。第 3 个请求因断线未完成，程序恢复两次测量后，模型在第 4 个请求中提出猜想。本地程序随后补测 3 题。另有一组[连续修正实验](../results/edit_session.json)，由模型设计五个例子，复核 [repair.py](../repair.py) 中的公式。

运行 `live` 会发起在线请求，需要登录 Codex CLI 并拥有相应模型权限。默认最多四次实验提议和一次总结，含失败请求的总上限为七次。私有调用文件保存在指定目录的 `private/`，请勿上传。

```powershell
.\research.cmd live --world both --model gpt-6.3-astra --out local-runs/new-model
.\research.cmd replay results/discovery/panel.json
```

若在线请求出现临时断线，可在相同命令后加 `--resume`。已完成的模型会话只能回放。录制的模型目的、数学工具输入和输出可以离线重新计算，模型本身不会被再次调用。

## 核验和结果范围

```powershell
.\research.cmd --self-test
.\research.cmd verify
.\research.cmd verify --full
python test_discovery.py
python test_counterexamples.py
python -I -S verify_proof.py results/discovery/tilt165.json.gz
```

[设定](../discovery/design.json)与[已冻结的选择](../results/discovery/fitted.json)分开保存。48 个配对题池，每池四种评分规则和四种策略，共 768 场，实际调用 8,846 次数学评分。选择冻结后在同一批 1,024 道较大题上计算 4,096 个不同的题目与规则组合。[汇总](../results/discovery/scores.json)中反复使用的测试标签不能当作额外独立样本。主动策略的 1,042 次提问和分歧随机策略的 1,854 次提问都按每场最多 16 次封顶，未结束的场次也计 16。该指标衡量实验次数，未计计算整张预测矩阵的耗时。

另一个[独立仿真实验](../results/discovery/grid_score.json)用四边独立对数均匀的换热系数，每档网格 512 组。140 组初始未决，调和修正按整图界判清 31 组，逐格相交另加 3 组，多迭代一步判清 100 组，覆盖前述 34 组。[本机诊断](../results/discovery/grid_time.json)只取各档前 24 个未决样本，预热后交替测 5 轮。调和修正中位每组约 1.27 毫秒，多做一步边界迭代约 0.59 毫秒。保留调和修正用于探索固定迭代步数下的替代证明。日常核验优先继续边界迭代。

[温度图核验手册](guide.md)说明如何导出证书并复算逐格误差。研究入口的完整核验会重新构造三份实验设计，复现两批选题对照和全部独立导热实验。
