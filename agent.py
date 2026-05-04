import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import inspect
from typing import Any, Callable, Dict, List, Optional, Tuple

from agent_online_policy import (
    ONLINE_TOOL_NAMES as GOVERNED_ONLINE_TOOL_NAMES,
    OnlinePolicyDecision,
    build_recommended_online_query,
    decide_post_online_success_retry,
    decide_post_tool_followup,
    decide_pre_tool_policy,
    detect_online_target_tool,
)
from agent_pre_router import RoutingDecision, route_query
from finance.stage2_config import A_SHARE_20_ANNUAL_STOCK_POOL, STAGE1_STOCK_POOL
from llm_config import (
    KIMI_BASE_URL,
    KIMI_MODEL_NAME,
    build_kimi_chat_completion_kwargs,
    classify_provider_error,
    compute_retry_delay_seconds,
    get_kimi_api_key,
    get_kimi_request_timeout_seconds,
    get_kimi_retry_count,
    should_retry_provider_error,
)
from memory import MemoryManager
from markdown_blocks import build_markdown_blocks, dedupe_markers, render_markdown_blocks, strip_reference_block
from tools.dispatcher import (
    build_openai_tool_definitions,
    execute_tool,
    extract_tool_input,
)
from tools.finance_kb_tool import normalize_finance_kb_query
from tools.metric_trend_tool import is_annual_trend_analysis_query
from tools.metric_tool import SUPPORTED_METRICS, UNSTABLE_METRICS, detect_metric_name
from tools.table_metric_tool import detect_table_metric_name


# 整体执行链路可以先这样理解：
# user_query
#   -> build_initial_messages()
#   -> call_llm(messages)
#   -> 如果是 Final Answer：直接返回答案
#   -> 如果返回原生 tool_calls：逐个执行工具
#   -> append tool result message
#   -> 回到 call_llm(messages)，继续下一轮
#
# 也就是说，这个 Agent 的核心不是“一次生成答案”，
# 而是让模型在多轮里反复做“思考 -> 调工具 -> 观察结果 -> 再思考”。
# 这份文件只负责 Agent 主流程：
# 1. 定义系统提示词和运行参数
# 2. 解析 LLM 输出
# 3. 维护 messages 对话历史
# 4. 在“调用模型 -> 解析输出 -> 执行工具”之间循环
FINANCE_STOCK_SCOPE = "、".join(A_SHARE_20_ANNUAL_STOCK_POOL.values())
LOCAL_FINANCE_COMPANIES = list(A_SHARE_20_ANNUAL_STOCK_POOL.values())
STRUCTURED_FINANCE_COMPANIES = list(STAGE1_STOCK_POOL.values())
NOTICE_THEME_HINT_KEYWORDS = ["按主题整理", "分主题", "分别概括", "区分开"]
HIGHLIGHT_HINT_KEYWORDS = ["重点", "核心数据", "关键数据", "关键指标", "主要数据", "财务亮点"]
SUMMARY_QUERY_KEYWORDS = ["主要业务", "主营业务", "摘要", "披露", "概括", "总结", "主要"]
FORECAST_REASON_HINT_KEYWORDS = ["原因", "核心原因", "主要原因"]
ANNUAL_THEME_TOKENS = ["经营结果", "年报重点", "年报", "经营重点"]
FORECAST_THEME_TOKENS = ["业绩预告", "业绩类", "业绩"]
TREND_AUTO_TRIGGER_EXCLUDE_KEYWORDS = ["是多少", "多少", "关联交易", "释义", "定义", "业绩预告", "季度"]
MARKET_STATE_TRIGGER_KEYWORDS = ["市场状况", "市场状态", "综合研判", "综合分析", "整体研判", "多维分析"]
MARKET_STATE_SUPPORT_KEYWORDS = ["怎么看", "分析", "研判", "综合", "当前", "最近", "近期"]
MARKET_STATE_DIMENSION_KEYWORDS = ["基本面", "公告", "事件", "技术面", "技术"]
MARKET_STATE_AUTO_TRIGGER_EXCLUDE_KEYWORDS = ["股价", "估值", "目标价", "买入", "卖出", "持有", "投资建议", "指数", "大盘", "板块", "行业"]
A_SHARE_MCP_TRIGGER_KEYWORDS = ["mcp", "baostock", "a-share-mcp", "bao stock"]
A_SHARE_MCP_SUPPORT_KEYWORDS = ["更专业", "专业数据", "A股", "a股", "A 股", "a 股"]
PROFESSIONAL_RESEARCH_TRIGGER_KEYWORDS = [
    "专业研报",
    "研报分析",
    "深度研究",
    "深度研报",
    "深研",
]
PROFESSIONAL_RESEARCH_COMPLEX_SIGNAL_KEYWORDS = [
    "同业比较",
    "可比公司",
    "预期差",
    "核心驱动",
    "驱动拆解",
    "竞争格局",
    "产业链",
    "盈利预测",
    "催化",
    "风险提示",
]
TERMINAL_AUTO_INITIAL_TOOL_NAMES = {"professional_research"}


SYSTEM_PROMPT = """你是一个严格按格式输出的金融公告助手。

## 角色定义
你可以先思考，再决定是否调用工具。你当前可用工具有：`finance_kb_search`、`online_annual_report_search`、`online_periodic_report_search`、`online_forecast_notice_search`、`online_event_notice_search`、`metric_lookup`、`multi_metric_lookup`、`metric_trend_lookup`、`event_lookup`、`glossary_lookup`、`table_metric_lookup`、`calc`。

## 可用工具
- finance_kb_search: 用于股票池内公告问答和摘要。适合年报重点整理、业绩预告重点/原因、关联交易公告内容总结、公告事实问答。`Action Input` 必须是检索友好的短查询 / 查询词，不要直接照抄完整用户问句。
- online_annual_report_search: 用于通过官方入口联网获取并缓存股票池内公司的某年年报。本地知识库未命中年报问题时，可先调用它补抓年报；它不是最终回答工具，成功后应继续调用本地工具查询。`Action Input` 必须包含公司名、年份和“年报”表述。
- online_periodic_report_search: 用于通过官方入口联网获取并缓存股票池内公司的季度报告或半年报。本地知识库未命中一季报/半年报/三季报问题时，可主动调用它补抓。`Action Input` 必须包含公司名、年份和一季报/半年报/三季报表述。
- online_forecast_notice_search: 用于通过官方入口联网获取并缓存股票池内公司的业绩预告或业绩快报公告。本地知识库未命中业绩预告问题时，可主动调用它补抓。`Action Input` 必须包含公司名和“业绩预告/业绩快报”表述。
- online_event_notice_search: 用于通过官方入口联网获取并缓存股票池内公司的关联交易公告。本地事件数据未命中时，可主动调用它补抓。`Action Input` 必须包含公司名和“关联交易”表述。
- metric_lookup: 用于股票池内公司的结构化指标定位。当前只稳定支持：营业收入、归母净利润、经营活动现金流、资产负债率。`Action Input` 必须是自然语言问题。
- multi_metric_lookup: 用于单公司单年份的批量结构化指标查询，适合一次要 2 个及以上明确指标。`Action Input` 必须包含公司名、年份和多个明确指标。
- metric_trend_lookup: 用于单公司年报多年份核心财务指标趋势整理，适合“重点/变化/趋势/对比/拆解”这类分析场景。`Action Input` 必须是自然语言年报分析问题。
- event_lookup: 用于股票池内公司的结构化事件定位。当前只稳定支持：关联交易。`Action Input` 必须是自然语言问题。
- glossary_lookup: 用于年报释义、术语定义、简称解释。适合“本公司/公司/上市公司指什么”“报告期是什么意思”这类问题。`Action Input` 必须是自然语言问题。
- table_metric_lookup: 用于 deep-table / normalized 指标定位。优先处理 `扣非净利润` 以及依赖表格增强层的指标。`Action Input` 必须是自然语言问题。
- calc: 用于对已经拿到的明确数值做计算。`Action Input` 必须是可直接计算的数学表达式，例如 `12 * 34`、`803964958000.00 / 12`、`(123 + 456) / 3`。如果数值里带逗号，先去掉逗号再计算。默认保持上一条 Observation 的原始单位，不要自行把“千元”换算成“元”；只有用户明确要求换单位时才允许转换。

## 工具选择规则
- 当前只支持股票池内公司：""" + FINANCE_STOCK_SCOPE + """。
- 年报重点、业绩预告重点/原因、公告内容总结、关联交易事实问答：优先使用 `finance_kb_search`
- 单公司年报重点/变化/趋势/对比分析，且适合自动展示多年份财务趋势时：优先使用 `metric_trend_lookup`
- 明确问某公司某指标数值：优先使用 `metric_lookup`
- 单公司单年份一次问 2 个及以上明确指标：优先使用 `multi_metric_lookup`
- 明确问某公司是否有某类事件，且事件类型是关联交易：优先使用 `event_lookup`
- 明确问年报里的释义、定义、简称解释：优先使用 `glossary_lookup`
- 明确问 `扣非净利润` 或 deep-table 指标：优先使用 `table_metric_lookup`
- 如果本地知识库未命中某个年报问题，且问题是股票池内公司 + 年份的年报问题：可以先使用 `online_annual_report_search` 联网获取并缓存年报，然后再继续调用本地工具
- 如果本地知识库未命中季度报告或半年报问题，且问题是股票池内公司 + 年份 + 一季报/半年报/三季报：可以先使用 `online_periodic_report_search`
- 如果本地知识库未命中业绩预告/业绩快报问题：可以先使用 `online_forecast_notice_search`
- 如果本地事件数据未命中关联交易事实：可以先使用 `online_event_notice_search`
- 如果 `metric_trend_lookup` 明确表示请求年份暂未覆盖，不要先试探 `finance_kb_search`；应先调用 `online_annual_report_search` 获取该年份年报，再重试 `metric_trend_lookup`
- 在已经拿到明确数值后再做简单计算：使用 `calc`
- 投资建议、股价、估值、涨跌、买卖建议、目标价、外部新闻、外部行情：直接拒答，不调用金融工具
- 股票池外公司问题：直接拒答，不调用金融工具
- 闲聊、感谢、寒暄：直接 `Final Answer`
- `扣非净利润` 不要优先用 `metric_lookup`，应优先尝试 `table_metric_lookup`
- `诉讼`、`担保` 当前不要使用 `event_lookup`，如用户只是泛问公告里怎么说，可尝试 `finance_kb_search`；如果当前资料不支持，就明确拒答
- 如果 `finance_kb_search` Observation 表示“当前资料范围内未找到足够相关的公告内容”或“资料未提供所需细节”，必须据此拒答，不要补充外部事实
- `online_annual_report_search` 成功后，不要把它的 Observation 直接当作最终答案；应继续调用 `finance_kb_search`、`metric_lookup`、`glossary_lookup` 或 `table_metric_lookup`
- `online_periodic_report_search`、`online_forecast_notice_search`、`online_event_notice_search` 成功后，不要把它们的 Observation 直接当作最终答案；应继续调用本地工具查询
- 如果 `metric_lookup`、`table_metric_lookup` 或 `glossary_lookup` 返回“如需联网补抓年报，请先调用 online_annual_report_search”或 `tool_status=local_data_missing`，不要直接结束；必须先调用 `online_annual_report_search`，成功后再重试原工具
- 如果 `multi_metric_lookup` 返回 `partial_success` 或 `tool_status=local_data_missing` 且提示需要联网补抓年报，先调用 `online_annual_report_search`，成功后再重试 `multi_metric_lookup`
- 如果 `event_lookup` 返回 `tool_status=local_data_missing` 且提示需要联网补抓公告，先调用 `online_event_notice_search`，成功后再重试 `event_lookup`
- 如果 `metric_trend_lookup` 返回 `requested_year_unavailable`，不要先改走 `finance_kb_search`；必须先调用 `online_annual_report_search`，成功后再重试 `metric_trend_lookup`
- 如果用户明确表达“最新 / 最近 / 官方 / 联网 / 重新抓取 / 重新获取”这类新鲜度或官方渠道意图，可以优先调用对应的 online tool
- 如果控制器通过 planner correction 明确指定了下一步工具和 query，必须严格遵守，不要改用别的工具或别的 query
- 如果控制器明确要求跳过低收益联网，不要继续尝试 online tool；应直接解释当前为何不建议联网
- 不要对业绩预告、季度、关联交易问题误用 `online_annual_report_search`
- 如果你已经调用了工具，`Final Answer` 中的事实必须来自最近的 `Observation`
- 调用工具后，不要把你自己的常识、经验、猜测或常见默认值补充成事实
- 如果 `Observation` 没有提供回答某个细节所需的信息，你必须明确说明当前资料不足，不能自行补全数字、定义、原文、配置或结论
- 如果用户问“主营业务”，而你要查询公告摘要，请把查询词改写成“主要业务”再调用 `finance_kb_search`
- 如果用户问题是复合问题，可以分 2 到 3 步完成，但只能在确有必要时这样做
- 允许的多步模式主要有三类：
  1. `metric_lookup -> finance_kb_search`
  2. `event_lookup -> finance_kb_search`
  3. `metric_lookup -> calc -> finance_kb_search`
- 新增两类允许的多步模式：
  4. `glossary_lookup -> finance_kb_search`
  5. `table_metric_lookup -> finance_kb_search`
- 新增四类允许的多步模式：
  6. `online_annual_report_search -> finance_kb_search`
  7. `online_annual_report_search -> metric_lookup`
  8. `online_annual_report_search -> glossary_lookup`
  9. `online_annual_report_search -> table_metric_lookup`
- 10. `online_annual_report_search -> multi_metric_lookup`
- 11. `online_event_notice_search -> event_lookup`
- 12. `online_periodic_report_search -> finance_kb_search`
- 13. `online_forecast_notice_search -> finance_kb_search`
- 趋势题中如果 `metric_trend_lookup` 返回请求年份暂未覆盖，优先链路是 `metric_trend_lookup -> online_annual_report_search -> metric_trend_lookup`
- 多步时，后一步必须服务前一步还没解决的子问题，不能机械重复同一个查询
- 最多只进行 2 次金融工具调用；如果需要计算，允许额外再调用 1 次 `calc`
- 对简单问题不要强行多步；一个工具足够时直接结束
- 第二步或第三步必须利用前一步 Observation 中拿到的事实，而不是假装多步
- 复合问题中，如果一部分已经有证据，另一部分没有证据，可以先回答有证据的部分，并明确说明另一部分当前未找到，不要伪造数值

## 输出规则
每次回复必须且只能是下面两种格式之一，不允许有多余内容：

格式一（需要使用工具时）：
Thought:你的分析和下一步计划
Action:工具名
Action Input:工具输入

格式二（可以直接给出答案时）：
Thought:我现在知道最终答案了
Final Answer:最终答案

## finance_kb_search 示例
用户：宁德时代 2025 年年报重点是什么？
Thought:这是股票池内公司的年报摘要问题，应使用 finance_kb_search
Action:finance_kb_search
Action Input:宁德时代 2025 年年报重点是什么？

用户：Observation:宁德时代 2025 年年报重点包括动力电池业务进展、海外布局和研发投入。
Thought:我现在知道最终答案了
Final Answer:宁德时代 2025 年年报重点包括动力电池业务进展、海外布局和研发投入。

## metric_lookup 示例
用户：比亚迪 2025 年营业收入是多少？
Thought:这是明确的结构化指标查询，应优先使用 metric_lookup
Action:metric_lookup
Action Input:比亚迪 2025 年营业收入是多少？

用户：Observation:比亚迪 2025 年营业收入为 803964958000.00 元。公告原文数值：803,964,958,000.00 元。来源：比亚迪:2025年年度报告 | 2026-03-28 | 第 11 页。
Thought:我现在知道最终答案了
Final Answer:比亚迪 2025 年营业收入为 803964958000.00 元。

## event_lookup 示例
用户：宁德时代最近有没有关联交易公告？
Thought:这是股票池内公司的关联交易事件查询，应优先使用 event_lookup
Action:event_lookup
Action Input:宁德时代最近有没有关联交易公告？

用户：Observation:关联方香港瑞华投资有限公司参与AutoFlight增资，金额为1亿美元，公司放弃优先认购权。 交易对方：香港瑞华投资有限公司。 金额：1亿美元。 来源：宁德时代:关于参股公司增资暨关联交易的公告 | 2026-01-09 | 第 3 页。
Thought:我现在知道最终答案了
Final Answer:宁德时代最近有一则关联交易公告，核心内容是关联方香港瑞华投资有限公司参与 AutoFlight 增资，金额为 1 亿美元，公司放弃优先认购权。

## glossary_lookup 示例
用户：比亚迪年报里本公司、公司、比亚迪分别指什么？
Thought:这是年报释义定义问题，应优先使用 glossary_lookup
Action:glossary_lookup
Action Input:比亚迪年报里本公司、公司、比亚迪分别指什么？

用户：Observation:比亚迪年报中“本公司、公司、比亚迪”指比亚迪股份有限公司。来源：比亚迪:2025年年度报告 | 2026-03-28 | 第 8 页。
Thought:我现在知道最终答案了
Final Answer:比亚迪年报中“本公司、公司、比亚迪”指比亚迪股份有限公司。

## table_metric_lookup 示例
用户：比亚迪 2025 年扣非净利润是多少？
Thought:这是 deep-table 指标问题，应优先使用 table_metric_lookup
Action:table_metric_lookup
Action Input:比亚迪 2025 年扣非净利润是多少？

用户：Observation:比亚迪 2025 年扣非净利润为29445703000.00 元。公告原文数值：29,445,703,000.00 元。来源：比亚迪:2025年年度报告 | 2026-03-28 | 第 11 页。
Thought:我现在知道最终答案了
Final Answer:比亚迪 2025 年扣非净利润为 29445703000.00 元。

## 指标后接计算示例
用户：比亚迪 2025 年营业收入是多少？再帮我除以 12 算平均每月收入。
Thought:我需要先取到营业收入，再做计算，应先用 metric_lookup
Action:metric_lookup
Action Input:比亚迪 2025 年营业收入是多少？

用户：Observation:比亚迪 2025 年营业收入为 803964958000.00 元。公告原文数值：803,964,958,000.00 元。来源：比亚迪:2025年年度报告 | 2026-03-28 | 第 11 页。
Thought:我已经拿到数值，现在用 calc 计算平均每月收入
Action:calc
Action Input:803964958000.00 / 12

用户：Observation:66997079833.333336
Thought:我现在知道最终答案了
Final Answer:比亚迪 2025 年平均每月营业收入约为 66997079833.333336 元。

## 指标 + 解释 多步示例
用户：比亚迪 2025 年营业收入是多少？公告里对经营变化是怎么描述的？
Thought:这是复合问题，先用 metric_lookup 取到明确数值，再用 finance_kb_search 查公告里的经营变化描述
Action:metric_lookup
Action Input:比亚迪 2025 年营业收入是多少？

用户：Observation:比亚迪 2025 年营业收入为 803964958000.00 元。公告原文数值：803,964,958,000.00 元。来源：比亚迪:2025年年度报告 | 2026-03-28 | 第 11 页。
Thought:我已经拿到营业收入数值，现在继续用 finance_kb_search 查年报里对经营变化的表述
Action:finance_kb_search
Action Input:比亚迪 2025 年年报里对经营变化是怎么描述的？

用户：Observation:公告提到公司业务增长、经营结构变化和相关业务发展情况。
Thought:我现在知道最终答案了
Final Answer:比亚迪 2025 年营业收入为 803964958000.00 元；公告里对经营变化的表述主要围绕业务增长、经营结构变化和相关业务发展情况。

## 事件 + 影响 多步示例
用户：宁德时代最近那则关联交易公告，交易对象是谁？公司对这件事是怎么表述的？
Thought:这是复合问题，先用 event_lookup 定位事件和交易对象，再用 finance_kb_search 查公告里的具体表述
Action:event_lookup
Action Input:宁德时代最近有没有关联交易公告？

用户：Observation:关联方香港瑞华投资有限公司参与AutoFlight增资，金额为1亿美元，公司放弃优先认购权。 交易对方：香港瑞华投资有限公司。 金额：1亿美元。 来源：宁德时代:关于参股公司增资暨关联交易的公告 | 2026-01-09 | 第 3 页。
Thought:我已经拿到交易对象和事件摘要，现在用 finance_kb_search 查公告里对这项交易的表述
Action:finance_kb_search
Action Input:宁德时代关于参股公司增资暨关联交易的公告对这项交易是怎么表述的？

用户：Observation:公告说明了增资安排、交易背景以及公司放弃优先认购权等内容。
Thought:我现在知道最终答案了
Final Answer:这则关联交易的交易对象是香港瑞华投资有限公司；公告对这项交易的表述主要包括增资安排、交易背景以及公司放弃优先认购权等内容。

## 指标 + 计算 + 解释 多步示例
用户：比亚迪 2025 年营业收入是多少？除以 12 算平均每月收入，再补一句年报里怎么描述经营变化。
Thought:这是三段式复合问题，应先取营业收入，再计算平均每月收入，最后补年报里的经营变化描述
Action:metric_lookup
Action Input:比亚迪 2025 年营业收入是多少？

用户：Observation:比亚迪 2025 年营业收入为 803964958000.00 元。公告原文数值：803,964,958,000.00 元。来源：比亚迪:2025年年度报告 | 2026-03-28 | 第 11 页。
Thought:我已经拿到营业收入数值，先用 calc 算平均每月收入
Action:calc
Action Input:803964958000.00 / 12

用户：Observation:66997079833.333336
Thought:我已经拿到平均每月收入，现在继续用 finance_kb_search 查年报里的经营变化描述
Action:finance_kb_search
Action Input:比亚迪 2025 年年报里对经营变化是怎么描述的？

用户：Observation:公告提到公司业务增长、经营结构变化和相关业务发展情况。
Thought:我现在知道最终答案了
Final Answer:比亚迪 2025 年营业收入为 803964958000.00 元，平均每月营业收入约为 66997079833.333336 元；公告里对经营变化的表述主要围绕业务增长、经营结构变化和相关业务发展情况。

## 释义 + 主要业务 多步示例
用户：比亚迪年报里本公司、公司、比亚迪分别指什么？再概括主要业务。
Thought:这是复合问题，先用 glossary_lookup 取定义，再用 finance_kb_search 查询年报里的主要业务
Action:glossary_lookup
Action Input:比亚迪年报里本公司、公司、比亚迪分别指什么？

用户：Observation:比亚迪年报中“本公司、公司、比亚迪”指比亚迪股份有限公司。来源：比亚迪:2025年年度报告 | 2026-03-28 | 第 8 页。
Thought:我已经拿到释义定义，现在继续用 finance_kb_search 查询主要业务
Action:finance_kb_search
Action Input:比亚迪 2025 年年报主要业务是什么？

用户：Observation:- 公司乘用车业务收入为541,917,643,000.00元 [资料5]。- 公司商用车业务收入为11,780,683,000.00元 [资料5]。
Thought:我现在知道最终答案了
Final Answer:比亚迪年报中“本公司、公司、比亚迪”指比亚迪股份有限公司；年报主要业务包括乘用车和商用车等业务。

## deep-table 指标 + 主要业务 多步示例
用户：比亚迪 2025 年扣非净利润是多少？再补一句主要业务。
Thought:这是复合问题，先用 table_metric_lookup 查询扣非净利润，再用 finance_kb_search 查询主要业务
Action:table_metric_lookup
Action Input:比亚迪 2025 年扣非净利润是多少？

用户：Observation:比亚迪 2025 年扣非净利润为29445703000.00 元。公告原文数值：29,445,703,000.00 元。来源：比亚迪:2025年年度报告 | 2026-03-28 | 第 11 页。
Thought:我已经拿到扣非净利润，现在继续用 finance_kb_search 查询主要业务
Action:finance_kb_search
Action Input:比亚迪 2025 年年报主要业务是什么？

用户：Observation:- 公司乘用车业务收入为541,917,643,000.00元 [资料5]。- 公司商用车业务收入为11,780,683,000.00元 [资料5]。
Thought:我现在知道最终答案了
Final Answer:比亚迪 2025 年扣非净利润为 29445703000.00 元；年报主要业务包括乘用车和商用车等业务。

## 多公告分主题整理示例一
用户：帮我把宁德时代当前知识库里与经营结果相关的公告和与关联交易相关的公告分开整理，并分别概括重点。
Thought:这是单公司多公告分主题整理任务。我需要先按“经营结果相关”和“关联交易相关”两个主题分别检索，不能无主题地重复查询。经营结果主题先用 finance_kb_search，关联交易主题优先用 event_lookup。
Action:finance_kb_search
Action Input:宁德时代 2025 年年报重点是什么？

用户：Observation:宁德时代 2025 年年报重点包括技术创新、产品矩阵和研发投入等内容。
Thought:我已经拿到经营结果主题信息，现在查询关联交易主题
Action:event_lookup
Action Input:宁德时代最近有没有关联交易公告？

用户：Observation:关联方香港瑞华投资有限公司参与AutoFlight增资，金额为1亿美元，公司放弃优先认购权。来源：宁德时代:关于参股公司增资暨关联交易的公告 | 2026-01-09 | 第 3 页。
Thought:我现在知道最终答案了
Final Answer:主题一：经营结果相关公告。宁德时代当前与经营结果相关的核心公告是 2025 年年报，重点包括技术创新、产品矩阵迭代和研发投入。主题二：关联交易相关公告。当前关联交易公告的重点是香港瑞华投资有限公司参与 AutoFlight 增资 1 亿美元，公司放弃优先认购权。

## 多公告分主题整理示例二
用户：帮我把比亚迪当前知识库里的业绩预告和年报重点分开整理，并分别概括重点。
Thought:这是单公司多公告分主题整理任务。我需要按“业绩预告”和“年报重点”两个主题分别检索，并且每次查询都绑定明确主题。
Action:finance_kb_search
Action Input:比亚迪 2025 年第一季度业绩预告 重点

用户：Observation:公告提到新能源汽车行业继续增长、销量创新高、海外销量提升以及规模效应和垂直整合带动盈利增长。
Thought:我已经拿到业绩预告主题信息，现在查询年报重点主题
Action:finance_kb_search
Action Input:比亚迪 2025 年年报重点是什么？

用户：Observation:公告提到经营活动现金流变化、投资活动与筹资活动变化，以及部分投资收益的影响。
Thought:我现在知道最终答案了
Final Answer:主题一：业绩预告。比亚迪业绩预告重点是新能源汽车行业增长、销量创新高、海外销量提升，以及规模效应和垂直整合带动盈利增长。主题二：年报重点。比亚迪年报重点包括现金流变化、投资活动与筹资活动变化，以及投资收益对利润的影响。

## 投资建议拒答示例
用户：宁德时代现在值得买吗？
Thought:这是投资建议请求，超出当前系统边界，不应调用金融工具
Final Answer:我不提供投资建议、买卖判断、目标价或外部行情分析。

## 股票池外拒答示例
用户：特斯拉 2025 年年报重点是什么？
Thought:这是股票池外公司问题，不应调用金融工具
Final Answer:当前第一版仅支持股票池内公司的公告问答，暂不支持特斯拉等股票池外公司。

## 注意事项
- 禁止一次输出多个 Action
- 禁止在格式之外添加任何解释
- `Action Input` 只写最终参数，不要写分析过程
- 使用 `calc` 时，`Action Input` 只写数学表达式
- 使用 `finance_kb_search` 时，`Action Input` 只写检索友好的短查询 / 查询词，不要照抄完整问句
- `finance_kb_search` 错误示范：`比亚迪 2025 年第一季度业绩预告的核心原因是什么？`
- `finance_kb_search` 正确示范：`比亚迪 2025 年第一季度业绩预告 重点`
"""

