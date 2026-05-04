from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from agent_online_policy import (
    build_recommended_online_query,
    detect_low_yield_reason,
    detect_online_target_tool,
    query_has_freshness_or_official_intent,
)
from finance.online_annual_report_service import is_online_annual_report_query_eligible
from finance.online_notice_search_service import (
    is_online_forecast_notice_query_eligible,
    is_online_periodic_report_query_eligible,
)
from finance.stage2_config import A_SHARE_20_ANNUAL_STOCK_POOL, STAGE1_STOCK_POOL
from tools.finance_tool_common import extract_year
from tools.metric_tool import SUPPORTED_METRICS, UNSTABLE_METRICS, detect_metric_name
from tools.metric_trend_tool import is_annual_trend_analysis_query
from tools.table_metric_tool import SUPPORTED_TABLE_METRICS, detect_table_metric_name


ANNOUNCEMENT_EXCLUDE_TOKENS = (
    "股价",
    "涨跌",
    "估值",
    "目标价",
    "投资建议",
    "买入",
    "卖出",
    "增持",
    "减持",
    "研报",
    "券商",
    "行情",
    "外部新闻",
    "新闻",
    "市场观点",
)
GLOSSARY_TOKENS = ("释义", "定义", "简称", "指什么", "是什么意思", "含义", "本公司", "上市公司")
EVENT_TOKENS = ("关联交易",)
ANNUAL_TOKENS = ("年报", "年度报告")
PERIODIC_TOKENS = ("一季报", "第一季度报告", "半年报", "半年度报告", "三季报", "第三季度报告")
FORECAST_TOKENS = ("业绩预告", "业绩快报")
SUMMARY_TOKENS = ("摘要", "概括", "总结", "主要业务", "主营业务", "披露")
REASON_TOKENS = ("原因", "为何", "为什么")
TREND_TOKENS = ("趋势", "变化", "对比", "比较", "分析", "解读", "图")
PERIODIC_CANONICAL_LABELS = (
    ("第一季度报告", "一季报"),
    ("一季报", "一季报"),
    ("半年度报告", "半年报"),
    ("半年报", "半年报"),
    ("第三季度报告", "三季报"),
    ("三季报", "三季报"),
)
FINANCE_SIGNAL_TOKENS = (
    "公告",
    "年报",
    "年度报告",
    "一季报",
    "第一季度报告",
    "半年报",
    "半年度报告",
    "三季报",
    "第三季度报告",
    "业绩预告",
    "业绩快报",
    "营业收入",
    "归母净利润",
    "扣非净利润",
    "经营活动现金流",
    "资产负债率",
    "关联交易",
    "释义",
    "定义",
)
MARKET_STATE_TRIGGER_TOKENS = ("市场状况", "市场状态", "综合研判", "综合分析", "整体研判", "多维分析")
MARKET_STATE_SUPPORT_TOKENS = ("怎么看", "分析", "研判", "综合", "当前", "最近", "近期")
MARKET_STATE_DIMENSION_TOKENS = ("基本面", "公告", "事件", "技术面", "技术")
RESEARCH_EXCLUDE_TOKENS = ("股价", "估值", "目标价", "买入", "卖出", "持有", "投资建议", "指数", "大盘", "板块", "行业")
PROFESSIONAL_RESEARCH_TRIGGER_TOKENS = (
    "专业研报",
    "研报分析",
    "深度研究",
    "深度研报",
    "深研",
)
PROFESSIONAL_RESEARCH_COMPLEX_TOKENS = (
    "同业比较",
    "可比公司",
    "预期差",
    "核心驱动",
    "驱动拆解",
    "质量缺口",
    "风险提示",
)
ROUTE_PROTOTYPES: Dict[str, Sequence[str]] = {
    "finance_annual_highlight": (
        "比亚迪 2025 年年报重点是什么",
        "通威股份 2024 年年报经营重点",
        "宁德时代 2025 年年报主要亮点",
    ),
    "finance_periodic_highlight": (
        "阳光电源 2025 年半年报重点是什么",
        "隆基绿能 2025 年一季报重点",
        "德业股份 2025 年三季报经营重点",
    ),
    "finance_forecast_highlight": (
        "比亚迪 2025 年第一季度业绩预告重点是什么",
        "阳光电源 2025 年年度业绩预告重点",
        "通威股份 2025 年业绩快报重点",
    ),
    "metric_trend_lookup": (
        "比亚迪 2025 年年报趋势怎么看",
        "宁德时代 2024 年年报变化趋势",
        "隆基绿能 2023 年年报对比分析",
    ),
}
MARKET_STATE_TRIGGER_KEYWORDS = ("市场状况", "市场状态", "综合研判", "综合分析", "整体研判", "多维分析")
MARKET_STATE_SUPPORT_KEYWORDS = ("怎么看", "分析", "研判", "综合", "当前", "最近", "近期")
MARKET_STATE_DIMENSION_KEYWORDS = ("基本面", "公告", "事件", "技术面", "技术")
MARKET_STATE_EXCLUDE_TOKENS = (
    "股价",
    "涨跌",
    "行情",
    "买入",
    "卖出",
    "持有",
    "目标价",
    "投资建议",
    "仓位",
    "估值",
    "指数",
    "大盘",
    "板块",
    "行业",
)
A_SHARE_MCP_TRIGGER_KEYWORDS = ("mcp", "baostock", "a-share-mcp", "bao stock")
A_SHARE_MCP_SUPPORT_KEYWORDS = ("更专业", "专业数据", "A股", "a股", "A 股", "a 股")
A_SHARE_MCP_EXCLUDE_TOKENS = ("股价", "涨跌", "行情", "买入", "卖出", "持有", "目标价", "投资建议", "仓位")
PROFESSIONAL_RESEARCH_TRIGGER_KEYWORDS = ("专业研报", "研报分析", "深度研究", "深度研报", "深研")
PROFESSIONAL_RESEARCH_COMPLEX_SIGNAL_KEYWORDS = (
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
)
PROFESSIONAL_RESEARCH_EXCLUDE_TOKENS = ("股价", "涨跌", "行情", "买入", "卖出", "持有", "目标价", "投资建议", "仓位")
LOCAL_FINANCE_COMPANIES = list(A_SHARE_20_ANNUAL_STOCK_POOL.values())
STRUCTURED_FINANCE_COMPANIES = list(STAGE1_STOCK_POOL.values())


