# 一张温度图，最多会错多少？

同济大学《人工智能与数学》 · 徐楷沅 · 2352163

[课堂汇报与论文合订版](课堂汇报与论文.pdf)含 11 页幻灯片和 8 页论文。下载后可通过书签和页内链接在图表与推导之间跳转。

| 用途 | 文件 |
| --- | --- |
| 课堂放映 | [可编辑 PPT 与逐页备注](Moonshine热仿真课堂汇报.pptx) · [投影 PDF](Moonshine热仿真课堂汇报.pdf) |
| 上台讲解 | [投影片与讲稿逐页对照](上台对照稿_投影片与逐字稿.pdf) · [Word 逐字稿](Moonshine课堂汇报_逐字稿.docx) · [打印稿](Moonshine课堂汇报_逐字稿.pdf) |
| 核对数学细节 | [课程论文](../../sharp_factor/paper/paper.pdf) · [LaTeX 源文件](../../sharp_factor/paper/paper.tex) · [论文插图](../../sharp_factor/paper/plate.pdf) |
| 现场演示 | [智能体和实验代码](../../sharp_factor/) · [运行与复现](../../START_HERE.md) · [逐页讲稿数据](script.json) |

## 从汇报到原始记录

| PPT 页码 | 讲什么 | 可以查什么 |
| --- | --- | --- |
| 1–4 | 最高温升接近，为什么仍有 38 格超标？ | [温度图算例](../../sharp_factor/results/example.json)，论文第 1–2 页 |
| 5–6 | 第一轮的答案怎样成为第二轮的猜想？ | [研究控制器](../integration/bound_agent.py)和[五轮工具结果](../../sharp_factor/results/agent_trace.json)，论文第 3 页 |
| 7 | 统一倍数为什么是 1.96？ | [独立有理数核验](../../sharp_factor/verify_math.py)，论文第 4–5 页 |
| 8 | 记录正负两峰，为什么可以少算一次？ | [第 38 组的原始数据](../../sharp_factor/results/peak_fixed.csv)，论文第 6 页 |
| 9 | 第 90 组怎样推翻早期猜想？ | [DeepSeek 的两轮记录](../residual_study/agent_extension/live_trace.json)，论文第 5 页 |
| 10–11 | 两批实验各减少了多少次误报？ | [原测试批](../../sharp_factor/results/peak_summary.json)和[新增批](../../sharp_factor/results/peak_extra.json)，论文第 7–8 页 |

[早期的交互演示](Moonshine现场演示.html)、[四格报告](moonshine-report.pdf)和[操作截图](备讲稿与研究总结.pdf)保留了前期探索过程。