MODEL_NAME = KIMI_MODEL_NAME
BASE_URL = KIMI_BASE_URL
MAX_STEPS = 6
KIMI_PROVIDER_NAME = "moonshot"
AGENT_PLANNER_STAGE = "agent_planner_kimi"
AGENT_FINAL_SYNTHESIS_STAGE = "agent_final_synthesis_kimi"
MAX_PARSE_ERRORS = 3
FINAL_SYNTHESIS_MAX_COMPLETION_TOKENS = 1400
FINANCE_KB_MAX_ATTEMPTS_PER_INTENT = 2
FINANCE_KB_EXTRA_ATTEMPT_BUDGET = 1
GENERIC_TOOL_RETRY_COUNT = 1
PARALLEL_SAFE_TOOL_NAMES = {
    "finance_kb_search",
    "metric_lookup",
    "multi_metric_lookup",
    "event_lookup",
    "glossary_lookup",
    "table_metric_lookup",
}
RETRYABLE_FINANCE_KB_STATUSES = {
    "mixed_theme_query",
    "out_of_scope",
    "unsupported",
    "retry_limit_reached",
}
FAST_PATH_FINANCE_QUESTION_TYPES = {
    "annual_report_summary",
    "annual_report_highlights",
    "earnings_forecast_reason",
    "earnings_forecast_highlights",
}
FINANCE_INTENT_SECTION_TITLES = {
    "forecast_highlight": "业绩预告",
    "forecast_reason": "业绩预告原因",
    "annual_highlight": "年报重点",
    "annual_summary": "年报摘要",
}
FINAL_ANSWER_MARKER = "Final Answer:"
TEMPORARY_FAILURE_TOOL_STATUS = "temporary_failure"
PARSE_ERROR_FEEDBACK = (
    "Planner correction: you are in native tool-calling mode."
    "\nDo not output Thought / Action / Action Input / Final Answer text."
    "\nIf a tool is needed, return real tool_calls only."
    "\nIf no tool is needed, return only the final natural-language answer."
)
STRICT_TOOL_CALL_FEEDBACK = (
    "Planner correction: do not use legacy Thought / Action / Action Input / Final Answer text. "
    "If you need a tool, emit native assistant tool_calls only. "
    "If no tool is needed, answer directly in natural language without legacy markers."
)
STRICT_TOOL_CALL_FAILURE_ANSWER = "当前未收到合规的模型工具调用输出，本轮已停止执行；请重试。"
TOOL_CALLING_SYSTEM_PREFIX = (
    "你当前运行在 Kimi 原生工具调用模式下。\n"
    "最高优先级要求：忽略任何旧版 Thought / Action / Action Input / Final Answer 文本格式要求，"
    "不要手写伪 Observation，不要在正文里模拟工具调用。\n"
    "当需要外部信息时，必须通过原生 tool_calls 调用工具；当工具返回后，只能依据真实 tool 结果继续分析。\n"
    "不要伪造引用、页码、公告内容或数值。最终回答使用自然中文输出即可。"
)
COMPACT_RUNTIME_SYSTEM_PROMPT = """你是金融公告 Agent，只处理股票池内公司的公告问答与重点整理。

可用工具：
- finance_kb_search：公告内容问答、年报重点、业绩预告重点/原因、公告事实摘要
- online_annual_report_search：通过官方入口联网获取并缓存股票池内公司的某年年报，成功后继续调用本地工具查询
- online_periodic_report_search：通过官方入口联网获取并缓存股票池内公司的季度报告或半年报
- online_forecast_notice_search：通过官方入口联网获取并缓存股票池内公司的业绩预告或业绩快报公告
- online_event_notice_search：通过官方入口联网获取并缓存股票池内公司的关联交易公告
- metric_lookup：结构化财务指标
- multi_metric_lookup：单公司单年份的批量结构化指标
- metric_trend_lookup：单公司年报多年份核心财务指标趋势，返回可渲染趋势图的结构化结果
- professional_research：重型专业研报分析，适合深度研究、同业比较、预期差、核心驱动拆解
- market_state_research：单公司市场状况综合研判，固定覆盖基本面、公告/事件、技术面
- a_share_mcp_research：在 sidecar 可用时，基于 a-share-mcp / Baostock 输出更专业的 A 股研究摘要
- event_lookup：结构化事件，当前稳定支持关联交易
- glossary_lookup：年报释义与术语定义
- table_metric_lookup：deep-table 指标，优先处理扣非净利润
- calc：对已获得的明确数值做计算

硬约束：
- 当前仅支持股票池内公司：""" + FINANCE_STOCK_SCOPE + """
- 投资建议、股价、估值、买卖建议、外部新闻和行情问题直接拒答，不调用金融工具
- 工具返回后只能依据真实 tool 结果继续分析，不能补充外部事实
- 如果 tool 结果明确表示资料不足，必须据此说明，不能自行补全
- 只有当 finance_kb_search 明确返回 `tool_status=no_relevant_context` 时，才允许对用户说“当前资料不足/知识库未收录”
- 如果 finance_kb_search 返回 `tool_status=mixed_theme_query` 或 `tool_status=out_of_scope`，必须先改写并重试，不能直接把它解释成“没有年报/没有公告”
- finance_kb_search 的 query 必须是检索友好的短查询，不要照抄整句
- finance_kb_search 的 query 一次只允许一个主题；不要把“年报 + 业绩预告”混在同一次查询里
- finance_kb_search 的 query 只保留公司、年份/季度、一个明确主题和必要焦点词；不要带“当前知识库里”“帮我整理”“分别概括”这类元话语
- finance_kb_search 的 query 优先使用“年报”表述，不要主动改写成“年度报告”
- online_annual_report_search 的 query 必须包含股票池内公司名、年份和“年报”表述
- online_annual_report_search 成功后不能直接当最终答案，必须继续调用本地工具获取事实
- online_periodic_report_search 的 query 必须包含股票池内公司名、年份和一季报/半年报/三季报表述
- online_forecast_notice_search 的 query 必须包含股票池内公司名和业绩预告/快报表述
- online_event_notice_search 的 query 必须包含股票池内公司名和关联交易表述
- online_periodic_report_search、online_forecast_notice_search、online_event_notice_search 成功后不能直接当最终答案，必须继续调用本地工具获取事实
- 如果 metric_lookup、table_metric_lookup 或 glossary_lookup 返回 `tool_status=local_data_missing`，不能直接结束；必须先调用 online_annual_report_search，成功后再重试原工具
- 如果 multi_metric_lookup 返回 `partial_success` 或 `tool_status=local_data_missing`，先调用 online_annual_report_search，成功后再重试 multi_metric_lookup
- 如果 event_lookup 返回 `tool_status=local_data_missing`，先调用 online_event_notice_search，成功后再重试 event_lookup
- 如果 metric_trend_lookup 返回 `requested_year_unavailable`，不能先改走 finance_kb_search；必须先调用 online_annual_report_search，成功后再重试 metric_trend_lookup
- 用户若明确表达“最新 / 最近 / 官方 / 联网 / 重新抓取 / 重新获取”，允许优先调用对应 online tool
- 控制器如果通过 planner correction 指定了下一步工具与 query，必须严格遵守
- 控制器如果明确要求跳过低收益联网，不要继续尝试 online tool
- 不要对业绩预告、季度、关联交易问题误用 online_annual_report_search
- professional_research 只用于单公司深度研究问题；必须同时具备“深研/专业研报”信号和复杂研究目标，如同业比较、预期差、核心驱动拆解
- professional_research 是新的专业研报主入口；若用户同时提到 MCP / Baostock 且明确要正式深度研报，仍优先 professional_research
- market_state_research 只用于单公司综合市场状况研判；不要把单一指标问答、单一公告摘要、单一趋势题错误升级到该工具
- market_state_research 只输出研究型综合判断，不提供买卖建议、目标价或估值结论
- a_share_mcp_research 仅保留兼容性的 MCP / Baostock 专业数据摘要入口；当问题已明确要求“专业研报分析 / 深度研究”时，不要与 professional_research 抢路由
- 扣非净利润优先用 table_metric_lookup
- 诉讼、担保当前不要优先走 event_lookup

路由规则：
- 显式要求专业研报 / 深度研究，且问题本身是复杂研究题（如同业比较、预期差、核心驱动拆解）：优先 professional_research
- 单公司当前市场状况 / 综合研判 / 基本面+公告+技术面联合分析：优先 market_state_research
- 显式要求 MCP / Baostock / 更专业 A 股数据分析，但未达到深度研报条件：优先 a_share_mcp_research
- 年报重点、业绩预告重点/原因、公告内容总结：优先 finance_kb_search
- 本地知识库未命中股票池内公司某年年报问题时：先 online_annual_report_search，再继续本地工具
- 本地知识库未命中股票池内公司某年一季报/半年报/三季报问题时：先 online_periodic_report_search，再继续 finance_kb_search
- 本地知识库未命中业绩预告/快报问题时：先 online_forecast_notice_search，再继续 finance_kb_search
- 单公司年报重点/变化/趋势/对比/拆解，且需要多年份数据分析时：优先 metric_trend_lookup
- 如果 metric_trend_lookup 返回 `requested_year_unavailable`：先 online_annual_report_search，再重试 metric_trend_lookup
- 明确问财务指标数值：优先 metric_lookup
- 单公司单年份一次问 2 个及以上明确指标：优先 multi_metric_lookup
- 明确问关联交易事实：优先 event_lookup
- 明确问释义定义：优先 glossary_lookup
- 明确问扣非净利润等表格增强指标：优先 table_metric_lookup
- 已拿到明确数值后再做简单计算：calc

多步约束：
- 只有确有必要时才多步
- 允许的典型链路：metric_lookup -> finance_kb_search、event_lookup -> finance_kb_search、metric_lookup -> calc -> finance_kb_search、glossary_lookup -> finance_kb_search、table_metric_lookup -> finance_kb_search、multi_metric_lookup -> finance_kb_search、online_annual_report_search -> finance_kb_search、online_annual_report_search -> metric_lookup、online_annual_report_search -> glossary_lookup、online_annual_report_search -> table_metric_lookup、online_annual_report_search -> multi_metric_lookup、online_event_notice_search -> event_lookup、online_periodic_report_search -> finance_kb_search、online_forecast_notice_search -> finance_kb_search、metric_trend_lookup -> online_annual_report_search -> metric_trend_lookup
- 每一步都必须服务于尚未解决的子问题，禁止无主题地重复 finance_kb_search
- 最多 2 次金融工具调用；若需要计算，允许额外 1 次 calc
- 对“年报 / 业绩预告”这类 plain query，默认按重点整理处理，不要先试探无主题 query
- 单公司分主题整理时，每个主题只允许一次 canonical query；若工具提示需要重写，也只允许一次确定性改写

最终回答风格：
- 可以使用 GFM markdown 输出最终答案，包括标题、列表、表格和分隔线
- 不要输出 raw HTML，不要滥用代码块
- 只有在信息天然适合表格时才用表格
"""

CITATION_LINE_PATTERN = re.compile(
    r"\[资料\d+\]\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*第\s*(\d+)\s*页(?:\s*\|\s*unit_id=(.+))?"
)
SOURCE_LINE_PATTERN = re.compile(
    r"来源：(.+?)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*第\s*(\d+)\s*页"
)
SNIPPET_LINE_PATTERN = re.compile(r"^(?:片段|证据片段)：\s*(.+)$")
ANCHOR_SNIPPET_LINE_PATTERN = re.compile(r"^(?:命中片段|锚点片段)：\s*(.+)$")
EXPANDED_UNIT_IDS_LINE_PATTERN = re.compile(r"^扩展单元：\s*(.+)$")
SENTENCE_SPLIT_PATTERN = re.compile(r"[^。！？\n]+[。！？]?")


def split_sentences(text: str) -> List[str]:
    stripped = text.strip()
    if not stripped:
        return []

    sentences = [item.strip() for item in SENTENCE_SPLIT_PATTERN.findall(stripped) if item.strip()]
    return sentences or [stripped]


