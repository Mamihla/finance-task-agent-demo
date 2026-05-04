"""Text and table parsing helpers for A-share MCP outputs."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from finance.a_share_mcp.contracts import *

def _clean_text_block(text: str) -> str:
    cleaned = str(text or "").replace("\r", "\n")
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()

def _strip_professional_public_qa_noise(text: str) -> str:
    cleaned = _clean_text_block(text)
    if not cleaned:
        return ""

    filtered_lines: List[str] = []
    for raw_line in cleaned.splitlines():
        line = str(raw_line or "").strip()
        if not line:
            continue
        line = re.sub(r"待裁决事项[:：][^。；;]*(?:数据包|字段|基线)[^。；;]*[。；;]?", "", line).strip()
        line = re.sub(r"请在后续数据包[^。；;]*[。；;]?", "", line).strip()
        line = re.sub(r"数据包中?未提供[^。；;]*[。；;]?", "", line).strip()
        line = re.sub(r"字段缺失[^。；;]*[。；;]?", "", line).strip()
        line = re.sub(r"缺乏一致预期基准(?:数值|字段)?[^。；;]*[。；;]?", "", line).strip()
        line = re.sub(r"[；;]\s*[一二三四五六七八九十]是\s*$", "", line).strip()
        line = re.sub(
            r"当前价格高于ma20（(?P<ma20>[^）]+)）但低于ma60（(?P<ma60>[^）]+)）——不对，ma60为[^，]+，价格[^，]+已站上两条均线，但",
            r"当前价格高于ma20（\g<ma20>）和ma60（\g<ma60>），但",
            line,
        ).strip()
        if not line:
            continue
        if any(marker in line for marker in PROFESSIONAL_RESEARCH_PUBLIC_NOISE_MARKERS):
            continue
        filtered_lines.append(line)
    return _clean_text_block("\n".join(filtered_lines))

def _strip_professional_internal_field_references(text: str) -> str:
    cleaned = _clean_text_block(text)
    if not cleaned:
        return ""
    public_field_replacements = {
        "derived_valuation.implied_net_profit_yi": "市场隐含净利润",
        "derived_valuation.implied_net_profit_yuan": "市场隐含净利润",
        "profit_reference.latest_net_profit_yi": "最新披露利润",
        "profit_reference.latest_net_profit_yuan": "最新披露利润",
        "profit_reference.annualized_net_profit_yi": "简单年化利润",
        "annualized_net_profit_yi": "简单年化利润",
        "growth_data.net_profit_yoy": "利润同比口径",
        "growth_data.revenue_yoy": "营收同比口径",
        "pe_ttm_3y_position": "近三年历史分位",
        "pe_ttm_3y_high": "近三年高点",
        "pe_ttm_3y_low": "近三年低点",
        "pe_ttm_3y_median": "近三年中位数",
        "pe_ttm_1y_position": "近一年历史分位",
        "pb_mrq_3y_position": "PB近三年历史分位",
        "pb_mrq_1y_position": "PB近一年历史分位",
        "roe_avg": "ROE",
    }
    for internal_name, public_name in public_field_replacements.items():
        cleaned = cleaned.replace(internal_name, public_name)
    internal_field_pattern = (
        r"derived_valuation|profit_reference|growth_data|signal_snapshot|comparison_table|"
        r"must_use_facts|forecast_count|market_consensus|analyst_forecast|expectation_baseline|"
        r"peer_type|roe_avg"
    )
    cleaned = re.sub(r"（[^（）]*(?:{})(?:[^（）]*)）".format(internal_field_pattern), "", cleaned)
    cleaned = re.sub(r"\([^()]*(?:{})(?:[^()]*)\)".format(internal_field_pattern), "", cleaned)
    return _clean_text_block(cleaned)

def _collapse_text(text: str) -> str:
    return re.sub(r"\s+", " ", _clean_text_block(text)).strip()

def _split_markdown_cells(line: str) -> List[str]:
    stripped = str(line or "").strip().strip("|").strip()
    if not stripped:
        return []
    return [cell.strip() for cell in stripped.split("|")]

def _is_markdown_divider_line(line: str) -> bool:
    stripped = str(line or "").strip()
    return bool(stripped) and bool(re.fullmatch(r"\|?[:\-\s|]+\|?", stripped))

def _looks_like_table_header_row(cells: Sequence[str]) -> bool:
    if not cells:
        return False
    for cell in cells:
        cell_text = str(cell or "").strip()
        if not cell_text:
            return False
        if re.search(r"[\u4e00-\u9fff]", cell_text):
            return False
        if re.search(r"\d", cell_text):
            return False
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", cell_text):
            return False
    return True

def _strip_meta_and_table_noise(text: str, *, remove_table_rows: bool) -> str:
    lines = _clean_text_block(text).splitlines()
    filtered_lines: List[str] = []
    in_meta_block = False
    for raw_line in lines:
        stripped = str(raw_line or "").strip()
        if not stripped:
            if filtered_lines and filtered_lines[-1] != "":
                filtered_lines.append("")
            continue
        if stripped.startswith("Meta:"):
            in_meta_block = True
            continue
        if in_meta_block:
            if stripped.startswith("- "):
                continue
            if not stripped.startswith("|"):
                continue
            in_meta_block = False
        if stripped.startswith("免责声明"):
            continue
        if _is_markdown_divider_line(stripped):
            continue
        if stripped.startswith("|"):
            cells = _split_markdown_cells(stripped)
            if _looks_like_table_header_row(cells):
                continue
            if remove_table_rows:
                continue
        filtered_lines.append(stripped)
    return _clean_text_block("\n".join(filtered_lines))

def _extract_text_excerpt(text: str, *, max_chars: int = 220) -> str:
    cleaned = _collapse_text(_strip_meta_and_table_noise(text, remove_table_rows=True))
    if not cleaned:
        return ""
    cleaned = cleaned.replace("免责声明", "").replace("仅供参考", "").strip("：:;；，, ")
    if len(cleaned) <= max_chars:
        return cleaned
    return "{}...".format(cleaned[: max_chars - 3].rstrip())

def _parse_markdown_table_rows(text: str) -> List[Dict[str, str]]:
    table_lines = [line.strip() for line in _clean_text_block(text).splitlines() if line.strip().startswith("|")]
    if len(table_lines) < 2:
        return []

    header_cells: List[str] = []
    data_rows: List[Dict[str, str]] = []
    for line in table_lines:
        if _is_markdown_divider_line(line):
            continue
        cells = _split_markdown_cells(line)
        if not cells:
            continue
        if not header_cells:
            if not _looks_like_table_header_row(cells):
                return []
            header_cells = cells
            continue
        if len(cells) < len(header_cells):
            continue
        row = dict(zip(header_cells, cells[: len(header_cells)]))
        data_rows.append(row)
    return data_rows

def _parse_tool_table_rows(text: str) -> List[Dict[str, Any]]:
    payload = _extract_json_object(text)
    data = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(data, list):
        normalized_rows: List[Dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            normalized_rows.append({str(key): value for key, value in item.items()})
        if normalized_rows:
            return normalized_rows
    return list(_parse_markdown_table_rows(text))

def _extract_json_object(text: str) -> Dict[str, Any]:
    payload_text = str(text or "").strip()
    if payload_text.startswith("```"):
        payload_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", payload_text, flags=re.IGNORECASE | re.DOTALL).strip()
    start_index = payload_text.find("{")
    end_index = payload_text.rfind("}")
    if start_index < 0 or end_index <= start_index:
        return {}
    try:
        parsed = json.loads(payload_text[start_index : end_index + 1])
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}

__all__ = [
    '_clean_text_block',
    '_strip_professional_public_qa_noise',
    '_strip_professional_internal_field_references',
    '_collapse_text',
    '_split_markdown_cells',
    '_is_markdown_divider_line',
    '_looks_like_table_header_row',
    '_strip_meta_and_table_noise',
    '_extract_text_excerpt',
    '_parse_markdown_table_rows',
    '_parse_tool_table_rows',
    '_extract_json_object'
]
