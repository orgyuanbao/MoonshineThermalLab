# 温度图核验与修正

在项目根目录运行 `python desktop.py`，Windows 用户也可双击 `start.cmd`。窗口显示方板上的温度预测和误差范围，坐标从左下角算起。改变四边的换热系数，观察哪些格子最先超出容差。[调温步长和预算实验](discovery.md)还可以指定每格的修改费用。

## 复现 PPT 开头的 38 个超标格

在项目根目录运行 `python tools/check_examples.py`。程序读取[方板工况](../results/historical.csv)里 `stream=original`、`n=48`、`index=122` 这行的四个换热系数，重新求误差区间，再调用标准库验证器检查修正方案。

两张图的最高温升之差约为 0.000147。把同一位置的温度逐格相减，最大绝对误差却约为 0.002211，出现在右上角。容差取 0.001 时，38 个格子必须修改，其余 2,266 格可以保留。修正后全图最大误差不超过 0.000999948。[查看逐图结果](../results/repairs.csv)

## 在窗口中再试两组工况

| 操作 | 预期结果 | 证据 |
| --- | --- | --- |
| 选择第 331 组，保持容差 0.001，执行核验与修正 | 24 × 24 网格中只有右上角必须修改。修正后全图误差小于 0.000785 | [原始证书](../results/proofs/repair_one.json.gz) |
| 选择第 518 组，保持相同容差，执行核验 | 96 × 96 网格在两步边界迭代后得到约 0.0009999541 的上界，原图通过 | [原始证书](../results/proofs/accept_fast.json.gz) |

![第 331 组的修正和误差证书](correction.png)

全图误差的上界不超过容差时，保留预测图。下界超过容差时，程序找出一定要改的格子和仍可能超标的格子。若区间跨过阈值，可以继续迭代。两组格子完全重合、改完又能通过核验时，改动格数就已最少。

## 新工况与独立核验

在已安装依赖的项目根目录运行。`--h` 从左、右、下、上依次指定换热系数，均在 0.2 至 5 之间。`--n` 为正方形网格边长，支持 24、48、96。CSV 第一行对应底边。导出时选择未占用的文件名。

```bash
python thermal_agent.py check --n 48 --h 0.3 1.8 2.5 0.7 --tau 0.001 --repair --locate
python thermal_agent.py check --case exceed --repair --locate --proof example.json.gz --field example.csv
python -I -S verify_proof.py example.json.gz
```

标准库验证器独立检查离散方程不等式及改格证据，`minimum` 为真表示最少改动已获证明。若对输出温度取整或改用更粗的调温步长，需重新验证。网格误差是相对于同一个离散方程的解计算的。

在四边换热系数都可取 0.2 至 5 的方板上，若不额外限制参考误差的峰值比例，3 × 3 及以上网格的最优参考值为 5/13，2 × 2 网格为 1/5。运行 `python thermal_agent.py search --n 3 --rho 1` 可以重现九格搜索。[课程论文](../paper/paper.pdf)第 2、3 页给出证明，[实验附录](research.pdf)说明步长和修改费用如何影响结果。

三组工具实验依次研究[参考换热系数](../results/model_session.json)、[核验时机](../results/policy_session.json)和[连续修正公式](../results/edit_session.json)。在根目录依次运行 `python lab.py`、`python policy_lab.py`、`python budget_lab.py` 可以重放。三组实验共用[固定依赖](../legacy/)和[版本校验记录](../results/publication.json)。
