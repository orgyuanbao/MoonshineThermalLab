# 温度预测最多会错多少？

同济大学《人工智能与数学》 · 徐楷沅 2352163 · 15 页 · 约 10 分钟

[PowerPoint](Moonshine热仿真课堂汇报.pptx) · [投影 PDF](Moonshine热仿真课堂汇报.pdf) · [Word 逐字稿](Moonshine课堂汇报_逐字稿.docx) · [打印逐字稿](Moonshine课堂汇报_逐字稿.pdf) · [上台对照稿](上台对照稿_投影片与逐字稿.pdf)

演示者备注与逐字稿逐页对应。蓝字写动作，黑字为口播。[上台对照稿](上台对照稿_投影片与逐字稿.pdf)每页上半部分是投影片，下半部分是本页讲稿。第 7、13 页的虚线为容差，柱端给出与容差的比值。

| 投影片 | 要回答的问题 | 可核对的材料 |
| --- | --- | --- |
| 1–3 | 最高温升只差 0.000147，为何仍有 38 格超差？ | [温度图数据](../../sharp_factor/results/example.json) · [论文图 1](../../sharp_factor/paper/paper.pdf#page=1) |
| 4 | 自研程序、Moonshine 与模型分别做什么？ | [控制器](../integration/bound_agent.py) · [模型接口](../../sharp_factor/research_agent.py) |
| 5–6 | 中心相同，外圈从 −10 变为 −2，上界为何能降到 11.86？ | [定理 1 与九格取等构造](../../sharp_factor/paper/paper.pdf#page=6) |
| 7–8 | 哪些误报可以省去？ | [原测试批第 38 组](../../sharp_factor/results/peak_fixed.csv) · [新增批](../../sharp_factor/results/peak_extra.csv) |
| 9 | 第 90 组怎样推翻原猜想？ | [两轮 DeepSeek 4.1 实验](../residual_study/agent_extension/live_trace.json) |
| 10 | 为什么扩大网格后还要回查？ | [GPT-6.3 五轮工具记录](../../sharp_factor/results/agent_trace.json) |
| 11–12 | 约束残差总和为零后，最坏的边界是哪一种？ | [本地六轮搜索](../../sharp_factor/results/balanced_trace.json) · [表 3](../../sharp_factor/paper/paper.pdf#page=11) |
| 13–15 | 八维预测怎样利用正交性减少重算？ | [第四批第 66 组](../../sharp_factor/results/projection_fixed.csv)对应 `validation,48,65` · [表 6](../../sharp_factor/paper/paper.pdf#page=16) |

温度图和逐格误差图来自同一组数值计算。封面与结尾的方板为概念插图。四张柱状图可在 PowerPoint 的“编辑数据”中修改。[讲稿与来源](script.json) · [论文 PDF](../../sharp_factor/paper/paper.pdf) · [复现指南](../../START_HERE.md)