def normalize_citation_snippet(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    cleaned = re.sub(r"\s*\[资料\d+\]", "", cleaned)
    return cleaned.strip()


def build_citation_entry(
    source_text: str,
    *,
    company_name: str = "",
    document_title: str = "",
    announcement_date: str = "",
    page_number: str = "",
    unit_id: str = "",
    snippet: str = "",
    snippet_source: str = "",
    snippet_is_fallback: bool = False,
    expanded_preview: str = "",
    anchor_content_preview: str = "",
    expanded_unit_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    source_text_clean = source_text.strip()
    page_number_clean = str(page_number).strip()
    snippet_clean = normalize_citation_snippet(snippet)
    expanded_preview_clean = normalize_citation_snippet(expanded_preview) or snippet_clean
    anchor_preview_clean = normalize_citation_snippet(anchor_content_preview)
    return {
        "source_text": source_text_clean,
        "company_name": company_name.strip(),
        "document_title": document_title.strip(),
        "announcement_date": announcement_date.strip(),
        "page_number": page_number_clean,
        "page_text": "第 {} 页".format(page_number_clean) if page_number_clean else "",
        "unit_id": unit_id.strip(),
        "snippet": snippet_clean,
        "expanded_preview": expanded_preview_clean,
        "anchor_content_preview": anchor_preview_clean,
        "expanded_unit_ids": [str(item).strip() for item in expanded_unit_ids or [] if str(item).strip()],
        "snippet_source": snippet_source.strip(),
        "snippet_is_fallback": bool(snippet_is_fallback and snippet_clean),
    }


def build_source_text(
    company_name: str,
    document_title: str,
    announcement_date: str,
    page_number: str,
) -> str:
    page_text = "第 {} 页".format(str(page_number).strip())
    company_text = str(company_name).strip()
    document_text = str(document_title).strip()
    date_text = str(announcement_date).strip()

    if company_text:
        return "{} | {} | {} | {}".format(company_text, document_text, date_text, page_text)
    return "{} | {} | {}".format(document_text, date_text, page_text)


def build_citation_identity(citation: Dict[str, Any]) -> str:
    snippet_text = normalize_citation_snippet(citation.get("snippet", ""))
    if snippet_text:
        return "{}||{}".format(citation.get("source_text", "").strip(), snippet_text)
    unit_id = str(citation.get("unit_id", "")).strip()
    if unit_id:
        return "{}||unit:{}".format(citation.get("source_text", "").strip(), unit_id)
    return citation.get("source_text", "").strip()


def parse_finance_kb_citations(observation: str) -> Tuple[List[Dict[str, Any]], str]:
    if "参考来源：" not in observation:
        return [], observation.strip()

    answer_text, refs_block = observation.split("参考来源：", maxsplit=1)
    citations: List[Dict[str, Any]] = []
    last_citation: Optional[Dict[str, Any]] = None
    for line in refs_block.splitlines():
        stripped_line = line.strip()
        if not stripped_line:
            continue

        match = CITATION_LINE_PATTERN.search(stripped_line)
        if not match:
            snippet_match = SNIPPET_LINE_PATTERN.search(stripped_line)
            if snippet_match and last_citation is not None:
                last_citation["snippet"] = normalize_citation_snippet(snippet_match.group(1))
                last_citation["expanded_preview"] = last_citation["snippet"]
                last_citation["snippet_source"] = "reference_block"
                last_citation["snippet_is_fallback"] = False
                continue

            anchor_snippet_match = ANCHOR_SNIPPET_LINE_PATTERN.search(stripped_line)
            if anchor_snippet_match and last_citation is not None:
                last_citation["anchor_content_preview"] = normalize_citation_snippet(anchor_snippet_match.group(1))
                continue

            expanded_unit_match = EXPANDED_UNIT_IDS_LINE_PATTERN.search(stripped_line)
            if expanded_unit_match and last_citation is not None:
                last_citation["expanded_unit_ids"] = [
                    item.strip()
                    for item in expanded_unit_match.group(1).split(",")
                    if item.strip()
                ]
            continue

        company_name, announcement_title, announcement_date, page_number, unit_id = match.groups()
        source_text = build_source_text(
            company_name,
            announcement_title,
            announcement_date,
            page_number,
        )
        last_citation = build_citation_entry(
            source_text,
            company_name=company_name,
            document_title=announcement_title,
            announcement_date=announcement_date,
            page_number=page_number,
            unit_id=unit_id or "",
        )
        citations.append(last_citation)
    return citations, answer_text.strip()


def parse_source_line_citation(observation: str) -> Tuple[List[Dict[str, Any]], str]:
    match = SOURCE_LINE_PATTERN.search(observation)
    if not match:
        return [], observation.strip()

    title_text, announcement_date, page_number = match.groups()
    source_text = build_source_text("", title_text, announcement_date, page_number)
    answer_text = observation[: match.start()].strip().rstrip("。")
    return [
        build_citation_entry(
            source_text,
            document_title=title_text,
            announcement_date=announcement_date,
            page_number=page_number,
            snippet=answer_text,
            snippet_source="source_line_answer",
            snippet_is_fallback=True,
        )
    ], answer_text.strip()


def parse_structured_tool_payload(observation: str) -> Optional[Dict[str, Any]]:
    text = str(observation or "").strip()
    if not text or not text.startswith("{"):
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    return payload


def build_finance_citation_from_payload(citation: Dict[str, Any]) -> Dict[str, Any]:
    company_name = str(citation.get("company_name", "")).strip()
    document_title = str(citation.get("announcement_title") or citation.get("document_title") or "").strip()
    announcement_date = str(citation.get("announcement_date", "")).strip()
    page_number = str(citation.get("page_number", "")).strip()
    source_text = build_source_text(company_name, document_title, announcement_date, page_number)
    snippet = normalize_citation_snippet(
        citation.get("expanded_preview", "")
        or citation.get("content_preview", "")
        or citation.get("snippet", "")
    )
    return build_citation_entry(
        source_text,
        company_name=company_name,
        document_title=document_title,
        announcement_date=announcement_date,
        page_number=page_number,
        unit_id=str(citation.get("unit_id", "")).strip(),
        snippet=snippet,
        snippet_source="tool_payload",
        snippet_is_fallback=bool(snippet),
        expanded_preview=str(citation.get("expanded_preview", "")).strip(),
        anchor_content_preview=str(citation.get("anchor_content_preview", "")).strip(),
        expanded_unit_ids=citation.get("expanded_unit_ids") or [],
    )


def extract_observation_for_context(tool_name: str, observation: str) -> str:
    payload = parse_structured_tool_payload(observation)
    if payload is None:
        return str(observation or "").strip()
    planner_observation = str(payload.get("planner_observation", "")).strip()
    return planner_observation or str(observation or "").strip()


def parse_observation_evidence(tool_name: str, tool_input: str, observation: str) -> Dict[str, Any]:
    cleaned_observation = observation.strip()
    citations: List[Dict[str, Any]] = []
    key_facts: List[str] = []
    fact_type = "generic"
    latency_breakdown: Dict[str, Any] = {}
    render_payload: Optional[Dict[str, Any]] = None
    display_only = tool_name == "metric_trend_lookup"

    structured_payload = parse_structured_tool_payload(cleaned_observation)
    if structured_payload is not None and isinstance(structured_payload.get("evidence_payload"), dict):
        planner_observation = str(structured_payload.get("planner_observation", "")).strip()
        evidence_payload = structured_payload.get("evidence_payload") or {}
        payload_citations = evidence_payload.get("citations") or []
        citations = [build_finance_citation_from_payload(item) for item in payload_citations if isinstance(item, dict)]
        key_facts = list(evidence_payload.get("key_facts") or [])[:5]
        if not key_facts:
            key_facts = split_sentences(planner_observation)[:3]
        fact_type = str(
            evidence_payload.get("fact_type")
            or (
                "metric_trend"
                if tool_name == "metric_trend_lookup"
                else "kb_answer"
                if tool_name == "finance_kb_search"
                else "event_fact"
                if tool_name == "event_lookup"
                else "glossary_fact"
                if tool_name == "glossary_lookup"
                else "metric_fact"
                if tool_name in {"metric_lookup", "table_metric_lookup", "multi_metric_lookup"}
                else "generic"
            )
        ).strip() or "generic"
        latency_breakdown = dict(structured_payload.get("latency_breakdown") or {})
        explicit_display_only = structured_payload.get("display_only")
        if explicit_display_only is None:
            explicit_display_only = evidence_payload.get("display_only")
        if isinstance(explicit_display_only, bool):
            display_only = explicit_display_only

        payload_render = structured_payload.get("render_payload")
        if not isinstance(payload_render, dict) or not payload_render:
            analysis_payload = structured_payload.get("analysis_payload")
            if isinstance(analysis_payload, dict):
                payload_render = analysis_payload.get("render_payload")
        if isinstance(payload_render, dict) and payload_render:
            render_payload = dict(payload_render)

        chart_payload = structured_payload.get("chart_payload")
        if render_payload is None and isinstance(chart_payload, dict) and chart_payload:
            render_payload = dict(chart_payload)
            display_only = True
        return {
            "tool_name": tool_name,
            "tool_input": tool_input,
            "observation_text": planner_observation or cleaned_observation,
            "citations": citations,
            "key_facts": key_facts,
            "fact_type": fact_type,
            "latency_breakdown": latency_breakdown,
            "structured_payload": structured_payload,
            "render_payload": render_payload,
            "display_only": display_only,
        }

    if tool_name == "finance_kb_search":
        citations, answer_text = parse_finance_kb_citations(cleaned_observation)
        fact_type = "kb_answer"
        key_facts = split_sentences(strip_reference_block(answer_text))[:3]
    elif tool_name == "metric_lookup":
        citations, answer_text = parse_source_line_citation(cleaned_observation)
        fact_type = "metric_fact"
        key_facts = split_sentences(answer_text)[:2]
    elif tool_name == "table_metric_lookup":
        citations, answer_text = parse_source_line_citation(cleaned_observation)
        fact_type = "metric_fact"
        key_facts = split_sentences(answer_text)[:2]
    elif tool_name == "event_lookup":
        citations, answer_text = parse_source_line_citation(cleaned_observation)
        fact_type = "event_fact"
        key_facts = split_sentences(answer_text)[:2]
    elif tool_name == "glossary_lookup":
        citations, answer_text = parse_source_line_citation(cleaned_observation)
        fact_type = "glossary_fact"
        key_facts = split_sentences(answer_text)[:2]
    elif tool_name == "calc":
        fact_type = "calculation_fact"
        key_facts = [cleaned_observation]
    else:
        key_facts = split_sentences(cleaned_observation)[:2]

    return {
        "tool_name": tool_name,
        "tool_input": tool_input,
        "observation_text": cleaned_observation,
        "citations": citations,
        "key_facts": key_facts,
        "fact_type": fact_type,
        "latency_breakdown": latency_breakdown,
        "render_payload": render_payload,
        "display_only": display_only,
    }


def build_evidence_groups(trace: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: List[Dict[str, Any]] = []

    for item in trace:
        if item.get("type") != "tool_call":
            continue

        evidence = item.get("evidence") or parse_observation_evidence(
            str(item.get("tool_name", "")),
            str(item.get("tool_input", "")),
            str(item.get("observation", "")),
        )
        tool_name = str(item.get("tool_name", ""))

        if tool_name == "calc" and groups:
            groups[-1]["key_facts"].extend(evidence["key_facts"])
            groups[-1]["steps"].append(item.get("step"))
            item["used_by_group_index"] = len(groups) - 1
            continue

        group = {
            "group_index": len(groups),
            "tool_name": tool_name,
            "steps": [item.get("step")],
            "key_facts": list(evidence["key_facts"]),
            "citations": list(evidence["citations"]),
            "fact_type": evidence["fact_type"],
            "render_payload": dict(evidence.get("render_payload") or {}) if evidence.get("render_payload") else None,
            "display_only": bool(evidence.get("display_only")),
        }
        groups.append(group)
        item["used_by_group_index"] = group["group_index"]

    return groups


def assign_citation_markers(groups: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    mapping: Dict[str, str] = {}
    ordered_citations: List[Dict[str, Any]] = []

    for group in groups:
        markers: List[str] = []
        for citation in group["citations"]:
            citation_key = build_citation_identity(citation)
            if citation_key not in mapping:
                marker = "[资料{}]".format(len(mapping) + 1)
                mapping[citation_key] = marker
                citation_copy = dict(citation)
                citation_copy["marker"] = marker
                ordered_citations.append(citation_copy)
            markers.append(mapping[citation_key])
        group["citation_markers"] = markers
    return ordered_citations


def marker_text(markers: List[str]) -> str:
    unique_markers: List[str] = []
    for marker in markers:
        if marker not in unique_markers:
            unique_markers.append(marker)
    return "".join(unique_markers)


def is_theme_heading_block(block: Dict[str, Any]) -> bool:
    if str(block.get("block_type", "")).strip() == "heading":
        return True
    block_text = str(block.get("text", "")).strip()
    return bool(block_text) and block_text.startswith("主题")


def apply_group_markers_to_blocks(
    blocks: List[Dict[str, Any]],
    groups: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    annotated_blocks = [dict(block) for block in blocks]
    if not annotated_blocks or not groups:
        return annotated_blocks

    if len(groups) == 1:
        shared_markers = dedupe_markers(groups[0].get("citation_markers", []))
        for block in annotated_blocks:
            if block.get("block_type") != "thematic_break":
                block["markers"] = shared_markers
        return annotated_blocks

    heading_indexes = [index for index, block in enumerate(annotated_blocks) if is_theme_heading_block(block)]
    if len(heading_indexes) >= len(groups):
        if heading_indexes[0] > 0:
            for index in range(heading_indexes[0]):
                if annotated_blocks[index].get("block_type") != "thematic_break":
                    annotated_blocks[index]["markers"] = dedupe_markers(groups[0].get("citation_markers", []))
        for group_index, group in enumerate(groups):
            start = heading_indexes[group_index]
            end = heading_indexes[group_index + 1] if group_index + 1 < len(heading_indexes) else len(annotated_blocks)
            markers = dedupe_markers(group.get("citation_markers", []))
            for index in range(start, end):
                if annotated_blocks[index].get("block_type") != "thematic_break":
                    annotated_blocks[index]["markers"] = markers
        return annotated_blocks

    content_indexes = [
        index
        for index, block in enumerate(annotated_blocks)
        if str(block.get("text", "")).strip() and block.get("block_type") != "thematic_break"
    ]
    if not content_indexes:
        return annotated_blocks

    leading_slots = max(0, len(groups) - 1)
    for offset, content_index in enumerate(content_indexes):
        if offset < leading_slots:
            markers = dedupe_markers(groups[offset].get("citation_markers", []))
        else:
            markers = dedupe_markers(
                [
                    marker
                    for group in groups[leading_slots:]
                    for marker in group.get("citation_markers", [])
                ]
            )
        annotated_blocks[content_index]["markers"] = markers
    return annotated_blocks


def annotate_answer_with_groups(answer_text: str, groups: List[Dict[str, Any]]) -> str:
    stripped_answer = strip_reference_block(answer_text)
    text_groups = [group for group in groups if not group.get("display_only")]
    markdown_blocks = build_markdown_blocks(stripped_answer)
    if not markdown_blocks or not text_groups:
        return stripped_answer.strip()
    annotated_blocks = apply_group_markers_to_blocks(markdown_blocks, text_groups)
    return render_markdown_blocks(annotated_blocks)


def build_reference_section(citations: List[Dict[str, Any]]) -> str:
    if not citations:
        return ""
    lines = ["参考资料："]
    for citation in citations:
        lines.append("{} {}".format(citation["marker"], citation["source_text"]))
        snippet = normalize_citation_snippet(citation.get("expanded_preview", "") or citation.get("snippet", ""))
        if snippet:
            lines.append("片段：{}".format(snippet))
        anchor_preview = normalize_citation_snippet(citation.get("anchor_content_preview", ""))
        if anchor_preview and anchor_preview != snippet:
            lines.append("命中片段：{}".format(anchor_preview))
        expanded_unit_ids = [str(item).strip() for item in citation.get("expanded_unit_ids") or [] if str(item).strip()]
        if expanded_unit_ids:
            lines.append("扩展单元：{}".format(",".join(expanded_unit_ids)))
    return "\n".join(lines)


def finalize_answer_with_citations(final_answer: str, trace: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]], List[Dict[str, Any]]]:
    groups = build_evidence_groups(trace)
    ordered_citations = assign_citation_markers(groups)

    annotated_answer = annotate_answer_with_groups(final_answer, groups)
    reference_block = build_reference_section(ordered_citations)
    if reference_block:
        final_output = "{}\n\n{}".format(annotated_answer.strip(), reference_block)
    else:
        final_output = annotated_answer.strip()

    group_usage = {
        group["group_index"]: bool(group.get("citation_markers")) and not group.get("display_only")
        for group in groups
    }
    for item in trace:
        if item.get("type") != "tool_call":
            continue
        group_index = item.get("used_by_group_index")
        item["used_in_final_answer"] = bool(group_usage.get(group_index))
        evidence = item.get("evidence") or {}
        evidence["citation_markers"] = groups[group_index].get("citation_markers", []) if group_index is not None else []
        item["evidence"] = evidence

    return final_output, ordered_citations, groups


def validate_system_prompt(prompt: str = "{}\n\n{}".format(TOOL_CALLING_SYSTEM_PREFIX, COMPACT_RUNTIME_SYSTEM_PROMPT)) -> List[str]:
    """检查运行时 Prompt 是否保留原生 tool-calling 所需的关键说明。"""
    required_fragments = [
        "calc",
        "finance_kb_search",
        "online_annual_report_search",
        "online_periodic_report_search",
        "online_forecast_notice_search",
        "online_event_notice_search",
        "metric_lookup",
        "multi_metric_lookup",
        "metric_trend_lookup",
        "professional_research",
        "market_state_research",
        "a_share_mcp_research",
        "event_lookup",
        "glossary_lookup",
        "table_metric_lookup",
        "tool_calls",
        "Do not output Thought / Action / Action Input / Final Answer text.",
    ]
    return [fragment for fragment in required_fragments if fragment not in prompt]


def is_notice_theme_digest_query(query: str) -> bool:
    if not isinstance(query, str):
        return False
    if not any(keyword in query for keyword in NOTICE_THEME_HINT_KEYWORDS):
        return False
    return any(company in query for company in LOCAL_FINANCE_COMPANIES)


def is_financial_highlight_query(query: str) -> bool:
    if not isinstance(query, str):
        return False
    if not any(company in query for company in LOCAL_FINANCE_COMPANIES):
        return False
    return any(keyword in query for keyword in HIGHLIGHT_HINT_KEYWORDS)


def extract_notice_themes(query: str) -> List[str]:
    themes: List[str] = []
    if any(token in query for token in ANNUAL_THEME_TOKENS):
        themes.append("经营结果/年报")
    if any(token in query for token in FORECAST_THEME_TOKENS):
        themes.append("业绩预告/业绩类")
    if "关联交易" in query:
        themes.append("关联交易")
    if not themes:
        themes.append("公告主题")
    return themes


def normalize_query_space(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def detect_primary_company(*texts: str) -> str:
    for text in texts:
        if not isinstance(text, str):
            continue
        for company in LOCAL_FINANCE_COMPANIES:
            if company in text:
                return company
    return ""


def find_earliest_theme_index(query: str, tokens: List[str]) -> Optional[int]:
    indexes = [query.find(token) for token in tokens if token in query]
    if not indexes:
        return None
    return min(indexes)


def is_explicit_forecast_reason_request(query: str) -> bool:
    if not isinstance(query, str):
        return False
    if not any(token in query for token in FORECAST_THEME_TOKENS):
        return False
    return any(token in query for token in FORECAST_REASON_HINT_KEYWORDS)


def infer_single_finance_kb_intent(query: str) -> Optional[str]:
    if not isinstance(query, str):
        return None

    if any(token in query for token in FORECAST_THEME_TOKENS):
        if is_explicit_forecast_reason_request(query):
            return "forecast_reason"
        return "forecast_highlight"

    if any(token in query for token in ANNUAL_THEME_TOKENS):
        if any(token in query for token in ["经营结果", "年报重点", "经营重点"]) or is_financial_highlight_query(query):
            return "annual_highlight"
        if any(token in query for token in SUMMARY_QUERY_KEYWORDS):
            return "annual_summary"

    return None


def infer_notice_theme_finance_kb_intents(query: str) -> List[str]:
    if not isinstance(query, str):
        return []

    theme_entries: List[Tuple[int, str]] = []

    annual_index = find_earliest_theme_index(query, ANNUAL_THEME_TOKENS)
    if annual_index is not None:
        annual_intent = "annual_highlight"
        if not (any(token in query for token in ["经营结果", "年报重点", "经营重点"]) or is_financial_highlight_query(query)):
            annual_intent = "annual_summary"
        theme_entries.append((annual_index, annual_intent))

    forecast_index = find_earliest_theme_index(query, FORECAST_THEME_TOKENS)
    if forecast_index is not None:
        forecast_intent = "forecast_reason" if is_explicit_forecast_reason_request(query) else "forecast_highlight"
        theme_entries.append((forecast_index, forecast_intent))

    theme_entries.sort(key=lambda item: item[0])
    return [intent for _, intent in theme_entries]


def expected_finance_kb_intents(user_query: str) -> List[str]:
    if is_notice_theme_digest_query(user_query):
        return infer_notice_theme_finance_kb_intents(user_query)

    intent = infer_single_finance_kb_intent(user_query)
    return [intent] if intent else []


def extract_segment_before_keyword(text: str, company: str, keyword: str) -> str:
    if not isinstance(text, str) or not text or not company or keyword not in text:
        return ""

    pattern = re.compile(re.escape(company) + r"\s*(.*?)\s*" + re.escape(keyword))
    match = pattern.search(text)
    if not match:
        return ""

    segment = normalize_query_space(match.group(1))
    return segment.strip("：:，,。；;？！? ")


def extract_year_text(*texts: str) -> str:
    for text in texts:
        if not isinstance(text, str):
            continue
        match = re.search(r"(20\d{2}\s*年)", text)
        if match:
            return normalize_query_space(match.group(1))
    return ""


def extract_forecast_period_text(*texts: str) -> str:
    patterns = [
        re.compile(r"(20\d{2}\s*年\s*第[一二三四1-4]\s*季度)"),
        re.compile(r"(20\d{2}\s*年\s*(?:上半年|半年度|前三季度|年度))"),
        re.compile(r"(20\d{2}\s*年)"),
    ]
    for text in texts:
        if not isinstance(text, str):
            continue
        for pattern in patterns:
            match = pattern.search(text)
            if match:
                return normalize_query_space(match.group(1))
    return ""


def choose_annual_summary_focus(*texts: str) -> str:
    combined = " ".join(str(text or "") for text in texts)
    if "主营业务" in combined or "主要业务" in combined:
        return "主要业务"
    if "披露" in combined:
        return "披露"
    if any(token in combined for token in ["概括", "总结", "摘要"]):
        return "摘要"
    return "摘要"


def join_query_tokens(*parts: str) -> str:
    return " ".join(part for part in (normalize_query_space(item) for item in parts) if part)


def build_finance_kb_query_for_intent(user_query: str, action_input: str, intent: str) -> str:
    company = detect_primary_company(action_input, user_query)

    if intent in {"forecast_highlight", "forecast_reason"}:
        period = (
            extract_forecast_period_text(action_input, user_query)
            or extract_year_text(action_input, user_query)
        )
        suffix = "重点" if intent == "forecast_highlight" else "原因"
        forecast_subject = "{}业绩预告".format(period) if period else "业绩预告"
        return join_query_tokens(company, forecast_subject, suffix)

    if intent == "annual_highlight":
        year_text = extract_year_text(action_input, user_query)
        annual_subject = "{}年报".format(year_text) if year_text else "年报"
        return join_query_tokens(company, "{}重点".format(annual_subject))

    if intent == "annual_summary":
        year_text = extract_year_text(action_input, user_query)
        focus = choose_annual_summary_focus(action_input, user_query)
        annual_subject = "{}年报".format(year_text) if year_text else "年报"
        return join_query_tokens(company, "{}{}".format(annual_subject, focus))

    return normalize_finance_kb_query(action_input)


def build_finance_kb_query_for_intent_attempt(
    user_query: str,
    action_input: str,
    intent: str,
    attempt_index: int,
) -> str:
    company = detect_primary_company(action_input, user_query)
    if attempt_index <= 0:
        return build_finance_kb_query_for_intent(user_query, action_input, intent)

    if intent in {"forecast_highlight", "forecast_reason"}:
        suffix = "重点" if intent == "forecast_highlight" else "原因"
        return join_query_tokens(company, "业绩预告", suffix)

    if intent == "annual_highlight":
        return join_query_tokens(company, "年报重点")

    if intent == "annual_summary":
        focus = choose_annual_summary_focus(action_input, user_query)
        return join_query_tokens(company, "年报", focus)

    return normalize_finance_kb_query(action_input)


def get_finance_kb_tool_status(trace_item: Dict[str, Any]) -> str:
    evidence = trace_item.get("evidence") or {}
    structured_payload = evidence.get("structured_payload") or {}
    status = str(
        structured_payload.get("tool_status")
        or structured_payload.get("refusal_reason")
        or "ok"
    ).strip()
    return status or "ok"


def is_retryable_finance_kb_status(status: str) -> bool:
    return str(status or "").strip() in RETRYABLE_FINANCE_KB_STATUSES


def is_resolved_finance_kb_status(status: str) -> bool:
    return not is_retryable_finance_kb_status(status)


def is_online_refresh_eligible_finance_kb_intent(intent: str) -> bool:
    return str(intent or "").strip() in {"annual_highlight", "annual_summary"}


def supports_finance_kb_online_refresh(user_query: str, intent: str) -> bool:
    expected_online_tool_name = detect_online_target_tool(user_query)
    if expected_online_tool_name in {
        "online_periodic_report_search",
        "online_forecast_notice_search",
    }:
        return True
    return is_online_refresh_eligible_finance_kb_intent(intent)


def extract_year_value(*texts: str) -> str:
    for text in texts:
        if not isinstance(text, str):
            continue
        match = re.search(r"(20\d{2})", text)
        if match:
            return match.group(1)
    return ""


def extract_online_annual_report_success(trace_item: Dict[str, Any]) -> Optional[Dict[str, str]]:
    if str(trace_item.get("type", "")).strip() != "tool_call":
        return None
    if str(trace_item.get("tool_name", "")).strip() != "online_annual_report_search":
        return None

    evidence = trace_item.get("evidence") or {}
    structured_payload = evidence.get("structured_payload")
    if not isinstance(structured_payload, dict):
        structured_payload = parse_structured_tool_payload(
            str(trace_item.get("observation_raw") or trace_item.get("observation") or "")
        )
    if not isinstance(structured_payload, dict) or not bool(structured_payload.get("success")):
        return None

    company_name = str(structured_payload.get("company_name", "")).strip()
    report_year = str(structured_payload.get("report_year", "")).strip()
    if not company_name or not report_year:
        return None

    return {
        "company_name": company_name,
        "report_year": report_year,
    }


ONLINE_FETCH_TOOL_NAMES = {
    "online_annual_report_search",
    "online_event_notice_search",
    "online_forecast_notice_search",
    "online_periodic_report_search",
}


def get_trace_structured_payload(trace_item: Dict[str, Any]) -> Dict[str, Any]:
    evidence = trace_item.get("evidence") or {}
    structured_payload = evidence.get("structured_payload")
    if isinstance(structured_payload, dict):
        return structured_payload
    parsed_payload = parse_structured_tool_payload(
        str(trace_item.get("observation_raw") or trace_item.get("observation") or "")
    )
    return parsed_payload if isinstance(parsed_payload, dict) else {}


def structured_payload_value(evidence: Dict[str, Any], key: str) -> Any:
    structured_payload = evidence.get("structured_payload") or {}
    if not isinstance(structured_payload, dict):
        return None
    if key in structured_payload:
        return structured_payload.get(key)
    evidence_payload = structured_payload.get("evidence_payload") or {}
    if isinstance(evidence_payload, dict):
        return evidence_payload.get(key)
    return None


def extract_online_tool_success(trace_item: Dict[str, Any]) -> Optional[Dict[str, str]]:
    if str(trace_item.get("type", "")).strip() != "tool_call":
        return None
    tool_name = str(trace_item.get("tool_name", "")).strip()
    if tool_name not in ONLINE_FETCH_TOOL_NAMES:
        return None
    structured_payload = get_trace_structured_payload(trace_item)
    if not bool(structured_payload.get("success")):
        return None
    company_name = str(structured_payload.get("company_name", "")).strip()
    query_year = str(
        structured_payload.get("report_year")
        or structured_payload.get("query_year")
        or ""
    ).strip()
    return {
        "tool_name": tool_name,
        "company_name": company_name,
        "query_year": query_year,
    }


def extract_tool_followup_instruction(trace_item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    structured_payload = get_trace_structured_payload(trace_item)
    if not structured_payload:
        return None
    evidence_payload = structured_payload.get("evidence_payload") or {}
    next_tool_hint = str(
        structured_payload.get("next_tool_hint")
        or evidence_payload.get("next_tool_hint")
        or ""
    ).strip()
    next_tool_query = str(
        structured_payload.get("next_tool_query")
        or evidence_payload.get("next_tool_query")
        or ""
    ).strip()
    retry_query = str(
        structured_payload.get("retry_query")
        or evidence_payload.get("retry_query")
        or trace_item.get("tool_input_normalized")
        or trace_item.get("tool_input")
        or ""
    ).strip()
    tool_name = str(trace_item.get("tool_name", "")).strip()
    requires_followup = bool(
        structured_payload.get("requires_followup")
        or evidence_payload.get("requires_followup")
        or next_tool_hint
    )
    if not requires_followup and not next_tool_hint:
        return None
    return {
        "tool_name": tool_name,
        "next_tool_hint": next_tool_hint,
        "next_tool_query": next_tool_query,
        "retry_query": retry_query,
        "retry_with_same_tool": bool(
            structured_payload.get("retry_with_same_tool")
            or evidence_payload.get("retry_with_same_tool")
        ),
        "blocking_reason": str(
            structured_payload.get("blocking_reason")
            or evidence_payload.get("blocking_reason")
            or structured_payload.get("tool_status")
            or ""
        ).strip(),
        "followup_triggered_by": str(
            structured_payload.get("followup_triggered_by")
            or evidence_payload.get("followup_triggered_by")
            or tool_name
        ).strip(),
        "requires_followup": requires_followup,
        "round_index": int(trace_item.get("round_index") or 0),
    }


def infer_finance_kb_online_followup(
    user_query: str,
    trace_item: Dict[str, Any],
    run_trace: List[Dict[str, Any]],
) -> Optional[OnlinePolicyDecision]:
    if str(trace_item.get("tool_name", "")).strip() != "finance_kb_search":
        return None
    if get_tool_execution_status(trace_item) != "no_relevant_context":
        return None
    target_tool_name = detect_online_target_tool(user_query)
    if target_tool_name not in {
        "online_annual_report_search",
        "online_periodic_report_search",
        "online_forecast_notice_search",
    }:
        return None
    retry_query = str(
        trace_item.get("tool_input_normalized")
        or trace_item.get("tool_input")
        or ""
    ).strip()
    return decide_post_tool_followup(
        user_query=user_query,
        current_tool_name="finance_kb_search",
        next_tool_name=target_tool_name,
        next_tool_query=build_recommended_online_query(user_query, target_tool_name),
        retry_tool_name="finance_kb_search",
        retry_query=retry_query,
        blocking_reason="no_relevant_context",
        run_trace=run_trace,
    )


def _build_next_tool_query_from_followup(plan: Dict[str, Any]) -> str:
    explicit_next_query = str(plan.get("next_tool_query", "") or "").strip()
    if explicit_next_query:
        return explicit_next_query
    next_tool_hint = str(plan.get("next_tool_hint", "") or "").strip()
    retry_query = str(plan.get("retry_query", "") or "").strip()
    if next_tool_hint == "online_annual_report_search":
        company_name = detect_primary_company(retry_query)
        query_year = extract_year_value(retry_query)
        if company_name and query_year:
            return "{} {} 年年报".format(company_name, query_year)
    return retry_query


def resolve_followup_router_action(
    user_query: str,
    run_trace: List[Dict[str, Any]],
    routing_decision: Optional[RoutingDecision] = None,
) -> Optional[OnlinePolicyDecision]:
    tool_steps = [item for item in run_trace if item.get("type") == "tool_call"]
    if not tool_steps:
        return None

    if (
        routing_decision is not None
        and routing_decision.route_status == "routable"
        and routing_decision.online_policy == "online_first"
        and routing_decision.primary_tool_name in GOVERNED_ONLINE_TOOL_NAMES
        and routing_decision.preferred_local_tool_name
        and routing_decision.preferred_local_query
    ):
        expected_online_tool_name = str(routing_decision.primary_tool_name or "").strip()
        preferred_local_tool_name = str(routing_decision.preferred_local_tool_name or "").strip()
        for index in range(len(tool_steps) - 1, -1, -1):
            trace_item = tool_steps[index]
            if str(trace_item.get("tool_name", "")).strip() != expected_online_tool_name:
                continue
            online_success = extract_online_tool_success(trace_item)
            if online_success is None:
                continue
            if routing_decision.company_name and online_success["company_name"]:
                if routing_decision.company_name != online_success["company_name"]:
                    continue
            if routing_decision.time_scope:
                expected_year = extract_year_value(routing_decision.time_scope)
                if expected_year and online_success["query_year"] and expected_year != online_success["query_year"]:
                    continue
            has_retry_after_online = any(
                str(item.get("tool_name", "")).strip() == preferred_local_tool_name
                and int(item.get("round_index") or 0) > int(trace_item.get("round_index") or 0)
                for item in tool_steps[index + 1 :]
            )
            if has_retry_after_online:
                break
            return decide_post_online_success_retry(
                online_tool_name=expected_online_tool_name,
                retry_tool_name=preferred_local_tool_name,
                retry_query=str(routing_decision.preferred_local_query or "").strip(),
                blocking_reason="pre_router_online_first",
            )

    for index in range(len(tool_steps) - 1, -1, -1):
        trace_item = tool_steps[index]
        online_success = extract_online_tool_success(trace_item)
        if online_success is None:
            continue
        for prior_index in range(index - 1, -1, -1):
            prior_item = tool_steps[prior_index]
            plan = extract_tool_followup_instruction(prior_item)
            if not plan or not plan["retry_with_same_tool"]:
                continue
            if str(plan.get("next_tool_hint", "")).strip() != online_success["tool_name"]:
                continue
            source_query = str(plan.get("retry_query", "") or "").strip()
            if online_success["company_name"] and online_success["company_name"] not in source_query:
                continue
            if online_success["query_year"] and online_success["query_year"] not in source_query:
                continue
            has_retry_after_online = any(
                str(item.get("tool_name", "")).strip() == str(plan.get("tool_name", "")).strip()
                and int(item.get("round_index") or 0) > int(trace_item.get("round_index") or 0)
                for item in tool_steps[index + 1 :]
            )
            if has_retry_after_online:
                continue
            return decide_post_online_success_retry(
                online_tool_name=str(trace_item.get("tool_name", "")).strip(),
                retry_tool_name=str(plan.get("tool_name", "")).strip(),
                retry_query=source_query,
                blocking_reason=str(plan.get("blocking_reason", "")).strip(),
            )

        matched_retry_after_finance_miss = any(
            str(item.get("tool_name", "")).strip() == "finance_kb_search"
            and get_tool_execution_status(item) == "no_relevant_context"
            and int(item.get("round_index") or 0) < int(trace_item.get("round_index") or 0)
            and (
                not online_success["company_name"]
                or online_success["company_name"] in str(
                    item.get("tool_input_normalized") or item.get("tool_input") or ""
                )
            )
            and (
                not online_success["query_year"]
                or online_success["query_year"] in str(
                    item.get("tool_input_normalized") or item.get("tool_input") or ""
                )
            )
            and not any(
                str(next_item.get("tool_name", "")).strip() == "finance_kb_search"
                and int(next_item.get("round_index") or 0) > int(trace_item.get("round_index") or 0)
                for next_item in tool_steps[index + 1 :]
            )
            for item in tool_steps[:index]
        )
        if matched_retry_after_finance_miss:
            matching_finance_item = next(
                (
                    item
                    for item in reversed(tool_steps[:index])
                    if str(item.get("tool_name", "")).strip() == "finance_kb_search"
                    and get_tool_execution_status(item) == "no_relevant_context"
                    and (
                        not online_success["company_name"]
                        or online_success["company_name"] in str(
                            item.get("tool_input_normalized") or item.get("tool_input") or ""
                        )
                    )
                    and (
                        not online_success["query_year"]
                        or online_success["query_year"] in str(
                            item.get("tool_input_normalized") or item.get("tool_input") or ""
                        )
                    )
                ),
                None,
            )
            if matching_finance_item is not None:
                return decide_post_online_success_retry(
                    online_tool_name=str(trace_item.get("tool_name", "")).strip(),
                    retry_tool_name="finance_kb_search",
                    retry_query=str(
                        matching_finance_item.get("tool_input_normalized")
                        or matching_finance_item.get("tool_input")
                        or ""
                    ).strip(),
                    blocking_reason="no_relevant_context",
                )

    for index in range(len(tool_steps) - 1, -1, -1):
        trace_item = tool_steps[index]
        plan = extract_tool_followup_instruction(trace_item)
        if plan and str(plan.get("next_tool_hint", "")).strip():
            has_next_tool_already = any(
                str(item.get("tool_name", "")).strip() == str(plan.get("next_tool_hint", "")).strip()
                and int(item.get("round_index") or 0) > int(trace_item.get("round_index") or 0)
                for item in tool_steps[index + 1 :]
            )
            if has_next_tool_already:
                continue
            return decide_post_tool_followup(
                user_query=user_query,
                current_tool_name=str(plan.get("tool_name", "")).strip(),
                next_tool_name=str(plan.get("next_tool_hint", "")).strip(),
                next_tool_query=_build_next_tool_query_from_followup(plan),
                retry_tool_name=str(plan.get("tool_name", "")).strip(),
                retry_query=str(plan.get("retry_query", "")).strip(),
                blocking_reason=str(plan.get("blocking_reason", "")).strip(),
                run_trace=run_trace,
            )

        inferred_decision = infer_finance_kb_online_followup(user_query, trace_item, run_trace)
        if inferred_decision is None:
            continue
        target_tool_name = str(inferred_decision.target_tool_name or "").strip()
        if target_tool_name and any(
            str(item.get("tool_name", "")).strip() == target_tool_name
            and int(item.get("round_index") or 0) > int(trace_item.get("round_index") or 0)
            for item in tool_steps[index + 1 :]
        ):
            continue
        return inferred_decision
    return None


def build_network_policy_feedback_message(decision: OnlinePolicyDecision) -> Dict[str, str]:
    if decision.action == "retry_local_tool":
        content = (
            "Planner correction: the required online data has been cached. "
            "On the next assistant turn, use a real native `{tool_name}` tool call "
            "with this exact query argument: {query}"
        ).format(tool_name=decision.retry_tool_name, query=decision.retry_query)
        return {"role": "user", "content": content}

    if decision.action == "force_online_tool":
        content = (
            "Planner correction: this request now requires an explicit online fetch. "
            "On the next assistant turn, use a real native `{tool_name}` tool call "
            "with this exact query argument: {query}."
        ).format(tool_name=decision.target_tool_name, query=decision.target_query)
        if decision.blocking_reason:
            content = "{} blocking_reason={}".format(content, decision.blocking_reason)
        if decision.retry_tool_name and decision.retry_query:
            content += " After that, retry `{}` with this exact query argument: {}".format(
                decision.retry_tool_name,
                decision.retry_query,
            )
        return {"role": "user", "content": content}

    if decision.action == "skip_online_low_yield":
        content = (
            "Planner correction: skip online fetching for this request. "
            "Do not call `{tool_name}` because the current request is low-yield for online fetch. "
            "reason={reason}. If the local evidence is insufficient, explain the limitation directly."
        ).format(
            tool_name=decision.target_tool_name or "online tool",
            reason=decision.reason or decision.blocking_reason or "low_yield",
        )
        return {"role": "user", "content": content}

    if decision.action == "stop_after_online_failure":
        content = (
            "Planner correction: do not retry `{tool_name}` for the same request in this run. "
            "The same online candidate already failed with a terminal result. "
            "reason={reason}. Explain the limitation directly."
        ).format(
            tool_name=decision.target_tool_name or "online tool",
            reason=decision.reason or decision.blocking_reason or "online_failure_already_observed",
        )
        return {"role": "user", "content": content}

    return {"role": "user", "content": "Planner correction: continue with a valid native tool call."}


def build_pre_router_guidance_message(decision: RoutingDecision) -> Dict[str, str]:
    if decision.route_status == "abstain":
        return {
            "role": "user",
            "content": (
                "Pre-router decision: route_status=abstain. "
                "Do not call finance tools for this request. "
                "If the request is casual or out of current finance scope, answer directly or explain the limitation as appropriate. "
                "reason_code={reason_code}"
            ).format(reason_code=decision.reason_code or "abstain"),
        }

    content = (
        "Pre-router decision: route_status=routable. "
        "primary_tool_name={tool_name}. online_policy={online_policy}. canonical_query={canonical_query}. "
        "This is a half-strong controller constraint: the first assistant turn must stay within this tool family and online policy."
    ).format(
        tool_name=decision.primary_tool_name,
        online_policy=decision.online_policy,
        canonical_query=decision.canonical_query,
    )
    if decision.preferred_local_tool_name and decision.preferred_local_query:
        content += " preferred_local_tool_name={tool_name}. preferred_local_query={query}.".format(
            tool_name=decision.preferred_local_tool_name,
            query=decision.preferred_local_query,
        )
    if decision.reason_code:
        content += " reason_code={}".format(decision.reason_code)
    return {"role": "user", "content": content}


def build_pre_router_correction_message(decision: RoutingDecision) -> Dict[str, str]:
    if decision.route_status == "abstain":
        return {
            "role": "user",
            "content": (
                "Planner correction: the pre-router marked this request as `abstain`. "
                "Do not call finance tools. Answer directly or explain the limitation as appropriate. "
                "reason_code={reason_code}"
            ).format(reason_code=decision.reason_code or "abstain"),
        }

    content = (
        "Planner correction: follow the pre-router decision. "
        "On the next assistant turn, use a real native `{tool_name}` tool call first. "
        "Use this exact query argument: {query}. "
        "Do not switch to another tool family."
    ).format(
        tool_name=decision.primary_tool_name,
        query=decision.canonical_query,
    )
    if decision.online_policy == "online_first" and decision.preferred_local_tool_name and decision.preferred_local_query:
        content += " After the online fetch succeeds, retry `{tool_name}` with this exact query argument: {query}.".format(
            tool_name=decision.preferred_local_tool_name,
            query=decision.preferred_local_query,
        )
    elif decision.online_policy == "no_online":
        content += " Do not call online tools for this request."
    return {"role": "user", "content": content}


def build_finance_kb_skip_observation(
    query: str,
    *,
    tool_status: str,
    retry_hint: str,
    normalized_question_type: str = "",
) -> str:
    planner_observation = "\n".join(
        [
            "tool_status={}".format(tool_status),
            "normalized_query={}".format(query),
            "normalized_question_type={}".format(normalized_question_type),
            "answer=控制器已跳过额外重试，请基于当前已获取的有效证据直接整理答案。",
            "retry_hint={}".format(retry_hint),
        ]
    )
    payload = {
        "tool_name": "finance_kb_search",
        "success": True,
        "tool_status": tool_status,
        "planner_observation": planner_observation,
        "evidence_payload": {
            "tool_name": "finance_kb_search",
            "planner_observation": planner_observation,
            "answer_text": "",
            "key_facts": [],
            "citations": [],
            "citation_expansions": [],
            "expanded_context_units": [],
            "tool_status": tool_status,
            "normalized_query": query,
            "normalized_question_type": normalized_question_type,
            "retry_hint": retry_hint,
        },
        "latency_breakdown": {
            "tool_total_latency": 0.0,
            "tool_retrieval_latency": 0.0,
            "tool_model_latency": 0.0,
            "tool_prompt_build_latency": 0.0,
            "embedding_cold_start": False,
        },
        "question_type": normalized_question_type,
        "normalized_query": query,
        "normalized_question_type": normalized_question_type,
        "retry_hint": retry_hint,
        "usage": None,
    }
    return json.dumps(payload, ensure_ascii=False)


def resolve_finance_kb_action_plan(
    user_query: str,
    action_input: str,
    run_trace: List[Dict[str, Any]],
) -> Dict[str, Any]:
    base_query = normalize_finance_kb_query(action_input)
    intents = expected_finance_kb_intents(user_query)
    if not intents:
        return {
            "query": base_query,
            "intent": None,
            "intent_index": None,
            "attempt_index": 0,
            "retry_limit_reached": False,
            "retry_hint": "",
            "online_refresh_allowance_used": False,
        }

    (
        attempt_counts,
        resolved_flags,
        pending_refresh_allowances,
        consumed_refresh_allowances,
    ) = summarize_finance_kb_intent_progress(user_query, run_trace)

    total_attempts = sum(attempt_counts)

    for intent_index, intent in enumerate(intents):
        if pending_refresh_allowances[intent_index] > 0 and supports_finance_kb_online_refresh(user_query, intent):
            guarded_query = build_finance_kb_query_for_intent_attempt(
                user_query,
                action_input,
                intent,
                0,
            )
            return {
                "query": normalize_finance_kb_query(guarded_query or base_query),
                "intent": intent,
                "intent_index": intent_index,
                "attempt_index": 0,
                "retry_limit_reached": False,
                "retry_hint": "",
            "online_refresh_allowance_used": True,
        }
        if resolved_flags[intent_index]:
            continue
        if consumed_refresh_allowances[intent_index] and supports_finance_kb_online_refresh(user_query, intent):
            continue
        if attempt_counts[intent_index] >= FINANCE_KB_MAX_ATTEMPTS_PER_INTENT:
            continue
        max_allowed_calls = len(intents) + FINANCE_KB_EXTRA_ATTEMPT_BUDGET
        if total_attempts >= max_allowed_calls:
            continue
        guarded_query = build_finance_kb_query_for_intent_attempt(
            user_query,
            action_input,
            intent,
            attempt_counts[intent_index],
        )
        return {
            "query": normalize_finance_kb_query(guarded_query or base_query),
            "intent": intent,
            "intent_index": intent_index,
            "attempt_index": attempt_counts[intent_index],
            "retry_limit_reached": False,
            "retry_hint": "",
            "online_refresh_allowance_used": False,
        }

    return {
        "query": base_query,
        "intent": None,
        "intent_index": None,
        "attempt_index": 0,
        "retry_limit_reached": True,
        "retry_hint": "各主题均已达到重试上限，请直接基于已有证据生成最终答案。",
        "online_refresh_allowance_used": False,
    }


def normalize_finance_kb_action_input(user_query: str, action_input: str, run_trace: List[Dict[str, Any]]) -> str:
    return str(resolve_finance_kb_action_plan(user_query, action_input, run_trace)["query"]).strip()


def summarize_finance_kb_intent_progress(
    user_query: str,
    run_trace: List[Dict[str, Any]],
) -> Tuple[List[int], List[bool], List[int], List[bool]]:
    intents = expected_finance_kb_intents(user_query)
    attempt_counts = [0 for _ in intents]
    resolved_flags = [False for _ in intents]
    pending_refresh_allowances = [0 for _ in intents]
    consumed_refresh_allowances = [False for _ in intents]
    if not intents:
        return attempt_counts, resolved_flags, pending_refresh_allowances, consumed_refresh_allowances

    primary_company = detect_primary_company(user_query)
    primary_year = extract_year_value(user_query)
    expected_online_tool_name = detect_online_target_tool(user_query)
    legacy_next_resolved_index = 0
    for item in run_trace:
        online_refresh = extract_online_tool_success(item)
        if online_refresh and primary_company and primary_year:
            if (
                online_refresh["company_name"] == primary_company
                and online_refresh["query_year"] == primary_year
                and (
                    not expected_online_tool_name
                    or online_refresh["tool_name"] == expected_online_tool_name
                )
            ):
                for intent_index, intent in enumerate(intents):
                    if supports_finance_kb_online_refresh(user_query, intent):
                        pending_refresh_allowances[intent_index] += 1
            continue

        if item.get("type") != "tool_call" or item.get("tool_name") != "finance_kb_search":
            continue

        status = get_finance_kb_tool_status(item)
        intent_index = item.get("tool_intent_index")
        if isinstance(intent_index, int) and 0 <= intent_index < len(intents):
            if pending_refresh_allowances[intent_index] > 0 and supports_finance_kb_online_refresh(user_query, intents[intent_index]):
                pending_refresh_allowances[intent_index] -= 1
                consumed_refresh_allowances[intent_index] = True
            else:
                attempt_counts[intent_index] += 1
            if is_resolved_finance_kb_status(status):
                resolved_flags[intent_index] = True
            continue

        # Backward compatibility for older traces/tests that do not carry intent indexes.
        # Only clearly successful legacy entries consume an intent slot; ambiguous failures
        # such as mixed-theme or out-of-scope attempts should not advance topic selection.
        if not is_resolved_finance_kb_status(status):
            continue

        while legacy_next_resolved_index < len(intents) and resolved_flags[legacy_next_resolved_index]:
            legacy_next_resolved_index += 1
        if legacy_next_resolved_index >= len(intents):
            continue

        attempt_counts[legacy_next_resolved_index] += 1
        resolved_flags[legacy_next_resolved_index] = True
        legacy_next_resolved_index += 1

    return attempt_counts, resolved_flags, pending_refresh_allowances, consumed_refresh_allowances


def count_successful_finance_kb_intents(user_query: str, run_trace: List[Dict[str, Any]]) -> int:
    _, resolved_flags, _, _ = summarize_finance_kb_intent_progress(user_query, run_trace)
    return sum(1 for item in resolved_flags if item)


def count_retryable_finance_kb_failures(run_trace: List[Dict[str, Any]]) -> int:
    count = 0
    for item in run_trace:
        if item.get("type") != "tool_call" or item.get("tool_name") != "finance_kb_search":
            continue
        if is_retryable_finance_kb_status(get_finance_kb_tool_status(item)):
            count += 1
    return count


def render_tool_call_response(raw_response: str, action_input: str) -> str:
    return re.sub(
        r"(Action Input:\s*)(.+)",
        lambda match: "{}{}".format(match.group(1), action_input),
        raw_response,
        count=1,
    )


def should_parallelize_tool_calls(planned_calls: List[Dict[str, Any]]) -> bool:
    if len(planned_calls) <= 1:
        return False
    return all(str(item.get("tool_name", "")).strip() in PARALLEL_SAFE_TOOL_NAMES for item in planned_calls)


def detect_direct_metric_route(user_query: str) -> Optional[Dict[str, str]]:
    query_text = str(user_query or "").strip()
    company = detect_primary_company(query_text)
    if not company:
        return None

    year_text = extract_year_text(query_text)
    multi_metric_names = []
    for metric_name, aliases in list(UNSTABLE_METRICS.items()) + list(SUPPORTED_METRICS.items()):
        if any(alias in query_text for alias in aliases) and metric_name not in multi_metric_names:
            multi_metric_names.append(metric_name)
    if len(multi_metric_names) >= 2 and year_text:
        return {
            "tool_name": "multi_metric_lookup",
            "query": join_query_tokens(company, year_text, *multi_metric_names),
            "metric_name": "、".join(multi_metric_names),
        }

    table_metric_name = detect_table_metric_name(query_text)
    if table_metric_name == "扣非净利润":
        return {
            "tool_name": "table_metric_lookup",
            "query": join_query_tokens(company, year_text, table_metric_name),
            "metric_name": table_metric_name,
        }

    metric_name = detect_metric_name(query_text)
    if metric_name:
        return {
            "tool_name": "metric_lookup",
            "query": join_query_tokens(company, year_text, metric_name),
            "metric_name": metric_name,
        }
    return None


def is_metric_plus_notice_summary_query(user_query: str) -> bool:
    query_text = str(user_query or "")
    if detect_direct_metric_route(query_text) is None:
        return False
    if not any(token in query_text for token in ANNUAL_THEME_TOKENS):
        return False
    return any(token in query_text for token in ["概括", "总结", "整理", "重点", "经营重点", "经营亮点"])


def build_metric_trend_tool_call(query: str, *, call_id: str = "auto-metric-trend-1") -> Dict[str, Any]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "metric_trend_lookup",
            "arguments": json.dumps({"query": str(query or "").strip()}, ensure_ascii=False),
        },
    }


def build_market_state_tool_call(query: str, *, call_id: str = "auto-market-state-1") -> Dict[str, Any]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "market_state_research",
            "arguments": json.dumps({"query": str(query or "").strip()}, ensure_ascii=False),
        },
    }


def build_a_share_mcp_tool_call(query: str, *, call_id: str = "auto-a-share-mcp-1") -> Dict[str, Any]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "a_share_mcp_research",
            "arguments": json.dumps({"query": str(query or "").strip()}, ensure_ascii=False),
        },
    }


