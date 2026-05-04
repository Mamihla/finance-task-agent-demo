"""Event fact normalization helpers for professional research."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence

from finance.a_share_mcp.contracts import *
from finance.a_share_mcp.data_text import _clean_text_block, _collapse_text
from finance.a_share_mcp.data_metrics import _normalize_yuan_amounts_to_yi, _parse_float

def _normalize_event_fact_items(value: Any) -> List[str]:
    if isinstance(value, list):
        items = value
    elif isinstance(value, str):
        items = [value]
    else:
        items = []
    normalized: List[str] = []
    for item in items:
        item_text = _collapse_text(str(item or ""))
        if item_text:
            normalized.append(item_text)
    return normalized

def _normalize_event_fact_payload(
    announcement_record: Dict[str, Any],
    detail_payload: Dict[str, Any],
    llm_payload: Dict[str, Any],
) -> Dict[str, Any]:
    expectation_signal = _collapse_text(str(llm_payload.get("expectation_signal", "")))
    if expectation_signal not in PROFESSIONAL_RESEARCH_EXPECTATION_SIGNALS:
        expectation_signal = "无法判断"
    announcement_type = _collapse_text(
        str(llm_payload.get("announcement_type") or announcement_record.get("announcement_type_raw") or "")
    ) or str(announcement_record.get("announcement_type_raw") or "").strip()
    signal_reason = _collapse_text(str(llm_payload.get("signal_reason", "")))
    key_metrics = _normalize_event_fact_items(llm_payload.get("key_metrics"))
    key_events = _normalize_event_fact_items(llm_payload.get("key_events"))
    return {
        "announcement_title": str(announcement_record.get("announcement_title", "")).strip(),
        "announcement_date": str(announcement_record.get("announcement_date", "")).strip(),
        "announcement_type_raw": str(announcement_record.get("announcement_type_raw", "")).strip(),
        "detail_url": str(
            detail_payload.get("attach_url_web")
            or announcement_record.get("detail_url")
            or ""
        ).strip(),
        "announcement_type": announcement_type,
        "key_metrics": key_metrics,
        "expectation_signal": expectation_signal,
        "signal_reason": signal_reason,
        "key_events": key_events,
    }

def _build_event_forecast_facts(event_facts: Sequence[Dict[str, Any]]) -> List[str]:
    facts: List[str] = []
    for item in list(event_facts)[:3]:
        announcement_title = str(item.get("announcement_title", "")).strip()
        expectation_signal = str(item.get("expectation_signal", "")).strip() or "无法判断"
        signal_reason = _normalize_yuan_amounts_to_yi(str(item.get("signal_reason", "")).strip())
        key_metrics = [
            _normalize_yuan_amounts_to_yi(str(metric).strip())
            for metric in list(item.get("key_metrics") or [])[:2]
            if str(metric).strip()
        ]
        summary = "{}：{}。".format(announcement_title or "公告", expectation_signal)
        if signal_reason:
            summary = "{} 判断依据：{}".format(summary.rstrip("。"), signal_reason)
            if not summary.endswith(("。", "！", "？")):
                summary += "。"
        if key_metrics:
            summary += " 核心数字：{}。".format("；".join(key_metrics))
        facts.append(summary.strip())
    return facts

def _build_event_fact_summary(item: Dict[str, Any]) -> str:
    announcement_title = str(item.get("announcement_title", "")).strip()
    expectation_signal = str(item.get("expectation_signal", "")).strip() or "无法判断"
    signal_reason = _normalize_yuan_amounts_to_yi(str(item.get("signal_reason", "")).strip())
    key_metrics = [
        _normalize_yuan_amounts_to_yi(str(metric).strip())
        for metric in list(item.get("key_metrics") or [])[:2]
        if str(metric).strip()
    ]
    summary = "{}：{}。".format(announcement_title or "公告", expectation_signal)
    if signal_reason:
        summary = "{} 判断依据：{}".format(summary.rstrip("。"), signal_reason)
        if not summary.endswith(("。", "！", "？")):
            summary += "。"
    if key_metrics:
        summary += " 核心数字：{}。".format("；".join(key_metrics))
    return summary.strip()

def _extract_event_metric_yoy_value(text: str) -> float | None:
    normalized_text = _clean_text_block(text).replace("％", "%")
    if not normalized_text:
        return None

    negative_direction_tokens = {"下降", "减少", "下滑", "回落"}
    positive_direction_tokens = {"增长", "增加", "提升", "上升"}
    search_patterns = [
        r"累计[^。\n]{0,40}?销量[^。\n]{0,40}?同比(?P<direction>下降|减少|下滑|回落|增长|增加|提升|上升)?\s*(?P<value>[+-]?\d+(?:\.\d+)?)%",
        r"销量[^。\n]{0,40}?同比(?P<direction>下降|减少|下滑|回落|增长|增加|提升|上升)?\s*(?P<value>[+-]?\d+(?:\.\d+)?)%",
    ]
    for pattern in search_patterns:
        match = re.search(pattern, normalized_text)
        if not match:
            continue
        value = _parse_float(match.group("value"))
        if value is None:
            continue
        direction = str(match.group("direction") or "").strip()
        if direction in negative_direction_tokens and value > 0:
            value = -value
        elif direction in positive_direction_tokens and value < 0:
            value = abs(value)
        return value
    return None

def _build_core_event_must_use_facts(event_facts: Sequence[Dict[str, Any]]) -> List[str]:
    selectors: List[tuple[str, Callable[[str], bool]]] = [
        ("产销快报", lambda title: "产销快报" in title),
        ("利润分配方案", lambda title: "利润分配方案" in title),
        ("年度报告摘要", lambda title: "年度报告摘要" in title),
        ("年度报告全文", lambda title: "年度报告" in title and "摘要" not in title),
    ]
    selected_facts: List[str] = []
    for _, matcher in selectors:
        matched_item = next(
            (
                item
                for item in list(event_facts or [])
                if matcher(str(item.get("announcement_title", "")).strip())
            ),
            None,
        )
        if matched_item:
            summary = _build_event_fact_summary(matched_item)
            if summary:
                selected_facts.append(summary)
    return selected_facts

def _sort_announcement_records_desc(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    def sort_key(item: Dict[str, Any]) -> tuple[str, str]:
        return (
            str(item.get("announcement_date", "")).strip(),
            str(item.get("announcement_title", "")).strip(),
        )

    return sorted(list(records), key=sort_key, reverse=True)

def _company_name_is_unknown(company_name: str) -> bool:
    stripped = str(company_name or "").strip()
    return not stripped or set(stripped) <= {"?"}

def _extract_company_name_from_event_title(title: str) -> str:
    cleaned = str(title or "").strip()
    if not cleaned:
        return ""
    candidate = re.split(r"[:：]", cleaned, maxsplit=1)[0].strip()
    if not candidate or _company_name_is_unknown(candidate):
        return ""
    if not re.search(r"[\u4e00-\u9fff]", candidate):
        return ""
    return candidate[:20]

__all__ = [
    '_normalize_event_fact_items',
    '_normalize_event_fact_payload',
    '_build_event_forecast_facts',
    '_build_event_fact_summary',
    '_extract_event_metric_yoy_value',
    '_build_core_event_must_use_facts',
    '_sort_announcement_records_desc',
    '_company_name_is_unknown',
    '_extract_company_name_from_event_title'
]
