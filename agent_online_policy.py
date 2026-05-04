from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List

from finance.online_annual_report_service import is_online_annual_report_query_eligible
from finance.online_event_notice_service import is_online_related_party_query_eligible
from finance.online_notice_search_service import (
    is_online_forecast_notice_query_eligible,
    is_online_periodic_report_query_eligible,
)
from finance.stage2_config import STAGE1_STOCK_POOL
from tools.finance_tool_common import company_scope_error, find_company_mentions


ONLINE_TOOL_NAMES = {
    "online_annual_report_search",
    "online_periodic_report_search",
    "online_forecast_notice_search",
    "online_event_notice_search",
}
ONLINE_FAILURE_TOOL_STATUSES = {
    "annual_report_not_found",
    "notice_not_found",
    "query_not_eligible",
    "service_error",
}
FRESHNESS_OR_OFFICIAL_TOKENS = (
    "最新",
    "最近",
    "刚刚",
    "官方",
    "联网",
    "重新抓取",
    "重新获取",
)
NON_ANNOUNCEMENT_TOKENS = (
    "股价",
    "涨跌",
    "估值",
    "目标价",
    "投资建议",
    "买入",
    "卖出",
    "增持",
    "减持",
    "券商",
    "研报",
    "外部新闻",
    "新闻",
    "市场观点",
    "行情",
)
ANNUAL_REPORT_TOKENS = ("年报", "年度报告")
PERIODIC_REPORT_TOKENS = ("一季报", "第一季度报告", "半年报", "半年度报告", "三季报", "第三季度报告")
FORECAST_NOTICE_TOKENS = ("业绩预告", "业绩快报")
EVENT_NOTICE_TOKENS = ("关联交易",)
PERIODIC_LABELS = (
    "一季报",
    "第一季度报告",
    "半年报",
    "半年度报告",
    "三季报",
    "第三季度报告",
)


@dataclass(frozen=True)
class OnlinePolicyDecision:
    stage: str
    action: str
    reason: str = ""
    target_tool_name: str = ""
    target_query: str = ""
    retry_tool_name: str = ""
    retry_query: str = ""
    blocking_reason: str = ""
    policy_tags: List[str] = field(default_factory=list)

    def to_trace_fields(self, *, source_query: str = "") -> Dict[str, Any]:
        return {
            "network_policy_stage": self.stage,
            "network_policy_action": self.action,
            "network_policy_reason": self.reason,
            "network_policy_target_tool": self.target_tool_name,
            "network_policy_low_yield": self.action == "skip_online_low_yield",
            "network_policy_from_query": str(source_query or "").strip(),
            "network_policy_saved_online_attempt": self.action in {"skip_online_low_yield", "stop_after_online_failure"},
            "network_policy_tags": list(self.policy_tags),
        }


def normalize_query_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def contains_any_token(text: str, tokens: tuple[str, ...]) -> bool:
    query_text = str(text or "")
    return any(token in query_text for token in tokens)


def extract_primary_company_name(*texts: str) -> str:
    for text in texts:
        normalized_text = str(text or "")
        for company in STAGE1_STOCK_POOL.values():
            if company in normalized_text:
                return company
    return ""


def extract_all_year_values(*texts: str) -> List[str]:
    years: List[str] = []
    for text in texts:
        for year in re.findall(r"(20\d{2})", str(text or "")):
            if year not in years:
                years.append(year)
    return years


def detect_online_family_candidates(query: str) -> List[str]:
    query_text = str(query or "")
    families: List[str] = []
    has_periodic_report_tokens = contains_any_token(query_text, PERIODIC_REPORT_TOKENS)
    if contains_any_token(query_text, EVENT_NOTICE_TOKENS):
        families.append("online_event_notice_search")
    if contains_any_token(query_text, FORECAST_NOTICE_TOKENS):
        families.append("online_forecast_notice_search")
    if has_periodic_report_tokens:
        families.append("online_periodic_report_search")
    if "年度报告" in query_text or ("年报" in query_text and not has_periodic_report_tokens):
        families.append("online_annual_report_search")
    return families