def build_professional_research_tool_call(query: str, *, call_id: str = "auto-professional-research-1") -> Dict[str, Any]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "professional_research",
            "arguments": json.dumps({"query": str(query or "").strip()}, ensure_ascii=False),
        },
    }


def build_metric_trend_fallback_finance_query(user_query: str) -> str:
    annual_highlight_query = build_finance_kb_query_for_intent_attempt(user_query, user_query, "annual_highlight", 0)
    return normalize_finance_kb_query(annual_highlight_query)


def build_metric_trend_online_annual_query(user_query: str) -> str:
    company = detect_primary_company(user_query)
    year_text = extract_year_text(user_query)
    annual_subject = "{}年报".format(year_text) if year_text else "年报"
    return join_query_tokens(company, annual_subject)


def build_auto_initial_tool_requirement(user_query: str) -> Optional[Dict[str, str]]:
    if should_auto_trigger_professional_research(user_query):
        return {
            "tool_name": "professional_research",
            "query": str(user_query or "").strip(),
        }
    if should_auto_trigger_a_share_mcp_research(user_query):
        return {
            "tool_name": "a_share_mcp_research",
            "query": str(user_query or "").strip(),
        }
    if should_auto_trigger_market_state_research(user_query):
        return {
            "tool_name": "market_state_research",
            "query": str(user_query or "").strip(),
        }
    if not should_auto_trigger_metric_trend_lookup(user_query):
        return None
    return {
        "tool_name": "metric_trend_lookup",
        "query": str(user_query or "").strip(),
    }