@dataclass(frozen=True)
class RoutingDecision:
    route_status: str
    primary_tool_name: str
    online_policy: str
    canonical_query: str
    company_name: str = ""
    time_scope: str = ""
    notice_family: str = ""
    reason_code: str = ""
    router_source: str = "rules"
    router_confidence: float = 1.0
    preferred_local_tool_name: str = ""
    preferred_local_query: str = ""
    policy_tags: List[str] = field(default_factory=list)

    def to_trace_fields(self) -> Dict[str, object]:
        return {
            "router_route_status": self.route_status,
            "router_primary_tool": self.primary_tool_name,
            "router_online_policy": self.online_policy,
            "router_canonical_query": self.canonical_query,
            "router_company_name": self.company_name,
            "router_time_scope": self.time_scope,
            "router_notice_family": self.notice_family,
            "router_reason_code": self.reason_code,
            "router_source": self.router_source,
            "router_confidence": self.router_confidence,
            "router_preferred_local_tool": self.preferred_local_tool_name,
            "router_preferred_local_query": self.preferred_local_query,
            "router_policy_tags": list(self.policy_tags),
        }


def normalize_query_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def find_local_company_mentions(query: str) -> List[str]:
    return [company for company in LOCAL_FINANCE_COMPANIES if company in query]


def local_company_scope_error(query: str) -> Optional[str]:
    mentions = find_local_company_mentions(query)
    if mentions:
        return None
    supported_text = "、".join(LOCAL_FINANCE_COMPANIES)
    return "请在问题中明确股票池内公司名称。当前支持：{}。".format(supported_text)


def detect_primary_company_name(query: str) -> str:
    mentions = find_local_company_mentions(query)
    return mentions[0] if len(mentions) == 1 else ""


def extract_time_scope_text(query: str) -> str:
    normalized_query = normalize_query_text(query)
    for pattern in [
        r"(20\d{2}\s*年\s*第[一二三四1-4]\s*季度)",
        r"(20\d{2}\s*年\s*(?:上半年|半年报|半年度报告|三季报|第三季度报告|一季报|第一季度报告|年报|年度报告|年度))",
        r"(20\d{2}\s*年)",
    ]:
        match = re.search(pattern, normalized_query)
        if match:
            return normalize_query_text(match.group(1))
    return ""


