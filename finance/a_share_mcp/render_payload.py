"""Render payload assembly for professional A-share MCP reports."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence

from finance.a_share_mcp.contracts import *
from finance.a_share_mcp.data_text import *
from finance.a_share_mcp.data_metrics import *
from finance.a_share_mcp.data_snapshots import *
from finance.a_share_mcp.data_events import *
from finance.a_share_mcp.data_facts import *
from finance.a_share_mcp.data_professional import *
from finance.a_share_mcp.output_public_text import *
from finance.a_share_mcp.output_quality import *
from finance.a_share_mcp.output_analyst import *
from finance.a_share_mcp.output_chief import *


def _build_professional_render_payload(
    company_name: str,
    analyst_outputs: Sequence[Dict[str, Any]],
    analyst_data_packages: Dict[str, Dict[str, Any]],
    chief_report: Dict[str, Any],
    chief_chain_debug: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    analyst_roles = [role for _, role in PROFESSIONAL_RESEARCH_ANALYST_ORDER]
    section_title_by_key = dict(PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ORDER)

    def infer_analyst_role(text: Any) -> str:
        normalized_text = str(text or "").strip()
        return next((role for role in analyst_roles if role in normalized_text), "")

    def clean_public_list(value: Any) -> List[str]:
        return [
            _strip_professional_public_qa_noise(str(item).strip())
            for item in list(value or [])
            if _strip_professional_public_qa_noise(str(item).strip())
        ]

    def build_report_markdown(sections: Sequence[Dict[str, Any]]) -> str:
        primary_markdown = str(public_chief_report.get("report_markdown", "")).strip()
        if primary_markdown:
            return primary_markdown
        primary_text = str(public_chief_report.get("report_text", "")).strip()
        if primary_text and primary_text.lstrip().startswith("#"):
            return primary_text
        markdown_lines: List[str] = []
        report_title = _strip_professional_public_qa_noise(str(public_chief_report.get("report_title", "")).strip())
        executive_bullets = clean_public_list(public_chief_report.get("executive_bullets"))
        core_debate = _strip_professional_public_qa_noise(str(public_chief_report.get("core_debate", "")).strip())
        if report_title:
            markdown_lines.extend(["# {}".format(report_title), ""])
        if executive_bullets:
            markdown_lines.append("## 摘要")
            markdown_lines.extend("- {}".format(item) for item in executive_bullets)
            markdown_lines.append("")
        if core_debate:
            markdown_lines.extend(["## 核心争议", core_debate, ""])
        for section in sections:
            title = _strip_professional_public_qa_noise(str(section.get("title", "")).strip())
            body = _strip_professional_public_qa_noise(str(section.get("body", "")).strip())
            if not title or not body:
                continue
            markdown_lines.extend(["## {}".format(title), body, ""])
        return "\n".join(markdown_lines).strip()

    def normalize_signal(direction: str) -> tuple[str, str]:
        normalized = str(direction or "").strip().lower()
        mapping = {
            "positive": ("positive", "偏多"),
            "偏多": ("positive", "偏多"),
            "negative": ("negative", "偏空"),
            "偏空": ("negative", "偏空"),
            "neutral": ("neutral", "中性"),
            "中性": ("neutral", "中性"),
            "mixed": ("mixed", "分化"),
            "高度分化": ("mixed", "分化"),
            "分化": ("mixed", "分化"),
            "low": ("mixed", "分化"),
        }
        return mapping.get(normalized, ("mixed", "分化"))

    def build_metric_card(
        *,
        metric_key: str,
        label: str,
        value: Any,
        unit: str,
        value_display: str,
        period: str,
        basis: str,
        comparison_value: Any,
        comparison_value_display: str,
        comparison_direction: str,
        description: str,
        takeaway: str,
        source_analyst_roles: Sequence[str],
    ) -> Dict[str, Any]:
        numeric_value = _parse_float(value)
        comparison_numeric = _parse_float(comparison_value)
        if numeric_value is None:
            numeric_value = 0.0
        if comparison_numeric is None:
            comparison_numeric = 0.0
        return {
            "metric_key": metric_key,
            "label": label,
            "value": numeric_value,
            "unit": unit,
            "value_display": value_display,
            "period": period,
            "comparison": {
                "basis": basis,
                "value": comparison_numeric,
                "value_display": comparison_value_display,
                "direction": comparison_direction,
            },
            "description": str(description or "").strip(),
            "takeaway": takeaway,
            "source_analyst_roles": list(source_analyst_roles),
        }

    def build_key_numbers_strip() -> List[Dict[str, Any]]:
        fundamental_package = dict(analyst_data_packages.get("基本面分析师") or {})
        valuation_package = dict(analyst_data_packages.get("估值/同业分析师") or {})
        event_package = dict(analyst_data_packages.get("预期差/事件分析师") or {})
        fundamental_snapshot = dict(fundamental_package.get("fundamental") or {})
        latest_quarter = next(iter(fundamental_snapshot.get("quarters") or []), {})
        valuation_snapshot = dict(valuation_package.get("valuation") or {})
        growth_data = dict(valuation_package.get("growth_data") or {})
        profit_data = dict(fundamental_package.get("profit_data") or {})
        balance_data = dict(fundamental_package.get("balance_data") or {})
        event_facts = [dict(item) for item in list(event_package.get("event_facts") or []) if isinstance(item, dict)]
        signal_snapshot = dict(event_package.get("signal_snapshot") or {})
        analysis_timeframe = str(event_package.get("analysis_timeframe", "")).strip() or str(
            signal_snapshot.get("analysis_timeframe", "")
        ).strip() or "当前窗口"
        latest_period = str(latest_quarter.get("period", "")).strip() or str(fundamental_snapshot.get("latest_period", "")).strip() or "最新披露期"

        def _yoy_to_percent(value: float | None) -> float | None:
            if value is None:
                return None
            return value * 100 if abs(value) <= 1.5 else value

        def _extract_direct_operating_cashflow_yoy(snapshot: Dict[str, Any]) -> float | None:
            for candidate_key in (
                "operating_cashflow_yoy",
                "operatingCashflowYoy",
                "cashflow_operating_yoy",
                "cashflow_operatingCashflow_yoy",
                "cfo_yoy",
                "cashflow_cfo_yoy",
            ):
                candidate_value = _parse_float(snapshot.get(candidate_key))
                if candidate_value is not None:
                    return _yoy_to_percent(candidate_value)
            return None

        def _extract_operating_cashflow_value(row: Dict[str, Any]) -> float | None:
            for candidate_keys in (
                ["operating_cashflow", "operatingCashflow", "cashflow_operating", "cashflowOperating", "cfo", "CFO"],
                ["operating_cashflow_amount", "cashflow_operating_amount", "cfo_amount"],
            ):
                candidate_value = _pick_first_float(row, candidate_keys)
                if candidate_value is not None:
                    return candidate_value
            return None

        def _build_operating_cashflow_yoy() -> float | None:
            def _extract_operating_cashflow_yoy_from_text(text: str) -> float | None:
                normalized_text = _clean_text_block(text).replace("％", "%")
                if not normalized_text or "现金流" not in normalized_text:
                    return None
                match = re.search(
                    r"(?:经营活动[^。\n]{0,40}?现金流|经营现金流)[^。\n]{0,40}?同比(?P<direction>下降|减少|下滑|回落|增长|增加|提升|上升)?\s*(?P<value>[+-]?\d+(?:\.\d+)?)%",
                    normalized_text,
                )
                if not match:
                    return None
                value = _parse_float(match.group("value"))
                if value is None:
                    return None
                direction = str(match.group("direction") or "").strip()
                if direction in {"下降", "减少", "下滑", "回落"} and value > 0:
                    return -value
                if direction in {"增长", "增加", "提升", "上升"} and value < 0:
                    return abs(value)
                return value

            for snapshot in (profit_data, balance_data, dict(latest_quarter)):
                direct_value = _extract_direct_operating_cashflow_yoy(snapshot)
                if direct_value is not None:
                    return direct_value

            profit_quarters = [dict(item) for item in list(profit_data.get("quarters") or []) if isinstance(item, dict)]
            if not profit_quarters:
                profit_quarters = [dict(item) for item in list(fundamental_snapshot.get("quarters") or []) if isinstance(item, dict)]
            if not profit_quarters:
                return None

            latest_year_quarter = _parse_year_and_quarter(latest_period)
            if latest_year_quarter is None:
                return None
            latest_year, latest_quarter_num = latest_year_quarter
            prior_period = "{}Q{}".format(int(latest_year) - 1, latest_quarter_num)
            latest_row = next((row for row in profit_quarters if str(row.get("period", "")).strip() == latest_period), profit_quarters[0])
            prior_row = next((row for row in profit_quarters if str(row.get("period", "")).strip() == prior_period), None)
            latest_cashflow = _extract_operating_cashflow_value(latest_row)
            prior_cashflow = _extract_operating_cashflow_value(prior_row or {})
            if latest_cashflow is None or prior_cashflow in (None, 0):
                for item in sorted(
                    event_facts,
                    key=lambda event_item: str(event_item.get("announcement_date", "")).strip(),
                    reverse=True,
                ):
                    for raw_text in [*(list(item.get("key_metrics") or [])), str(item.get("signal_reason", "")).strip()]:
                        parsed_value = _extract_operating_cashflow_yoy_from_text(str(raw_text))
                        if parsed_value is not None:
                            return parsed_value
                return None
            return ((latest_cashflow - prior_cashflow) / prior_cashflow) * 100.0

        def _format_percent_display(value: float | None) -> str:
            return "{:.2f}%".format(value) if value is not None else "暂无数据"

        def _extract_event_yoy_by_keywords(
            keywords: Sequence[str],
            *,
            exclude_keywords: Sequence[str] = (),
        ) -> float | None:
            for item in sorted(
                event_facts,
                key=lambda event_item: str(event_item.get("announcement_date", "")).strip(),
                reverse=True,
            ):
                for raw_text in [*(list(item.get("key_metrics") or [])), str(item.get("signal_reason", "")).strip()]:
                    metric_text = _clean_text_block(str(raw_text)).replace("％", "%")
                    if not metric_text:
                        continue
                    if any(excluded in metric_text for excluded in exclude_keywords):
                        continue
                    if not any(keyword in metric_text for keyword in keywords):
                        continue
                    match = re.search(
                        r"同比(?P<direction>下降|减少|下滑|回落|增长|增加|提升|上升)?\s*(?P<value>[+-]?\d+(?:\.\d+)?)%",
                        metric_text,
                    )
                    if not match:
                        continue
                    value = _parse_float(match.group("value"))
                    if value is None:
                        continue
                    direction = str(match.group("direction") or "").strip()
                    if direction in {"下降", "减少", "下滑", "回落"} and value > 0:
                        return -value
                    if direction in {"增长", "增加", "提升", "上升"} and value < 0:
                        return abs(value)
                    return value
            return None

        def _metric_direction_description(
            value: float | None,
            *,
            positive_text: str,
            negative_text: str,
            neutral_text: str = "持平",
            missing_text: str = "数据待补充",
        ) -> str:
            if value is None:
                return missing_text
            if value > 0:
                return positive_text
            if value < 0:
                return negative_text
            return neutral_text

        def _historical_position_description(value: float | None) -> str:
            if value is None:
                return "历史分位待补充"
            return "历史分位{:.0f}%".format(value * 100)

        def _expectation_description() -> str:
            for item in sorted(
                event_facts,
                key=lambda event_item: str(event_item.get("announcement_date", "")).strip(),
                reverse=True,
            ):
                expectation_signal = _clean_text_block(str(item.get("expectation_signal", "")))
                if expectation_signal in PROFESSIONAL_RESEARCH_EXPECTATION_SIGNALS and expectation_signal != "无法判断":
                    return expectation_signal
            return ""

        def _compact_metric_period(value: str) -> str:
            text = _clean_text_block(value)
            if not text:
                return "当前窗口"
            quarter_match = re.search(r"(20\d{2})\s*[年/-]?\s*([1-4])\s*(?:季度|季|Q)", text, re.IGNORECASE)
            if quarter_match:
                return "{}Q{}".format(quarter_match.group(1), quarter_match.group(2))
            month_match = re.search(r"(20\d{2})\s*年\s*([1-9]|1[0-2])\s*月", text)
            if month_match:
                month = int(month_match.group(2))
                return "{}Q{}".format(month_match.group(1), ((month - 1) // 3) + 1)
            iso_date_match = re.search(r"(20\d{2})-(0[1-9]|1[0-2])-\d{2}", text)
            if iso_date_match and ("至" not in text and "-" not in text[10:]):
                month = int(iso_date_match.group(2))
                return "{}Q{}".format(iso_date_match.group(1), ((month - 1) // 3) + 1)
            return text if len(text) <= 10 else "当前窗口"

        def _twenty_day_change_description(value: float | None) -> str:
            if value is None:
                return "走势待补充"
            abs_value = abs(value)
            if value >= 5:
                return "强反弹"
            if value > 0:
                return "弱反弹" if abs_value < 5 else "反弹"
            if value <= -5:
                return "明显回调"
            if value < 0:
                return "弱回调"
            return "横盘"

        def _build_sales_yoy() -> tuple[float | None, str]:
            def _is_sales_event(item: Dict[str, Any]) -> bool:
                title_text = " ".join(
                    str(item.get(key, "")).strip()
                    for key in ("announcement_title", "announcement_type_raw", "announcement_type")
                )
                return "产销快报" in title_text or "月度经营情况" in title_text

            sorted_event_items = sorted(
                event_facts,
                key=lambda item: str(item.get("announcement_date", "")).strip(),
                reverse=True,
            )
            search_items = [item for item in sorted_event_items if _is_sales_event(item)] or sorted_event_items
            if not search_items:
                return None, analysis_timeframe

            for prefer_cumulative in (True, False):
                for item in search_items:
                    metrics = [str(metric).strip() for metric in list(item.get("key_metrics") or []) if str(metric).strip()]
                    for metric_text in metrics:
                        if prefer_cumulative and "累计" not in metric_text:
                            continue
                        if "销量" not in metric_text:
                            continue
                        yoy_value = _extract_event_metric_yoy_value(metric_text)
                        if yoy_value is not None:
                            return yoy_value, (
                                str(item.get("announcement_title", "")).strip()
                                or str(item.get("announcement_date", "")).strip()
                                or analysis_timeframe
                            )
            return None, analysis_timeframe

        net_profit_yoy = _parse_float(growth_data.get("net_profit_yoy"))
        if net_profit_yoy is None:
            event_net_profit_yoy = _extract_event_yoy_by_keywords(["归母净利润", "净利润"], exclude_keywords=["扣非"])
            net_profit_yoy = event_net_profit_yoy / 100 if event_net_profit_yoy is not None else None
        operating_cashflow_yoy = _build_operating_cashflow_yoy()
        latest_pe_ttm = _parse_float(valuation_snapshot.get("latest_pe_ttm"))
        pe_position = _parse_float(valuation_snapshot.get("pe_ttm_3y_position"))
        if pe_position is None:
            pe_position = _parse_float(valuation_snapshot.get("pe_ttm_1y_position"))
        sales_yoy, sales_period = _build_sales_yoy()
        trading_package = dict(analyst_data_packages.get("交易面分析师") or {})
        trading_market = dict(trading_package.get("market") or {})
        change_20d = _parse_float(trading_market.get("change_20d"))

        net_profit_card = build_metric_card(
            metric_key="net_profit_yoy",
            label="归母净利同比",
            value=net_profit_yoy * 100 if net_profit_yoy is not None else 0.0,
            unit="%",
            value_display=_format_percent_display(net_profit_yoy * 100 if net_profit_yoy is not None else None),
            period=str(growth_data.get("note", "")).strip() or latest_period,
            basis="yoy",
            comparison_value=net_profit_yoy * 100 if net_profit_yoy is not None else 0.0,
            comparison_value_display=_format_percent_display(net_profit_yoy * 100 if net_profit_yoy is not None else None),
            comparison_direction=(
                "negative"
                if net_profit_yoy is not None and net_profit_yoy < 0
                else "positive" if net_profit_yoy is not None else "neutral"
            ),
            description=_expectation_description()
            or _metric_direction_description(
                net_profit_yoy,
                positive_text="盈利改善",
                negative_text="盈利承压",
            ),
            takeaway="净利斜率决定盈利修复节奏。",
            source_analyst_roles=["估值/同业分析师"],
        )
        cashflow_card = build_metric_card(
            metric_key="operating_cashflow_yoy",
            label="经营现金流同比",
            value=operating_cashflow_yoy if operating_cashflow_yoy is not None else 0.0,
            unit="%",
            value_display=_format_percent_display(operating_cashflow_yoy),
            period=latest_period,
            basis="yoy",
            comparison_value=operating_cashflow_yoy if operating_cashflow_yoy is not None else 0.0,
            comparison_value_display=_format_percent_display(operating_cashflow_yoy),
            comparison_direction=(
                "positive"
                if operating_cashflow_yoy is not None and operating_cashflow_yoy >= 0
                else "negative" if operating_cashflow_yoy is not None else "neutral"
            ),
            description=_metric_direction_description(
                operating_cashflow_yoy,
                positive_text="现金流改善",
                negative_text="现金流承压",
            ),
            takeaway="现金流兑现决定盈利质量。",
            source_analyst_roles=["基本面分析师"],
        )
        valuation_card = build_metric_card(
            metric_key="latest_pe_ttm",
            label="PE(TTM)",
            value=latest_pe_ttm if latest_pe_ttm is not None else 0.0,
            unit="倍",
            value_display="{:.1f}倍".format(latest_pe_ttm) if latest_pe_ttm is not None else "暂无数据",
            period="最新",
            basis="absolute",
            comparison_value=pe_position if pe_position is not None else 0.0,
            comparison_value_display="{:.0f}%历史分位".format(pe_position * 100) if pe_position is not None else "暂无数据",
            comparison_direction=(
                "negative" if pe_position is not None and pe_position >= 0.7 else "neutral" if pe_position is not None else "neutral"
            ),
            description=_historical_position_description(pe_position),
            takeaway="历史分位决定估值容忍度。",
            source_analyst_roles=["估值/同业分析师"],
        )
        sales_card = build_metric_card(
            metric_key="sales_yoy",
            label="销量累计同比",
            value=sales_yoy if sales_yoy is not None else 0.0,
            unit="%",
            value_display=_format_percent_display(sales_yoy),
            period=sales_period,
            basis="yoy",
            comparison_value=sales_yoy if sales_yoy is not None else 0.0,
            comparison_value_display=_format_percent_display(sales_yoy),
            comparison_direction="positive" if sales_yoy is not None and sales_yoy >= 0 else "negative" if sales_yoy is not None else "neutral",
            description=_compact_metric_period(sales_period),
            takeaway="销量节奏决定事件催化强弱。",
            source_analyst_roles=["预期差/事件分析师"],
        )
        change_20d_card = build_metric_card(
            metric_key="change_20d",
            label="近20日涨幅",
            value=change_20d if change_20d is not None else 0.0,
            unit="%",
            value_display=_format_percent_display(change_20d),
            period=str(trading_market.get("latest_trade_date", "")).strip() or "最新",
            basis="absolute",
            comparison_value=change_20d if change_20d is not None else 0.0,
            comparison_value_display=_format_percent_display(change_20d),
            comparison_direction=(
                "positive"
                if change_20d is not None and change_20d > 0
                else "negative" if change_20d is not None and change_20d < 0 else "neutral"
            ),
            description=_twenty_day_change_description(change_20d),
            takeaway="短线价格弹性反映交易确认度。",
            source_analyst_roles=["交易面分析师"],
        )

        cards: List[Dict[str, Any]] = [
            net_profit_card,
            valuation_card,
            sales_card if sales_yoy is not None else cashflow_card,
            change_20d_card,
        ]
        if sales_yoy is not None and operating_cashflow_yoy is not None:
            cards.append(cashflow_card)
        return cards

    def build_conflict_summary() -> List[Dict[str, Any]]:
        chief_debug = dict(chief_chain_debug or {})
        step1_output = dict(chief_debug.get("step1_output") or {})
        step2_output = dict(chief_debug.get("step2_output") or {})
        conflicts = {
            str(item.get("id", "")).strip(): dict(item)
            for item in list(step1_output.get("conflicts") or [])
            if isinstance(item, dict) and str(item.get("id", "")).strip()
        }
        impacted_section_by_role = {
            "基本面分析师": ["executive_conclusion", "earnings_analysis", "risks_and_validation"],
            "估值/同业分析师": ["executive_conclusion", "valuation_positioning", "risks_and_validation"],
            "预期差/事件分析师": ["executive_conclusion", "expectation_gap", "risks_and_validation"],
            "交易面分析师": ["executive_conclusion", "trading_structure", "risks_and_validation"],
        }

        def extract_impacted_roles(*dimension_texts: Any) -> List[str]:
            impacted_roles: List[str] = []
            for dimension_text in dimension_texts:
                text = str(dimension_text or "").strip()
                matched_roles = sorted(
                    ((text.find(role), role) for role in analyst_roles if role in text),
                    key=lambda item: item[0],
                )
                for _, role in matched_roles:
                    if role not in impacted_roles:
                        impacted_roles.append(role)
            return impacted_roles

        summary_items: List[Dict[str, Any]] = []
        for item in list(step2_output.get("conflict_resolutions") or []):
            if not isinstance(item, dict):
                continue
            conflict_id = str(item.get("conflict_id", "")).strip()
            if not conflict_id:
                continue
            conflict_payload = conflicts.get(conflict_id, {})
            impacted_roles = extract_impacted_roles(
                conflict_payload.get("dimension_a"),
                conflict_payload.get("dimension_b"),
            )
            impacted_section_keys: List[str] = []
            for role in impacted_roles:
                impacted_section_keys.extend(impacted_section_by_role.get(role, []))
            impacted_section_keys = list(dict.fromkeys(impacted_section_keys))
            parties = []
            for side_name in ("a", "b"):
                dimension = _strip_professional_public_qa_noise(
                    str(conflict_payload.get("dimension_{}".format(side_name), "")).strip()
                )
                signal = _strip_professional_public_qa_noise(
                    str(conflict_payload.get("signal_{}".format(side_name), "")).strip()
                )
                evidence_items = clean_public_list(conflict_payload.get("evidence_{}".format(side_name)))
                role = infer_analyst_role(dimension) or dimension
                if role or signal or evidence_items:
                    parties.append(
                        {
                            "role": role,
                            "dimension": dimension,
                            "signal": signal,
                            "evidence_items": evidence_items,
                        }
                    )
            resolution = {
                "decision_type": _strip_professional_public_qa_noise(str(item.get("decision_type", "")).strip()),
                "decision": _strip_professional_public_qa_noise(str(item.get("decision", "")).strip()),
                "evidence_basis": clean_public_list(item.get("evidence_basis")),
                "judgment": _strip_professional_public_qa_noise(str(item.get("judgment", "")).strip()),
                "conclusion": _strip_professional_public_qa_noise(str(item.get("conclusion", "")).strip()),
                "confidence_boundary": _strip_professional_public_qa_noise(
                    str(item.get("confidence_boundary", "")).strip()
                ),
            }
            report_structure = item.get("report_structure")
            if isinstance(report_structure, dict):
                resolution["report_structure"] = {
                    key: _strip_professional_public_qa_noise(str(report_structure.get(key, "")).strip())
                    for key in ("winner_content", "loser_content", "level")
                    if _strip_professional_public_qa_noise(str(report_structure.get(key, "")).strip())
                }
            summary_items.append(
                {
                    "conflict_id": conflict_id,
                    "severity": str(conflict_payload.get("severity", "")).strip() or "medium",
                    "adjudication_status": "resolved",
                    "decision": _strip_professional_public_qa_noise(str(item.get("decision", "")).strip())
                    or "已完成裁决。",
                    "impacted_analyst_roles": list(dict.fromkeys(impacted_roles)),
                    "impacted_section_keys": impacted_section_keys,
                    "parties": parties,
                    "resolution": resolution,
                    "impacted_sections": [
                        {"section_key": section_key, "title": section_title_by_key.get(section_key, section_key)}
                        for section_key in impacted_section_keys
                    ],
                }
            )
        return summary_items

    def build_chief_sections() -> tuple[List[Dict[str, Any]], str]:
        chief_debug = dict(chief_chain_debug or {})
        step3_output = dict(chief_debug.get("step3_output") or {})
        section_reasoning = dict(step3_output.get("section_reasoning") or {})
        public_section_map = {
            str(section.get("title", "")).strip(): _strip_professional_public_qa_noise(str(section.get("body", "")).strip())
            for section in list(public_chief_report.get("sections") or [])
            if str(section.get("title", "")).strip()
        }
        conflict_summary_items = build_conflict_summary()
        related_sections_by_conflict: Dict[str, List[str]] = {}
        for item in conflict_summary_items:
            conflict_id = str(item.get("conflict_id", "")).strip()
            section_keys = [str(key).strip() for key in list(item.get("impacted_section_keys") or []) if str(key).strip()]
            if conflict_id and section_keys:
                related_sections_by_conflict[conflict_id] = section_keys

        sections: List[Dict[str, Any]] = []
        paragraphs: List[str] = []
        for display_order, (section_key, title) in enumerate(PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ORDER, start=1):
            body = ""
            for legacy_title in PROFESSIONAL_RESEARCH_SCHEMA_SECTION_SOURCE_TITLES.get(section_key, []):
                candidate = _clean_text_block(public_section_map.get(legacy_title, ""))
                if candidate:
                    body = candidate
                    break
            if not body:
                continue
            related_conflict_ids = [
                conflict_id
                for conflict_id, section_keys in related_sections_by_conflict.items()
                if section_key in section_keys
            ]
            sections.append(
                {
                    "section_key": section_key,
                    "display_order": display_order,
                    "title": title,
                    "body": body,
                    "source_analyst_roles": list(PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ROLE_MAP.get(section_key, [])),
                    "related_conflict_ids": related_conflict_ids,
                    "evidence_items": [
                        {
                            "evidence_id": "{}-e{}".format(section_key, evidence_index),
                            "text": evidence_text,
                            "source": "section_reasoning",
                            **(
                                {"analyst_role": infer_analyst_role(evidence_text)}
                                if infer_analyst_role(evidence_text)
                                else {}
                            ),
                            **({"conflict_id": related_conflict_ids[0]} if related_conflict_ids else {}),
                        }
                        for evidence_index, evidence_text in enumerate(
                            clean_public_list(dict(section_reasoning.get(section_key) or {}).get("evidence")),
                            start=1,
                        )
                    ],
                }
            )
            paragraphs.append("{}：{}".format(title, body))
        return sections, "\n\n".join(paragraphs)

    analyst_cards: List[Dict[str, Any]] = []
    analyst_output_map = {str(item.get("analyst_role", "")).strip(): item for item in analyst_outputs}
    public_chief_report = _build_professional_public_chief_report(chief_report, company_name=company_name)
    for display_order, (analyst_key, analyst_role) in enumerate(PROFESSIONAL_RESEARCH_ANALYST_ORDER, start=1):
        output = analyst_output_map.get(analyst_role) or {}
        analyst_cards.append(
            {
                "type": "analyst_card",
                "analyst_key": analyst_key,
                "display_order": display_order,
                "analyst_role": analyst_role,
                "title": _strip_professional_public_qa_noise(str(output.get("headline", "")).strip()) or analyst_role,
                "headline": _strip_professional_public_qa_noise(str(output.get("headline", "")).strip()),
                "core_profile_sentence": _strip_professional_public_qa_noise(
                    str(output.get("core_profile_sentence", "")).strip()
                ),
                "thesis": _strip_professional_public_qa_noise(str(output.get("thesis", "")).strip()),
                "body_paragraphs": [
                    _strip_professional_public_qa_noise(str(item).strip())
                    for item in list(output.get("body_paragraphs") or [])
                    if _strip_professional_public_qa_noise(str(item).strip())
                ],
                "evidence_items": [
                    _strip_professional_public_qa_noise(str(item).strip())
                    for item in list(output.get("evidence_items") or [])
                    if _strip_professional_public_qa_noise(str(item).strip())
                ],
                "risk_notes": [
                    _strip_professional_public_qa_noise(str(item).strip())
                    for item in list(output.get("risk_notes") or [])
                    if _strip_professional_public_qa_noise(str(item).strip())
                ],
                "chief_analyst_memo": _strip_professional_public_qa_noise(
                    str(output.get("chief_analyst_memo", "")).strip()
                ),
            }
        )

    chief_sections, chief_report_text = build_chief_sections()
    step3_output = dict(dict(chief_chain_debug or {}).get("step3_output") or {})
    source_report_markdown = str(step3_output.get("final_report_markdown", ""))
    signal_direction, signal_label = normalize_signal(
        str(dict(chief_chain_debug or {}).get("step1_output", {}) and dict((chief_chain_debug or {}).get("step1_output") or {}).get("dominant_direction", ""))
    )
    stock_code = str((analyst_data_packages.get("基本面分析师") or {}).get("stock_code", "")).strip()
    normalized_stock_code = stock_code.removeprefix("sh.").removeprefix("sz.")
    chief_report_card = {
        "type": "chief_report_card",
        "title": "{}研报总览".format(company_name or "公司"),
        "company_name": company_name,
        "stock_code": normalized_stock_code,
        "signal_direction": signal_direction,
        "signal_label": signal_label,
        "summary": public_chief_report["summary"],
        "key_numbers_strip": build_key_numbers_strip(),
    }
    for field_name in ("report_title", "executive_bullets", "core_debate"):
        field_value = public_chief_report.get(field_name)
        if field_value:
            chief_report_card[field_name] = field_value
    chief_report_block = {
        "type": "chief_report",
        "title": "总稿",
        "sections": chief_sections,
        "report_text": str(public_chief_report.get("report_text", "")).strip() or chief_report_text,
        "report_markdown": str(public_chief_report.get("report_markdown", "")).strip()
        or str(public_chief_report.get("report_text", "")).strip()
        or build_report_markdown(chief_sections),
    }
    if source_report_markdown.strip():
        chief_report_block["source_report_markdown"] = source_report_markdown
    for field_name in ("report_title", "executive_bullets", "core_debate"):
        field_value = public_chief_report.get(field_name)
        if field_value:
            chief_report_block[field_name] = field_value
    return {
        "analyst_cards": analyst_cards,
        "chief_report_card": chief_report_card,
        "chief_report_block": chief_report_block,
        "conflict_adjudication_summary": build_conflict_summary(),
        "cards": [
            {
                "type": "professional_research_summary",
                "title": "{} 专业研报分析".format(company_name),
                "summary": public_chief_report["summary"],
            },
            chief_report_card,
            *analyst_cards,
        ],
        "display_blocks": [chief_report_block],
    }


__all__ = [
    '_build_professional_render_payload',
]
