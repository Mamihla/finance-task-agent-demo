"""面向 Agent 的年报联网获取工具。"""

from __future__ import annotations

import json
from typing import Any, Callable, Dict

from finance.metric_series_curator import invalidate_runtime_metric_series_curated_cache
from finance.online_annual_report_service import ensure_online_annual_report_for_query
from tools.finance_tool_common import invalidate_finance_tool_caches
from tools.online_tool_common import build_online_tool_payload


TOOL_NAME = "online_annual_report_search"
SUCCESS_OBSERVATION_TEMPLATE = "已从官方入口获取并缓存{company_name} {report_year} 年年报，后续请继续调用本地工具查询。"
INVALID_QUERY_MESSAGE = "年报联网获取失败，原因：查询内容必须是非空字符串，且需包含公司名和年份。"
QUERY_NOT_ELIGIBLE_MESSAGE = "年报联网获取仅支持股票池内公司 + 年份的年报问题，请提供明确公司名和年份。"


def _build_success_observation(company_name: str, report_year: str) -> str:
    return SUCCESS_OBSERVATION_TEMPLATE.format(
        company_name=str(company_name or "").strip(),
        report_year=str(report_year or "").strip(),
    )


def online_annual_report_search(query: str) -> str:
    return _online_annual_report_search_with_runner(query, ensure_online_annual_report_for_query)


def _online_annual_report_search_with_runner(
    query: str,
    runner: Callable[[str], Dict[str, Any]],
) -> str:
    if not isinstance(query, str) or not query.strip():
        return _build_payload(
            success=False,
            tool_status="invalid_query",
            planner_observation=INVALID_QUERY_MESSAGE,
            retry_hint="请提供股票池内公司名、年份和年报相关表述，例如“比亚迪 2025 年年报”。",
        )

    cleaned_query = query.strip()

    try:
        result = runner(cleaned_query)
    except Exception as exc:
        return _build_payload(
            success=False,
            tool_status="service_error",
            planner_observation="年报联网获取失败，原因：{}。".format(exc),
            retry_hint="请稍后重试，或改用更明确的公司名和年份。",
        )

    if not isinstance(result, dict):
        return _build_payload(
            success=False,
            tool_status="invalid_response",
            planner_observation="年报联网获取失败，原因：返回结果格式无效。",
            retry_hint="请稍后重试。",
        )

    success = bool(result.get("success"))
    tool_status = str(result.get("reason", "") or ("ok" if success else "invalid_query")).strip()
    company_name = str(result.get("company_name", "") or "").strip()
    report_year = str(result.get("report_year", "") or "").strip()
    cache_hit = bool(result.get("cache_hit"))
    selected_pages = list(result.get("selected_pages") or [])
    diagnostics = dict(result.get("diagnostics") or {})
    selected_document_title = str(
        diagnostics.get("selected_title")
        or result.get("announcement_title")
        or ""
    ).strip()

    if success:
        invalidate_finance_tool_caches()
        invalidate_runtime_metric_series_curated_cache()
        return _build_payload(
            success=True,
            tool_status="ok",
            planner_observation=_build_success_observation(company_name, report_year),
            company_name=company_name,
            report_year=report_year,
            cache_hit=cache_hit,
            selected_pages=selected_pages,
            selected_document_title=selected_document_title,
            online_fetch_reason="annual_report",
        )

    if tool_status == "query_not_eligible":
        planner_observation = QUERY_NOT_ELIGIBLE_MESSAGE
        retry_hint = "请改写成股票池内公司 + 年份的年报查询，例如“宁德时代 2025 年年报”。"
    elif tool_status == "annual_report_not_found":
        planner_observation = "未从官方入口找到{} {} 年年报。".format(company_name or "目标公司", report_year or "目标年份")
        retry_hint = "请确认公司名和年份是否正确。"
    else:
        planner_observation = "年报联网获取未成功，原因：{}。".format(tool_status or "unknown_error")
        retry_hint = "请稍后重试，或改用更明确的公司名和年份。"

    return _build_payload(
        success=False,
        tool_status=tool_status,
        planner_observation=planner_observation,
        company_name=company_name,
        report_year=report_year,
        cache_hit=cache_hit,
        selected_pages=selected_pages,
        selected_document_title=selected_document_title,
        retry_hint=retry_hint,
        online_fetch_reason="annual_report",
    )


def _build_payload(
    *,
    success: bool,
    tool_status: str,
    planner_observation: str,
    company_name: str = "",
    report_year: str = "",
    cache_hit: bool = False,
    selected_pages: list[Any] | None = None,
    selected_document_title: str = "",
    retry_hint: str = "",
    online_fetch_reason: str = "",
) -> str:
    return build_online_tool_payload(
        tool_name=TOOL_NAME,
        success=success,
        tool_status=tool_status,
        planner_observation=planner_observation,
        company_name=company_name,
        query_year=report_year,
        cache_hit=cache_hit,
        selected_pages=selected_pages,
        selected_document_title=selected_document_title,
        retry_hint=retry_hint,
        online_fetch_reason=online_fetch_reason,
        extra_fields={"report_year": str(report_year or "").strip()},
    )