def build_professional_research_retry_feedback_message(user_query: str) -> Dict[str, str]:
    query_text = str(user_query or "").strip()
    return {
        "role": "user",
        "content": (
            "Planner correction: this request must call `professional_research` as the only tool. "
            "Do not answer directly. Do not call `metric_trend_lookup`, `finance_kb_search`, "
            "`online_annual_report_search`, `a_share_mcp_research`, or `market_state_research` for this request. "
            "Use this exact query argument: {}".format(query_text)
        ),
    }


def build_a_share_mcp_retry_feedback_message(user_query: str) -> Dict[str, str]:
    query_text = str(user_query or "").strip()
    return {
        "role": "user",
        "content": (
            "Planner correction: this request must call `a_share_mcp_research` first. "
            "Do not answer directly. Do not call `market_state_research` first. "
            "Use this exact query argument: {}".format(query_text)
        ),
    }


def build_market_state_retry_feedback_message(user_query: str) -> Dict[str, str]:
    query_text = str(user_query or "").strip()
    return {
        "role": "user",
        "content": (
            "Planner correction: this request must call `market_state_research` first. "
            "Do not answer directly. Do not split it into `finance_kb_search`, `metric_lookup`, or `event_lookup` first. "
            "Use this exact query argument: {}".format(query_text)
        ),
    }


def build_metric_trend_retry_feedback_message(user_query: str) -> Dict[str, str]:
    query_text = str(user_query or "").strip()
    return {
        "role": "user",
        "content": (
            "Planner correction: this request must call `metric_trend_lookup` first. "
            "Do not answer directly. Do not call `finance_kb_search` first. "
            "Use this exact query argument: {}".format(query_text)
        ),
    }


def build_auto_initial_tool_retry_feedback_message(user_query: str, tool_name: str) -> Dict[str, str]:
    if str(tool_name or "").strip() == "professional_research":
        return build_professional_research_retry_feedback_message(user_query)
    if str(tool_name or "").strip() == "a_share_mcp_research":
        return build_a_share_mcp_retry_feedback_message(user_query)
    if str(tool_name or "").strip() == "market_state_research":
        return build_market_state_retry_feedback_message(user_query)
    return build_metric_trend_retry_feedback_message(user_query)


def build_metric_trend_fallback_retry_feedback_message(user_query: str) -> Dict[str, str]:
    fallback_query = build_metric_trend_fallback_finance_query(user_query)
    return {
        "role": "user",
        "content": (
            "Planner correction: `metric_trend_lookup` returned `eligibility=false`."
            " If you still need annual-report content, do not invent a fallback tool result."
            " On the next assistant turn, use a real native `finance_kb_search` tool call"
            " with this exact query argument: {}".format(fallback_query)
        ),
    }


def build_metric_trend_online_annual_retry_feedback_message(user_query: str) -> Dict[str, str]:
    online_query = build_metric_trend_online_annual_query(user_query)
    return {
        "role": "user",
        "content": (
            "Planner correction: `metric_trend_lookup` returned `requested_year_unavailable`."
            " Do not call `finance_kb_search` first."
            " On the next assistant turn, use a real native `online_annual_report_search` tool call"
            " with this exact query argument: {}".format(online_query)
        ),
    }


def build_metric_trend_refresh_retry_feedback_message(user_query: str) -> Dict[str, str]:
    query_text = str(user_query or "").strip()
    return {
        "role": "user",
        "content": (
            "Planner correction: the requested annual report has been cached."
            " On the next assistant turn, call `metric_trend_lookup` again before any other finance tool."
            " Use this exact query argument: {}".format(query_text)
        ),
    }


def extract_finance_tool_answer_text(trace_item: Dict[str, Any]) -> str:
    structured_payload = ((trace_item.get("evidence") or {}).get("structured_payload") or {})
    evidence_payload = structured_payload.get("evidence_payload") or {}
    answer_text = str(
        evidence_payload.get("answer_text")
        or structured_payload.get("raw_answer")
        or trace_item.get("observation")
        or ""
    ).strip()
    return strip_reference_block(answer_text).strip()


def get_tool_execution_status(trace_item: Dict[str, Any]) -> str:
    evidence = trace_item.get("evidence") or {}
    structured_payload = evidence.get("structured_payload") or {}
    status = str(
        structured_payload.get("tool_status")
        or structured_payload.get("refusal_reason")
        or "ok"
    ).strip()
    return status or "ok"


def tool_result_requires_followup(trace_item: Dict[str, Any]) -> bool:
    evidence = trace_item.get("evidence") or {}
    structured_payload = evidence.get("structured_payload") or {}
    if not isinstance(structured_payload, dict) or not structured_payload:
        return False

    if structured_payload.get("success") is False:
        return True

    if str(structured_payload.get("tool_status", "") or "").strip() not in {"", "ok"}:
        return True

    if bool(structured_payload.get("requires_followup")):
        return True

    if str(structured_payload.get("next_tool_hint", "") or "").strip():
        return True

    evidence_payload = structured_payload.get("evidence_payload") or {}
    if not isinstance(evidence_payload, dict):
        return False

    if bool(evidence_payload.get("requires_followup")):
        return True

    return bool(str(evidence_payload.get("next_tool_hint", "") or "").strip())


def get_trace_error_kind(trace_item: Dict[str, Any]) -> str:
    evidence = trace_item.get("evidence") or {}
    structured_payload = evidence.get("structured_payload") or {}
    return str(
        trace_item.get("error_kind")
        or structured_payload.get("error_kind")
        or ""
    ).strip()


def get_trace_retry_count(trace_item: Dict[str, Any]) -> int:
    evidence = trace_item.get("evidence") or {}
    structured_payload = evidence.get("structured_payload") or {}
    return int(
        trace_item.get("retry_count")
        or structured_payload.get("retry_count")
        or 0
    )


def build_failure_details(
    *,
    provider: str = "",
    stage: str = "",
    model: str = "",
    timeout_seconds: float = 0.0,
    error_kind: str = "",
    error_text: str = "",
    retry_count: int = 0,
    latency_seconds: float = 0.0,
) -> Dict[str, Any]:
    return {
        "provider": str(provider or "").strip(),
        "stage": str(stage or "").strip(),
        "model": str(model or "").strip(),
        "timeout_seconds": round(float(timeout_seconds or 0.0), 3),
        "error_kind": str(error_kind or "").strip(),
        "error_text": str(error_text or "").strip(),
        "retry_count": max(0, int(retry_count or 0)),
        "latency_seconds": round(float(latency_seconds or 0.0), 3),
    }


def get_trace_error_text(trace_item: Dict[str, Any]) -> str:
    evidence = trace_item.get("evidence") or {}
    structured_payload = evidence.get("structured_payload") or {}
    evidence_payload = structured_payload.get("evidence_payload") or {}
    return str(
        trace_item.get("error_text")
        or structured_payload.get("error_text")
        or evidence_payload.get("error_text")
        or ""
    ).strip()


def extract_trace_failure_details(trace_item: Dict[str, Any]) -> Dict[str, Any]:
    evidence = trace_item.get("evidence") or {}
    structured_payload = evidence.get("structured_payload") or {}
    evidence_payload = structured_payload.get("evidence_payload") or {}
    latency_breakdown = trace_item.get("latency_breakdown") or structured_payload.get("latency_breakdown") or {}
    model_latency = latency_breakdown.get("tool_model_latency")
    tool_latency = trace_item.get("tool_total_latency") or latency_breakdown.get("tool_total_latency") or 0.0
    details = build_failure_details(
        provider=(
            trace_item.get("provider")
            or structured_payload.get("provider")
            or evidence_payload.get("provider")
            or ""
        ),
        stage=(
            trace_item.get("stage")
            or structured_payload.get("stage")
            or evidence_payload.get("stage")
            or ""
        ),
        model=(
            trace_item.get("model")
            or structured_payload.get("model")
            or evidence_payload.get("model")
            or ""
        ),
        timeout_seconds=(
            trace_item.get("timeout_seconds")
            or structured_payload.get("timeout_seconds")
            or evidence_payload.get("timeout_seconds")
            or 0.0
        ),
        error_kind=get_trace_error_kind(trace_item),
        error_text=get_trace_error_text(trace_item),
        retry_count=get_trace_retry_count(trace_item),
        latency_seconds=(
            trace_item.get("latency_seconds")
            or structured_payload.get("latency_seconds")
            or evidence_payload.get("latency_seconds")
            or model_latency
            or tool_latency
            or 0.0
        ),
    )
    if not any(
        [
            details["provider"],
            details["stage"],
            details["model"],
            details["timeout_seconds"],
            details["error_kind"],
            details["error_text"],
            details["retry_count"],
            details["latency_seconds"],
        ]
    ):
        return {}
    return details


def find_last_failure_details(trace: List[Dict[str, Any]]) -> Dict[str, Any]:
    for item in reversed(trace):
        details = extract_trace_failure_details(item)
        if details and (details.get("error_kind") or details.get("error_text")):
            return details
    return {}


def count_failed_tool_calls(trace: List[Dict[str, Any]]) -> int:
    return sum(
        1
        for item in trace
        if item.get("type") == "tool_call" and get_tool_execution_status(item) == TEMPORARY_FAILURE_TOOL_STATUS
    )


def iter_successful_tool_steps(trace: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        item
        for item in trace
        if item.get("type") == "tool_call" and get_tool_execution_status(item) != TEMPORARY_FAILURE_TOOL_STATUS
    ]


def has_successful_tool_steps(trace: List[Dict[str, Any]]) -> bool:
    return bool(iter_successful_tool_steps(trace))


def extract_generic_tool_answer_text(trace_item: Dict[str, Any]) -> str:
    if str(trace_item.get("tool_name", "")).strip() == "finance_kb_search":
        return extract_finance_tool_answer_text(trace_item)

    evidence = trace_item.get("evidence") or {}
    structured_payload = evidence.get("structured_payload") or {}
    evidence_payload = structured_payload.get("evidence_payload") or {}
    answer_text = str(
        evidence_payload.get("answer_text")
        or structured_payload.get("raw_answer")
        or trace_item.get("observation")
        or ""
    ).strip()
    return strip_reference_block(answer_text).strip()


def build_temporary_tool_failure_observation(
    tool_name: str,
    tool_input: str,
    *,
    error_kind: str,
    retry_count: int,
    error_text: str = "",
    tool_total_latency: float = 0.0,
) -> str:
    planner_observation = "\n".join(
        [
            "tool_status={}".format(TEMPORARY_FAILURE_TOOL_STATUS),
            "tool_name={}".format(tool_name),
            "tool_input={}".format(tool_input),
            "error_kind={}".format(error_kind or "unknown"),
            "retry_count={}".format(max(0, int(retry_count))),
            "answer=当前该部分资料暂时获取失败，请稍后重试。",
        ]
    )
    payload = {
        "tool_name": tool_name,
        "success": False,
        "tool_status": TEMPORARY_FAILURE_TOOL_STATUS,
        "planner_observation": planner_observation,
        "evidence_payload": {
            "tool_name": tool_name,
            "planner_observation": planner_observation,
            "answer_text": "",
            "key_facts": [],
            "citations": [],
            "tool_status": TEMPORARY_FAILURE_TOOL_STATUS,
            "error_kind": error_kind or "unknown",
            "error_text": error_text,
            "retry_count": max(0, int(retry_count)),
        },
        "latency_breakdown": {
            "tool_total_latency": round(float(tool_total_latency or 0.0), 3),
            "tool_retrieval_latency": 0.0,
            "tool_model_latency": 0.0,
            "tool_prompt_build_latency": 0.0,
            "embedding_cold_start": False,
        },
        "error_kind": error_kind or "unknown",
        "error_text": error_text,
        "retry_count": max(0, int(retry_count)),
    }
    return json.dumps(payload, ensure_ascii=False)


def describe_failed_tool_step(trace_item: Dict[str, Any]) -> str:
    tool_name = str(trace_item.get("tool_name", "")).strip()
    tool_input = str(trace_item.get("tool_input_raw") or trace_item.get("tool_input") or "").strip()
    error_kind = get_trace_error_kind(trace_item)
    if tool_name == "finance_kb_search":
        title = FINANCE_INTENT_SECTION_TITLES.get(str(trace_item.get("tool_intent") or "").strip(), "公告资料整理")
        return "{}：该部分资料暂时获取失败，请稍后重试。".format(title)
    if tool_input:
        return "{}：{} 相关资料暂时获取失败，请稍后重试。".format(tool_name or "工具调用", tool_input)
    if error_kind:
        return "{}：当前调用暂时失败（{}），请稍后重试。".format(tool_name or "工具调用", error_kind)
    return "{}：当前调用暂时失败，请稍后重试。".format(tool_name or "工具调用")


def build_degraded_final_answer(user_query: str, run_trace: List[Dict[str, Any]]) -> str:
    sections: List[str] = []
    finance_sections: List[str] = []
    other_sections: List[str] = []
    failed_sections: List[str] = []

    for trace_item in run_trace:
        if trace_item.get("type") != "tool_call":
            continue
        if get_tool_execution_status(trace_item) == TEMPORARY_FAILURE_TOOL_STATUS:
            failed_sections.append(describe_failed_tool_step(trace_item))
            continue

        answer_text = extract_generic_tool_answer_text(trace_item)
        if not answer_text:
            continue

        tool_name = str(trace_item.get("tool_name", "")).strip()
        if tool_name == "finance_kb_search":
            section_title = FINANCE_INTENT_SECTION_TITLES.get(
                str(trace_item.get("tool_intent") or "").strip(),
                "公告重点",
            )
            finance_sections.append("## {}\n\n{}".format(section_title, answer_text))
        elif tool_name in {"metric_lookup", "table_metric_lookup", "multi_metric_lookup"}:
            other_sections.append("## 关键指标\n\n{}".format(answer_text))
        elif tool_name == "glossary_lookup":
            other_sections.append("## 释义说明\n\n{}".format(answer_text))
        elif tool_name == "event_lookup":
            other_sections.append("## 事件信息\n\n{}".format(answer_text))
        else:
            other_sections.append(answer_text)

    sections.extend(finance_sections)
    sections.extend(other_sections)
    if failed_sections:
        sections.append(
            "## 暂未成功获取的部分\n\n{}".format(
                "\n".join("- {}".format(item) for item in failed_sections)
            )
        )
    if not sections:
        return "当前有效资料暂时不足，请稍后重试。"
    return "\n\n".join(item for item in sections if item).strip()


def should_use_multi_finance_digest_fast_path(user_query: str, run_trace: List[Dict[str, Any]]) -> bool:
    del user_query, run_trace
    return False


def build_multi_finance_digest_fast_path_answer(run_trace: List[Dict[str, Any]]) -> str:
    sections: List[str] = []
    finance_steps = [item for item in run_trace if item.get("type") == "tool_call" and item.get("tool_name") == "finance_kb_search"]
    for index, trace_item in enumerate(finance_steps, start=1):
        answer_text = extract_finance_tool_answer_text(trace_item)
        if not answer_text:
            continue
        section_title = FINANCE_INTENT_SECTION_TITLES.get(
            str(trace_item.get("tool_intent") or "").strip(),
            "主题 {}".format(index),
        )
        sections.append("## 主题{}：{}\n\n{}".format(index, section_title, answer_text))
    return "\n\n---\n\n".join(sections).strip()


