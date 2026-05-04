"""Explicit online periodic-report fetch tool."""

from __future__ import annotations

from typing import Any, Callable, Dict

from finance.online_notice_search_service import ensure_online_periodic_report_for_query
from tools.finance_tool_common import invalidate_finance_tool_caches
from tools.online_tool_common import build_online_tool_payload


TOOL_NAME = "online_periodic_report_search"


def online_periodic_report_search(query: str) -> str:
    return _online_periodic_report_search_with_runner(query, ensure_online_periodic_report_for_query)


def _online_periodic_report_search_with_runner(
    query: str,
    runner: Callable[[str], Dict[str, Any]],
) -> str:
    if not isinstance(query, str) or not query.strip():
        return build_online_tool_payload(
            tool_name=TOOL_NAME,
            success=False,
            tool_status="invalid_query",
            planner_observation="定期报告联网获取失败，原因：查询内容必须是非空字符串。",
            retry_hint="请提供股票池内公司名、年份和明确的定期报告类型，例如“比亚迪 2025 年半年报”。",
            online_fetch_reason="periodic_report",
        )

    cleaned_query = query.strip()
    try:
        result = runner(cleaned_query)
    except Exception as exc:
        return build_online_tool_payload(
            tool_name=TOOL_NAME,
            success=False,
            tool_status="service_error",
            planner_observation="定期报告联网获取失败，原因：{}。".format(exc),
            retry_hint="请稍后重试。",
            online_fetch_reason="periodic_report",
        )

    success = bool(result.get("success"))
    tool_status = str(result.get("reason", "") or ("ok" if success else "invalid_response")).strip()
    company_name = str(result.get("company_name", "") or "").strip()
    query_year = str(result.get("query_year", "") or "").strip()
    period_label = str(result.get("period_label", "") or "").strip()
    selected_document_title = str(result.get("selected_document_title", "") or "").strip()
    if success:
        invalidate_finance_tool_caches()
        planner_observation = "已从官方入口获取并缓存{} {} {}，后续请继续调用本地工具查询。".format(
            company_name or "目标公司",
            query_year,
            period_label or "定期报告",
        ).strip()
        return build_online_tool_payload(
            tool_name=TOOL_NAME,
            success=True,
            tool_status="ok",
            planner_observation=planner_observation,
            company_name=company_name,
            query_year=query_year,
            cache_hit=bool(result.get("cache_hit")),
            selected_pages=list(result.get("selected_pages") or []),
            selected_document_title=selected_document_title,
            online_fetch_reason="periodic_report",
            extra_fields={
                "notice_kind": str(result.get("notice_kind", "") or "").strip(),
                "period_label": period_label,
                "candidate_count": int(result.get("candidate_count") or 0),
            },
        )

    if tool_status == "query_not_eligible":
        planner_observation = "定期报告联网获取仅支持股票池内公司 + 年份 + 一季报/半年报/三季报查询。"
        retry_hint = "例如“阳光电源 2025 年半年报”。"
    elif tool_status == "notice_not_found":
        planner_observation = "{} {} {}未从官方入口找到。".format(
            company_name or "目标公司",
            query_year or "目标年份",
            period_label or "定期报告",
        )
        retry_hint = "请确认公司名、年份和报告类型是否正确。"
    else:
        planner_observation = "定期报告联网获取未成功，原因：{}。".format(tool_status or "unknown_error")
        retry_hint = "请稍后重试。"

    return build_online_tool_payload(
        tool_name=TOOL_NAME,
        success=False,
        tool_status=tool_status,
        planner_observation=planner_observation,
        company_name=company_name,
        query_year=query_year,
        cache_hit=bool(result.get("cache_hit")),
        selected_pages=list(result.get("selected_pages") or []),
        selected_document_title=selected_document_title,
        retry_hint=retry_hint,
        online_fetch_reason="periodic_report",
        extra_fields={
            "notice_kind": str(result.get("notice_kind", "") or "").strip(),
            "period_label": period_label,
            "candidate_count": int(result.get("candidate_count") or 0),
        },
    )
