"""Trend lookup tool for curated annual-report metric series."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from finance.metric_series_curator import DEFAULT_TREND_METRICS, load_runtime_metric_series_curated
from tools.finance_tool_common import extract_year, find_company_mentions


TREND_TRIGGER_KEYWORDS = ["重点", "亮点", "拆解", "分析", "概览", "概况", "变化", "趋势", "对比", "比较", "解读", "图"]
ANNUAL_QUERY_KEYWORDS = ["年报", "年度报告", "经营结果", "财务指标", "财务数据"]
EXCLUDE_QUERY_KEYWORDS = ["业绩预告", "季度", "关联交易", "释义", "定义", "股价", "估值", "买入", "卖出"]


def is_annual_trend_analysis_query(query: str) -> bool:
    text = str(query or "").strip()
    if not text:
        return False
    if any(keyword in text for keyword in EXCLUDE_QUERY_KEYWORDS):
        return False
    if not any(keyword in text for keyword in ANNUAL_QUERY_KEYWORDS):
        return False
    return any(keyword in text for keyword in TREND_TRIGGER_KEYWORDS)


def build_ineligible_payload(
    query: str,
    company_name: str,
    reason: str,
    message: str,
    *,
    available_start_year: Optional[int] = None,
    available_end_year: Optional[int] = None,
    next_tool_hint: str = "",
    next_tool_query: str = "",
    retry_query: str = "",
    retry_with_same_tool: bool = False,
    retry_hint: str = "",
    blocking_reason: str = "",
) -> str:
    cleaned_next_tool_hint = str(next_tool_hint or "").strip()
    cleaned_next_tool_query = str(next_tool_query or "").strip()
    cleaned_retry_query = str(retry_query or "").strip()
    cleaned_retry_hint = str(retry_hint or "").strip()
    cleaned_blocking_reason = str(blocking_reason or "").strip() or reason
    requires_followup = bool(cleaned_next_tool_hint)
    payload = {
        "tool_name": "metric_trend_lookup",
        "success": False,
        "tool_status": reason,
        "eligibility": {
            "eligible": False,
            "reason": reason,
            "message": message,
            "available_start_year": available_start_year,
            "available_end_year": available_end_year,
        },
        "planner_observation": message,
        "evidence_payload": {
            "tool_name": "metric_trend_lookup",
            "answer_text": message,
            "planner_observation": message,
            "key_facts": [message],
            "citations": [],
            "tool_status": reason,
            "retry_hint": cleaned_retry_hint,
            "next_tool_hint": cleaned_next_tool_hint,
            "next_tool_query": cleaned_next_tool_query,
            "retry_query": cleaned_retry_query,
            "retry_with_same_tool": bool(retry_with_same_tool),
            "blocking_reason": cleaned_blocking_reason,
            "followup_triggered_by": "metric_trend_lookup",
            "requires_followup": requires_followup,
        },
        "chart_payload": None,
        "query": query,
        "company_name": company_name,
        "available_start_year": available_start_year,
        "available_end_year": available_end_year,
        "retry_hint": cleaned_retry_hint,
        "next_tool_hint": cleaned_next_tool_hint,
        "next_tool_query": cleaned_next_tool_query,
        "retry_query": cleaned_retry_query,
        "retry_with_same_tool": bool(retry_with_same_tool),
        "blocking_reason": cleaned_blocking_reason,
        "followup_triggered_by": "metric_trend_lookup",
        "requires_followup": requires_followup,
    }
    return json.dumps(payload, ensure_ascii=False)


def build_source_citation(source_ref: Dict[str, Any]) -> Dict[str, Any]:
    preview = "{metric_name} {year} 年：{value_display}".format(
        metric_name=source_ref["metric_name"],
        year=source_ref["year"],
        value_display=source_ref["value_display"],
    )
    return {
        "company_name": source_ref["company_name"],
        "announcement_title": source_ref["announcement_title"],
        "announcement_date": source_ref["announcement_date"],
        "page_number": source_ref["page_number"],
        "unit_id": source_ref["evidence_unit_id"],
        "content_preview": preview,
        "expanded_preview": preview,
        "anchor_content_preview": preview,
        "expanded_unit_ids": [source_ref["source_ref_id"]],
    }


def is_valid_series_point(point: Dict[str, Any]) -> bool:
    if not isinstance(point, dict):
        return False

    required_fields = (
        "year",
        "value_numeric",
        "value_display",
        "unit",
        "source_ref_id",
        "announcement_id",
        "announcement_title",
        "announcement_date",
        "page_number",
    )
    for field_name in required_fields:
        if point.get(field_name) in (None, ""):
            return False

    try:
        int(point["year"])
        float(point["value_numeric"])
        int(point["page_number"])
    except (TypeError, ValueError):
        return False
    return True


def is_valid_series_record(item: Dict[str, Any]) -> bool:
    if not isinstance(item, dict):
        return False
    if str(item.get("company_name", "")).strip() == "":
        return False
    if str(item.get("metric_name", "")).strip() == "":
        return False
    if str(item.get("unit", "")).strip() == "":
        return False

    points = item.get("points")
    source_refs = item.get("source_refs")
    if not isinstance(points, list) or not points:
        return False
    if not isinstance(source_refs, list):
        return False
    return all(is_valid_series_point(point) for point in points)


def compute_available_year_range(series_items: List[Dict[str, Any]]) -> Tuple[Optional[int], Optional[int]]:
    years = sorted(
        {
            int(point["year"])
            for item in series_items
            for point in item.get("points") or []
            if isinstance(point, dict) and str(point.get("year", "")).strip()
        }
    )
    if not years:
        return None, None
    return years[0], years[-1]


def compute_common_end_year(series_items: List[Dict[str, Any]], requested_year: Optional[str]) -> Optional[int]:
    requested_year_int: Optional[int] = None
    if requested_year:
        try:
            requested_year_int = int(requested_year)
        except ValueError:
            requested_year_int = None

    candidate_end_years = sorted(
        {
            int(point["year"])
            for item in series_items
            for point in item.get("points") or []
            if isinstance(point, dict) and str(point.get("year", "")).strip()
        }
    )
    end_year_counter: Dict[int, int] = {}
    for end_year in candidate_end_years:
        supporting_metric_count = 0
        for item in series_items:
            selected_points = select_consecutive_points(item["points"], end_year)
            if len(selected_points) < 3:
                continue
            selected_years = {int(point["year"]) for point in selected_points}
            if requested_year_int is not None and requested_year_int not in selected_years:
                continue
            supporting_metric_count += 1
        if supporting_metric_count > 0:
            end_year_counter[end_year] = supporting_metric_count

    eligible_end_years = [year for year, count in end_year_counter.items() if count >= 2]
    if not eligible_end_years:
        return None
    return max(eligible_end_years)


def select_consecutive_points(points: List[Dict[str, Any]], end_year: int) -> List[Dict[str, Any]]:
    ordered_points = sorted(points, key=lambda item: int(item["year"]))
    index_by_year = {int(point["year"]): point for point in ordered_points}
    if end_year not in index_by_year:
        return []

    selected_years = [end_year]
    probe_year = end_year - 1
    while probe_year in index_by_year:
        selected_years.append(probe_year)
        probe_year -= 1
    selected_years.sort()

    if len(selected_years) < 3:
        return []
    return [index_by_year[year] for year in selected_years]


def build_metric_summary(metric_item: Dict[str, Any]) -> str:
    points = metric_item["points"]
    first_point = points[0]
    last_point = points[-1]
    return "{metric_name}：{start_year} 年 {start_value}，{end_year} 年 {end_value}".format(
        metric_name=metric_item["metric_name"],
        start_year=first_point["year"],
        start_value=first_point["value_display"],
        end_year=last_point["year"],
        end_value=last_point["value_display"],
    )


def build_chart_payload(company_name: str, selected_metrics: List[Dict[str, Any]], query: str) -> Dict[str, Any]:
    years = sorted({int(point["year"]) for item in selected_metrics for point in item["points"]})
    default_metric = selected_metrics[0]["metric_name"]
    source_refs: List[Dict[str, Any]] = []
    seen_source_ref_ids = set()

    for item in selected_metrics:
        for point in item["points"]:
            source_ref = {
                "source_ref_id": point["source_ref_id"],
                "company_name": company_name,
                "metric_name": item["metric_name"],
                "year": point["year"],
                "value_display": point["value_display"],
                "announcement_id": point["announcement_id"],
                "announcement_title": point["announcement_title"],
                "announcement_date": point["announcement_date"],
                "page_number": point["page_number"],
                "source_text": point["source_text"],
                "content_preview": point["content_preview"],
                "evidence_unit_id": point["evidence_unit_id"],
            }
            if source_ref["source_ref_id"] in seen_source_ref_ids:
                continue
            seen_source_ref_ids.add(source_ref["source_ref_id"])
            source_refs.append(source_ref)

    chart_metrics = []
    for item in selected_metrics:
        metric_source_refs = [ref for ref in source_refs if ref["metric_name"] == item["metric_name"]]
        chart_metrics.append(
            {
                "metric_name": item["metric_name"],
                "label": item["metric_name"],
                "unit": item["unit"],
                "default_enabled": bool(item["default_enabled"]),
                "points": [
                    {
                        "year": point["year"],
                        "value": point["value_numeric"],
                        "value_display": point["value_display"],
                        "unit": point["unit"],
                        "source_ref_id": point["source_ref_id"],
                    }
                    for point in item["points"]
                ],
                "source_refs": metric_source_refs,
            }
        )

    return {
        "card_type": "financial_trend",
        "title": "{company_name} 核心财务指标趋势".format(company_name=company_name),
        "subtitle": "根据已入库年报自动整理的多年份核心指标序列",
        "company_name": company_name,
        "query": query,
        "start_year": min(years),
        "end_year": max(years),
        "default_metric": default_metric,
        "metrics": chart_metrics,
        "source_refs": source_refs,
    }


def metric_trend_lookup(query: str) -> str:
    if not isinstance(query, str):
        return build_ineligible_payload("", "", "invalid_query", "趋势图查询失败，原因：查询内容必须是字符串。")

    cleaned_query = query.strip()
    if not cleaned_query:
        return build_ineligible_payload("", "", "empty_query", "趋势图查询失败，原因：查询内容不能为空。")

    mentioned_companies = find_company_mentions(cleaned_query)
    if len(mentioned_companies) != 1:
        return build_ineligible_payload(
            cleaned_query,
            "",
            "company_scope_invalid",
            "趋势图能力当前仅支持单公司年报分析场景，请在问题里明确一个股票池内公司。",
        )

    company_name = mentioned_companies[0]
    if not is_annual_trend_analysis_query(cleaned_query):
        return build_ineligible_payload(
            cleaned_query,
            company_name,
            "query_not_eligible",
            "{company_name} 当前问题不属于年报趋势图自动展示场景。".format(company_name=company_name),
        )

    requested_year = extract_year(cleaned_query)
    curated_series = [
        item
        for item in load_runtime_metric_series_curated()
        if is_valid_series_record(item)
        and item["company_name"] == company_name
        and item["metric_name"] in DEFAULT_TREND_METRICS
    ]
    if not curated_series:
        return build_ineligible_payload(
            cleaned_query,
            company_name,
            "series_unavailable",
            "{company_name} 当前没有可用的多年份核心指标序列，暂不展示趋势图。".format(company_name=company_name),
        )

    available_start_year, available_end_year = compute_available_year_range(curated_series)
    end_year = compute_common_end_year(curated_series, requested_year)
    if end_year is None:
        fallback_end_year = compute_common_end_year(curated_series, None)
        if requested_year and fallback_end_year is not None:
            return build_ineligible_payload(
                cleaned_query,
                company_name,
                "requested_year_unavailable",
                "{company_name} 当前趋势数据可展示范围为 {start_year}-{end_year} 年，暂未覆盖 {requested_year} 年。".format(
                    company_name=company_name,
                    start_year=available_start_year or "未知起始年份",
                    end_year=available_end_year or "未知结束年份",
                    requested_year=requested_year,
                ),
                available_start_year=available_start_year,
                available_end_year=available_end_year,
                next_tool_hint="online_annual_report_search",
                next_tool_query="{} {} 年年报".format(company_name, requested_year).strip(),
                retry_query=cleaned_query,
                retry_with_same_tool=True,
                retry_hint="请先调用 online_annual_report_search 联网获取对应公司该年份年报，再重试当前趋势查询。",
                blocking_reason="requested_year_unavailable",
            )
        return build_ineligible_payload(
            cleaned_query,
            company_name,
            "insufficient_consecutive_years",
            "{company_name} 当前缺少至少两个核心指标的连续三年数据，暂不展示趋势图。".format(company_name=company_name),
            available_start_year=available_start_year,
            available_end_year=available_end_year,
        )

    selected_metrics: List[Dict[str, Any]] = []
    for series in sorted(curated_series, key=lambda item: item["metric_order"]):
        selected_points = select_consecutive_points(series["points"], end_year)
        if len(selected_points) < 3:
            continue
        selected_metrics.append(
            {
                "metric_name": series["metric_name"],
                "unit": series["unit"],
                "default_enabled": series["default_enabled"],
                "points": [
                    {
                        **point,
                        "company_name": company_name,
                        "source_text": next(
                            (
                                ref["source_text"]
                                for ref in series["source_refs"]
                                if ref["source_ref_id"] == point["source_ref_id"]
                            ),
                            "",
                        ),
                        "content_preview": next(
                            (
                                ref["content_preview"]
                                for ref in series["source_refs"]
                                if ref["source_ref_id"] == point["source_ref_id"]
                            ),
                            "",
                        ),
                        "evidence_unit_id": next(
                            (
                                ref["evidence_unit_id"]
                                for ref in series["source_refs"]
                                if ref["source_ref_id"] == point["source_ref_id"]
                            ),
                            "",
                        ),
                    }
                    for point in selected_points
                ],
            }
        )

    if len(selected_metrics) < 2:
        return build_ineligible_payload(
            cleaned_query,
            company_name,
            "insufficient_default_metrics",
            "{company_name} 当前只有一个核心指标满足连续三年门槛，暂不展示趋势图。".format(company_name=company_name),
        )

    chart_payload = build_chart_payload(company_name, selected_metrics, cleaned_query)
    key_facts = [build_metric_summary(metric_item) for metric_item in selected_metrics[:4]]
    planner_observation = "{company_name} 已整理出 {start_year}-{end_year} 年的核心财务指标趋势，可直接展示趋势图。".format(
        company_name=company_name,
        start_year=chart_payload["start_year"],
        end_year=chart_payload["end_year"],
    )
    citations = [
        build_source_citation(source_ref)
        for source_ref in chart_payload["source_refs"]
    ]

    payload = {
        "tool_name": "metric_trend_lookup",
        "success": True,
        "tool_status": "ok",
        "eligibility": {
            "eligible": True,
            "reason": "ok",
            "message": planner_observation,
            "company_name": company_name,
            "start_year": chart_payload["start_year"],
            "end_year": chart_payload["end_year"],
            "metric_count": len(selected_metrics),
        },
        "planner_observation": planner_observation,
        "evidence_payload": {
            "tool_name": "metric_trend_lookup",
            "answer_text": planner_observation,
            "planner_observation": planner_observation,
            "key_facts": key_facts,
            "citations": citations,
            "tool_status": "ok",
        },
        "chart_payload": chart_payload,
        "query": cleaned_query,
        "company_name": company_name,
        "available_start_year": chart_payload["start_year"],
        "available_end_year": chart_payload["end_year"],
    }
    return json.dumps(payload, ensure_ascii=False)
