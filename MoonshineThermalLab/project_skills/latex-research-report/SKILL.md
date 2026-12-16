---
name: latex-research-report
description: 从研究记录生成单轮 LaTeX 报告，按数据来源整理跨轮论文材料。
metadata:
  title: 研究证据转 LaTeX 报告
  category: installed
---

# 研究证据转 LaTeX 报告

## Summary

单轮研究完成计算、审核和归档后，项目适配器从本轮证据生成报告。课程论文按下方的跨轮结构组织材料，使用仓库中的 LaTeX 源文件编译。

## Execution Steps

1. 核对会话、轮次、执行结果、审核意见与归档记录。
2. 优先读取本次审核对应的蓝图写入回执。没有写入回执时，采用提交审核的证明。
3. 按时间记录程序输出、错误和修正。找到反例时列出见证和检查次数。通过有限检验时写清枚举范围。
4. 依照 Evidence Layout 排版，每项结果附原始文件或事件行号。
5. 保存输入、排版结果和技能加载回执。编译器缺失时保存源文件和原因。

## Evidence Layout

```json
{
  "research_question": "turn_prompt",
  "proofs": "reviewed_blueprint_or_submitted_proof",
  "experiments": "research_tool_results",
  "reviews": "chronological_reviews_and_archive",
  "sources": "turn_file_digests"
}
```

## Course Paper Execution

1. 从 `results/agent_trace.json` 提取五轮参数、精确分数和最坏位置。用 `residual_study/agent_extension/live_trace.json` 核对第 90 组反例与第二轮的分块检验。
2. 从 `paper/paper.tex` 提取方板模型、离散最大值原理、最优倍数和双峰取等构造。将下列证据按问题、智能体、证明、实验四个主节组织。
3. 用 `results/peak_fixed.csv` 和 `results/peak_extra.csv` 比较固定预测的误报次数。单独核对 `results/adaptive.csv` 和 `results/peak_adaptive.csv` 中的独立更新次数。
4. 保留模型选择、工具计算和数学推导的归属。把技能加载记录单独存放，引用已有研究不增加模型调用次数。

## Course Paper Layout

```json
[
  "problem",
  "bounds",
  "four_cell",
  "research",
  "agent_extension",
  "experiments",
  "discussion",
  "sources"
]
```

## Tool Calls

- `load_skill_definition` 从已安装技能注册表加载本技能，并在 Moonshine 的技能审计日志登记这次调用。

## File References

- `input.txt` 保存本轮实际任务。
- `moonshine_events.jsonl` 保存逐次工具请求、结果和归档回执。
- `turn_summary.json` 保存本轮结束状态与会话身份。
- `integration.json` 保存项目、研究模式、模型和启动时间。

## Output Contract

报告目录包含 `report_input.json`、`load_skill_definition.json`、`report.tex` 与 `receipt.json`。成功编译时另附 `report.pdf`。生成回执列出技能、触发途径、输入与成品 SHA-256、编译状态和限定范围。证据不足时只给出待补原因。