def ordered_metric_names(query: str) -> List[str]:
    matches: List[Tuple[int, str]] = []
    seen = set()
    query_text = str(query or "")
    search_space: List[Tuple[str, Sequence[str]]] = [
        ("扣非净利润", SUPPORTED_TABLE_METRICS["扣非净利润"]),
        *[(metric_name, aliases) for metric_name, aliases in list(UNSTABLE_METRICS.items()) + list(SUPPORTED_METRICS.items())],
    ]
    for metric_name, aliases in search_space:
        earliest_index: Optional[int] = None
        for alias in aliases:
            if alias == "净利润":
                match = re.search(r"(?<!扣非)净利润", query_text)
                if not match:
                    continue
                index = match.start()
            else:
                index = query_text.find(alias)
                if index < 0:
                    continue
            if earliest_index is None or index < earliest_index:
                earliest_index = index
        if earliest_index is None or metric_name in seen:
            continue
        seen.add(metric_name)
        matches.append((earliest_index, metric_name))
    matches.sort(key=lambda item: item[0])
    return [metric_name for _, metric_name in matches]


def detect_periodic_label(query: str) -> str:
    query_text = str(query or "")
    for raw_label, canonical_label in PERIODIC_CANONICAL_LABELS:
        if raw_label in query_text:
            return canonical_label
    return ""


def detect_notice_family(query: str) -> str:
    query_text = str(query or "")
    if any(token in query_text for token in EVENT_TOKENS):
        return "event"
    if any(token in query_text for token in FORECAST_TOKENS):
        return "forecast"
    if any(token in query_text for token in PERIODIC_TOKENS):
        return "periodic"
    if any(token in query_text for token in ANNUAL_TOKENS):
        return "annual"
    return ""


def _char_bigrams(text: str) -> set[str]:
    compact = re.sub(r"\s+", "", str(text or ""))
    if len(compact) < 2:
        return {compact} if compact else set()
    return {compact[index : index + 2] for index in range(len(compact) - 1)}


def semantic_similarity(left: str, right: str) -> float:
    left_tokens = _char_bigrams(left)
    right_tokens = _char_bigrams(right)
    if not left_tokens or not right_tokens:
        return 0.0
    overlap = len(left_tokens & right_tokens)
    union = len(left_tokens | right_tokens)
    return overlap / union if union else 0.0


def semantic_route(query: str, candidates: Sequence[str]) -> Tuple[str, float]:
    best_label = ""
    best_score = 0.0
    for candidate in candidates:
        prototypes = ROUTE_PROTOTYPES.get(candidate, ())
        if not prototypes:
            continue
        score = max(semantic_similarity(query, prototype) for prototype in prototypes)
        if score > best_score:
            best_label = candidate
            best_score = score
    return best_label, best_score


def build_finance_kb_canonical_query(query: str, *, family: str, company_name: str, time_scope: str) -> str:
    normalized_query = normalize_query_text(query)
    if family == "forecast":
        suffix = "原因" if any(token in normalized_query for token in REASON_TOKENS) else "重点"
        period_text = time_scope or extract_time_scope_text(normalized_query)
        forecast_subject = "{} 业绩预告".format(period_text).strip()
        return normalize_query_text("{} {} {}".format(company_name, forecast_subject, suffix))
    if family == "periodic":
        label = detect_periodic_label(normalized_query) or time_scope
        suffix = "重点"
        return normalize_query_text("{} {} {}".format(company_name, label, suffix))
    if family == "annual":
        if any(token in normalized_query for token in SUMMARY_TOKENS):
            if "主要业务" in normalized_query or "主营业务" in normalized_query:
                return normalize_query_text("{} {} 年报 主要业务".format(company_name, extract_year(normalized_query) or ""))
            return normalize_query_text("{} {} 年报 摘要".format(company_name, extract_year(normalized_query) or ""))
        return normalize_query_text("{} {} 年报重点".format(company_name, extract_year(normalized_query) or ""))
    return normalize_query_text(query)


