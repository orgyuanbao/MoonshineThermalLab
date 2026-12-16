# 一张温度图最多会错多少？

同济大学《人工智能与数学》 · 徐楷沅 2352163 · 14 页 · 约 10 分钟

[PowerPoint](Moonshine热仿真课堂汇报.pptx) · [投影 PDF](Moonshine热仿真课堂汇报.pdf) · [Word 逐字稿](Moonshine课堂汇报_逐字稿.docx) · [打印逐字稿](Moonshine课堂汇报_逐字稿.pdf) · [上台对照稿](上台对照稿_投影片与逐字稿.pdf)

| 页码 | 讲解内容 | 依据 |
| --- | --- | --- |
| 1–3 | 最高温升接近，为什么还有 38 格超差？ | [温度图数据](../../sharp_factor/results/example.json) |
| 4–6 | 九格示例中，负峰幅值从 10 降到 2，双峰界简式给出 11.92。 | [定理 1 与图 3](../../sharp_factor/paper/paper.pdf#page=6) |
| 7 | 原测试批第 38 组，双峰界占容差的 84.38%。 | [逐例数据](../../sharp_factor/results/peak_fixed.csv) 中的 `holdout,48,37` 及[表 3、图 4](../../sharp_factor/paper/paper.pdf#page=10) |
| 8 | 新增批 768 次预测，误报从 127 次降到 56 次。 | [新增批](../../sharp_factor/results/peak_extra.csv)及[表 4](../../sharp_factor/paper/paper.pdf#page=12) |
| 9 | 第 90 组反例改变了第二轮的检验对象。 | [两次 DeepSeek 调用](../residual_study/agent_extension/live_trace.json) |
| 10–11 | GPT-6.3 如何用上一轮的答案选择下一次检验？ | [五轮工具记录](../../sharp_factor/results/agent_trace.json)及[图 2、表 2](../../sharp_factor/paper/paper.pdf#page=3) |
| 12 | 九格系数为 144/155，中心误差达到精确上界 1838/155。 | [图 3 与取等构造](../../sharp_factor/paper/paper.pdf#page=7) |
| 13–14 | 最小统一倍数、误报次数与后续研究 | [论文结论](../../sharp_factor/paper/paper.pdf#page=13) |

演讲者备注与[逐页讲稿](script.json)对应。对照稿每页包含一张投影片和该页口播，可按书签跳转。
