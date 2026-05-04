"""Fact and report-section assembly helpers for A-share MCP research."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence

from finance.a_share_mcp.contracts import *
from finance.a_share_mcp.data_text import _clean_text_block, _collapse_text, _extract_text_excerpt, _strip_meta_and_table_noise, _parse_tool_table_rows
from finance.a_share_mcp.data_metrics import _format_billions_amount, _format_metric_delta, _format_metric_value, _normalize_metric_numeric_value, _parse_float, _quarter_label

def _extract_technical_summary(text: str) -> str:
    cleaned = _clean_text_block(text)
    if not cleaned:
        return ""

    price_change_match = re.search(r"区间涨跌幅:\s*([+-]?\d+(?:\.\d+)?)%", cleaned)
    ma20_match = re.search(r"20日均线:\s*([+-]?\d+(?:\.\d+)?)", cleaned)
    summary_parts: List[str] = []
    if price_change_match:
        summary_parts.append("近180日区间涨跌幅 {}%".format(price_change_match.group(1)))
    if ma20_match:
        summary_parts.append("20日均线 {}".format(ma20_match.group(1)))
    if summary_parts:
        return "；".join(summary_parts) + "。"
    return _extract_text_excerpt(cleaned, max_chars=220)

def _build_section(title: str, body: str, *, tool_name: str, status: str = MCP_STATUS_OK) -> Dict[str, Any]:
    return {
        "title": title,
        "body": _clean_text_block(body),
        "tool_name": tool_name,
        "status": status,
    }

def _build_market_facts_from_snapshots(
    technical_snapshot: Dict[str, Any],
    market_snapshot: Dict[str, Any],
    valuation_snapshot: Dict[str, Any],
    supplemental_summary: str,
) -> List[str]:
    del valuation_snapshot
    facts: List[str] = []
    latest_trade_date = str(market_snapshot.get("latest_trade_date", "")).strip()
    latest_close = _parse_float(market_snapshot.get("latest_close"))
    ma20 = _parse_float(technical_snapshot.get("ma20"))
    ma60 = _parse_float(technical_snapshot.get("ma60"))
    if latest_close is not None:
        if ma20 is not None and ma60 is not None:
            facts.append(
                "截至{}收盘价为{:.2f}元，20日/60日均线分别为{:.2f}元和{:.2f}元。".format(
                    latest_trade_date or "最新交易日",
                    latest_close,
                    ma20,
                    ma60,
                )
            )
        else:
            facts.append(
                "截至{}收盘价为{:.2f}元。".format(
                    latest_trade_date or "最新交易日",
                    latest_close,
                )
            )

    change_20d = _parse_float(market_snapshot.get("change_20d"))
    change_60d = _parse_float(market_snapshot.get("change_60d"))
    volume_ratio = _parse_float(market_snapshot.get("volume_ratio"))
    turnover_avg_20d = _parse_float(market_snapshot.get("turnover_avg_20d"))
    if change_20d is not None or change_60d is not None:
        facts.append(
            "近20日/60日涨跌幅分别约为{}和{}，量比约为{}，近20日平均换手率约为{}。".format(
                "{:.2f}%".format(change_20d) if change_20d is not None else "未返回",
                "{:.2f}%".format(change_60d) if change_60d is not None else "未返回",
                "{:.2f}".format(volume_ratio) if volume_ratio is not None else "未返回",
                "{:.2f}%".format(turnover_avg_20d) if turnover_avg_20d is not None else "未返回",
            )
        )

    total_market_cap = _parse_float(market_snapshot.get("total_market_cap"))
    float_market_cap = _parse_float(market_snapshot.get("float_market_cap"))
    if total_market_cap is not None or float_market_cap is not None:
        facts.append(
            "按最新收盘价推导总市值/流通市值约为{} / {}。".format(
                _format_billions_amount(total_market_cap),
                _format_billions_amount(float_market_cap),
            )
        )

    summary = _collapse_text(supplemental_summary)
    if summary:
        facts.append(summary if summary.endswith("。") else summary + "。")
    return facts[:3]

def _build_dimension_payload(
    tool_name: str,
    status: str,
    *,
    error_text: str = "",
    **extra_payload: Any,
) -> Dict[str, Any]:
    payload = {
        "tool_name": tool_name,
        "status": status,
        "error_text": str(error_text or "").strip(),
    }
    payload.update(extra_payload)
    return payload

def _build_overlay_response(
    *,
    status: str,
    mcp_enhanced: bool,
    company_name: str = "",
    stock_code: str = "",
    latest_trading_date: str = "",
    analysis_timeframe: str = "",
    enhancement_source: str = "",
    mcp_analysis_summary: str = "",
    technical_excerpt: str = "",
    financial_excerpt: str = "",
    forecast_excerpt: str = "",
    sections: Sequence[Dict[str, Any]] | None = None,
    research_facts: Dict[str, List[str]] | None = None,
    writer_mode: str = "",
    missing_data: Sequence[str] | None = None,
    mcp_runtime_status: str | None = None,
    mcp_missing_tools: Sequence[str] | None = None,
    error_text: str = "",
    technical_snapshot: Dict[str, Any] | None = None,
    market_snapshot: Dict[str, Any] | None = None,
    valuation_snapshot: Dict[str, Any] | None = None,
    fundamental_snapshot: Dict[str, Any] | None = None,
    dimension_payloads: Dict[str, Any] | None = None,
    dimension_status: Dict[str, str] | None = None,
    missing_data_by_dimension: Dict[str, List[str]] | None = None,
    series_window: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    return {
        "status": status,
        "mcp_enhanced": mcp_enhanced,
        "company_name": company_name,
        "stock_code": stock_code,
        "enhancement_source": enhancement_source,
        "latest_trading_date": latest_trading_date,
        "analysis_timeframe": analysis_timeframe,
        "mcp_analysis_summary": mcp_analysis_summary,
        "technical_excerpt": technical_excerpt,
        "financial_excerpt": financial_excerpt,
        "forecast_excerpt": forecast_excerpt,
        "sections": list(sections or []),
        "research_facts": dict(research_facts or {}),
        "writer_mode": writer_mode,
        "missing_data": list(missing_data or []),
        "mcp_runtime_status": mcp_runtime_status or status,
        "mcp_missing_tools": list(mcp_missing_tools or []),
        "error_text": error_text,
        "technical_snapshot": dict(technical_snapshot or {}),
        "market_snapshot": dict(market_snapshot or {}),
        "valuation_snapshot": dict(valuation_snapshot or {}),
        "fundamental_snapshot": dict(fundamental_snapshot or {"quarters": []}),
        "dimension_payloads": dict(dimension_payloads or {}),
        "dimension_status": dict(dimension_status or {}),
        "missing_data_by_dimension": dict(missing_data_by_dimension or {}),
        "series_window": dict(series_window or {}),
    }

def _build_financial_facts(text: str) -> List[str]:
    rows = _parse_tool_table_rows(text)
    if not rows:
        excerpt = _extract_text_excerpt(text)
        return [excerpt] if excerpt else []

    def sort_key(row: Dict[str, Any]) -> tuple[int, int]:
        return (
            int(_parse_float(row.get("year")) or 0),
            int(_parse_float(row.get("quarter")) or 0),
        )

    ordered_rows = sorted(rows, key=sort_key)
    latest_row = ordered_rows[-1]
    previous_row = ordered_rows[-2] if len(ordered_rows) >= 2 else None
    latest_period = _quarter_label(latest_row)
    facts: List[str] = []

    for column_name, metric_label, unit_kind in FINANCIAL_METRIC_SPECS:
        latest_raw_value = latest_row.get(column_name)
        latest_value = _parse_float(latest_raw_value)
        if latest_value is None:
            continue
        if previous_row is not None:
            previous_raw_value = previous_row.get(column_name)
            previous_value = _parse_float(previous_raw_value)
        else:
            previous_raw_value = None
            previous_value = None
        latest_value = _normalize_metric_numeric_value(column_name, latest_raw_value, unit_kind)
        if latest_value != latest_value:
            continue
        if previous_value is not None:
            previous_value = _normalize_metric_numeric_value(column_name, previous_raw_value, unit_kind)
            if previous_value != previous_value:
                previous_value = None
        if previous_value is None:
            facts.append(
                "最新披露期（{}）{}为{}。".format(
                    latest_period,
                    metric_label,
                    _format_metric_value(latest_value, unit_kind),
                )
            )
        else:
            facts.append(
                "最新披露期（{}）{}为{}，{}。".format(
                    latest_period,
                    metric_label,
                    _format_metric_value(latest_value, unit_kind),
                    _format_metric_delta(latest_value, previous_value, unit_kind),
                )
            )
        if len(facts) >= 3:
            break
    return facts

def _build_forecast_facts(text: str) -> List[str]:
    rows = _parse_tool_table_rows(text)
    if not rows:
        excerpt = _extract_text_excerpt(text)
        return [excerpt] if excerpt else []

    ordered_rows = sorted(rows, key=lambda row: str(row.get("profitForcastExpPubDate", "")).strip())
    latest_row = ordered_rows[-1]
    facts: List[str] = []
    forecast_date = str(latest_row.get("profitForcastExpPubDate", "")).strip()
    forecast_type = str(latest_row.get("profitForcastType", "")).strip()
    if forecast_date or forecast_type:
        facts.append(
            "最新业绩预告披露于{}，类型为{}。".format(
                forecast_date or "未披露",
                forecast_type or "未说明",
            )
        )
    high_pct = _parse_float(latest_row.get("profitForcastChgPctUp"))
    low_pct = _parse_float(latest_row.get("profitForcastChgPctDwn"))
    if high_pct is not None or low_pct is not None:
        if high_pct is not None and low_pct is not None:
            facts.append("预告同比变动区间约为 {:.2f}% 至 {:.2f}%。".format(low_pct, high_pct))
        else:
            facts.append("预告同比变动上限约为 {:.2f}%。".format(high_pct if high_pct is not None else low_pct))
    abstract = _extract_text_excerpt(str(latest_row.get("profitForcastAbstract", "")).strip(), max_chars=160)
    if abstract:
        facts.append(abstract)
    return facts[:3]

def _build_market_facts(text: str) -> List[str]:
    cleaned = _strip_meta_and_table_noise(text, remove_table_rows=True)
    if not cleaned:
        return []
    raw_sentences = re.split(r"(?<=[。！？；])\s*|\n+", cleaned)
    facts: List[str] = []
    for sentence in raw_sentences:
        sentence_text = _collapse_text(sentence)
        if not sentence_text:
            continue
        if sentence_text.startswith("Error:"):
            continue
        facts.append(sentence_text.rstrip("。；") + "。")
        if len(facts) >= 3:
            break
    return facts

def _build_risk_facts(market_facts: List[str], financial_facts: List[str], forecast_facts: List[str], missing_data: List[str]) -> List[str]:
    facts: List[str] = []
    if not market_facts:
        facts.append("市场交易维度可用信息有限，本次专业增强更偏重经营与业绩信号。")
    if not financial_facts:
        facts.append("财务质量维度暂未获得足够稳定的结构化补充结果。")
    if not forecast_facts:
        facts.append("业绩预告维度暂无新增稳定结果，后续仍需跟踪。")
    for item in missing_data:
        item_text = str(item).strip()
        if item_text:
            facts.append(item_text)
    if not facts:
        facts.append("当前增强结果主要基于 A 股 MCP / Baostock 的可得数据，后续仍需跟踪新增披露。")
    return facts[:4]

def _build_research_facts(
    company_name: str,
    stock_code: str,
    latest_trading_date: str,
    analysis_timeframe: str,
    *,
    market_facts: List[str],
    financial_facts: List[str],
    forecast_facts: List[str],
    event_facts: List[Dict[str, Any]] | None,
    missing_data: List[str],
) -> Dict[str, Any]:
    return {
        "overview_facts": [
            "公司：{}".format(company_name),
            "股票代码：{}".format(stock_code),
            "最新交易日：{}".format(latest_trading_date or "未返回"),
            "分析窗口：{}".format(analysis_timeframe or "未返回"),
            "数据来源：{}".format(MCP_ANALYSIS_SOURCE),
        ],
        "market_facts": market_facts,
        "financial_facts": financial_facts,
        "event_facts": list(event_facts or []),
        "forecast_facts": forecast_facts,
        "risk_facts": _build_risk_facts(market_facts, financial_facts, forecast_facts, missing_data),
    }

def _infer_summary_tone(research_facts: Dict[str, List[str]]) -> str:
    joined_text = " ".join(
        json.dumps(fact, ensure_ascii=False) if isinstance(fact, (dict, list)) else str(fact)
        for facts in research_facts.values()
        for fact in facts
    )
    positive_hits = sum(joined_text.count(keyword) for keyword in ["增长", "预增", "提升", "稳健", "改善", "高增长", "高位"])
    caution_hits = sum(joined_text.count(keyword) for keyword in ["下降", "有限", "风险", "承压", "波动", "跟踪"])
    if positive_hits >= caution_hits + 1:
        return "专业数据增强视角认为，公司当前经营与业绩信号仍偏积极，但市场交易与后续披露仍需持续验证。"
    if caution_hits >= positive_hits + 1:
        return "专业数据增强视角认为，当前可用数据对经营与业绩的支持有限，结论仍应以跟踪验证为主。"
    return "专业数据增强视角认为，公司当前经营与业绩信号整体平稳，后续仍需结合新增披露继续观察。"

def _compose_section_body(opening: str, facts: Sequence[str], empty_text: str) -> str:
    lines = [str(opening or "").strip()]
    if facts:
        lines.extend("- {}".format(str(item).strip()) for item in facts[:3] if str(item).strip())
    else:
        lines.append("- {}".format(empty_text))
    return _clean_text_block("\n".join(lines))

def _build_fallback_sell_side_sections(research_facts: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    summary = _infer_summary_tone(research_facts)
    return [
        _build_section(
            "核心结论",
            _compose_section_body(summary, research_facts.get("financial_facts", []) + research_facts.get("forecast_facts", []), "当前可用事实仍不足以给出更强判断。"),
            tool_name="mcp_writer_fallback",
        ),
        _build_section(
            "市场表现与交易特征",
            _compose_section_body("从专业数据增强视角看，当前市场交易维度仍以跟踪观察为主。", research_facts.get("market_facts", []), "当前市场交易维度可用信息有限。"),
            tool_name="mcp_writer_fallback",
        ),
        _build_section(
            "财务质量与盈利能力",
            _compose_section_body("财务质量仍是本次专业数据增强中较有支撑的维度。", research_facts.get("financial_facts", []), "当前财务质量维度暂无新增稳定事实。"),
            tool_name="mcp_writer_fallback",
        ),
        _build_section(
            "业绩预告与经营信号",
            _compose_section_body("业绩预告与经营信号为当前景气度判断提供了补充线索。", research_facts.get("forecast_facts", []), "当前业绩预告维度暂无新增稳定事实。"),
            tool_name="mcp_writer_fallback",
        ),
        _build_section(
            "风险提示与信息边界",
            _compose_section_body("本次专业数据增强仍受可得数据范围约束。", research_facts.get("risk_facts", []), "当前暂无额外风险提示。"),
            tool_name="mcp_writer_fallback",
        ),
    ]

__all__ = [
    '_extract_technical_summary',
    '_build_section',
    '_build_market_facts_from_snapshots',
    '_build_dimension_payload',
    '_build_overlay_response',
    '_build_financial_facts',
    '_build_forecast_facts',
    '_build_market_facts',
    '_build_risk_facts',
    '_build_research_facts',
    '_infer_summary_tone',
    '_compose_section_body',
    '_build_fallback_sell_side_sections'
]