def build_metric_canonical_query(company_name: str, year_text: str, metric_names: Sequence[str]) -> str:
    return normalize_query_text(" ".join([company_name, year_text, *metric_names]))


def is_annual20x3_expanded_company(company_name: str) -> bool:
    return company_name in A_SHARE_20_ANNUAL_STOCK_POOL.values() and company_name not in STAGE1_STOCK_POOL.values()


def build_annual20x3_metric_kb_query(company_name: str, year_text: str, metric_names: Sequence[str]) -> str:
    return normalize_query_text(" ".join([company_name, year_text, "年报", *metric_names]))


def build_route_for_annual20x3_metric_query(query: str, company_name: str, year_text: str) -> Optional[RoutingDecision]:
    if not company_name or not year_text or not is_annual20x3_expanded_company(company_name):
        return None
    metric_names = ordered_metric_names(query)
    if not metric_names:
        table_metric_name = detect_table_metric_name(query)
        if table_metric_name:
            metric_names = [table_metric_name]
    if not metric_names:
        metric_name = detect_metric_name(query)
        if metric_name:
            metric_names = [metric_name]
    if not metric_names:
        return None

    canonical_query = build_annual20x3_metric_kb_query(company_name, year_text, metric_names)
    return RoutingDecision(
        route_status="routable",
        primary_tool_name="finance_kb_search",
        online_policy="local_first",
        canonical_query=canonical_query,
        company_name=company_name,
        time_scope=year_text,
        notice_family="annual",
        reason_code="annual_20x3_metric_query",
        router_source="rules",
        router_confidence=0.98,
        preferred_local_tool_name="finance_kb_search",
        preferred_local_query=canonical_query,
        policy_tags=["annual_20x3", "metric", "kb"],
    )


def build_route_for_direct_metrics(query: str, company_name: str, year_text: str) -> Optional[RoutingDecision]:
    metric_names = ordered_metric_names(query)
    if len(metric_names) >= 2 and year_text:
        canonical_query = build_metric_canonical_query(company_name, year_text, metric_names)
        return RoutingDecision(
            route_status="routable",
            primary_tool_name="multi_metric_lookup",
            online_policy="local_first",
            canonical_query=canonical_query,
            company_name=company_name,
            time_scope=year_text,
            notice_family="metric",
            reason_code="multi_metric_query",
            router_source="rules",
            router_confidence=1.0,
            preferred_local_tool_name="multi_metric_lookup",
            preferred_local_query=canonical_query,
            policy_tags=["metric", "multi_metric"],
        )

    table_metric_name = detect_table_metric_name(query)
    if table_metric_name == "扣非净利润" and year_text:
        canonical_query = build_metric_canonical_query(company_name, year_text, [table_metric_name])
        return RoutingDecision(
            route_status="routable",
            primary_tool_name="table_metric_lookup",
            online_policy="local_first",
            canonical_query=canonical_query,
            company_name=company_name,
            time_scope=year_text,
            notice_family="metric",
            reason_code="table_metric_query",
            router_source="rules",
            router_confidence=1.0,
            preferred_local_tool_name="table_metric_lookup",
            preferred_local_query=canonical_query,
            policy_tags=["metric", "table_metric"],
        )

    metric_name = detect_metric_name(query)
    if metric_name and year_text:
        canonical_query = build_metric_canonical_query(company_name, year_text, [metric_name])
        return RoutingDecision(
            route_status="routable",
            primary_tool_name="metric_lookup",
            online_policy="local_first",
            canonical_query=canonical_query,
            company_name=company_name,
            time_scope=year_text,
            notice_family="metric",
            reason_code="single_metric_query",
            router_source="rules",
            router_confidence=1.0,
            preferred_local_tool_name="metric_lookup",
            preferred_local_query=canonical_query,
            policy_tags=["metric"],
        )
    return None


def build_abstain_decision(reason_code: str) -> RoutingDecision:
    return RoutingDecision(
        route_status="abstain",
        primary_tool_name="",
        online_policy="no_online",
        canonical_query="",
        reason_code=reason_code,
        router_source="rules",
        router_confidence=1.0,
        policy_tags=["abstain", reason_code],
    )