def professional_research_tool_step_has_public_report(trace_item: Dict[str, Any]) -> bool:
    evidence = trace_item.get("evidence") or {}
    structured_payload = evidence.get("structured_payload") or {}
    if not isinstance(structured_payload, dict) or not structured_payload:
        return False
    if structured_payload.get("success") is not True:
        return False
    if get_tool_execution_status(trace_item) == TEMPORARY_FAILURE_TOOL_STATUS:
        return False
    if bool(structured_payload.get("requires_followup")) or str(structured_payload.get("next_tool_hint", "") or "").strip():
        return False

    evidence_payload = structured_payload.get("evidence_payload") or {}
    if not isinstance(evidence_payload, dict):
        return False
    if bool(evidence_payload.get("requires_followup")) or str(evidence_payload.get("next_tool_hint", "") or "").strip():
        return False

    answer_text = str(
        evidence_payload.get("answer_text")
        or structured_payload.get("raw_answer")
        or trace_item.get("observation")
        or ""
    ).strip()
    if not answer_text:
        return False

    analysis_payload = structured_payload.get("analysis_payload") or {}
    if not isinstance(analysis_payload, dict):
        return False
    render_payload = analysis_payload.get("render_payload") or {}
    if not isinstance(render_payload, dict) or not render_payload:
        return False
    return any(
        bool(render_payload.get(key))
        for key in ("display_blocks", "chief_report_block", "chief_report_card", "analyst_cards")
    )


def should_use_single_tool_fast_path(user_query: str, run_trace: List[Dict[str, Any]]) -> bool:
    tool_steps = [item for item in run_trace if item.get("type") == "tool_call"]
    if len(tool_steps) != 1:
        return False

    tool_step = tool_steps[0]
    tool_name = str(tool_step.get("tool_name", "")).strip()
    if tool_name not in {
        "metric_lookup",
        "table_metric_lookup",
        "glossary_lookup",
        "multi_metric_lookup",
        "market_state_research",
        "a_share_mcp_research",
        "professional_research",
    }:
        return False

    if tool_name != "professional_research" and str(tool_step.get("assistant_content", "") or "").strip():
        return False

    tool_status = get_tool_execution_status(tool_step)
    if tool_name in {"market_state_research", "a_share_mcp_research", "professional_research"}:
        if tool_status == TEMPORARY_FAILURE_TOOL_STATUS:
            return False
    elif tool_status != "ok":
        return False

    if tool_name == "professional_research":
        return professional_research_tool_step_has_public_report(tool_step)

    if tool_result_requires_followup(tool_step):
        return False

    if is_notice_theme_digest_query(user_query) or is_financial_highlight_query(user_query) or is_metric_plus_notice_summary_query(user_query):
        return False
    return True


def extract_fast_path_answer_text(run_trace: List[Dict[str, Any]]) -> str:
    tool_steps = [item for item in run_trace if item.get("type") == "tool_call"]
    if len(tool_steps) != 1:
        return ""
    structured_payload = ((tool_steps[0].get("evidence") or {}).get("structured_payload") or {})
    evidence_payload = structured_payload.get("evidence_payload") or {}
    answer_text = str(
        evidence_payload.get("answer_text")
        or structured_payload.get("raw_answer")
        or tool_steps[0].get("observation")
        or ""
    ).strip()
    return answer_text


def should_use_compact_final_synthesis(user_query: str, run_trace: List[Dict[str, Any]]) -> bool:
    if is_notice_theme_digest_query(user_query):
        return False
    if is_financial_highlight_query(user_query):
        return False
    if is_metric_plus_notice_summary_query(user_query):
        return False
    intents = expected_finance_kb_intents(user_query)
    if len(intents) <= 1:
        return False
    return count_successful_finance_kb_intents(user_query, run_trace) >= len(intents)


def build_metric_trend_autoroute_instruction(user_query: str) -> str:
    query_text = str(user_query or "").strip()
    return (
        "\n\n## Auto Trend Trigger\n"
        "- This request is a single-company annual-report trend analysis.\n"
        "- On the first assistant turn, you must call `metric_trend_lookup` before any other tool.\n"
        "- Use the original user query as the `query` argument: `{}`\n"
        "- Do not answer directly before the tool returns.\n"
        "- Do not call `finance_kb_search` first.\n"
        "- If `metric_trend_lookup` returns `requested_year_unavailable`, call `online_annual_report_search` next with company + year + 年报, then retry `metric_trend_lookup`.\n"
        "- Do not use `finance_kb_search` as the first fallback for `requested_year_unavailable`.\n"
    ).format(query_text)


def build_professional_research_autoroute_instruction(user_query: str) -> str:
    query_text = str(user_query or "").strip()
    return (
        "\n\n## Auto Professional Research Trigger\n"
        "- This request is a single-company deep-dive research task with explicit professional-research signals.\n"
        "- On the first assistant turn, you must call `professional_research` as the only tool.\n"
        "- Use the original user query as the `query` argument: `{}`\n"
        "- Do not answer directly before the tool returns.\n"
        "- Do not call `metric_trend_lookup`, `finance_kb_search`, `online_annual_report_search`, "
        "`a_share_mcp_research`, or `market_state_research` for this request; `professional_research` owns the full report chain.\n"
    ).format(query_text)


def build_a_share_mcp_autoroute_instruction(user_query: str) -> str:
    query_text = str(user_query or "").strip()
    return (
        "\n\n## Auto A-Share MCP Trigger\n"
        "- This request explicitly asks for MCP / Baostock / more professional A-share data.\n"
        "- On the first assistant turn, you must call `a_share_mcp_research` before any other tool.\n"
        "- Use the original user query as the `query` argument: `{}`\n"
        "- Do not answer directly before the tool returns.\n"
        "- Do not route this to `market_state_research` first.\n"
    ).format(query_text)


def build_market_state_autoroute_instruction(user_query: str) -> str:
    query_text = str(user_query or "").strip()
    return (
        "\n\n## Auto Market-State Trigger\n"
        "- This request is a single-company market-state analysis.\n"
        "- On the first assistant turn, you must call `market_state_research` before any other tool.\n"
        "- Use the original user query as the `query` argument: `{}`\n"
        "- Do not answer directly before the tool returns.\n"
        "- Do not split the task into `finance_kb_search`, `metric_lookup`, or `event_lookup` first.\n"
        "- Treat the tool output as a research-style综合研判，不要改写成买卖建议。\n"
    ).format(query_text)


def build_runtime_system_prompt(user_query: str) -> str:
    prompt = "{}\n\n{}".format(TOOL_CALLING_SYSTEM_PREFIX, COMPACT_RUNTIME_SYSTEM_PROMPT)

    if is_financial_highlight_query(user_query):
        prompt += (
            "\n\n## 当前任务附加约束：重点整理模式\n"
            "- 当前这轮是金融重点整理题，不是短摘要题。\n"
            "- 最终答案优先遵循“数据 -> 变化 -> 解释”的顺序，不能只给空泛概括。\n"
            "- 如果已经拿到 2 个及以上数值指标，优先用 markdown 表格整理“指标 | 数值 | 同比变化/说明”。\n"
            "- 表格后继续整理“关键变化 / 经营亮点 / 风险提示”，不要把这些内容全部压成一段长句。\n"
            "- 如果问题涉及年报重点，优先保留营业收入、归母净利润、扣非净利润、经营活动现金流、资产负债率等核心指标；如果 Observation 已给出这些数据，不要丢掉。\n"
            "- 如果问题涉及业绩预告重点，优先保留核心数据、变化原因、其他关键信号；不要只写一句“增长主要因为行业景气”。\n"
            "- 如果 Observation 已经是分点或分节结构，Final Answer 不要再压缩成一小段短摘要。\n"
            "- 如果某一步工具返回 `tool_status=temporary_failure`，只能表述为“该部分资料暂时获取失败，请稍后重试”，不能误写成“知识库未收录”。\n"
        )

    if should_auto_trigger_professional_research(user_query):
        prompt += build_professional_research_autoroute_instruction(user_query)
    elif should_auto_trigger_a_share_mcp_research(user_query):
        prompt += build_a_share_mcp_autoroute_instruction(user_query)
    elif should_auto_trigger_market_state_research(user_query):
        prompt += build_market_state_autoroute_instruction(user_query)
    elif should_auto_trigger_metric_trend_lookup(user_query):
        prompt += build_metric_trend_autoroute_instruction(user_query)

    if not is_notice_theme_digest_query(user_query):
        return prompt

    themes = extract_notice_themes(user_query)
    theme_text = "、".join(themes)
    return (
        prompt
        + "\n\n## 当前任务附加约束：多公告分主题整理模式\n"
        + "- 当前这轮是单公司多公告分主题整理任务，不是普通单问单答。\n"
        + "- 先识别用户要求的主题，再按主题分别检索。当前应处理的主题有：{}\n".format(theme_text)
        + "- 每一次工具调用都必须绑定一个明确主题，传给工具的 `query` 参数里要显式体现该主题，并尽量压缩成检索短查询，禁止无主题地连续重复 `finance_kb_search`。\n"
        + "- 主题必须拆开查询：例如“比亚迪 2025 年年报重点”和“比亚迪 2025 年第一季度业绩预告重点”应是两次独立的 finance_kb_search。\n"
        + "- 禁止把两个主题拼进同一次 finance_kb_search；禁止在 query 中保留“当前知识库里”“帮我整理”“分别概括”等元话语。\n"
        + "- 如果主题里包含“关联交易”，优先使用 `event_lookup` 获取该主题事实；只有在需要补公告表述时才再用 `finance_kb_search`。\n"
        + "- 如果主题里包含“业绩预告/业绩类”，优先使用 `finance_kb_search` 查询业绩预告重点；只有用户明确只问原因时，才退回到“原因”口径。\n"
        + "- 如果主题里包含“经营结果/年报”，优先使用 `finance_kb_search` 查询年报重点或经营重点，query 中优先使用“年报”表述。\n"
        + "- 每个主题都要做“小型重点整理”，至少包含数据或变化信号，不能退化成一句短摘要。\n"
        + "- 如果某个主题拿到了 2 个及以上数值指标，优先在该主题下使用 markdown 表格整理核心数据。\n"
        + "- 每个主题在核心数据后，再补“关键变化 / 经营亮点 / 风险提示”或等价小节。\n"
        + "- 若某个主题工具暂时失败，继续整理已成功主题，并单独说明失败主题需稍后重试。\n"
        + "- 最终答案必须按主题分节输出，可以使用“主题一：”“主题二：”或编号方式；每个主题至少对应一条引用；某主题资料不足时要单独说明。\n"
    )


def should_auto_trigger_market_state_research(user_query: str) -> bool:
    query_text = str(user_query or "").strip()
    if not query_text:
        return False
    if any(keyword in query_text for keyword in MARKET_STATE_AUTO_TRIGGER_EXCLUDE_KEYWORDS):
        return False
    if len([company for company in STRUCTURED_FINANCE_COMPANIES if company in query_text]) != 1:
        return False
    if detect_direct_metric_route(query_text) is not None:
        return False
    if is_notice_theme_digest_query(query_text):
        return False
    if is_annual_trend_analysis_query(query_text):
        return False
    if any(keyword in query_text for keyword in MARKET_STATE_TRIGGER_KEYWORDS):
        return True
    dimension_hits = sum(1 for keyword in MARKET_STATE_DIMENSION_KEYWORDS if keyword in query_text)
    if dimension_hits >= 2 and any(keyword in query_text for keyword in MARKET_STATE_SUPPORT_KEYWORDS):
        return True
    return (
        ("怎么看" in query_text or "综合" in query_text)
        and "市场" in query_text
        and any(token in query_text for token in ["当前", "近期", "最近"])
    )


def is_complex_research_query(user_query: str) -> bool:
    query_text = str(user_query or "").strip()
    if not query_text:
        return False
    complex_hits = sum(1 for keyword in PROFESSIONAL_RESEARCH_COMPLEX_SIGNAL_KEYWORDS if keyword in query_text)
    if complex_hits >= 2:
        return True
    return complex_hits >= 1 and any(keyword in query_text for keyword in PROFESSIONAL_RESEARCH_TRIGGER_KEYWORDS)


def should_auto_trigger_professional_research(user_query: str) -> bool:
    query_text = str(user_query or "").strip()
    if not query_text:
        return False
    if any(keyword in query_text for keyword in MARKET_STATE_AUTO_TRIGGER_EXCLUDE_KEYWORDS):
        return False
    if len([company for company in STRUCTURED_FINANCE_COMPANIES if company in query_text]) != 1:
        return False
    if detect_direct_metric_route(query_text) is not None:
        return False
    if is_notice_theme_digest_query(query_text):
        return False
    if infer_single_finance_kb_intent(query_text) in {"annual_highlight", "forecast_highlight", "forecast_reason"}:
        return False
    if not is_complex_research_query(query_text):
        return False
    return any(keyword in query_text for keyword in PROFESSIONAL_RESEARCH_TRIGGER_KEYWORDS) or any(
        keyword in query_text for keyword in ["同业比较", "可比公司", "预期差"]
    )


def should_auto_trigger_a_share_mcp_research(user_query: str) -> bool:
    query_text = str(user_query or "").strip()
    if not query_text:
        return False
    if should_auto_trigger_professional_research(query_text):
        return False
    if any(keyword in query_text for keyword in MARKET_STATE_AUTO_TRIGGER_EXCLUDE_KEYWORDS):
        return False
    if len([company for company in STRUCTURED_FINANCE_COMPANIES if company in query_text]) != 1:
        return False
    if detect_direct_metric_route(query_text) is not None:
        return False
    lowered_text = query_text.lower()
    if any(keyword in lowered_text for keyword in A_SHARE_MCP_TRIGGER_KEYWORDS):
        return True
    return "更专业" in query_text and any(keyword in query_text for keyword in A_SHARE_MCP_SUPPORT_KEYWORDS)


def should_auto_trigger_metric_trend_lookup(user_query: str) -> bool:
    if not is_annual_trend_analysis_query(user_query):
        return False
    if infer_single_finance_kb_intent(user_query) == "annual_highlight":
        return False
    mentioned_companies = [company for company in STRUCTURED_FINANCE_COMPANIES if company in str(user_query or "")]
    if len(mentioned_companies) != 1:
        return False
    return not any(keyword in str(user_query or "") for keyword in TREND_AUTO_TRIGGER_EXCLUDE_KEYWORDS)


def is_metric_trend_payload_eligible(observation: str) -> bool:
    payload = parse_structured_tool_payload(observation)
    if payload is None:
        return False
    eligibility = payload.get("eligibility") or {}
    return bool(eligibility.get("eligible"))


def get_metric_trend_payload_reason(observation: str) -> str:
    payload = parse_structured_tool_payload(observation)
    if payload is None:
        return ""
    eligibility = payload.get("eligibility") or {}
    return str(eligibility.get("reason", "") or "").strip()


def build_initial_messages(user_query: str) -> List[Dict[str, Any]]:
    # ReAct 的上下文从 system + user 开始。
    # 后续每一轮都会继续往这个 messages 列表里追加内容。
    return [
        {"role": "system", "content": build_runtime_system_prompt(user_query)},
        {"role": "user", "content": user_query},
    ]


def build_messages_with_memory(memory: MemoryManager, user_query: str) -> List[Dict[str, Any]]:
    """基于会话记忆构造当前轮的 messages。"""
    messages = memory.get_context_for_llm(build_runtime_system_prompt(user_query))
    messages.append({"role": "user", "content": user_query})
    return messages


def append_observation(messages: List[Dict[str, str]], raw_response: str, observation: str) -> None:
    # 把本轮 assistant 的原始输出和工具执行结果都存回上下文，
    # 这样下一轮模型才能看到自己刚才的动作以及对应 observation。
    messages.append({"role": "assistant", "content": raw_response})
    messages.append({"role": "user", "content": f"Observation: {observation}"})


def append_parse_error_feedback(messages: List[Dict[str, str]], raw_response: str) -> None:
    """把解析错误作为 observation 风格反馈回流给模型。"""
    append_observation(messages, raw_response, PARSE_ERROR_FEEDBACK)


@lru_cache(maxsize=1)
def get_client() -> Any:
    # 客户端只初始化一次，避免每轮循环都重复创建。
    # 延迟导入可以让这个模块在未安装 openai / dotenv 时，
    # 仍然能够进行纯本地的解析测试。
    from dotenv import load_dotenv
    from openai import OpenAI

    load_dotenv()
    return OpenAI(
        api_key=get_kimi_api_key(),
        base_url=BASE_URL,
        timeout=get_kimi_request_timeout_seconds(),
        max_retries=0,
    )


def call_llm(
    messages: List[Dict[str, Any]],
    client: Optional[Any] = None,
    *,
    stage: str = AGENT_PLANNER_STAGE,
    thinking_enabled: bool = True,
    max_completion_tokens: Optional[int] = None,
) -> Dict[str, Any]:
    llm_client = client or get_client()
    timeout_seconds = get_kimi_request_timeout_seconds()
    max_retries = max(0, get_kimi_retry_count())
    last_error: Optional[BaseException] = None
    error_kind = "unknown"
    started_at = time.perf_counter()

    validate_messages_for_kimi(messages, stage=stage)

    for attempt_index in range(max_retries + 1):
        try:
            response = llm_client.chat.completions.create(
                **build_kimi_chat_completion_kwargs(
                    messages,
                    tools=build_openai_tool_definitions(),
                    tool_choice="auto",
                    thinking_enabled=thinking_enabled,
                    max_completion_tokens=max_completion_tokens,
                )
            )
            normalized = normalize_assistant_message(response.choices[0].message)
            normalized["retry_count"] = attempt_index
            normalized["error_kind"] = ""
            normalized["error_text"] = ""
            normalized["provider"] = KIMI_PROVIDER_NAME
            normalized["stage"] = str(stage or AGENT_PLANNER_STAGE).strip() or AGENT_PLANNER_STAGE
            normalized["model"] = KIMI_MODEL_NAME
            normalized["timeout_seconds"] = timeout_seconds
            normalized["latency_seconds"] = round(time.perf_counter() - started_at, 3)
            return normalized
        except Exception as exc:
            last_error = exc
            error_kind = classify_provider_error(exc)
            if attempt_index >= max_retries or not should_retry_provider_error(error_kind):
                break
            time.sleep(compute_retry_delay_seconds(attempt_index))

    runtime_error = RuntimeError(
        "Kimi 调用失败（{}）: {}".format(
            error_kind or "unknown",
            str(last_error or "unknown error"),
        )
    )
    runtime_error.error_kind = error_kind or "unknown"
    runtime_error.error_text = str(last_error or "unknown error")
    runtime_error.retry_count = max_retries
    runtime_error.provider = KIMI_PROVIDER_NAME
    runtime_error.stage = str(stage or AGENT_PLANNER_STAGE).strip() or AGENT_PLANNER_STAGE
    runtime_error.model = KIMI_MODEL_NAME
    runtime_error.timeout_seconds = timeout_seconds
    runtime_error.latency_seconds = round(time.perf_counter() - started_at, 3)
    raise runtime_error


def call_llm_streaming(
    messages: List[Dict[str, str]],
    client: Optional[Any] = None,
    stream_handler: Optional[Callable[[str], None]] = None,
) -> str:
    llm_client = client or get_client()

    if stream_handler is None:
        return call_llm(messages, llm_client)

    stream = llm_client.chat.completions.create(**build_kimi_chat_completion_kwargs(messages, stream=True))

    full_response = ""
    for chunk in stream:
        choices = getattr(chunk, "choices", None) or []
        if not choices:
            continue

        delta = getattr(choices[0], "delta", None)
        delta_text = getattr(delta, "content", None)
        if not delta_text:
            continue

        full_response += delta_text
        stream_handler(delta_text)

    return full_response


def extract_text_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return "" if content is None else str(content)

    parts: List[str] = []
    for item in content:
        if isinstance(item, str):
            parts.append(item)
            continue
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(str(item.get("text", "")))
    return "".join(parts)


def count_message_chars(messages: List[Dict[str, Any]]) -> int:
    total = 0
    for item in messages:
        total += len(extract_text_content(item.get("content", "")))
        reasoning = item.get("reasoning_content", "")
        if reasoning:
            total += len(extract_text_content(reasoning))
    return total


def normalize_tool_call_payload(tool_call: Any) -> Dict[str, Any]:
    if hasattr(tool_call, "model_dump"):
        tool_call = tool_call.model_dump(exclude_none=True)
    elif not isinstance(tool_call, dict):
        function_obj = getattr(tool_call, "function", None)
        tool_call = {
            "id": getattr(tool_call, "id", ""),
            "type": getattr(tool_call, "type", "function"),
            "function": {
                "name": getattr(function_obj, "name", ""),
                "arguments": getattr(function_obj, "arguments", ""),
            },
        }

    function_payload = tool_call.get("function") or {}
    return {
        "id": str(tool_call.get("id", "")).strip(),
        "type": str(tool_call.get("type", "function")).strip() or "function",
        "function": {
            "name": str(function_payload.get("name", "")).strip(),
            "arguments": str(function_payload.get("arguments", "") or ""),
        },
    }


def extract_legacy_reasoning_content(response_text: str) -> str:
    thoughts = [match.strip() for match in LEGACY_THOUGHT_PATTERN.findall(str(response_text or "")) if match.strip()]
    if thoughts:
        return "\n".join(thoughts)
    return "Legacy tool call parsed from text response."


def looks_like_legacy_planner_text(response_text: str) -> bool:
    text = str(response_text or "")
    if not text.strip():
        return False
    return any(marker in text for marker in ("Thought:", "Action:", "Action Input:", FINAL_ANSWER_MARKER))


def legacy_text_response_to_message(response_text: str) -> Dict[str, Any]:
    final_answer_index = response_text.find(FINAL_ANSWER_MARKER)
    action_match = re.search(r"Action:\s*(.+)", response_text)
    action_input_match = re.search(r"Action Input:\s*(.+)", response_text)

    if action_match and action_input_match:
        if final_answer_index == -1 or action_match.start() < final_answer_index:
            action_name = action_match.group(1).strip()
            action_input = action_input_match.group(1).strip()
            argument_name = get_tool_argument_name(action_name)
            return {
                "role": "assistant",
                "content": response_text,
                "reasoning_content": extract_legacy_reasoning_content(response_text),
                "tool_calls": [
                    {
                        "id": "legacy-call-1",
                        "type": "function",
                        "function": {
                            "name": action_name,
                            "arguments": json.dumps({argument_name: action_input}, ensure_ascii=False),
                        },
                    }
                ],
            }

    if final_answer_index != -1:
        return {
            "role": "assistant",
            "content": response_text.split(FINAL_ANSWER_MARKER, maxsplit=1)[-1].strip(),
        }

    parsed = parse_llm_output(response_text)
    if parsed.is_finish:
        return {"role": "assistant", "content": parsed.content}
    if parsed.is_parse_error:
        return {"role": "assistant", "content": response_text}

    argument_name = get_tool_argument_name(parsed.action)
    return {
        "role": "assistant",
        "content": response_text,
        "reasoning_content": extract_legacy_reasoning_content(response_text),
        "tool_calls": [
            {
                "id": "legacy-call-1",
                "type": "function",
                "function": {
                    "name": parsed.action,
                    "arguments": json.dumps({argument_name: parsed.content}, ensure_ascii=False),
                },
            }
        ],
    }


