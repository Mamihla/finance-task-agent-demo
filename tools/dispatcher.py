"""统一工具调度入口。"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.calc_tool import calculator
from tools.a_share_mcp_tool import a_share_mcp_research
from tools.event_tool import event_lookup
from tools.finance_kb_tool import finance_kb_search
from tools.glossary_tool import glossary_lookup
from tools.market_state_tool import market_state_research
from tools.metric_tool import metric_lookup
from tools.metric_trend_tool import metric_trend_lookup
from tools.professional_research_tool import professional_research
from tools.multi_metric_tool import multi_metric_lookup
from tools.online_annual_report_search_tool import online_annual_report_search
from tools.online_event_notice_search_tool import online_event_notice_search
from tools.online_forecast_notice_search_tool import online_forecast_notice_search
from tools.online_periodic_report_search_tool import online_periodic_report_search
from tools.table_metric_tool import table_metric_lookup

try:
    from tools.rag_tool import ask_knowledge_base
except Exception:
    ask_knowledge_base = None

UNKNOWN_TOOL_TEMPLATE = "Error: Tool '{action_name}' not found"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    argument_name: str
    argument_description: str
    runner: Callable[[str], str]

    def to_openai_tool(self) -> Dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        self.argument_name: {
                            "type": "string",
                            "description": self.argument_description,
                        }
                    },
                    "required": [self.argument_name],
                    "additionalProperties": False,
                },
            },
        }


tool_registry: Dict[str, ToolSpec] = {
    "calc": ToolSpec(
        name="calc",
        description="对已经拿到的明确数值做数学计算。",
        argument_name="expression",
        argument_description="可直接计算的数学表达式，例如 12 * 34 或 803964958000 / 12。",
        runner=calculator,
    ),
    "finance_kb_search": ToolSpec(
        name="finance_kb_search",
        description="检索股票池内公告内容，适合年报重点、业绩预告重点、原因、公告摘要和事实问答。",
        argument_name="query",
        argument_description="检索友好的中文短查询，不要照抄整句。",
        runner=finance_kb_search,
    ),
    "online_annual_report_search": ToolSpec(
        name="online_annual_report_search",
        description="通过官方入口联网获取并缓存股票池内公司的某年年报，适合本地知识库未命中时先补抓年报。",
        argument_name="query",
        argument_description="包含公司名和年份的年报查询，例如“比亚迪 2025 年年报”。",
        runner=online_annual_report_search,
    ),
    "online_periodic_report_search": ToolSpec(
        name="online_periodic_report_search",
        description="通过官方入口联网获取并缓存股票池内公司的季度报告或半年报，适合本地知识库未命中定期报告问题时补抓。",
        argument_name="query",
        argument_description="包含公司名、年份和一季报/半年报/三季报表述，例如“阳光电源 2025 年半年报”。",
        runner=online_periodic_report_search,
    ),
    "online_forecast_notice_search": ToolSpec(
        name="online_forecast_notice_search",
        description="通过官方入口联网获取并缓存股票池内公司的业绩预告或业绩快报公告。",
        argument_name="query",
        argument_description="包含公司名和业绩预告/快报表述，例如“比亚迪 2025 年第一季度业绩预告”。",
        runner=online_forecast_notice_search,
    ),
    "online_event_notice_search": ToolSpec(
        name="online_event_notice_search",
        description="通过官方入口联网获取并缓存股票池内公司的关联交易公告。",
        argument_name="query",
        argument_description="包含公司名和关联交易表述，例如“宁德时代最近有没有关联交易公告？”。",
        runner=online_event_notice_search,
    ),
    "metric_lookup": ToolSpec(
        name="metric_lookup",
        description="查询结构化财务指标，如营业收入、归母净利润、经营活动现金流、资产负债率。",
        argument_name="query",
        argument_description="自然语言指标问题。",
        runner=metric_lookup,
    ),
    "multi_metric_lookup": ToolSpec(
        name="multi_metric_lookup",
        description="批量查询单公司单年份的多个结构化指标，适合一次性询问 2 个及以上明确财务指标。",
        argument_name="query",
        argument_description="包含单公司、单年份和多个明确指标的自然语言问题。",
        runner=multi_metric_lookup,
    ),
    "metric_trend_lookup": ToolSpec(
        name="metric_trend_lookup",
        description="查询单公司年报多年份核心财务指标趋势，并返回可渲染趋势图的结构化结果。",
        argument_name="query",
        argument_description="自然语言年报分析问题，如“比亚迪 2025 年年报重点，顺便看趋势”。",
        runner=metric_trend_lookup,
    ),
    "event_lookup": ToolSpec(
        name="event_lookup",
        description="查询结构化事件，当前稳定支持关联交易。",
        argument_name="query",
        argument_description="自然语言事件问题。",
        runner=event_lookup,
    ),
    "glossary_lookup": ToolSpec(
        name="glossary_lookup",
        description="查询年报释义、术语定义、简称解释。",
        argument_name="query",
        argument_description="自然语言释义问题。",
        runner=glossary_lookup,
    ),
    "table_metric_lookup": ToolSpec(
        name="table_metric_lookup",
        description="查询依赖 deep-table 增强层的财务指标，优先处理扣非净利润等表格指标。",
        argument_name="query",
        argument_description="自然语言指标问题。",
        runner=table_metric_lookup,
    ),
    "market_state_research": ToolSpec(
        name="market_state_research",
        description="对股票池内单公司做固定模板的市场状况综合研判，覆盖基本面、公告/事件和技术面。",
        argument_name="query",
        argument_description="单公司综合市场状况问题，例如“帮我看下比亚迪当前市场状况，从基本面、公告和技术面综合研判”。",
        runner=market_state_research,
    ),
    "a_share_mcp_research": ToolSpec(
        name="a_share_mcp_research",
        description="在 sidecar 可用时，基于 a-share-mcp / Baostock 为股票池内单公司生成更专业的 A 股研究摘要。",
        argument_name="query",
        argument_description="单公司专业 A 股研究问题，例如“基于 A 股 MCP / Baostock 专业分析一下比亚迪当前情况”。",
        runner=a_share_mcp_research,
    ),
    "professional_research": ToolSpec(
        name="professional_research",
        description="面向股票池内单公司的重型专业研报分析工具，适合深度研究、同业比较、预期差和核心驱动拆解。",
        argument_name="query",
        argument_description="单公司深度研究问题，例如“给我做一份比亚迪专业研报分析，重点看同业比较、预期差和核心驱动”。",
        runner=professional_research,
    ),
}

if ask_knowledge_base is not None:
    tool_registry["rag"] = ToolSpec(
        name="rag",
        description="通用知识库检索工具。",
        argument_name="query",
        argument_description="自然语言检索问题。",
        runner=ask_knowledge_base,
    )


def get_tool_spec(action_name: str) -> Optional[ToolSpec]:
    return tool_registry.get(str(action_name or "").strip())


def get_tool_argument_name(action_name: str) -> str:
    spec = get_tool_spec(action_name)
    if spec is None:
        return "query"
    return spec.argument_name


def build_openai_tool_definitions(tool_names: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    if tool_names is None:
        specs = list(tool_registry.values())
    else:
        specs = [tool_registry[name] for name in tool_names if name in tool_registry]
    return [spec.to_openai_tool() for spec in specs]


def extract_tool_input(action_name: str, arguments: Any) -> str:
    spec = get_tool_spec(action_name)
    if spec is None:
        return str(arguments or "").strip()

    if isinstance(arguments, dict):
        value = arguments.get(spec.argument_name, "")
    else:
        value = arguments
    return str(value or "").strip()


def execute_tool(action_name: str, action_input: str) -> str:
    """按工具名路由，统一输入输出都为字符串。"""
    tool_spec = get_tool_spec(action_name)
    if tool_spec is None:
        return UNKNOWN_TOOL_TEMPLATE.format(action_name=action_name)
    return tool_spec.runner(action_input)


def run_dispatcher_smoke_test() -> Dict[str, Any]:
    """执行调度层最小路由验证。"""
    return {
        "calc_case": execute_tool("calc", "12 * 34"),
        "finance_kb_case": execute_tool("finance_kb_search", "宁德时代 2025 年年报重点是什么？"),
        "online_annual_report_tool_schema": any(
            item["function"]["name"] == "online_annual_report_search" for item in build_openai_tool_definitions()
        ),
        "metric_case": execute_tool("metric_lookup", "比亚迪 2025 年营业收入是多少？"),
        "metric_trend_case": execute_tool("metric_trend_lookup", "比亚迪 2025 年年报重点和趋势是什么？"),
        "event_case": execute_tool("event_lookup", "宁德时代最近有没有关联交易公告？"),
        "glossary_case": execute_tool("glossary_lookup", "比亚迪年报里本公司、公司、比亚迪分别指什么？"),
        "table_metric_case": execute_tool("table_metric_lookup", "比亚迪 2025 年扣非净利润是多少？"),
        "unknown_case": execute_tool("unknown", "xxx"),
        "tool_definitions": build_openai_tool_definitions(),
    }


def assert_dispatcher_smoke_test_passed(result: Dict[str, Any]) -> None:
    """验证调度层行为保持稳定。"""
    assert result["calc_case"] == "408", "calc 路由回归失败"
    assert isinstance(result["finance_kb_case"], str) and result["finance_kb_case"].strip(), "finance_kb_search 路由未返回有效文本"
    assert result["online_annual_report_tool_schema"] is True, "未构建 online_annual_report_search tool schema"
    assert "比亚迪 2025 年营业收入为" in result["metric_case"], "metric_lookup 路由未返回结构化结果"
    assert "\"tool_name\": \"metric_trend_lookup\"" in result["metric_trend_case"], "metric_trend_lookup 路由未返回结构化 payload"
    assert "关联交易" in result["event_case"], "event_lookup 路由未返回结构化结果"
    assert "比亚迪股份有限公司" in result["glossary_case"], "glossary_lookup 路由未返回释义结果"
    assert "比亚迪 2025 年扣非净利润为" in result["table_metric_case"], "table_metric_lookup 路由未返回增强指标结果"
    assert result["unknown_case"] == UNKNOWN_TOOL_TEMPLATE.format(action_name="unknown"), "未知工具错误提示异常"
    assert any(item["function"]["name"] == "finance_kb_search" for item in result["tool_definitions"]), "未构建 finance_kb_search tool schema"
    assert any(item["function"]["name"] == "market_state_research" for item in result["tool_definitions"]), "未构建 market_state_research tool schema"
    assert any(item["function"]["name"] == "a_share_mcp_research" for item in result["tool_definitions"]), "未构建 a_share_mcp_research tool schema"
    assert any(item["function"]["name"] == "professional_research" for item in result["tool_definitions"]), "未构建 professional_research tool schema"


def print_dispatcher_smoke_test_result(result: Dict[str, Any]) -> None:
    """打印调度层测试结果。"""
    print("===== Dispatcher 调度测试 =====")
    print("calc_case:", result["calc_case"])
    print("finance_kb_case:", result["finance_kb_case"])
    print("metric_case:", result["metric_case"])
    print("metric_trend_case:", result["metric_trend_case"])
    print("event_case:", result["event_case"])
    print("glossary_case:", result["glossary_case"])
    print("table_metric_case:", result["table_metric_case"])
    print("unknown_case:", result["unknown_case"])
    print("tool_count:", len(result["tool_definitions"]))


if __name__ == "__main__":
    smoke_result = run_dispatcher_smoke_test()
    assert_dispatcher_smoke_test_passed(smoke_result)
    print_dispatcher_smoke_test_result(smoke_result)