def detect_periodic_label(query: str) -> str:
    query_text = str(query or "")
    for label in PERIODIC_LABELS:
        if label in query_text:
            if label in {"第一季度报告"}:
                return "一季报"
            if label in {"半年度报告"}:
                return "半年报"
            if label in {"第三季度报告"}:
                return "三季报"
            return label
    return ""


def detect_online_target_tool(query: str) -> str:
    families = detect_online_family_candidates(query)
    if len(families) != 1:
        return ""
    return families[0]


def query_has_freshness_or_official_intent(query: str) -> bool:
    return contains_any_token(query, FRESHNESS_OR_OFFICIAL_TOKENS)


def is_multi_period_query(query: str, target_tool_name: str) -> bool:
    year_values = extract_all_year_values(query)
    if len(year_values) > 1:
        return True
    if target_tool_name == "online_periodic_report_search":
        labels = [label for label in PERIODIC_LABELS if label in str(query or "")]
        normalized_labels = []
        for label in labels:
            if label in {"第一季度报告"}:
                label = "一季报"
            elif label in {"半年度报告"}:
                label = "半年报"
            elif label in {"第三季度报告"}:
                label = "三季报"
            if label not in normalized_labels:
                normalized_labels.append(label)
        return len(normalized_labels) > 1
    return False


def build_recommended_online_query(query: str, target_tool_name: str) -> str:
    normalized_query = normalize_query_text(query)
    company_name = extract_primary_company_name(normalized_query)
    year_values = extract_all_year_values(normalized_query)
    target_year = year_values[0] if year_values else ""

    if target_tool_name == "online_annual_report_search" and company_name and target_year:
        return "{} {} 年年报".format(company_name, target_year)
    if target_tool_name == "online_periodic_report_search" and company_name and target_year:
        label = detect_periodic_label(normalized_query)
        if label:
            return "{} {} 年{}".format(company_name, target_year, label)
    return normalized_query


def has_terminal_online_failure(
    run_trace: List[Dict[str, Any]],
    *,
    target_tool_name: str,
    target_query: str,
) -> bool:
    normalized_target_query = normalize_query_text(target_query)
    target_company = extract_primary_company_name(normalized_target_query)
    target_year = extract_all_year_values(normalized_target_query)
    target_year_value = target_year[0] if target_year else ""

    for item in run_trace:
        if item.get("type") != "tool_call":
            continue
        if str(item.get("tool_name", "")).strip() != str(target_tool_name or "").strip():
            continue
        evidence = item.get("evidence") or {}
        structured_payload = evidence.get("structured_payload") or {}
        tool_status = str(structured_payload.get("tool_status", "") or "").strip()
        if tool_status not in ONLINE_FAILURE_TOOL_STATUSES:
            continue

        prior_query = normalize_query_text(
            str(item.get("tool_input_normalized") or item.get("tool_input") or "")
        )
        if normalized_target_query and prior_query == normalized_target_query:
            return True

        prior_company = extract_primary_company_name(
            prior_query,
            str(structured_payload.get("company_name", "") or ""),
        )
        prior_year_values = extract_all_year_values(
            prior_query,
            str(structured_payload.get("report_year", "") or ""),
            str(structured_payload.get("query_year", "") or ""),
        )
        prior_year = prior_year_values[0] if prior_year_values else ""

        if target_company and prior_company != target_company:
            continue
        if target_year_value and prior_year and prior_year != target_year_value:
            continue
        if target_company and target_company == prior_company:
            return True
    return False


