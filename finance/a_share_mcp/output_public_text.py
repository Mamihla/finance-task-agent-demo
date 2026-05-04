"""Public report text normalization helpers."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Sequence

from finance.a_share_mcp.contracts import *
from finance.a_share_mcp.data_text import *
from finance.a_share_mcp.data_metrics import *
from finance.a_share_mcp.data_snapshots import *
from finance.a_share_mcp.data_events import *
from finance.a_share_mcp.data_facts import *
from finance.a_share_mcp.data_professional import *

def _contains_forbidden_report_text(text: str) -> bool:
    normalized = str(text or "")
    if not normalized:
        return False
    if "|" in normalized:
        return True
    return any(
        token in normalized
        for token in [
            "Meta:",
            "专业数据概览",
            "报告概览",
            "| code |",
            "| year |",
            "| quarter |",
            "profit_roeAvg",
            "growth_YOYNI",
            "cashflow_CFOToNP",
            "cashflow_CFOToOR",
            "profit_netProfit",
            "profit_totalShare",
            "profit_liqaShare",
            "profitForcastExpPubDate",
            "profitForcastExpStatDate",
            "profitForcastType",
            "profitForcastAbstract",
            "数据包未提供",
            "数据包中未提供",
            "未提供该字段",
            "字段缺失",
            "——不对",
            "不对，",
            "growth_data",
            "signal_snapshot",
            "comparison_table",
            "must_use_facts",
            "forecast_count",
            "derived_valuation",
            "profit_reference",
            "peer_type",
            "roe_avg",
            "market_consensus",
            "analyst_forecast",
            "expectation_baseline",
            "第一优先级",
            "第二优先级",
            "第三优先级",
            "第四优先级",
            "高优先级",
            "最高权重",
            "高权重",
            "请裁决",
            "无法分析叙事",
            "无法从叙事",
            "基于数据包",
            "数据包约束",
            "建议后续补充",
        ]
    )

def _section_body_has_bullets(body: str) -> bool:
    return any(str(line or "").strip().startswith("- ") for line in str(body or "").splitlines())

def _normalize_report_summary(summary: str, fallback_summary: str) -> str:
    cleaned = _collapse_text(summary)
    if not cleaned or _contains_forbidden_report_text(cleaned):
        return fallback_summary
    if cleaned.endswith(("。", "！", "？")):
        return cleaned
    return cleaned + "。"

def _normalize_rendered_sections(sections: Any) -> List[Dict[str, Any]]:
    if not isinstance(sections, list):
        return []
    section_map: Dict[str, str] = {}
    for item in sections:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        body = _strip_meta_and_table_noise(str(item.get("body", "")).strip(), remove_table_rows=True)
        body = _clean_text_block(body)
        if not title or title not in SELL_SIDE_SECTION_TITLES:
            continue
        if not body or _contains_forbidden_report_text(body) or not _section_body_has_bullets(body):
            continue
        section_map[title] = body
    if any(title not in section_map for title in SELL_SIDE_SECTION_TITLES):
        return []
    return [
        _build_section(title, section_map[title], tool_name="mcp_writer")
        for title in SELL_SIDE_SECTION_TITLES
    ]

def _section_excerpt(sections: Sequence[Dict[str, Any]], title: str, *, max_chars: int = 150) -> str:
    for section in sections:
        if str(section.get("title", "")).strip() != title:
            continue
        body = _collapse_text(str(section.get("body", "")).replace("- ", ""))
        if not body:
            return ""
        if len(body) <= max_chars:
            return body
        return "{}...".format(body[: max_chars - 3].rstrip())
    return ""

def _contains_prohibited_advice(text: str) -> bool:
    del text
    return False

__all__ = [
    '_contains_forbidden_report_text',
    '_section_body_has_bullets',
    '_normalize_report_summary',
    '_normalize_rendered_sections',
    '_section_excerpt',
    '_contains_prohibited_advice',
]