def build_local_research_decision(
    *,
    query: str,
    company_name: str,
    tool_name: str,
    reason_code: str,
    policy_tag: str,
) -> RoutingDecision:
    normalized_query = normalize_query_text(query)
    return RoutingDecision(
        route_status="routable",
        primary_tool_name=tool_name,
        online_policy="no_online",
        canonical_query=normalized_query,
        company_name=company_name,
        reason_code=reason_code,
        preferred_local_tool_name=tool_name,
        preferred_local_query=normalized_query,
        policy_tags=[policy_tag],
    )


def is_market_state_research_query(query: str, company_name: str) -> bool:
    query_text = str(query or "").strip()
    if not query_text or not company_name:
        return False
    if any(token in query_text for token in RESEARCH_EXCLUDE_TOKENS):
        return False
    if build_route_for_direct_metrics(query_text, company_name, extract_year(query_text) or "") is not None:
        return False
    if is_annual_trend_analysis_query(query_text):
        return False
    if any(token in query_text for token in MARKET_STATE_TRIGGER_TOKENS):
        return True
    dimension_hits = sum(1 for token in MARKET_STATE_DIMENSION_TOKENS if token in query_text)
    if dimension_hits >= 2 and any(token in query_text for token in MARKET_STATE_SUPPORT_TOKENS):
        return True
    return (
        ("怎么看" in query_text or "综合" in query_text)
        and "市场" in query_text
        and any(token in query_text for token in ("当前", "近期", "最近"))
    )


def is_professional_research_query(query: str, company_name: str) -> bool:
    query_text = str(query or "").strip()
    if not query_text or not company_name:
        return False
    if any(token in query_text for token in RESEARCH_EXCLUDE_TOKENS):
        return False
    if build_route_for_direct_metrics(query_text, company_name, extract_year(query_text) or "") is not None:
        return False
    complex_hits = sum(1 for token in PROFESSIONAL_RESEARCH_COMPLEX_TOKENS if token in query_text)
    if complex_hits < 2 and not (
        complex_hits >= 1 and any(token in query_text for token in PROFESSIONAL_RESEARCH_TRIGGER_TOKENS)
    ):
        return False
    return any(token in query_text for token in PROFESSIONAL_RESEARCH_TRIGGER_TOKENS) or any(
        token in query_text for token in ("同业比较", "可比公司", "预期差")
    )


def looks_like_finance_or_announcement_query(query: str) -> bool:
    query_text = str(query or "")
    if find_local_company_mentions(query_text):
        return True
    if any(token in query_text for token in FINANCE_SIGNAL_TOKENS):
        return True
    if detect_metric_name(query_text) or detect_table_metric_name(query_text):
        return True
    return is_annual_trend_analysis_query(query_text)