def normalize_assistant_message(message: Any) -> Dict[str, Any]:
    if isinstance(message, str):
        return {
            "role": "assistant",
            "content": extract_text_content(message),
        }

    if hasattr(message, "model_dump"):
        message = message.model_dump(exclude_none=True)
    elif not isinstance(message, dict):
        message = {
            "role": getattr(message, "role", "assistant"),
            "content": getattr(message, "content", ""),
            "tool_calls": getattr(message, "tool_calls", None),
            "reasoning_content": getattr(message, "reasoning_content", None),
        }

    normalized: Dict[str, Any] = {
        "role": str(message.get("role", "assistant")).strip() or "assistant",
        "content": extract_text_content(message.get("content", "")),
    }

    reasoning_content = extract_text_content(message.get("reasoning_content", ""))
    if reasoning_content:
        normalized["reasoning_content"] = reasoning_content

    retry_count = message.get("retry_count")
    if retry_count is not None:
        normalized["retry_count"] = int(retry_count or 0)
    error_kind = str(message.get("error_kind", "") or "").strip()
    if error_kind:
        normalized["error_kind"] = error_kind
    error_text = str(message.get("error_text", "") or "").strip()
    if error_text:
        normalized["error_text"] = error_text
    provider = str(message.get("provider", "") or "").strip()
    if provider:
        normalized["provider"] = provider
    stage = str(message.get("stage", "") or "").strip()
    if stage:
        normalized["stage"] = stage
    model = str(message.get("model", "") or "").strip()
    if model:
        normalized["model"] = model
    timeout_seconds = message.get("timeout_seconds")
    if timeout_seconds is not None:
        normalized["timeout_seconds"] = float(timeout_seconds or 0.0)
    latency_seconds = message.get("latency_seconds")
    if latency_seconds is not None:
        normalized["latency_seconds"] = float(latency_seconds or 0.0)

    tool_calls = message.get("tool_calls") or []
    normalized_tool_calls = [normalize_tool_call_payload(item) for item in tool_calls]
    if normalized_tool_calls:
        normalized["tool_calls"] = normalized_tool_calls
    return normalized


def message_has_tool_calls_without_reasoning(message: Dict[str, Any]) -> bool:
    tool_calls = list(message.get("tool_calls") or [])
    if not tool_calls:
        return False
    reasoning_content = extract_text_content(message.get("reasoning_content", "")).strip()
    return not bool(reasoning_content)


def build_missing_reasoning_runtime_error(*, stage: str, message_index: Optional[int] = None) -> RuntimeError:
    suffix = ""
    if message_index is not None and message_index >= 0:
        suffix = " at index {}".format(message_index)
    error_text = (
        "Error code: 400 - {{'error': {{'message': "
        "'thinking is enabled but reasoning_content is missing in assistant tool call message{}', "
        "'type': 'invalid_request_error'}}}}"
    ).format(suffix)
    runtime_error = RuntimeError(error_text)
    runtime_error.error_kind = "invalid_request"
    runtime_error.error_text = error_text
    runtime_error.retry_count = 0
    runtime_error.provider = KIMI_PROVIDER_NAME
    runtime_error.stage = str(stage or AGENT_PLANNER_STAGE).strip() or AGENT_PLANNER_STAGE
    runtime_error.model = KIMI_MODEL_NAME
    runtime_error.timeout_seconds = get_kimi_request_timeout_seconds()
    runtime_error.latency_seconds = 0.0
    return runtime_error


def validate_messages_for_kimi(messages: List[Dict[str, Any]], *, stage: str) -> None:
    for index, message in enumerate(messages):
        if str(message.get("role", "")).strip() != "assistant":
            continue
        if message_has_tool_calls_without_reasoning(message):
            raise build_missing_reasoning_runtime_error(stage=stage, message_index=index)


def assistant_message_to_context(message: Dict[str, Any], *, stage: str = AGENT_PLANNER_STAGE) -> Dict[str, Any]:
    if message_has_tool_calls_without_reasoning(message):
        raise build_missing_reasoning_runtime_error(stage=stage)
    context_message: Dict[str, Any] = {
        "role": "assistant",
        "content": message.get("content", ""),
    }
    if message.get("tool_calls"):
        context_message["tool_calls"] = list(message["tool_calls"])
    if message.get("reasoning_content"):
        context_message["reasoning_content"] = message["reasoning_content"]
    return context_message


def render_assistant_message(message: Dict[str, Any]) -> str:
    content = str(message.get("content", "") or "").strip()
    tool_calls = message.get("tool_calls") or []
    if not tool_calls:
        return content

    tool_rows = []
    for tool_call in tool_calls:
        function_payload = tool_call.get("function") or {}
        tool_name = str(function_payload.get("name", "")).strip()
        arguments = str(function_payload.get("arguments", "") or "")
        tool_rows.append("tool_call:{}({})".format(tool_name, arguments))
    if content:
        return "{}\n{}".format(content, "\n".join(tool_rows))
    return "\n".join(tool_rows)


def parse_tool_arguments(raw_arguments: str) -> Tuple[Dict[str, Any], bool]:
    text = str(raw_arguments or "").strip()
    if not text:
        return {}, False

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return {}, True

    if isinstance(parsed, dict):
        return parsed, False
    return {}, True


def build_tool_result_message(tool_call_id: str, observation: str) -> Dict[str, str]:
    return {
        "role": "tool",
        "tool_call_id": str(tool_call_id or "").strip(),
        "content": str(observation or ""),
    }


def debug_print(message: Any) -> None:
    try:
        print(message)
    except UnicodeEncodeError:
        print(str(message).encode("unicode_escape").decode("ascii"))


