"""Explicit online event-notice fetch tool for related-party events."""

from __future__ import annotations

from typing import Any, Callable, Dict

from finance.online_event_notice_service import ensure_online_related_party_events_for_query
from tools.finance_tool_common import invalidate_finance_tool_caches
from tools.online_tool_common import build_online_tool_payload


TOOL_NAME = "online_event_notice_search"


def online_event_notice_search(query: str) -> str:
    return _online_event_notice_search_with_runner(query, ensure_online_related_party_events_for_query)


def _online_event_notice_search_with_runner(
    query: str,
    runner: Callable[[str], Dict[str, Any]],
) -> str:
    if not isinstance(query, str) or not query.strip():
        return build_online_tool_payload(
            tool_name=TOOL_NAME,
            success=False,
            tool_status="invalid_query",
            planner_observation="事件联网获取失败，原因：查询内容必须是非空字符串。",
            retry_hint="请提供股票池内公司名和事件类型，例如“宁德时代最近有没有关联交易公告？”。",
            online_fetch_reason="event_notice",
        )

    cleaned_query = query.strip()
    try:
        result = runner(cleaned_query)
    except Exception as exc:
        return build_online_tool_payload(
            tool_name=TOOL_NAME,
            success=False,
            tool_status="service_error",
            planner_observation="事件联网获取失败，原因：{}。".format(exc),
            retry_hint="请稍后重试。",
            online_fetch_reason="event_notice",
        )

    success = bool(result.get("success"))
    tool_status = str(result.get("reason", "") or ("ok" if success else "invalid_response")).strip()
    company_name = str(result.get("company_name", "") or "").strip()
    query_year = str(result.get("query_year", "") or "").strip()
    processed_announcements = list(result.get("processed_announcements") or [])
    selected_document_title = str(
        (processed_announcements[0] or {}).get("announcement_title", "") if processed_announcements else ""
    ).strip()

    if success:
        invalidate_finance_tool_caches()
        planner_observation = "已从官方入口获取并缓存{}的关联交易公告，后续请继续调用本地工具查询。".format(company_name or "目标公司")
        return build_online_tool_payload(
            tool_name=TOOL_NAME,
            success=True,
            tool_status="ok",
            planner_observation=planner_observation,
            company_name=company_name,
            query_year=query_year,
            cache_hit=bool(result.get("cache_hit")),
            selected_document_title=selected_document_title,
            online_fetch_reason="event_notice",
            extra_fields={
                "event_type": str(result.get("event_type", "") or "").strip(),
                "candidate_count": int(result.get("candidate_count") or 0),
            },
        )

    if tool_status == "query_not_eligible":
        planner_observation = "事件联网获取仅支持股票池内公司的关联交易公告，请提供明确公司名和事件类型。"
        retry_hint = "例如“宁德时代最近有没有关联交易公告？”。"
    elif tool_status == "notice_not_found":
        planner_observation = "{} 未从官方入口找到可用的关联交易公告。".format(company_name or "目标公司")
        retry_hint = "请确认公司名、年份或事件类型是否正确。"
    else:
        planner_observation = "事件联网获取未成功，原因：{}。".format(tool_status or "unknown_error")
        retry_hint = "请稍后重试。"

    return build_online_tool_payload(
        tool_name=TOOL_NAME,
        success=False,
        tool_status=tool_status,
        planner_observation=planner_observation,
        company_name=company_name,
        query_year=query_year,
        cache_hit=bool(result.get("cache_hit")),
        selected_document_title=selected_document_title,
        retry_hint=retry_hint,
        online_fetch_reason="event_notice",
        extra_fields={
            "event_type": str(result.get("event_type", "") or "").strip(),
            "candidate_count": int(result.get("candidate_count") or 0),
        },
    )