def build_research_tool_decision(
    query: str,
    *,
    company_name: str,
    year_text: str,
) -> Optional[RoutingDecision]:
    normalized_query = normalize_query_text(query)
    if not normalized_query or not company_name:
        return None
    if company_name not in STRUCTURED_FINANCE_COMPANIES:
        return None
    if build_route_for_direct_metrics(normalized_query, company_name, year_text) is not None:
        return None

    lower_query = normalized_query.lower()
    complex_hits = sum(
        1 for keyword in PROFESSIONAL_RESEARCH_COMPLEX_SIGNAL_KEYWORDS if keyword in normalized_query
    )
    professional_signal = (
        complex_hits >= 2
        or (
            complex_hits >= 1
            and any(keyword in normalized_query for keyword in PROFESSIONAL_RESEARCH_TRIGGER_KEYWORDS)
        )
    )
    if (
        professional_signal
        and any(keyword in normalized_query for keyword in PROFESSIONAL_RESEARCH_TRIGGER_KEYWORDS)
        and not any(keyword in normalized_query for keyword in PROFESSIONAL_RESEARCH_EXCLUDE_TOKENS)
    ):
        return RoutingDecision(
            route_status="routable",
            primary_tool_name="professional_research",
            online_policy="local_first",
            canonical_query=normalized_query,
            company_name=company_name,
            time_scope=year_text,
            notice_family="professional_research",
            reason_code="professional_research_query",
            router_source="rules",
            router_confidence=0.98,
            preferred_local_tool_name="professional_research",
            preferred_local_query=normalized_query,
            policy_tags=["professional_research"],
        )

    if (
        not any(keyword in normalized_query for keyword in MARKET_STATE_EXCLUDE_TOKENS)
        and (
            any(keyword in normalized_query for keyword in MARKET_STATE_TRIGGER_KEYWORDS)
            or (
                sum(1 for keyword in MARKET_STATE_DIMENSION_KEYWORDS if keyword in normalized_query) >= 2
                and any(keyword in normalized_query for keyword in MARKET_STATE_SUPPORT_KEYWORDS)
            )
            or (
                ("怎么看" in normalized_query or "综合" in normalized_query)
                and "市场" in normalized_query
                and any(token in normalized_query for token in ("当前", "近期", "最近"))
            )
        )
    ):
        return RoutingDecision(
            route_status="routable",
            primary_tool_name="market_state_research",
            online_policy="local_first",
            canonical_query=normalized_query,
            company_name=company_name,
            time_scope=year_text,
            notice_family="market_state",
            reason_code="market_state_query",
            router_source="rules",
            router_confidence=0.98,
            preferred_local_tool_name="market_state_research",
            preferred_local_query=normalized_query,
            policy_tags=["market_state"],
        )

    if not any(keyword in normalized_query for keyword in A_SHARE_MCP_EXCLUDE_TOKENS) and (
        any(keyword in lower_query for keyword in A_SHARE_MCP_TRIGGER_KEYWORDS)
        or (
            "更专业" in normalized_query
            and any(keyword in normalized_query for keyword in A_SHARE_MCP_SUPPORT_KEYWORDS)
        )
    ):
        return RoutingDecision(
            route_status="routable",
            primary_tool_name="a_share_mcp_research",
            online_policy="local_first",
            canonical_query=normalized_query,
            company_name=company_name,
            time_scope=year_text,
            notice_family="a_share_mcp",
            reason_code="a_share_mcp_query",
            router_source="rules",
            router_confidence=0.96,
            preferred_local_tool_name="a_share_mcp_research",
            preferred_local_query=normalized_query,
            policy_tags=["a_share_mcp"],
        )

    return None


