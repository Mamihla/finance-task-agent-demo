"""Shared constants and data contracts for the A-share MCP client."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_A_SHARE_MCP_SERVER_ROOT = PROJECT_ROOT / "vendor" / "a-share-mcp"
DEFAULT_A_SHARE_MCP_SERVER_PYTHON = DEFAULT_A_SHARE_MCP_SERVER_ROOT / ".venv" / "Scripts" / "python.exe"
DEFAULT_A_SHARE_MCP_TIMEOUT_SECONDS = 20.0
DEFAULT_A_SHARE_MCP_DETAIL_TIMEOUT_SECONDS = 45.0

MCP_STATUS_DISABLED = "disabled"
MCP_STATUS_NOT_CONFIGURED = "not_configured"
MCP_STATUS_OK = "ok"
MCP_STATUS_PARTIAL = "partial"
MCP_STATUS_TEMPORARY_FAILURE = "temporary_failure"

MCP_ANALYSIS_SOURCE = "a-share-mcp / Baostock"
SELL_SIDE_SECTION_TITLES = [
    "核心结论",
    "市场表现与交易特征",
    "财务质量与盈利能力",
    "业绩预告与经营信号",
    "风险提示与信息边界",
]
REPORT_DISCLAIMER = "以上内容属于专业数据增强结果，不构成投资建议。"
PROFESSIONAL_RESEARCH_ANALYSIS_TYPE = "professional_research"
PROFESSIONAL_RESEARCH_ANALYST_ORDER = [
    ("fundamental", "基本面分析师"),
    ("valuation_peer", "估值/同业分析师"),
    ("expectation_event", "预期差/事件分析师"),
    ("trading", "交易面分析师"),
]
PROFESSIONAL_RESEARCH_SECTION_TITLES = [
    "核心结论",
    "预期差",
    "盈利分析",
    "估值定位",
    "交易结构",
    "风险与验证点",
]
PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ORDER = [
    ("executive_conclusion", "核心结论"),
    ("expectation_gap", "预期差"),
    ("earnings_analysis", "盈利分析"),
    ("valuation_positioning", "估值定位"),
    ("trading_structure", "交易结构"),
    ("risks_and_validation", "风险与验证点"),
]
PROFESSIONAL_RESEARCH_SCHEMA_SECTION_SOURCE_TITLES = {
    "executive_conclusion": ["核心结论", "核心判断"],
    "expectation_gap": ["预期差", "预期差与事件催化"],
    "earnings_analysis": ["盈利分析", "基本面与经营质量"],
    "valuation_positioning": ["估值定位", "估值与同业定位"],
    "trading_structure": ["交易结构", "交易结构验证"],
    "risks_and_validation": ["风险与验证点", "风险与后续观察"],
}
PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ROLE_MAP = {
    "executive_conclusion": ["基本面分析师", "估值/同业分析师", "预期差/事件分析师", "交易面分析师"],
    "expectation_gap": ["预期差/事件分析师", "估值/同业分析师"],
    "earnings_analysis": ["基本面分析师"],
    "valuation_positioning": ["估值/同业分析师"],
    "trading_structure": ["交易面分析师"],
    "risks_and_validation": ["基本面分析师", "估值/同业分析师", "预期差/事件分析师", "交易面分析师"],
}
PROFESSIONAL_RESEARCH_CONDITIONAL_MARKERS = ["若", "如果", "一旦", "假如", "需警惕", "需关注", "否则"]
PROFESSIONAL_RESEARCH_PUBLIC_NOISE_MARKERS = [
    "quality_gaps",
    "未通过质检",
    "低可信参考",
    "thesis 过短",
    "正文不满足 2-3 段",
    "结构化跟踪为主",
    "数据包未提供",
    "数据包中未提供",
    "后续数据包",
    "未提供该字段",
    "字段缺失",
    "——不对",
    "不对，",
    "未提供 growth_data",
    "growth_data",
    "roe_avg",
    "peer_type",
    "signal_snapshot",
    "comparison_table",
    "must_use_facts",
    "forecast_count",
    "derived_valuation",
    "profit_reference",
    "chief_analyst_memo",
    "market_consensus",
    "analyst_forecast",
    "expectation_baseline",
    "Wind",
    "wind一致预期",
    "第一优先级",
    "第二优先级",
    "第三优先级",
    "第四优先级",
    "高优先级",
    "请裁决",
    "无法分析叙事",
    "基于数据包",
    "数据包约束",
    "建议后续补充",
]
PROFESSIONAL_RESEARCH_EXPECTATION_UNSUPPORTED_ATTRIBUTION_MARKERS = [
    "成本费用端",
    "成本或费用",
    "成本端",
    "费用端",
    "成本控制",
    "费用刚性",
    "固定成本",
    "规模效应",
    "行业平均",
    "高端化",
    "产品结构",
    "资本化政策",
    "库存消化",
    "补贴退坡",
    "减值压力",
]
PROFESSIONAL_RESEARCH_PROCESS_STYLE_MARKERS = [
    "综合四位分析师",
    "专业研报综合判断认为",
    "已整理完成",
    "重点覆盖",
    "继续跟踪价值",
    "流程说明",
]
PROFESSIONAL_RESEARCH_WEAK_MAIN_CLAUSE_MARKERS = [
    "继续跟踪",
    "继续观察",
    "继续关注",
    "仍待观察",
    "仍需验证",
    "资料有限",
    "信息有限",
    "数据缺口",
]
PROFESSIONAL_RESEARCH_BOUNDARY_TOKENS = {
    "基本面分析师": ["MACD", "RSI", "量比", "换手率", "PE", "PB", "预增", "催化"],
    "估值/同业分析师": ["MACD", "RSI", "业绩预告", "催化", "订单兑现"],
    "预期差/事件分析师": ["MACD", "RSI", "量比", "换手率", "PE", "PB", "ROE", "现金流/净利润"],
    "交易面分析师": ["ROE", "现金流/净利润", "预增", "催化", "同业对比", "同行估值", "政策", "订单", "业绩不及预期", "大盘系统性风险"],
}

FINANCIAL_METRIC_SPECS = [
    ("profit_roeAvg", "ROE均值", "pct"),
    ("cashflow_CFOToNP", "经营现金流/净利润", "ratio"),
    ("cashflow_CFOToOR", "经营现金流/营收", "pct"),
    ("growth_YOYNI", "净利润同比", "pct"),
    ("balance_liabilityToAsset", "资产负债率", "pct"),
]
PROFESSIONAL_RESEARCH_CONTROLLED_PEER_CANDIDATES = [
    {"code": "sh.601633", "name": "长城汽车", "industry": "C36汽车制造业"},
    {"code": "sz.000625", "name": "长安汽车", "industry": "C36汽车制造业"},
    {"code": "sh.601127", "name": "赛力斯", "industry": "C36汽车制造业"},
    {"code": "sh.601238", "name": "广汽集团", "industry": "C36汽车制造业"},
    {"code": "sh.600104", "name": "上汽集团", "industry": "C36汽车制造业", "peer_type": "traditional_peer"},
]
PROFESSIONAL_RESEARCH_LLM_TIMEOUT_SECONDS = 90.0
PROFESSIONAL_RESEARCH_EVENT_LIST_SYMBOLS = ["财务报告", "重大事项", "风险提示"]
PROFESSIONAL_RESEARCH_EXPECTATION_SIGNALS = {"超预期", "符合预期", "低于预期", "无法判断"}
PROFESSIONAL_RESEARCH_EVENT_LIST_CONCURRENCY = 8
PROFESSIONAL_RESEARCH_EVENT_DETAIL_CONCURRENCY = 5
PROFESSIONAL_RESEARCH_EVENT_LLM_CONCURRENCY = 3


@dataclass(frozen=True)
class AShareMCPConfig:
    enabled: bool
    server_root: Path
    server_python: Path
    timeout_seconds: float
    detail_timeout_seconds: float


@dataclass(frozen=True)
class MCPToolCall:
    name: str
    arguments: Dict[str, Any]


@dataclass(frozen=True)
class AShareMCPDependencies:
    llm_client: Callable[..., Dict[str, Any]]
    chief_chain_runner: Callable[[Dict[str, Dict[str, Any]]], Dict[str, Any]]
    notice_list_fetcher: Callable[..., List[Dict[str, Any]]]
    notice_detail_fetcher: Callable[..., Dict[str, Any]]
    env_loader: Callable[..., Any]


__all__ = [
    'PROJECT_ROOT',
    'DEFAULT_A_SHARE_MCP_SERVER_ROOT',
    'DEFAULT_A_SHARE_MCP_SERVER_PYTHON',
    'DEFAULT_A_SHARE_MCP_TIMEOUT_SECONDS',
    'DEFAULT_A_SHARE_MCP_DETAIL_TIMEOUT_SECONDS',
    'MCP_STATUS_DISABLED',
    'MCP_STATUS_NOT_CONFIGURED',
    'MCP_STATUS_OK',
    'MCP_STATUS_PARTIAL',
    'MCP_STATUS_TEMPORARY_FAILURE',
    'MCP_ANALYSIS_SOURCE',
    'SELL_SIDE_SECTION_TITLES',
    'REPORT_DISCLAIMER',
    'PROFESSIONAL_RESEARCH_ANALYSIS_TYPE',
    'PROFESSIONAL_RESEARCH_ANALYST_ORDER',
    'PROFESSIONAL_RESEARCH_SECTION_TITLES',
    'PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ORDER',
    'PROFESSIONAL_RESEARCH_SCHEMA_SECTION_SOURCE_TITLES',
    'PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ROLE_MAP',
    'PROFESSIONAL_RESEARCH_CONDITIONAL_MARKERS',
    'PROFESSIONAL_RESEARCH_PUBLIC_NOISE_MARKERS',
    'PROFESSIONAL_RESEARCH_EXPECTATION_UNSUPPORTED_ATTRIBUTION_MARKERS',
    'PROFESSIONAL_RESEARCH_PROCESS_STYLE_MARKERS',
    'PROFESSIONAL_RESEARCH_WEAK_MAIN_CLAUSE_MARKERS',
    'PROFESSIONAL_RESEARCH_BOUNDARY_TOKENS',
    'FINANCIAL_METRIC_SPECS',
    'PROFESSIONAL_RESEARCH_CONTROLLED_PEER_CANDIDATES',
    'PROFESSIONAL_RESEARCH_LLM_TIMEOUT_SECONDS',
    'PROFESSIONAL_RESEARCH_EVENT_LIST_SYMBOLS',
    'PROFESSIONAL_RESEARCH_EXPECTATION_SIGNALS',
    'PROFESSIONAL_RESEARCH_EVENT_LIST_CONCURRENCY',
    'PROFESSIONAL_RESEARCH_EVENT_DETAIL_CONCURRENCY',
    'PROFESSIONAL_RESEARCH_EVENT_LLM_CONCURRENCY',
    'AShareMCPConfig',
    'MCPToolCall',
    'AShareMCPDependencies',
]
