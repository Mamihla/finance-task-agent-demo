# Professional Research Demo

本 Demo 展示专业研报分析链路：系统通过真实工具调用进入 A 股 MCP 专业研究能力，由多位分析师并行生成观点，再交给主稿链完成冲突归纳、裁决和最终 Markdown 研报输出。

演示视频：[multi-agent professional research demo](https://github.com/Mamihla/finance-task-agent-demo/releases/download/demo-videos/finance-task-agent-multi-agent-research-demo.mp4)

## 演示入口

可在 Web 产品中输入类似 prompt：

```text
请给我做一份比亚迪专业研报分析，重点拆解基本面、估值、预期差和交易结构。
```

以下截图展示实际产品页面中的专业研报布局：

![专业研报总览](assets/professional-research-overview.png)

![原始 Markdown 子章节](assets/professional-research-section.png)

![分析师底稿卡片](assets/professional-research-analysts.png)

## 多智能体研报流程

专业研报流程包含 4 位分析师与主稿链：

| 角色 | 关注点 |
| --- | --- |
| 基本面分析师 | 收入、利润、现金流、ROE、资产负债与经营质量 |
| 估值/同业分析师 | PE、PB、ROE、同业分位与估值溢价 |
| 预期差/事件分析师 | 市场隐含预期、业绩验证窗口、公告或财报事件 |
| 交易分析师 | 价格位置、量能结构、均线、MACD、RSI 与关键价位 |

主稿链负责把分析师输出整理为可阅读的机构研报：

1. 识别不同分析师之间的冲突、共识和证据强弱。
2. 由 chief chain 对冲突做裁决，形成核心论点。
3. Step3 生成原始 `final_report_markdown` 终稿。
4. 前端按 Markdown 标题渲染为报告章节，同时保留原文用于复制和导出。

## UI 预期行为

- 展示专业研报布局，而不是普通聊天气泡。
- 展示 4 位分析师卡片、冲突摘要、主稿结论和最终研报。
- 主报告章节来自原始 Markdown 标题，不自行改写报告结构。
- 复制与导出使用原始 `final_report_markdown`，确保用户拿到完整终稿。
- 工具轨迹来自真实 `tool_calls` 与 observation，不伪造调用记录。

## 样例输出

样例报告见：[sample_reports/professional_research_sample.md](sample_reports/professional_research_sample.md)。

该样例为脱敏后的 Markdown 研报示例，不包含 API key、token 或本地私密日志。