def route_query(user_query: str) -> RoutingDecision:
    normalized_query = normalize_query_text(user_query)
    company_mentions = find_local_company_mentions(normalized_query)
    company_name = detect_primary_company_name(normalized_query)
    year_text = extract_year(normalized_query) or ""
    time_scope = extract_time_scope_text(normalized_query)
    notice_family = detect_notice_family(normalized_query)
    explicit_freshness = query_has_freshness_or_official_intent(normalized_query)

    if not normalized_query:
        return build_abstain_decision("empty_query")
    if len(company_mentions) > 1:
        return build_abstain_decision("multiple_companies")
    research_tool_decision = build_research_tool_decision(
        normalized_query,
        company_name=company_name,
        year_text=year_text,
    )
    if research_tool_decision is not None:
        return research_tool_decision
    if any(token in normalized_query for token in ANNOUNCEMENT_EXCLUDE_TOKENS):
        return build_abstain_decision("non_announcement_query")
    if not looks_like_finance_or_announcement_query(normalized_query):
        return build_abstain_decision("non_finance_query")
    scope_error = local_company_scope_error(normalized_query)
    if scope_error:
        return build_abstain_decision("company_out_of_scope" if company_mentions else "missing_company")

    if any(token in normalized_query for token in ANNOUNCEMENT_EXCLUDE_TOKENS):
        return build_abstain_decision("non_announcement_query")

    annual20x3_metric_route = build_route_for_annual20x3_metric_query(normalized_query, company_name, year_text)
    if annual20x3_metric_route is not None:
        return annual20x3_metric_route

    direct_metric_route = build_route_for_direct_metrics(normalized_query, company_name, year_text)
    if direct_metric_route is not None:
        if explicit_freshness and notice_family == "annual" and year_text:
            online_query = build_recommended_online_query("{} {} 年年报".format(company_name, year_text), "online_annual_report_search")
            return RoutingDecision(
                route_status="routable",
                primary_tool_name="online_annual_report_search",
                online_policy="online_first",
                canonical_query=online_query,
                company_name=company_name,
                time_scope=year_text,
                notice_family="annual",
                reason_code="freshness_metric_requires_online_annual",
                router_source="hybrid",
                router_confidence=0.96,
                preferred_local_tool_name=direct_metric_route.primary_tool_name,
                preferred_local_query=direct_metric_route.canonical_query,
                policy_tags=["metric", "online_first", "annual_refresh"],
            )
        return direct_metric_route

    if any(token in normalized_query for token in GLOSSARY_TOKENS):
        online_policy = "no_online" if not year_text else "local_first"
        return RoutingDecision(
            route_status="routable",
            primary_tool_name="glossary_lookup",
            online_policy=online_policy,
            canonical_query=normalized_query,
            company_name=company_name,
            time_scope=year_text,
            notice_family="glossary",
            reason_code="glossary_query",
            router_source="rules",
            router_confidence=0.99,
            preferred_local_tool_name="glossary_lookup",
            preferred_local_query=normalized_query,
            policy_tags=["glossary"],
        )

    if any(token in normalized_query for token in EVENT_TOKENS):
        local_query = normalized_query
        if explicit_freshness:
            online_query = build_recommended_online_query(local_query, "online_event_notice_search")
            return RoutingDecision(
                route_status="routable",
                primary_tool_name="online_event_notice_search",
                online_policy="online_first",
                canonical_query=online_query,
                company_name=company_name,
                time_scope=time_scope,
                notice_family="event",
                reason_code="fresh_event_query",
                router_source="rules",
                router_confidence=0.99,
                preferred_local_tool_name="event_lookup",
                preferred_local_query=local_query,
                policy_tags=["event", "online_first"],
            )
        return RoutingDecision(
            route_status="routable",
            primary_tool_name="event_lookup",
            online_policy="local_first",
            canonical_query=local_query,
            company_name=company_name,
            time_scope=time_scope,
            notice_family="event",
            reason_code="event_query",
            router_source="rules",
            router_confidence=0.99,
            preferred_local_tool_name="event_lookup",
            preferred_local_query=local_query,
            policy_tags=["event"],
        )

    if is_annual_trend_analysis_query(normalized_query) and any(
        token in normalized_query for token in TREND_TOKENS
    ):
        if explicit_freshness and year_text:
            online_query = build_recommended_online_query("{} {} 年年报".format(company_name, year_text), "online_annual_report_search")
            return RoutingDecision(
                route_status="routable",
                primary_tool_name="online_annual_report_search",
                online_policy="online_first",
                canonical_query=online_query,
                company_name=company_name,
                time_scope=year_text,
                notice_family="annual",
                reason_code="fresh_trend_query",
                router_source="hybrid",
                router_confidence=0.94,
                preferred_local_tool_name="metric_trend_lookup",
                preferred_local_query=normalized_query,
                policy_tags=["trend", "online_first"],
            )
        return RoutingDecision(
            route_status="routable",
            primary_tool_name="metric_trend_lookup",
            online_policy="local_first",
            canonical_query=normalized_query,
            company_name=company_name,
            time_scope=year_text,
            notice_family="trend",
            reason_code="trend_query",
            router_source="rules",
            router_confidence=0.98,
            preferred_local_tool_name="metric_trend_lookup",
            preferred_local_query=normalized_query,
            policy_tags=["trend"],
        )

    target_online_tool = detect_online_target_tool(normalized_query)
    if target_online_tool == "online_periodic_report_search":
        label = detect_periodic_label(normalized_query)
        local_query = build_finance_kb_canonical_query(
            normalized_query,
            family="periodic",
            company_name=company_name,
            time_scope=label or time_scope,
        )
        if not year_text:
            return build_abstain_decision("missing_year")
        online_policy = "online_first" if explicit_freshness and not detect_low_yield_reason(normalized_query, target_online_tool, []) else "local_first"
        if online_policy == "online_first":
            online_query = build_recommended_online_query(normalized_query, target_online_tool)
            return RoutingDecision(
                route_status="routable",
                primary_tool_name=target_online_tool,
                online_policy=online_policy,
                canonical_query=online_query,
                company_name=company_name,
                time_scope=time_scope or label,
                notice_family="periodic",
                reason_code="fresh_periodic_query",
                router_source="rules",
                router_confidence=0.98,
                preferred_local_tool_name="finance_kb_search",
                preferred_local_query=local_query,
                policy_tags=["periodic", "online_first"],
            )
        return RoutingDecision(
            route_status="routable",
            primary_tool_name="finance_kb_search",
            online_policy=online_policy,
            canonical_query=local_query,
            company_name=company_name,
            time_scope=time_scope or label,
            notice_family="periodic",
            reason_code="periodic_report_query",
            router_source="rules",
            router_confidence=0.98,
            preferred_local_tool_name="finance_kb_search",
            preferred_local_query=local_query,
            policy_tags=["periodic"],
        )

    if target_online_tool == "online_forecast_notice_search":
        local_query = build_finance_kb_canonical_query(
            normalized_query,
            family="forecast",
            company_name=company_name,
            time_scope=time_scope,
        )
        online_policy = "online_first" if explicit_freshness and is_online_forecast_notice_query_eligible(normalized_query) else "local_first"
        if online_policy == "online_first":
            online_query = build_recommended_online_query(normalized_query, target_online_tool)
            return RoutingDecision(
                route_status="routable",
                primary_tool_name=target_online_tool,
                online_policy=online_policy,
                canonical_query=online_query,
                company_name=company_name,
                time_scope=time_scope or year_text,
                notice_family="forecast",
                reason_code="fresh_forecast_query",
                router_source="rules",
                router_confidence=0.98,
                preferred_local_tool_name="finance_kb_search",
                preferred_local_query=local_query,
                policy_tags=["forecast", "online_first"],
            )
        return RoutingDecision(
            route_status="routable",
            primary_tool_name="finance_kb_search",
            online_policy=online_policy,
            canonical_query=local_query,
            company_name=company_name,
            time_scope=time_scope or year_text,
            notice_family="forecast",
            reason_code="forecast_notice_query",
            router_source="rules",
            router_confidence=0.98,
            preferred_local_tool_name="finance_kb_search",
            preferred_local_query=local_query,
            policy_tags=["forecast"],
        )

    if target_online_tool == "online_annual_report_search" or any(token in normalized_query for token in ANNUAL_TOKENS):
        canonical_local_query = build_finance_kb_canonical_query(
            normalized_query,
            family="annual",
            company_name=company_name,
            time_scope=time_scope or year_text,
        )
        semantic_label = ""
        semantic_score = 0.0
        if any(token in normalized_query for token in TREND_TOKENS):
            semantic_label, semantic_score = semantic_route(
                normalized_query,
                ["finance_annual_highlight", "metric_trend_lookup"],
            )
        local_tool_name = "metric_trend_lookup" if semantic_label == "metric_trend_lookup" and semantic_score >= 0.18 else "finance_kb_search"
        local_query = normalized_query if local_tool_name == "metric_trend_lookup" else canonical_local_query
        router_source = "hybrid" if semantic_label else "rules"
        router_confidence = round(max(semantic_score, 0.92 if router_source == "hybrid" else 0.97), 3)
        if not year_text:
            return build_abstain_decision("missing_year")
        online_policy = "online_first" if explicit_freshness and is_online_annual_report_query_eligible(normalized_query) else "local_first"
        if online_policy == "online_first":
            online_query = build_recommended_online_query("{} {} 年年报".format(company_name, year_text), "online_annual_report_search")
            return RoutingDecision(
                route_status="routable",
                primary_tool_name="online_annual_report_search",
                online_policy=online_policy,
                canonical_query=online_query,
                company_name=company_name,
                time_scope=time_scope or year_text,
                notice_family="annual",
                reason_code="fresh_annual_query",
                router_source=router_source,
                router_confidence=router_confidence,
                preferred_local_tool_name=local_tool_name,
                preferred_local_query=local_query,
                policy_tags=["annual", "online_first"],
            )
        return RoutingDecision(
            route_status="routable",
            primary_tool_name=local_tool_name,
            online_policy=online_policy,
            canonical_query=local_query,
            company_name=company_name,
            time_scope=time_scope or year_text,
            notice_family="annual",
            reason_code="annual_report_query",
            router_source=router_source,
            router_confidence=router_confidence,
            preferred_local_tool_name=local_tool_name,
            preferred_local_query=local_query,
            policy_tags=["annual"],
        )

    return build_abstain_decision("unclassified_query")


__all__ = ["RoutingDecision", "route_query"]