def detect_low_yield_reason(query: str, target_tool_name: str, run_trace: List[Dict[str, Any]]) -> str:
    normalized_query = normalize_query_text(query)
    if contains_any_token(normalized_query, NON_ANNOUNCEMENT_TOKENS):
        return "non_announcement_query"

    if company_scope_error(normalized_query):
        mentions = find_company_mentions(normalized_query)
        if mentions:
            return "company_out_of_scope"
        return "missing_company"

    if len(find_company_mentions(normalized_query)) > 1:
        return "multiple_companies"

    families = detect_online_family_candidates(normalized_query)
    if len(families) > 1:
        return "mixed_notice_families"

    if is_multi_period_query(normalized_query, target_tool_name):
        return "multiple_periods"

    if target_tool_name in {"online_annual_report_search", "online_periodic_report_search"}:
        if not extract_all_year_values(normalized_query):
            return "missing_year"

    if target_tool_name == "online_annual_report_search" and not contains_any_token(normalized_query, ANNUAL_REPORT_TOKENS):
        return "missing_annual_report_semantics"

    if target_tool_name == "online_periodic_report_search" and not contains_any_token(normalized_query, PERIODIC_REPORT_TOKENS):
        return "missing_periodic_report_semantics"

    if target_tool_name == "online_forecast_notice_search" and not contains_any_token(normalized_query, FORECAST_NOTICE_TOKENS):
        return "missing_forecast_notice_semantics"

    if target_tool_name == "online_event_notice_search" and not contains_any_token(normalized_query, EVENT_NOTICE_TOKENS):
        return "missing_event_notice_semantics"

    if target_tool_name == "online_annual_report_search" and not is_online_annual_report_query_eligible(normalized_query):
        return "query_not_eligible"
    if target_tool_name == "online_periodic_report_search" and not is_online_periodic_report_query_eligible(normalized_query):
        return "query_not_eligible"
    if target_tool_name == "online_forecast_notice_search" and not is_online_forecast_notice_query_eligible(normalized_query):
        return "query_not_eligible"
    if target_tool_name == "online_event_notice_search" and not is_online_related_party_query_eligible(normalized_query):
        return "query_not_eligible"

    if has_terminal_online_failure(
        run_trace,
        target_tool_name=target_tool_name,
        target_query=normalized_query,
    ):
        return "online_failure_already_observed"

    return ""


def should_force_online_first(user_query: str, target_tool_name: str, run_trace: List[Dict[str, Any]]) -> bool:
    if not query_has_freshness_or_official_intent(user_query):
        return False
    if any(item.get("type") == "tool_call" for item in run_trace):
        return False
    return bool(target_tool_name)


def decide_pre_tool_policy(
    *,
    user_query: str,
    planned_tool_name: str,
    planned_query: str,
    run_trace: List[Dict[str, Any]],
) -> OnlinePolicyDecision:
    target_tool_name = detect_online_target_tool(user_query)
    if target_tool_name and should_force_online_first(user_query, target_tool_name, run_trace):
        low_yield_reason = detect_low_yield_reason(user_query, target_tool_name, run_trace)
        if low_yield_reason and planned_tool_name in ONLINE_TOOL_NAMES:
            return OnlinePolicyDecision(
                stage="pre_tool",
                action="skip_online_low_yield",
                reason=low_yield_reason,
                target_tool_name=target_tool_name,
                target_query=build_recommended_online_query(user_query, target_tool_name),
                blocking_reason=low_yield_reason,
                policy_tags=["online_first_candidate", "low_yield"],
            )
        if planned_tool_name != target_tool_name:
            return OnlinePolicyDecision(
                stage="pre_tool",
                action="force_online_tool",
                reason="freshness_or_official_query_requires_online_first",
                target_tool_name=target_tool_name,
                target_query=build_recommended_online_query(user_query, target_tool_name),
                blocking_reason="online_first_required",
                policy_tags=["online_first", "freshness_or_official"],
            )

    if planned_tool_name in ONLINE_TOOL_NAMES:
        low_yield_reason = ""
        if not any(item.get("type") == "tool_call" for item in run_trace):
            low_yield_reason = detect_low_yield_reason(user_query, planned_tool_name, run_trace)
        if not low_yield_reason and has_terminal_online_failure(
            run_trace,
            target_tool_name=planned_tool_name,
            target_query=normalize_query_text(planned_query or user_query),
        ):
            low_yield_reason = "online_failure_already_observed"
        if low_yield_reason == "online_failure_already_observed":
            return OnlinePolicyDecision(
                stage="pre_tool",
                action="stop_after_online_failure",
                reason=low_yield_reason,
                target_tool_name=planned_tool_name,
                target_query=normalize_query_text(planned_query or user_query),
                blocking_reason=low_yield_reason,
                policy_tags=["terminal_online_failure"],
            )
        if low_yield_reason:
            return OnlinePolicyDecision(
                stage="pre_tool",
                action="skip_online_low_yield",
                reason=low_yield_reason,
                target_tool_name=planned_tool_name,
                target_query=normalize_query_text(planned_query or user_query),
                blocking_reason=low_yield_reason,
                policy_tags=["low_yield"],
            )

    return OnlinePolicyDecision(stage="pre_tool", action="allow")


