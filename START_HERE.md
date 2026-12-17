# 复现指南

在仓库根目录使用 Python 3.12。五轮检验按记录中的模型选择重算，按回车逐轮推进，加 `--auto` 可连续运行。接着程序自动执行六轮本地策略和四批数据核验。

~~~console
python -B -X utf8 sharp_factor/reproduce.py --demo
~~~

| 复现内容 | 运行命令 | 核对结果 |
| --- | --- | --- |
| 五轮检验 | `python -B -X utf8 sharp_factor/reproduce.py --demo --auto` | 前两轮最大比值为 5483/3131 和 299/155 |
| 两轮反例实验 | `python -B -X utf8 MoonshineThermalLab/residual_study/agent_extension/verify_live_trace.py` | 第 90 组出现反例，第二轮分块界通过 1,296 组检验 |
| 论文图 3、图 4 和固定边界算例 | `python -B -X utf8 sharp_factor/paper_checks.py` | 135 组有理数检验、九格取等例、256 个散点和跨网格改判次数 |
| 零和残差与投影算例 | `python -B -X utf8 sharp_factor/balanced_agent.py`，随后运行 `python -B -X utf8 sharp_factor/verify_projection.py` | 六轮调用、45,028 行受限放大倍数、四批上界与误报分布 |
| 三种网格 | `python -B -X utf8 sharp_factor/reproduce.py --full` | 3,072 次固定预测与 6,144 行独立更新记录 |
| 论文、投影片和讲稿 | `python -B -X utf8 tools/verify_release.py` | 11 页投影片、23 段动作与口播、17 页论文、28 页合订版及其双向跳转 |

前四项只用 Python 标准库。后两项需要先安装依赖。

~~~console
python -m pip install -r sharp_factor/requirements.txt pypdf==6.21.4
~~~

[发起新的模型调用](sharp_factor/README.md#重新调用模型) · [数据与实验](sharp_factor/) · [论文](sharp_factor/paper/paper.pdf) · [汇报与论文合订版](MoonshineThermalLab/classroom/人工智能与数学_汇报与课程论文_徐楷沅_2352163.pdf) · [汇报索引](MoonshineThermalLab/classroom/) · [项目首页](README.md)