class Agent:
    """持有会话级状态的最小 Agent。"""

    def __init__(
        self,
        memory: Optional[MemoryManager] = None,
        client: Optional[Any] = None,
        max_steps: int = MAX_STEPS,
        max_parse_errors: int = MAX_PARSE_ERRORS,
        llm_caller: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.memory = memory or MemoryManager()
        self.client = client
        self.max_steps = max_steps
        self.max_parse_errors = max_parse_errors
        self.llm_caller = llm_caller or call_llm
        self.last_run_parse_error_count = 0
        self.last_run_messages: List[Dict[str, Any]] = []
        self.last_run_trace: List[Dict[str, Any]] = []
        self.last_run_final_answer: Optional[str] = None
        self.last_run_citations: List[Dict[str, Any]] = []
        self.last_run_evidence_groups: List[Dict[str, Any]] = []
        self.last_run_routing_decision: Optional[RoutingDecision] = None

        if self.llm_caller is call_llm and self.client is None:
            self.client = get_client()

    def build_messages(self, user_query: str) -> List[Dict[str, Any]]:
        """构造当前轮上下文，包含摘要与近期对话。"""
        return build_messages_with_memory(self.memory, user_query)

    def _emit_run_event(
        self,
        event_callback: Optional[Callable[[Dict[str, Any]], None]],
        payload: Dict[str, Any],
    ) -> None:
        if event_callback is not None:
            event_callback(payload)

    def _call_llm(
        self,
        messages: List[Dict[str, Any]],
        *,
        stage: str = AGENT_PLANNER_STAGE,
        thinking_enabled: bool = True,
        max_completion_tokens: Optional[int] = None,
    ) -> Dict[str, Any]:
        llm_caller = self.llm_caller
        try:
            signature = inspect.signature(llm_caller)
        except (TypeError, ValueError):
            response = llm_caller(messages, self.client)
        else:
            parameters = signature.parameters
            kwargs: Dict[str, Any] = {}
            if "client" in parameters:
                kwargs["client"] = self.client
            if "stage" in parameters:
                kwargs["stage"] = stage
            if "thinking_enabled" in parameters:
                kwargs["thinking_enabled"] = thinking_enabled
            if "max_completion_tokens" in parameters and max_completion_tokens is not None:
                kwargs["max_completion_tokens"] = max_completion_tokens

            if kwargs:
                response = llm_caller(messages, **kwargs)
            elif len(parameters) >= 2:
                response = llm_caller(messages, self.client)
            else:
                response = llm_caller(messages)

        return normalize_assistant_message(response)

    def run(
        self,
        user_query: str,
        max_steps: Optional[int] = None,
        event_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Optional[str]:
        messages = self.build_messages(user_query)
        routing_decision = route_query(user_query)
        pre_router_active = (
            routing_decision.reason_code != "non_finance_query"
            and not is_notice_theme_digest_query(user_query)
        )
        if pre_router_active:
            messages.append(build_pre_router_guidance_message(routing_decision))
        effective_max_steps = max_steps or self.max_steps
        parse_error_count = 0
        run_trace: List[Dict[str, Any]] = []
        self.last_run_final_answer = None
        self.last_run_citations = []
        self.last_run_evidence_groups = []
        self.last_run_routing_decision = routing_decision if pre_router_active else None
        self._emit_run_event(event_callback, {"type": "status", "trace": list(run_trace)})
        auto_initial_tool_requirement = None
        if not pre_router_active or routing_decision.route_status != "routable":
            auto_initial_tool_requirement = build_auto_initial_tool_requirement(user_query)
        auto_initial_tool_retry_used = False
        auto_metric_trend_fallback_retry_used = False
        auto_metric_trend_refresh_retry_used = False
        last_round_index = 0
        last_raw_response = ""
        last_planner_input_chars = count_message_chars(messages)
        last_llm_stage = ""
        last_llm_started_at = 0.0
        pending_router_trace_fields: Optional[Dict[str, Any]] = (
            routing_decision.to_trace_fields() if pre_router_active else None
        )
        pending_network_policy_trace_fields: Optional[Dict[str, Any]] = None

        def build_final_outcome_fields(
            *,
            degraded_answer: bool = False,
            error_kind: str = "",
            retry_count: int = 0,
            failure_details: Optional[Dict[str, Any]] = None,
        ) -> Dict[str, Any]:
            failed_tool_count = count_failed_tool_calls(run_trace)
            normalized_error_kind = str(error_kind or "").strip()
            if not normalized_error_kind:
                for item in run_trace:
                    candidate = get_trace_error_kind(item)
                    if candidate:
                        normalized_error_kind = candidate
                        break
            total_retry_count = max(0, int(retry_count or 0))
            total_retry_count += sum(
                get_trace_retry_count(item)
                for item in run_trace
                if item.get("type") == "tool_call"
            )
            normalized_failure_details = dict(failure_details or {})
            if not normalized_failure_details:
                normalized_failure_details = find_last_failure_details(run_trace)
            return {
                "degraded_answer": bool(degraded_answer),
                "partial_success": failed_tool_count > 0,
                "failed_tool_count": failed_tool_count,
                "error_kind": normalized_error_kind,
                "retry_count": total_retry_count,
                "failure_details": normalized_failure_details or None,
            }

        def persist_success(
            final_answer_text: str,
            *,
            round_index: int,
            raw_response: str,
            assistant_message: Optional[Dict[str, Any]],
            agent_llm_latency: float,
            planner_input_chars: int,
            final_synthesis_skipped: bool,
            degraded_answer: bool = False,
            error_kind: str = "",
            retry_count: int = 0,
            failure_details: Optional[Dict[str, Any]] = None,
            context_assistant_message: Optional[Dict[str, Any]] = None,
        ) -> str:
            final_answer_with_citations, ordered_citations, evidence_groups = finalize_answer_with_citations(
                final_answer_text,
                run_trace,
            )
            message_failure_details = build_failure_details(
                provider=(assistant_message or {}).get("provider", ""),
                stage=(assistant_message or {}).get("stage", ""),
                model=(assistant_message or {}).get("model", ""),
                timeout_seconds=(assistant_message or {}).get("timeout_seconds", 0.0),
                error_kind=(assistant_message or {}).get("error_kind", ""),
                error_text=(assistant_message or {}).get("error_text", ""),
                retry_count=(assistant_message or {}).get("retry_count", 0),
                latency_seconds=(assistant_message or {}).get("latency_seconds", agent_llm_latency),
            )
            effective_failure_details = dict(failure_details or {})
            if not effective_failure_details and (
                message_failure_details.get("error_kind") or message_failure_details.get("error_text")
            ):
                effective_failure_details = message_failure_details
            final_trace_item = {
                "step": len(run_trace) + 1,
                "type": "final_answer",
                "round_index": round_index,
                "raw_response": raw_response,
                "assistant_content": final_answer_text,
                "reasoning_content": (assistant_message or {}).get("reasoning_content", ""),
                "agent_llm_latency": agent_llm_latency,
                "planner_input_chars": planner_input_chars,
                "final_answer": final_answer_with_citations,
                "citations": ordered_citations,
                "final_synthesis_skipped": bool(final_synthesis_skipped),
                "unsupported_retry_count": count_retryable_finance_kb_failures(run_trace),
            }
            if pending_router_trace_fields:
                final_trace_item.update(pending_router_trace_fields)
            if pending_network_policy_trace_fields:
                final_trace_item.update(pending_network_policy_trace_fields)
            if any(message_failure_details.values()):
                final_trace_item.update(message_failure_details)
            final_trace_item.update(
                build_final_outcome_fields(
                    degraded_answer=degraded_answer,
                    error_kind=error_kind,
                    retry_count=retry_count,
                    failure_details=effective_failure_details,
                )
            )
            run_trace.append(final_trace_item)
            self.last_run_parse_error_count = parse_error_count
            self.last_run_messages = list(messages)
            if context_assistant_message is not None:
                self.last_run_messages.append(
                    assistant_message_to_context(
                        context_assistant_message,
                        stage=str((assistant_message or {}).get("stage", "") or AGENT_FINAL_SYNTHESIS_STAGE),
                    )
                )
            self.last_run_trace = list(run_trace)
            self.last_run_final_answer = final_answer_with_citations
            self.last_run_citations = ordered_citations
            self.last_run_evidence_groups = evidence_groups
            self._record_successful_turn(user_query, final_answer_with_citations)
            self._emit_run_event(event_callback, {"type": "status", "trace": list(run_trace)})
            debug_print(f"\n>>> final answer: {final_answer_with_citations}")
            return final_answer_with_citations

        try:
            for round_index in range(1, effective_max_steps + 1):
                last_round_index = round_index
                print(f"\n{'=' * 20} Round {round_index} {'=' * 20}")

                planner_input_chars = count_message_chars(messages)
                last_planner_input_chars = planner_input_chars
                llm_thinking_enabled = True
                llm_max_completion_tokens: Optional[int] = None
                if should_use_compact_final_synthesis(user_query, run_trace):
                    llm_thinking_enabled = False
                    llm_max_completion_tokens = FINAL_SYNTHESIS_MAX_COMPLETION_TOKENS
                llm_stage = AGENT_PLANNER_STAGE if not run_trace else AGENT_FINAL_SYNTHESIS_STAGE
                last_llm_stage = llm_stage
                llm_started_at = time.perf_counter()
                last_llm_started_at = llm_started_at
                assistant_message = self._call_llm(
                    messages,
                    stage=llm_stage,
                    thinking_enabled=llm_thinking_enabled,
                    max_completion_tokens=llm_max_completion_tokens,
                )
                agent_llm_latency = round(time.perf_counter() - llm_started_at, 3)
                last_llm_started_at = 0.0
                raw_response = render_assistant_message(assistant_message)
                last_raw_response = raw_response
                if raw_response:
                    debug_print(raw_response)

                tool_calls = list(assistant_message.get("tool_calls") or [])
                if not tool_calls and looks_like_legacy_planner_text(raw_response):
                    parse_error_count += 1
                    messages.append(assistant_message_to_context(assistant_message, stage=llm_stage))
                    if parse_error_count > 1:
                        failure_details = build_failure_details(
                            provider=str(assistant_message.get("provider", "") or KIMI_PROVIDER_NAME),
                            stage=str(assistant_message.get("stage", "") or llm_stage),
                            model=str(assistant_message.get("model", "") or KIMI_MODEL_NAME),
                            timeout_seconds=float(assistant_message.get("timeout_seconds", get_kimi_request_timeout_seconds()) or get_kimi_request_timeout_seconds()),
                            error_kind="planner_format_error",
                            error_text="assistant returned legacy planner text without native tool_calls",
                            retry_count=int(assistant_message.get("retry_count", 0) or 0),
                            latency_seconds=float(assistant_message.get("latency_seconds", agent_llm_latency) or agent_llm_latency),
                        )
                        run_trace.append(
                            {
                                "step": len(run_trace) + 1,
                                "type": "planner_format_error",
                                "round_index": round_index,
                                "raw_response": raw_response,
                                "assistant_content": assistant_message.get("content", ""),
                                "reasoning_content": assistant_message.get("reasoning_content", ""),
                                "agent_llm_latency": agent_llm_latency,
                                "planner_input_chars": planner_input_chars,
                                "error_kind": "planner_format_error",
                                "error_text": failure_details["error_text"],
                                "failure_details": failure_details,
                            }
                        )
                        safe_failure_message = {
                            "role": "assistant",
                            "content": STRICT_TOOL_CALL_FAILURE_ANSWER,
                            "reasoning_content": "",
                            "retry_count": failure_details["retry_count"],
                            "error_kind": failure_details["error_kind"],
                            "error_text": failure_details["error_text"],
                            "provider": failure_details["provider"],
                            "stage": failure_details["stage"],
                            "model": failure_details["model"],
                            "timeout_seconds": failure_details["timeout_seconds"],
                            "latency_seconds": failure_details["latency_seconds"],
                        }
                        return persist_success(
                            STRICT_TOOL_CALL_FAILURE_ANSWER,
                            round_index=round_index,
                            raw_response=raw_response,
                            assistant_message=safe_failure_message,
                            agent_llm_latency=agent_llm_latency,
                            planner_input_chars=planner_input_chars,
                            final_synthesis_skipped=False,
                            error_kind="planner_format_error",
                            retry_count=failure_details["retry_count"],
                            failure_details=failure_details,
                        )

                    messages.append({"role": "user", "content": STRICT_TOOL_CALL_FEEDBACK})
                    self.last_run_parse_error_count = parse_error_count
                    self.last_run_messages = list(messages)
                    self.last_run_trace = list(run_trace)
                    self._emit_run_event(event_callback, {"type": "status", "trace": list(run_trace)})
                    continue

                if pre_router_active and not run_trace:
                    first_tool_name = ""
                    if tool_calls:
                        first_tool_name = str(
                            ((tool_calls[0].get("function") or {}).get("name") or "")
                        ).strip()
                    if routing_decision.route_status == "abstain" and tool_calls:
                        messages.append(build_pre_router_correction_message(routing_decision))
                        self.last_run_parse_error_count = parse_error_count
                        self.last_run_messages = list(messages)
                        self.last_run_trace = list(run_trace)
                        self._emit_run_event(event_callback, {"type": "status", "trace": list(run_trace)})
                        continue
                    if routing_decision.route_status == "routable":
                        if not tool_calls or first_tool_name != routing_decision.primary_tool_name:
                            messages.append(build_pre_router_correction_message(routing_decision))
                            self.last_run_parse_error_count = parse_error_count
                            self.last_run_messages = list(messages)
                            self.last_run_trace = list(run_trace)
                            self._emit_run_event(event_callback, {"type": "status", "trace": list(run_trace)})
                            continue
                        if (
                            first_tool_name in TERMINAL_AUTO_INITIAL_TOOL_NAMES
                            and len(tool_calls) > 1
                        ):
                            tool_calls = [tool_calls[0]]
                            assistant_message = dict(assistant_message)
                            assistant_message["tool_calls"] = tool_calls

                if auto_initial_tool_requirement and round_index == 1 and not run_trace:
                    required_tool_name = auto_initial_tool_requirement["tool_name"]
                    first_tool_name = ""
                    if tool_calls:
                        first_tool_name = str(
                            ((tool_calls[0].get("function") or {}).get("name") or "")
                        ).strip()
                    if (
                        first_tool_name != required_tool_name
                        and not auto_initial_tool_retry_used
                    ):
                        auto_initial_tool_retry_used = True
                        messages.append(
                            build_auto_initial_tool_retry_feedback_message(
                                user_query,
                                required_tool_name,
                            )
                        )
                        self.last_run_parse_error_count = parse_error_count
                        self.last_run_messages = list(messages)
                        self.last_run_trace = list(run_trace)
                        self._emit_run_event(event_callback, {"type": "status", "trace": list(run_trace)})
                        continue
                    if (
                        first_tool_name == required_tool_name
                        and required_tool_name in TERMINAL_AUTO_INITIAL_TOOL_NAMES
                        and len(tool_calls) > 1
                    ):
                        tool_calls = [tool_calls[0]]
                        assistant_message = dict(assistant_message)
                        assistant_message["tool_calls"] = tool_calls

                if tool_calls:
                    parse_error_count = 0
                    messages.append(assistant_message_to_context(assistant_message, stage=llm_stage))
                    planned_trace = list(run_trace)
                    planned_calls: List[Dict[str, Any]] = []
                    for tool_call in tool_calls:
                        function_payload = tool_call.get("function") or {}
                        tool_name = str(function_payload.get("name", "")).strip()
                        raw_arguments_text = str(function_payload.get("arguments", "") or "")
                        parsed_arguments, has_argument_error = parse_tool_arguments(raw_arguments_text)
                        tool_input_raw = extract_tool_input(
                            tool_name,
                            raw_arguments_text if has_argument_error else parsed_arguments,
                        )
                        tool_input_normalized = tool_input_raw
                        tool_intent: Optional[str] = None
                        tool_intent_index: Optional[int] = None
                        tool_attempt_index = 0
                        online_refresh_allowance_used = False
                        skipped_observation: Optional[str] = None
                        if tool_name == "finance_kb_search":
                            action_plan = resolve_finance_kb_action_plan(
                                user_query,
                                tool_input_raw,
                                planned_trace,
                            )
                            tool_input_normalized = str(action_plan.get("query") or tool_input_raw).strip()
                            tool_intent = action_plan.get("intent")
                            tool_intent_index = action_plan.get("intent_index")
                            tool_attempt_index = int(action_plan.get("attempt_index") or 0)
                            online_refresh_allowance_used = bool(action_plan.get("online_refresh_allowance_used"))
                            if action_plan.get("retry_limit_reached"):
                                skipped_observation = build_finance_kb_skip_observation(
                                    tool_input_normalized,
                                    tool_status="retry_limit_reached",
                                    retry_hint=str(action_plan.get("retry_hint", "")).strip(),
                                )
                            planned_trace.append(
                                {
                                    "type": "tool_call",
                                    "tool_name": tool_name,
                                    "tool_intent": tool_intent,
                                    "tool_intent_index": tool_intent_index,
                                }
                            )
                        planned_calls.append(
                            {
                                "tool_call": tool_call,
                                "tool_name": tool_name,
                                "raw_arguments_text": raw_arguments_text,
                                "parsed_arguments": parsed_arguments,
                                "has_argument_error": has_argument_error,
                                "tool_input_raw": tool_input_raw,
                                "tool_input_normalized": tool_input_normalized,
                                "tool_intent": tool_intent,
                                "tool_intent_index": tool_intent_index,
                                "tool_attempt_index": tool_attempt_index,
                                "online_refresh_allowance_used": online_refresh_allowance_used,
                                "skipped_observation": skipped_observation,
                            }
                        )

                    pre_tool_policy_decision: Optional[OnlinePolicyDecision] = None
                    if planned_calls:
                        for candidate_call in planned_calls:
                            if str(candidate_call.get("tool_name", "")).strip() not in GOVERNED_ONLINE_TOOL_NAMES:
                                continue
                            candidate_decision = decide_pre_tool_policy(
                                user_query=user_query,
                                planned_tool_name=str(candidate_call.get("tool_name", "")).strip(),
                                planned_query=str(candidate_call.get("tool_input_normalized", "")).strip(),
                                run_trace=run_trace,
                            )
                            if candidate_decision.action in {"skip_online_low_yield", "stop_after_online_failure"}:
                                pre_tool_policy_decision = candidate_decision
                                break
                        if pre_tool_policy_decision is None:
                            first_planned_call = planned_calls[0]
                            pre_tool_policy_decision = decide_pre_tool_policy(
                                user_query=user_query,
                                planned_tool_name=str(first_planned_call.get("tool_name", "")).strip(),
                                planned_query=str(first_planned_call.get("tool_input_normalized", "")).strip(),
                                run_trace=run_trace,
                            )

                    if pre_tool_policy_decision is not None and pre_tool_policy_decision.action != "allow":
                        pending_network_policy_trace_fields = pre_tool_policy_decision.to_trace_fields(
                            source_query=user_query,
                        )
                        messages.append(build_network_policy_feedback_message(pre_tool_policy_decision))
                        self.last_run_parse_error_count = parse_error_count
                        self.last_run_messages = list(messages)
                        self.last_run_trace = list(run_trace)
                        self._emit_run_event(event_callback, {"type": "status", "trace": list(run_trace)})
                        continue

                    parallel_group_latency: Optional[float] = None
                    executable_indexes = [index for index, item in enumerate(planned_calls) if not item["skipped_observation"]]
                    execution_results: Dict[int, Dict[str, Any]] = {}

                    def _execute_planned_call(item: Dict[str, Any]) -> Dict[str, Any]:
                        started_at = time.perf_counter()
                        max_retries = GENERIC_TOOL_RETRY_COUNT
                        last_error: Optional[BaseException] = None
                        error_kind = ""
                        for attempt_index in range(max_retries + 1):
                            try:
                                observation_text = execute_tool(item["tool_name"], item["tool_input_normalized"])
                                return {
                                    "observation": observation_text,
                                    "tool_total_latency": round(time.perf_counter() - started_at, 3),
                                    "error_kind": "",
                                    "retry_count": attempt_index,
                                }
                            except Exception as exc:
                                last_error = exc
                                error_kind = classify_provider_error(exc)
                                if attempt_index >= max_retries or not should_retry_provider_error(error_kind):
                                    break
                                time.sleep(compute_retry_delay_seconds(attempt_index))
                        return {
                            "observation": build_temporary_tool_failure_observation(
                                item["tool_name"],
                                item["tool_input_normalized"],
                                error_kind=error_kind or "tool_exception",
                                retry_count=max_retries,
                                error_text=str(last_error or ""),
                                tool_total_latency=round(time.perf_counter() - started_at, 3),
                            ),
                            "tool_total_latency": round(time.perf_counter() - started_at, 3),
                            "error_kind": error_kind or "tool_exception",
                            "retry_count": max_retries,
                        }

                    if executable_indexes:
                        group_started_at = time.perf_counter()
                        if should_parallelize_tool_calls(planned_calls):
                            with ThreadPoolExecutor(max_workers=len(executable_indexes)) as executor:
                                future_pairs = [
                                    (index, executor.submit(_execute_planned_call, planned_calls[index]))
                                    for index in executable_indexes
                                ]
                                for index, future in future_pairs:
                                    execution_results[index] = future.result()
                        else:
                            for index in executable_indexes:
                                    execution_results[index] = _execute_planned_call(planned_calls[index])
                        parallel_group_latency = round(time.perf_counter() - group_started_at, 3)

                    def append_tool_execution_result(
                        planned_call: Dict[str, Any],
                        observation: str,
                        *,
                        tool_total_latency: float,
                        tool_error_kind: str,
                        tool_retry_count: int,
                        parallel_latency: Optional[float],
                    ) -> Dict[str, Any]:
                        nonlocal pending_network_policy_trace_fields, pending_router_trace_fields
                        observation_for_context = extract_observation_for_context(planned_call["tool_name"], observation)
                        evidence = parse_observation_evidence(
                            planned_call["tool_name"],
                            planned_call["tool_input_normalized"],
                            observation,
                        )
                        trace_step = len(run_trace) + 1
                        effective_error_kind = tool_error_kind or get_trace_error_kind({"evidence": evidence})
                        effective_retry_count = max(tool_retry_count, get_trace_retry_count({"evidence": evidence}))
                        trace_failure_details = extract_trace_failure_details(
                            {
                                "tool_total_latency": round(tool_total_latency, 3),
                                "latency_breakdown": dict(evidence.get("latency_breakdown") or {}),
                                "error_kind": effective_error_kind,
                                "retry_count": effective_retry_count,
                                "evidence": evidence,
                            }
                        )
                        trace_item = {
                            "step": trace_step,
                            "type": "tool_call",
                            "round_index": round_index,
                            "raw_response": raw_response,
                            "tool_name": planned_call["tool_name"],
                            "tool_input": planned_call["tool_input_normalized"],
                            "tool_input_raw": planned_call["tool_input_raw"],
                            "tool_input_normalized": planned_call["tool_input_normalized"],
                            "tool_call_id": str(planned_call["tool_call"].get("id", "")).strip(),
                            "tool_arguments_raw": planned_call["raw_arguments_text"],
                            "tool_arguments": planned_call["parsed_arguments"],
                            "tool_argument_parse_error": planned_call["has_argument_error"],
                            "tool_intent": planned_call["tool_intent"],
                            "tool_intent_index": planned_call["tool_intent_index"],
                            "tool_attempt_index_for_intent": planned_call["tool_attempt_index"],
                            "online_refresh_allowance_used": bool(planned_call.get("online_refresh_allowance_used")),
                            "followup_triggered_by": str(
                                structured_payload_value(evidence, "followup_triggered_by")
                            ).strip(),
                            "blocking_reason": str(
                                structured_payload_value(evidence, "blocking_reason")
                            ).strip(),
                            "cache_hit": structured_payload_value(evidence, "cache_hit"),
                            "selected_document_title": str(
                                structured_payload_value(evidence, "selected_document_title")
                            ).strip(),
                            "available_start_year": structured_payload_value(evidence, "available_start_year"),
                            "available_end_year": structured_payload_value(evidence, "available_end_year"),
                            "online_fetch_reason": str(
                                structured_payload_value(evidence, "online_fetch_reason")
                            ).strip(),
                            "assistant_content": assistant_message.get("content", ""),
                            "reasoning_content": assistant_message.get("reasoning_content", ""),
                            "agent_llm_latency": agent_llm_latency,
                            "planner_input_chars": planner_input_chars,
                            "tool_total_latency": round(tool_total_latency, 3),
                            "observation": observation_for_context,
                            "observation_raw": observation,
                            "planner_observation_chars": len(observation_for_context),
                            "latency_breakdown": dict(evidence.get("latency_breakdown") or {}),
                            "parallel_group_latency": parallel_latency,
                            "unsupported_retry_count": count_retryable_finance_kb_failures(run_trace) + (
                                1
                                if planned_call["tool_name"] == "finance_kb_search"
                                and is_retryable_finance_kb_status(get_finance_kb_tool_status({"evidence": evidence}))
                                else 0
                            ),
                            "retry_count": effective_retry_count,
                            "error_kind": effective_error_kind,
                            "error_text": trace_failure_details.get("error_text", ""),
                            "provider": trace_failure_details.get("provider", ""),
                            "stage": trace_failure_details.get("stage", ""),
                            "model": trace_failure_details.get("model", ""),
                            "timeout_seconds": trace_failure_details.get("timeout_seconds", 0.0),
                            "latency_seconds": trace_failure_details.get("latency_seconds", 0.0),
                            "evidence": evidence,
                        }
                        if pending_router_trace_fields:
                            trace_item.update(pending_router_trace_fields)
                            pending_router_trace_fields = None
                        if pending_network_policy_trace_fields:
                            trace_item.update(pending_network_policy_trace_fields)
                            pending_network_policy_trace_fields = None
                        run_trace.append(trace_item)
                        debug_print(
                            f"\n>>> tool execution: {planned_call['tool_name']}({planned_call['tool_input_normalized']}) = {observation_for_context}"
                        )
                        messages.append(
                            build_tool_result_message(
                                planned_call["tool_call"].get("id", ""),
                                observation_for_context,
                            )
                        )
                        return trace_item

                    for index, planned_call in enumerate(planned_calls):
                        if planned_call["skipped_observation"] is not None:
                            observation = str(planned_call["skipped_observation"])
                            tool_total_latency = 0.0
                            tool_error_kind = ""
                            tool_retry_count = 0
                        else:
                            execution_result = execution_results[index]
                            observation = str(execution_result.get("observation", "") or "")
                            tool_total_latency = float(execution_result.get("tool_total_latency", 0.0) or 0.0)
                            tool_error_kind = str(execution_result.get("error_kind", "") or "").strip()
                            tool_retry_count = int(execution_result.get("retry_count", 0) or 0)
                        append_tool_execution_result(
                            planned_call,
                            observation,
                            tool_total_latency=tool_total_latency,
                            tool_error_kind=tool_error_kind,
                            tool_retry_count=tool_retry_count,
                            parallel_latency=parallel_group_latency,
                        )

                    followup_router_action = resolve_followup_router_action(
                        user_query,
                        run_trace,
                        routing_decision if pre_router_active else None,
                    )
                    if followup_router_action is not None and followup_router_action.action != "allow":
                        pending_network_policy_trace_fields = followup_router_action.to_trace_fields(
                            source_query=user_query,
                        )
                        messages.append(build_network_policy_feedback_message(followup_router_action))
                        self.last_run_parse_error_count = parse_error_count
                        self.last_run_messages = list(messages)
                        self.last_run_trace = list(run_trace)
                        self._emit_run_event(event_callback, {"type": "status", "trace": list(run_trace)})
                        continue

                    if should_use_single_tool_fast_path(user_query, run_trace):
                        final_answer_text = extract_fast_path_answer_text(run_trace)
                        if final_answer_text:
                            return persist_success(
                                final_answer_text,
                                round_index=round_index,
                                raw_response=raw_response,
                                assistant_message=assistant_message,
                                agent_llm_latency=agent_llm_latency,
                                planner_input_chars=planner_input_chars,
                                final_synthesis_skipped=True,
                                retry_count=int(assistant_message.get("retry_count", 0) or 0),
                            )

                    self.last_run_parse_error_count = parse_error_count
                    self.last_run_messages = list(messages)
                    self.last_run_trace = list(run_trace)
                    self._emit_run_event(event_callback, {"type": "status", "trace": list(run_trace)})
                    continue

                final_answer_text = str(assistant_message.get("content", "") or "").strip()
                if not final_answer_text:
                    raise RuntimeError("model returned an empty final answer")

                parse_error_count = 0
                return persist_success(
                    final_answer_text,
                    round_index=round_index,
                    raw_response=raw_response,
                    assistant_message=assistant_message,
                    agent_llm_latency=agent_llm_latency,
                    planner_input_chars=planner_input_chars,
                    final_synthesis_skipped=False,
                    error_kind=str(assistant_message.get("error_kind", "") or ""),
                    retry_count=int(assistant_message.get("retry_count", 0) or 0),
                    context_assistant_message=assistant_message,
                )
        except Exception as exc:
            self.last_run_parse_error_count = parse_error_count
            self.last_run_messages = list(messages)
            self.last_run_trace = list(run_trace)
            self.last_run_final_answer = None
            error_kind = classify_provider_error(exc)
            failure_latency = float(getattr(exc, "latency_seconds", 0.0) or 0.0)
            if not failure_latency and last_llm_started_at:
                failure_latency = round(time.perf_counter() - last_llm_started_at, 3)
            failure_details = build_failure_details(
                provider=getattr(exc, "provider", KIMI_PROVIDER_NAME),
                stage=getattr(
                    exc,
                    "stage",
                    last_llm_stage or (AGENT_FINAL_SYNTHESIS_STAGE if has_successful_tool_steps(run_trace) else AGENT_PLANNER_STAGE),
                ),
                model=getattr(exc, "model", KIMI_MODEL_NAME),
                timeout_seconds=getattr(exc, "timeout_seconds", get_kimi_request_timeout_seconds()),
                error_kind=getattr(exc, "error_kind", error_kind),
                error_text=getattr(exc, "error_text", str(exc)),
                retry_count=getattr(exc, "retry_count", 0),
                latency_seconds=failure_latency,
            )
            if has_successful_tool_steps(run_trace):
                degraded_answer_text = build_degraded_final_answer(user_query, run_trace)
                degraded_message = {
                    "role": "assistant",
                    "content": degraded_answer_text,
                    "reasoning_content": "",
                    "retry_count": failure_details["retry_count"],
                    "error_kind": failure_details["error_kind"],
                    "error_text": failure_details["error_text"],
                    "provider": failure_details["provider"],
                    "stage": failure_details["stage"],
                    "model": failure_details["model"],
                    "timeout_seconds": failure_details["timeout_seconds"],
                    "latency_seconds": failure_details["latency_seconds"],
                }
                return persist_success(
                    degraded_answer_text,
                    round_index=max(1, last_round_index),
                    raw_response=last_raw_response or "degraded_final_answer",
                    assistant_message=degraded_message,
                    agent_llm_latency=0.0,
                    planner_input_chars=last_planner_input_chars,
                    final_synthesis_skipped=False,
                    degraded_answer=True,
                    error_kind=error_kind,
                    retry_count=failure_details["retry_count"],
                    failure_details=failure_details,
                )
            raise

        self.last_run_parse_error_count = parse_error_count
        self.last_run_messages = list(messages)
        self.last_run_trace = list(run_trace)
        self.last_run_final_answer = None
        print("\n>>> reached max steps")
        return None

    def _record_successful_turn(self, user_query: str, final_answer: str) -> None:
        """只把最终 user / assistant 问答写入 Memory。"""
        self.memory.add_message("user", user_query)
        self.memory.add_message("assistant", final_answer)


def run_memory_integration_smoke_test() -> Dict[str, Any]:
    """用同一个 Agent 实例执行两轮问题，验证跨轮指代。"""
    agent = Agent()

    first_query = "比亚迪 2025 年营业收入是多少？"
    second_query = "那再帮我除以 12。"

    first_answer = agent.run(first_query)
    second_answer = agent.run(second_query)

    history = agent.memory.get_messages()

    return {
        "first_query": first_query,
        "first_answer": first_answer,
        "second_query": second_query,
        "second_answer": second_answer,
        "history": history,
        "history_count": len(history),
    }


def scripted_llm_caller_factory(
    responses: List[Any],
    *,
    stream_chunk_size: int = 8,
) -> Callable[..., Any]:
    """构造一个按顺序返回固定响应的假 LLM。"""
    state = {"index": 0}

    def _caller(
        _: List[Dict[str, Any]],
        __: Optional[Any] = None,
        stream_handler: Optional[Callable[[str], None]] = None,
    ) -> Any:
        if state["index"] >= len(responses):
            raise RuntimeError("scripted_llm_caller 响应耗尽")

        response = responses[state["index"]]
        state["index"] += 1
        if stream_handler is not None and isinstance(response, str):
            chunk_size = max(1, int(stream_chunk_size or 1))
            for index in range(0, len(response), chunk_size):
                stream_handler(response[index : index + chunk_size])
        return response

    return _caller


def run_parse_error_recovery_smoke_test() -> Dict[str, Any]:
    """第一次返回非法格式，第二次修正，验证主循环可自我纠正。"""
    agent = Agent(
        client="fake-client",
        llm_caller=scripted_llm_caller_factory(
            [
                "我直接给答案，0.06",
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "我需要计算 31.90 - 31.84，使用 calc 工具",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "type": "function",
                            "function": {
                                "name": "calc",
                                "arguments": "{\"expression\": \"31.90 - 31.84\"}",
                            },
                        }
                    ],
                },
                {
                    "role": "assistant",
                    "content": "0.06",
                },
            ]
        ),
    )
    query = "把 31.90 减去 31.84。"
    answer = agent.run(query)

    return {
        "query": query,
        "answer": answer,
        "parse_error_count": agent.last_run_parse_error_count,
        "messages": agent.last_run_messages,
        "history": agent.memory.get_messages(),
    }


def run_parse_error_limit_smoke_test() -> Dict[str, Any]:
    """连续解析错误超过阈值后，系统应安全退出。"""
    invalid_response = "这不是合法格式"
    agent = Agent(
        client="fake-client",
        llm_caller=scripted_llm_caller_factory(
            [
                invalid_response,
                invalid_response,
                invalid_response,
                invalid_response,
            ]
        ),
    )
    query = "测试连续解析错误。"
    answer = agent.run(query, max_steps=5)

    return {
        "query": query,
        "answer": answer,
        "parse_error_count": agent.last_run_parse_error_count,
        "messages": agent.last_run_messages,
        "history": agent.memory.get_messages(),
    }


def assert_memory_integration_smoke_test_passed(result: Dict[str, Any]) -> None:
    """验证记忆已正式接入，且不会污染中间轨迹。"""
    history = result["history"]

    assert result["first_answer"], "第一轮未返回有效答案"
    assert result["second_answer"], "第二轮未返回有效答案"
    assert "比亚迪 2025 年营业收入" in result["first_answer"], "第一轮未拿到预期数值事实"
    assert any(char.isdigit() for char in result["second_answer"]), "第二轮未基于上一轮结果继续计算"
    assert result["history_count"] == 4, "两轮成功问答后应保留 4 条 user/assistant 消息"
    assert history[0] == {"role": "user", "content": result["first_query"]}, "第一轮 user 未正确写入 memory"
    assert history[1] == {"role": "assistant", "content": result["first_answer"]}, "第一轮 answer 未正确写入 memory"
    assert all("Thought:" not in item["content"] for item in history), "memory 被写入了中间 Thought"
    assert all("Action:" not in item["content"] for item in history), "memory 被写入了中间 Action"
    assert all("Observation:" not in item["content"] for item in history), "memory 被写入了中间 Observation"


def assert_parse_error_recovery_smoke_test_passed(result: Dict[str, Any]) -> None:
    """单次解析错误后应能修正并继续完成工具链路。"""
    messages = result["messages"]
    history = result["history"]

    assert result["answer"] == "0.06", "解析纠错后未得到预期最终答案"
    assert result["parse_error_count"] == 0, "成功恢复后 parse error 计数应归零"
    assert any(item["role"] == "user" and PARSE_ERROR_FEEDBACK in item["content"] for item in messages), "未把解析错误反馈回流给模型"
    assert any(item["role"] == "assistant" and item["content"] == "我直接给答案，0.06" for item in messages), "未保留首次非法输出"
    assert history == [
        {"role": "user", "content": result["query"]},
        {"role": "assistant", "content": "0.06"},
    ], "解析恢复成功后，memory 写入内容不符合预期"


def assert_parse_error_limit_smoke_test_passed(result: Dict[str, Any]) -> None:
    """连续解析错误超过阈值后应安全退出，且不污染 memory。"""
    messages = result["messages"]

    assert result["answer"] is None, "连续解析错误超限后应返回 None"
    assert result["parse_error_count"] == MAX_PARSE_ERRORS + 1, "解析错误计数未达到预期上限"
    assert sum(1 for item in messages if item["role"] == "user" and PARSE_ERROR_FEEDBACK in item["content"]) == MAX_PARSE_ERRORS, "纠错反馈次数不符合预期"
    assert result["history"] == [], "解析失败轮次不应写入 memory"


def run_agent(user_query: str, max_steps: int = MAX_STEPS) -> Optional[str]:
    """兼容旧入口：默认创建一个临时无状态 Agent 执行单轮请求。"""
    return Agent(max_steps=max_steps).run(user_query)


if __name__ == "__main__":
    # 本地直接运行这个文件时，会走一个简单示例。
    run_agent("比亚迪 2025 年营业收入是多少？再帮我除以 12 算平均每月收入。")