def decide_post_tool_followup(
    *,
    user_query: str,
    current_tool_name: str,
    next_tool_name: str,
    next_tool_query: str,
    retry_tool_name: str = "",
    retry_query: str = "",
    blocking_reason: str = "",
    run_trace: List[Dict[str, Any]],
) -> OnlinePolicyDecision:
    target_query = normalize_query_text(next_tool_query or user_query)
    if next_tool_name in ONLINE_TOOL_NAMES:
        low_yield_reason = detect_low_yield_reason(target_query, next_tool_name, run_trace)
        if low_yield_reason == "online_failure_already_observed":
            return OnlinePolicyDecision(
                stage="post_tool",
                action="stop_after_online_failure",
                reason=low_yield_reason,
                target_tool_name=next_tool_name,
                target_query=target_query,
                retry_tool_name=retry_tool_name,
                retry_query=retry_query,
                blocking_reason=blocking_reason or low_yield_reason,
                policy_tags=["terminal_online_failure", current_tool_name],
            )
        if low_yield_reason:
            return OnlinePolicyDecision(
                stage="post_tool",
                action="skip_online_low_yield",
                reason=low_yield_reason,
                target_tool_name=next_tool_name,
                target_query=target_query,
                retry_tool_name=retry_tool_name,
                retry_query=retry_query,
                blocking_reason=blocking_reason or low_yield_reason,
                policy_tags=["low_yield", current_tool_name],
            )
        return OnlinePolicyDecision(
            stage="post_tool",
            action="force_online_tool",
            reason="tool_followup_requires_online_fetch",
            target_tool_name=next_tool_name,
            target_query=target_query,
            retry_tool_name=retry_tool_name,
            retry_query=retry_query,
            blocking_reason=blocking_reason,
            policy_tags=[current_tool_name, "online_followup"],
        )

    return OnlinePolicyDecision(stage="post_tool", action="allow")


def decide_post_online_success_retry(
    *,
    online_tool_name: str,
    retry_tool_name: str,
    retry_query: str,
    blocking_reason: str,
) -> OnlinePolicyDecision:
    return OnlinePolicyDecision(
        stage="post_tool",
        action="retry_local_tool",
        reason="required_online_data_cached",
        target_tool_name=online_tool_name,
        retry_tool_name=retry_tool_name,
        retry_query=normalize_query_text(retry_query),
        blocking_reason=blocking_reason,
        policy_tags=["online_success", retry_tool_name],
    )


__all__ = [
    "ONLINE_FAILURE_TOOL_STATUSES",
    "ONLINE_TOOL_NAMES",
    "OnlinePolicyDecision",
    "build_recommended_online_query",
    "decide_post_online_success_retry",
    "decide_post_tool_followup",
    "decide_pre_tool_policy",
    "detect_low_yield_reason",
    "detect_online_family_candidates",
    "detect_online_target_tool",
]
