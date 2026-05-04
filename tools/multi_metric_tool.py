"""Batch structured metric lookup tool for single-company multi-metric queries."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from tools.finance_tool_common import (
    company_scope_error,
    extract_year,
    find_company_mentions,
    format_source,
    load_all_metric_records,
    load_all_normalized_metric_records,
    normalize_numeric_string,
)
from tools.metric_tool import SUPPORTED_METRICS, UNSTABLE_METRICS
from tools.table_metric_tool import SUPPORTED_TABLE_METRICS


TOOL_NAME = "multi_metric_lookup"


def _ordered_metric_matches(query: str) -> List[str]:
    matches: List[Tuple[int, str]] = []
    seen = set()
    search_space: List[Tuple[str, List[str]]] = [
        ("扣非净利润", SUPPORTED_TABLE_METRICS["扣非净利润"]),
        *[(metric_name, aliases) for metric_name, aliases in SUPPORTED_METRICS.items()],
    ]
    for metric_name, aliases in search_space:
        earliest_index: Optional[int] = None
        for alias in aliases:
            index = str(query or "").find(alias)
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


def _build_metric_citation(record: Dict[str, Any]) -> Dict[str, Any]:
    preview = str(record.get("evidence_text") or record.get("metric_value_raw") or record.get("metric_value") or "").strip()
    return {
        "company_name": str(record.get("company_name", "")).strip(),
        "announcement_title": str(record.get("announcement_title", "")).strip(),
        "announcement_date": str(record.get("announcement_date", "")).strip(),
        "page_number": int(record.get("evidence_page") or 0),
        "unit_id": str(record.get("evidence_unit_id", "")).strip(),
        "content_preview": preview,
        "expanded_preview": preview,
        "anchor_content_preview": preview,
        "expanded_unit_ids": [str(record.get("evidence_unit_id", "")).strip()] if str(record.get("evidence_unit_id", "")).strip() else [],
    }


def _resolve_raw_metric(company_name: str, year: str, metric_name: str) -> Optional[Dict[str, Any]]:
    candidates = [
        record
        for record in load_all_metric_records()
        if str(record.get("company_name", "")).strip() == company_name
        and str(record.get("metric_name", "")).strip() == metric_name
        and (not year or str(record.get("period", "")).strip() == year)
    ]
    if not candidates:
        return None
    candidates.sort(
        key=lambda record: (
            str(record.get("announcement_date", "")),
            str(record.get("announcement_id", "")),
        ),
        reverse=True,
    )
    return candidates[0]


def _resolve_table_metric(company_name: str, year: str, metric_name: str) -> Optional[Dict[str, Any]]:
    candidates = [
        record
        for record in load_all_normalized_metric_records()
        if str(record.get("company_name", "")).strip() == company_name
        and str(record.get("standard_metric_name", "")).strip() == metric_name
        and (not year or str(record.get("period_year", "")).strip() == year)
    ]
    if not candidates:
        return None
    candidates.sort(
        key=lambda record: (
            str(record.get("announcement_date", "")),
            str(record.get("announcement_id", "")),
            int(record.get("evidence_page") or 0),
        ),
        reverse=True,
    )
    return candidates[0]


def _build_resolved_metric(metric_name: str, record: Dict[str, Any], *, from_table: bool) -> Dict[str, Any]:
    if from_table:
        numeric_value = normalize_numeric_string(str(record.get("metric_value_numeric_text", "")))
        unit_text = str(record.get("unit_normalized", "") or "").strip()
        raw_value = str(record.get("metric_value_raw", "")).strip()
        source_layer = str(record.get("source_layer", "")).strip() or "table_row"
    else:
        numeric_value = normalize_numeric_string(str(record.get("metric_value", "")))
        unit_text = str(record.get("metric_unit", "") or "").strip()
        raw_value = str(record.get("metric_value", "")).strip()
        source_layer = str(record.get("source_layer", "")).strip() or "paragraph_unit"
    value_text = "{} {}".format(numeric_value, unit_text).strip() if unit_text else numeric_value
    raw_value_text = "{} {}".format(raw_value, unit_text).strip() if unit_text else raw_value
    return {
        "metric_name": metric_name,
        "value_text": value_text,
        "raw_value_text": raw_value_text,
        "source_text": format_source(record),
        "source_layer": source_layer,
        "citation": _build_metric_citation(record),
    }


def multi_metric_lookup(query: str) -> str:
    if not isinstance(query, str):
        return json.dumps(
            {
                "tool_name": TOOL_NAME,
                "success": False,
                "tool_status": "invalid_query",
                "planner_observation": "批量指标查询失败，原因：查询内容必须是字符串。",
                "evidence_payload": {
                    "tool_name": TOOL_NAME,
                    "answer_text": "批量指标查询失败，原因：查询内容必须是字符串。",
                    "key_facts": [],
                    "citations": [],
                },
            },
            ensure_ascii=False,
        )

    cleaned_query = query.strip()
    if not cleaned_query:
        return json.dumps(
            {
                "tool_name": TOOL_NAME,
                "success": False,
                "tool_status": "empty_query",
                "planner_observation": "批量指标查询失败，原因：查询内容不能为空。",
                "evidence_payload": {
                    "tool_name": TOOL_NAME,
                    "answer_text": "批量指标查询失败，原因：查询内容不能为空。",
                    "key_facts": [],
                    "citations": [],
                },
            },
            ensure_ascii=False,
        )

    scope_error = company_scope_error(cleaned_query)
    if scope_error:
        return json.dumps(
            {
                "tool_name": TOOL_NAME,
                "success": False,
                "tool_status": "company_scope_invalid",
                "planner_observation": scope_error,
                "evidence_payload": {
                    "tool_name": TOOL_NAME,
                    "answer_text": scope_error,
                    "key_facts": [scope_error],
                    "citations": [],
                },
            },
            ensure_ascii=False,
        )

    mentions = find_company_mentions(cleaned_query)
    year = extract_year(cleaned_query)
    metric_names = _ordered_metric_matches(cleaned_query)
    if len(mentions) != 1 or not year or len(metric_names) < 2:
        planner_observation = "批量指标查询仅支持单公司 + 单年份/单期间 + 2 个及以上明确指标。"
        return json.dumps(
            {
                "tool_name": TOOL_NAME,
                "success": False,
                "tool_status": "query_not_eligible",
                "planner_observation": planner_observation,
                "evidence_payload": {
                    "tool_name": TOOL_NAME,
                    "answer_text": planner_observation,
                    "key_facts": [planner_observation],
                    "citations": [],
                },
                "partial_success": False,
                "resolved_metrics": [],
                "missing_metrics": metric_names,
            },
            ensure_ascii=False,
        )

    company_name = mentions[0]
    resolved_metrics: List[Dict[str, Any]] = []
    missing_metrics: List[str] = []
    citations: List[Dict[str, Any]] = []
    for metric_name in metric_names:
        if metric_name in UNSTABLE_METRICS or metric_name == "扣非净利润":
            record = _resolve_table_metric(company_name, year, metric_name)
            if record is None:
                missing_metrics.append(metric_name)
                continue
            resolved = _build_resolved_metric(metric_name, record, from_table=True)
        else:
            record = _resolve_raw_metric(company_name, year, metric_name)
            if record is None:
                missing_metrics.append(metric_name)
                continue
            resolved = _build_resolved_metric(metric_name, record, from_table=False)
        resolved_metrics.append(resolved)
        citations.append(resolved["citation"])

    metric_lines = [
        "{}：{}。来源：{}。".format(item["metric_name"], item["value_text"], item["source_text"])
        for item in resolved_metrics
    ]
    planner_observation = "{} {} 年已命中 {} 项结构化指标。".format(
        company_name,
        year,
        len(resolved_metrics),
    )
    if missing_metrics:
        planner_observation += " 缺失指标：{}。".format("、".join(missing_metrics))
    answer_text = "\n".join(metric_lines) if metric_lines else planner_observation
    requires_followup = bool(missing_metrics)
    tool_status = "ok"
    if not resolved_metrics:
        tool_status = "local_data_missing"
        planner_observation = "{} {} 年未找到这些指标的结构化记录：{}。如需联网补抓年报，请先调用 online_annual_report_search。".format(
            company_name,
            year,
            "、".join(metric_names),
        )
        answer_text = planner_observation
        requires_followup = True
    elif missing_metrics:
        tool_status = "partial_success"

    payload = {
        "tool_name": TOOL_NAME,
        "success": bool(resolved_metrics),
        "tool_status": tool_status,
        "planner_observation": planner_observation,
        "evidence_payload": {
            "tool_name": TOOL_NAME,
            "answer_text": answer_text,
            "key_facts": metric_lines[:5] or [planner_observation],
            "citations": citations,
            "tool_status": tool_status,
        },
        "company_name": company_name,
        "query_year": year,
        "partial_success": bool(resolved_metrics) and bool(missing_metrics),
        "resolved_metrics": [
            {
                "metric_name": item["metric_name"],
                "value_text": item["value_text"],
                "raw_value_text": item["raw_value_text"],
                "source_text": item["source_text"],
                "source_layer": item["source_layer"],
            }
            for item in resolved_metrics
        ],
        "missing_metrics": missing_metrics,
    }
    if requires_followup:
        retry_hint = "请先调用 online_annual_report_search 联网获取对应公司该年份年报，再重试当前批量指标查询。"
        payload["retry_hint"] = retry_hint
        payload["next_tool_hint"] = "online_annual_report_search"
        payload["next_tool_query"] = "{} {} 年年报".format(company_name, year).strip()
        payload["retry_query"] = cleaned_query
        payload["retry_with_same_tool"] = True
        payload["blocking_reason"] = "local_data_missing"
        payload["followup_triggered_by"] = TOOL_NAME
        payload["requires_followup"] = True
        payload["evidence_payload"].update(
            {
                "retry_hint": retry_hint,
                "next_tool_hint": "online_annual_report_search",
                "next_tool_query": "{} {} 年年报".format(company_name, year).strip(),
                "retry_query": cleaned_query,
                "retry_with_same_tool": True,
                "blocking_reason": "local_data_missing",
                "followup_triggered_by": TOOL_NAME,
                "requires_followup": True,
            }
        )
    return json.dumps(payload, ensure_ascii=False)
