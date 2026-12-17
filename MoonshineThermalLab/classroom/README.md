# 《人工智能与数学》第一次汇报

**残差上界研究智能体（ResidualBoundAgent）** · 徐楷沅 · 2352163

[打开汇报与课程论文合订版](人工智能与数学_汇报与课程论文_徐楷沅_2352163.pdf)。前 11 页为投影片，后 17 页为论文《离散导热方程的最优误差放大系数》。下载到本地，用 PDF 阅读器打开书签即可逐页定位。点击投影片中的论文摘图可跳到对应的推导或实验表，点击论文页码可返回相关投影片。

| 用途 | 文件 |
| --- | --- |
| 课堂放映 | [PowerPoint，含逐页备注和资料出处](人工智能与数学第一次汇报_徐楷沅_2352163.pptx) · [投影 PDF](人工智能与数学_投影版.pdf) |
| 讲稿排练 | [可编辑的 Word 逐字稿](人工智能与数学_逐页讲稿.docx) · [打印版 PDF](人工智能与数学_逐页讲稿.pdf) |
| 阅读推导 | [课程论文 PDF](../../sharp_factor/paper/paper.pdf) · [LaTeX 源码](../../sharp_factor/paper/paper.tex) |

讲稿和投影片逐页对应。蓝字提示指向哪里，黑字可以直接朗读。全稿 23 段，预计用时 8 分 12 秒。

| 投影片 | 主要内容 | 相关材料 |
| --- | --- | --- |
| 1–4 | 两张温度图的最高温升只差 0.000147，为什么还有 38 格超标？四格算例说明残差的符号和位置会改变误差。 | [方板算例](../../sharp_factor/results/example.json) |
| 5、8 | 中心为 +10、外圈为 −2 时，只看最大幅值给出 19.60。保留两个峰值后降至 11.92，代入九格网系数可收紧至 11.86，低于容差 12。 | [双峰界的推导与取等例](../../sharp_factor/paper/paper.pdf#page=6) |
| 6–7 | 我们编写控制器、精确检验器和报告技能。Moonshine 分派工具，GPT-6.3 根据上轮结果选择下一组参数。 | [研究控制器](../integration/bound_agent.py) · [五轮记录](../../sharp_factor/results/agent_trace.json) |
| 9 | DeepSeek 4.1 在第 90 组反例出现后按约定切换公式。后续六轮本地搜索检验零和条件下的最坏排列。 | [两轮实验](../residual_study/agent_extension/live_trace.json) · [零和搜索](../../sharp_factor/results/balanced_trace.json) |
| 10–11 | 新增批中，双峰界将误报从 127 次降至 56 次。第四批中，边界修正与投影将误报从 72 次降至 17 次，9 次实际超标全部检出。 | [四批统计](../../sharp_factor/results/projection_summary.json) |

[复现实验](../../START_HERE.md) · [逐页讲稿数据](script.json) · [项目首页](../../README.md)
