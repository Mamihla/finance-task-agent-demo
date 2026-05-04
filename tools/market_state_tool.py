"""Single-company market-state research tool."""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any, Dict, List

import pandas as pd

try:
    import akshare as ak
except Exception:  # pragma: no cover - environment dependent
    ak = None

from finance.a_share_mcp_client import build_market_state_mcp_overlay
from finance.metric_series_curator import DEFAULT_TREND_METRICS, load_metric_series_curated
from finance.stage2_config import STAGE1_STOCK_POOL
from tools.finance_kb_tool import finance_kb_search
from tools.finance_tool_common import (
    company_scope_error,
    find_company_mentions,
    load_all_metric_records,
    normalize_numeric_string,
)


STATUS_POSITIVE = "偏强"
STATUS_NEUTRAL = "中性"
STATUS_NEGATIVE = "承压"

DIMENSION_FUNDAMENTALS = "基本面"
DIMENSION_ANNOUNCEMENT = "公告/事件"
DIMENSION_TECHNICAL = "技术面"

FACT_TYPE_MARKET_STATE = "market_state_research"
TECH_LOOKBACK_DAYS = 60
TECH_FETCH_BUFFER_DAYS = 180
TECH_FETCH_RETRY_COUNT = 3

FUNDAMENTAL_METRICS = list(DEFAULT_TREND_METRICS) + ["资产负债率"]
OUT_OF_SCOPE_KEYWORDS = ["买入", "卖出", "持有", "目标价", "投资建议", "估值", "仓位"]
MARKET_WIDE_KEYWORDS = ["大盘", "指数", "全市场", "板块", "行业"]
POSITIVE_ANNOUNCEMENT_KEYWORDS = ["增长", "提升", "改善", "创新高", "回升", "突破", "扩张", "盈利"]
NEGATIVE_ANNOUNCEMENT_KEYWORDS = ["下滑", "下降", "亏损", "承压", "风险", "不确定", "减值", "波动"]


def _parse_payload(raw_text: str) -> Dict[str, Any]:
    text = str(raw_text or "").strip()
    if not text.startswith("{"):
        return {}
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _dedupe_citations(citations: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    deduped: List[Dict[str, Any]] = []
    seen = set()
    for citation in citations:
        if not isinstance(citation, dict):
            continue
        key = (
            str(citation.get("company_name", "")).strip(),
            str(citation.get("announcement_title", "")).strip(),
            str(citation.get("announcement_date", "")).strip(),
            str(citation.get("page_number", "")).strip(),
            str(citation.get("unit_id", "")).strip(),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(citation)
    return deduped


def _build_ineligible_payload(query: str, company_name: str, reason: str, message: str) -> str:
    return json.dumps(
        {
            "tool_name": "market_state_research",
            "success": False,
            "tool_status": reason,
            "planner_observation": message,
            "evidence_payload": {
                "tool_name": "market_state_research",
                "fact_type": FACT_TYPE_MARKET_STATE,
                "answer_text": message,
                "key_facts": [message],
                "citations": [],
            },
            "analysis_payload": {
                "company_name": company_name,
                "analysis_date": str(date.today()),
                "overall_state": STATUS_NEUTRAL,
                "dimensions": [],
                "key_risks": [],
                "missing_data": [message],
            },
            "query": str(query or "").strip(),
        },
        ensure_ascii=False,
    )


def _build_dimension_result(
    dimension: str,
    *,
    status: str,
    summary: str,
    key_facts: List[str] | None = None,
    citations: List[Dict[str, Any]] | None = None,
    data_gap: str = "",
    score: int = 0,
    risk_flags: List[str] | None = None,
) -> Dict[str, Any]:
    return {
        "dimension": dimension,
        "status": status,
        "summary": summary,
        "key_facts": [str(item).strip() for item in (key_facts or []) if str(item).strip()],
        "citations": _dedupe_citations(list(citations or [])),
        "data_gap": str(data_gap or "").strip(),
        "score": int(score or 0),
        "risk_flags": [str(item).strip() for item in (risk_flags or []) if str(item).strip()],
    }


def _parse_optional_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _format_optional_number(value: float | None, *, digits: int = 2, suffix: str = "") -> str:
    if value is None:
        return "未返回"
    return "{value:.{digits}f}{suffix}".format(value=value, digits=digits, suffix=suffix)


def _format_optional_percent(value: float | None, *, digits: int = 2) -> str:
    return _format_optional_number(value, digits=digits, suffix="%")


def _describe_ratio_position(value: float | None) -> str:
    if value is None:
        return "位置未返回"
    percentile = value * 100.0
    if percentile >= 70:
        return "位于近 60 日偏高分位（{:.0f}%）".format(percentile)
    if percentile <= 30:
        return "位于近 60 日偏低分位（{:.0f}%）".format(percentile)
    return "位于近 60 日中位附近（{:.0f}%）".format(percentile)


def _status_from_score(score: int, *, positive_threshold: int = 2, negative_threshold: int = -2) -> str:
    if score >= positive_threshold:
        return STATUS_POSITIVE
    if score <= negative_threshold:
        return STATUS_NEGATIVE
    return STATUS_NEUTRAL


def _status_score(status: str) -> int:
    if status == STATUS_POSITIVE:
        return 1
    if status == STATUS_NEGATIVE:
        return -1
    return 0


def _reverse_stock_pool() -> Dict[str, str]:
    return {company_name: stock_code for stock_code, company_name in STAGE1_STOCK_POOL.items()}


def _extract_year(query: str) -> str:
    match = re.search(r"(20\d{2})", str(query or ""))
    return match.group(1) if match else ""


def _build_finance_query(company_name: str, query_year: str, topic: str) -> str:
    if query_year:
        return "{} {} 年{}".format(company_name, query_year, topic)
    return "{} {}".format(company_name, topic)


def _extract_answer_text(payload: Dict[str, Any]) -> str:
    evidence_payload = payload.get("evidence_payload") or {}
    return str(
        evidence_payload.get("answer_text")
        or payload.get("planner_observation")
        or ""
    ).strip()


def _score_metric_direction(metric_name: str, start_value: float, end_value: float) -> int:
    if metric_name == "资产负债率":
        if end_value <= start_value - 1.0:
            return 1
        if end_value >= start_value + 1.0:
            return -1
        return 0

    baseline = abs(start_value) if start_value not in (None, 0) else 0.0
    if baseline <= 0:
        if end_value > 0:
            return 1
        if end_value < 0:
            return -1
        return 0

    change_ratio = (end_value - start_value) / baseline
    if change_ratio >= 0.05:
        return 1
    if change_ratio <= -0.05:
        return -1
    return 0


def _describe_metric_series(metric_item: Dict[str, Any]) -> str:
    points = list(metric_item.get("points") or [])
    if len(points) < 2:
        last_point = points[-1] if points else {}
        return "{metric_name}：最新值 {value}".format(
            metric_name=str(metric_item.get("metric_name", "")).strip(),
            value=str(last_point.get("value_display", "")).strip(),
        )
    first_point = points[0]
    last_point = points[-1]
    metric_name = str(metric_item.get("metric_name", "")).strip()
    if metric_name == "资产负债率":
        return "{metric_name}：{start_year} 年 {start_value}，{end_year} 年 {end_value}".format(
            metric_name=metric_name,
            start_year=first_point["year"],
            start_value=first_point["value_display"],
            end_year=last_point["year"],
            end_value=last_point["value_display"],
        )
    direction = "增至" if float(last_point["value_numeric"]) >= float(first_point["value_numeric"]) else "降至"
    return "{metric_name}：{start_year} 年 {start_value}，{end_year} 年 {direction} {end_value}".format(
        metric_name=metric_name,
        start_year=first_point["year"],
        start_value=first_point["value_display"],
        end_year=last_point["year"],
        direction=direction,
        end_value=last_point["value_display"],
    )


def _build_citation_from_source_ref(source_ref: Dict[str, Any], company_name: str) -> Dict[str, Any]:
    preview = str(source_ref.get("content_preview") or "").strip()
    unit_id = str(source_ref.get("evidence_unit_id") or "").strip()
    return {
        "company_name": company_name,
        "announcement_title": str(source_ref.get("announcement_title", "")).strip(),
        "announcement_date": str(source_ref.get("announcement_date", "")).strip(),
        "page_number": int(source_ref.get("page_number") or 0),
        "unit_id": unit_id,
        "content_preview": preview,
        "expanded_preview": preview,
        "anchor_content_preview": preview,
        "expanded_unit_ids": [unit_id] if unit_id else [],
    }


def _build_citation_from_metric_record(record: Dict[str, Any]) -> Dict[str, Any]:
    preview = str(record.get("evidence_text") or "").strip()
    unit_id = str(record.get("evidence_unit_id") or "").strip()
    return {
        "company_name": str(record.get("company_name", "")).strip(),
        "announcement_title": str(record.get("announcement_title", "")).strip(),
        "announcement_date": str(record.get("announcement_date", "")).strip(),
        "page_number": int(record.get("evidence_page") or 0),
        "unit_id": unit_id,
        "content_preview": preview,
        "expanded_preview": preview,
        "anchor_content_preview": preview,
        "expanded_unit_ids": [unit_id] if unit_id else [],
    }


def _build_fallback_fundamental_result(company_name: str) -> Dict[str, Any]:
    latest_records = [
        record
        for record in load_all_metric_records()
        if str(record.get("company_name", "")).strip() == company_name
        and str(record.get("metric_name", "")).strip() in {"营业收入", "归母净利润", "经营活动现金流", "资产负债率"}
    ]
    if not latest_records:
        return _build_dimension_result(
            DIMENSION_FUNDAMENTALS,
            status=STATUS_NEUTRAL,
            summary="当前未拿到可直接用于基本面研判的核心年报指标。",
            data_gap="缺少连续多年核心财务指标，基本面维度仅能保守处理。",
        )

    latest_records.sort(
        key=lambda item: (
            str(item.get("announcement_date", "")),
            str(item.get("announcement_id", "")),
            str(item.get("metric_name", "")),
        ),
        reverse=True,
    )
    chosen: Dict[str, Dict[str, Any]] = {}
    for record in latest_records:
        metric_name = str(record.get("metric_name", "")).strip()
        chosen.setdefault(metric_name, record)

    score = 0
    key_facts: List[str] = []
    citations: List[Dict[str, Any]] = []
    risk_flags: List[str] = []

    revenue_record = chosen.get("营业收入")
    if revenue_record:
        key_facts.append(
            "营业收入：{} {}".format(
                normalize_numeric_string(str(revenue_record.get("metric_value", ""))),
                str(revenue_record.get("metric_unit", "")).strip(),
            ).strip()
        )
        citations.append(_build_citation_from_metric_record(revenue_record))
        score += 1

    profit_record = chosen.get("归母净利润")
    if profit_record:
        profit_value = float(normalize_numeric_string(str(profit_record.get("metric_value", "0")) or "0"))
        key_facts.append(
            "归母净利润：{} {}".format(
                normalize_numeric_string(str(profit_record.get("metric_value", ""))),
                str(profit_record.get("metric_unit", "")).strip(),
            ).strip()
        )
        citations.append(_build_citation_from_metric_record(profit_record))
        score += 1 if profit_value > 0 else -1
        if profit_value <= 0:
            risk_flags.append("归母净利润为负，盈利质量承压。")

    cashflow_record = chosen.get("经营活动现金流")
    if cashflow_record:
        cashflow_value = float(normalize_numeric_string(str(cashflow_record.get("metric_value", "0")) or "0"))
        key_facts.append(
            "经营活动现金流：{} {}".format(
                normalize_numeric_string(str(cashflow_record.get("metric_value", ""))),
                str(cashflow_record.get("metric_unit", "")).strip(),
            ).strip()
        )
        citations.append(_build_citation_from_metric_record(cashflow_record))
        score += 1 if cashflow_value > 0 else -1
        if cashflow_value <= 0:
            risk_flags.append("经营活动现金流为负，现金回收需要继续跟踪。")

    debt_record = chosen.get("资产负债率")
    if debt_record:
        debt_value = float(normalize_numeric_string(str(debt_record.get("metric_value", "0")) or "0"))
        key_facts.append("资产负债率：{} {}".format(
            normalize_numeric_string(str(debt_record.get("metric_value", ""))),
            str(debt_record.get("metric_unit", "")).strip(),
        ).strip())
        citations.append(_build_citation_from_metric_record(debt_record))
        if debt_value >= 70:
            score -= 1
            risk_flags.append("资产负债率偏高，财务杠杆需要关注。")
        elif debt_value <= 55:
            score += 1

    status = _status_from_score(score, positive_threshold=2, negative_threshold=-1)
    summary = "{} 当前能拿到最新一期核心指标，但缺少充分的多年份连续序列，基本面暂按{}处理。".format(
        company_name,
        status,
    )
    return _build_dimension_result(
        DIMENSION_FUNDAMENTALS,
        status=status,
        summary=summary,
        key_facts=key_facts[:4],
        citations=citations[:4],
        data_gap="缺少连续多年核心财务指标，当前基本面判断主要依据最新一期年报。",
        score=score,
        risk_flags=risk_flags,
    )


def _run_fundamentals_worker(company_name: str, user_query: str) -> Dict[str, Any]:
    del user_query
    series_items = [
        item
        for item in load_metric_series_curated()
        if str(item.get("company_name", "")).strip() == company_name
        and str(item.get("metric_name", "")).strip() in FUNDAMENTAL_METRICS
    ]
    if not series_items:
        return _build_fallback_fundamental_result(company_name)

    ordered_series = sorted(series_items, key=lambda item: int(item.get("metric_order", 999) or 999))
    score = 0
    key_facts: List[str] = []
    citations: List[Dict[str, Any]] = []
    risk_flags: List[str] = []
    latest_year = 0

    for metric_item in ordered_series:
        points = list(metric_item.get("points") or [])
        if len(points) < 2:
            continue
        first_point = points[0]
        last_point = points[-1]
        latest_year = max(latest_year, int(last_point.get("year") or 0))
        score += _score_metric_direction(
            str(metric_item.get("metric_name", "")).strip(),
            float(first_point.get("value_numeric") or 0.0),
            float(last_point.get("value_numeric") or 0.0),
        )
        key_facts.append(_describe_metric_series(metric_item))
        source_refs = list(metric_item.get("source_refs") or [])
        if source_refs:
            citations.append(_build_citation_from_source_ref(source_refs[-1], company_name))

    status = _status_from_score(score, positive_threshold=2, negative_threshold=-2)
    if status == STATUS_NEGATIVE:
        risk_flags.append("多项核心财务指标趋势未形成共振，基本面仍需继续验证。")
    elif status == STATUS_NEUTRAL:
        risk_flags.append("核心指标存在分化，基本面结论暂不宜做过强判断。")

    data_gap = ""
    if len(key_facts) < 3:
        data_gap = "可用的多年份核心财务指标不足 3 项，基本面维度完整性有限。"

    latest_year_text = "{} 年".format(latest_year) if latest_year else "最新一期"
    summary = "{} 的{}核心财务序列显示，营收、利润、现金流与杠杆信号综合后，基本面判断为{}。".format(
        company_name,
        latest_year_text,
        status,
    )
    return _build_dimension_result(
        DIMENSION_FUNDAMENTALS,
        status=status,
        summary=summary,
        key_facts=key_facts[:5],
        citations=citations[:5],
        data_gap=data_gap,
        score=score,
        risk_flags=risk_flags,
    )


def _announcement_text_score(text: str) -> int:
    score = 0
    for keyword in POSITIVE_ANNOUNCEMENT_KEYWORDS:
        if keyword in text:
            score += 1
    for keyword in NEGATIVE_ANNOUNCEMENT_KEYWORDS:
        if keyword in text:
            score -= 1
    return score


def _truncate_text(text: str, limit: int = 70) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) <= limit:
        return cleaned
    return "{}...".format(cleaned[: limit - 3])


def _is_finance_payload_usable(payload: Dict[str, Any]) -> bool:
    if not payload:
        return False
    if not bool(payload.get("success")):
        return False
    tool_status = str(payload.get("tool_status", "")).strip()
    return tool_status == "ok"


def _run_announcement_worker(company_name: str, user_query: str) -> Dict[str, Any]:
    query_year = _extract_year(user_query)
    annual_query = _build_finance_query(company_name, query_year, "年报重点")
    forecast_query = _build_finance_query(company_name, query_year, "业绩预告重点") if query_year else "{} 业绩预告重点".format(company_name)
    annual_payload = _parse_payload(finance_kb_search(annual_query))
    forecast_payload = _parse_payload(finance_kb_search(forecast_query))

    score = 0
    citations: List[Dict[str, Any]] = []
    key_facts: List[str] = []
    risk_flags: List[str] = []
    data_gaps: List[str] = []

    annual_answer = _extract_answer_text(annual_payload)
    if _is_finance_payload_usable(annual_payload) and annual_answer:
        key_facts.append("年报重点：{}".format(_truncate_text(annual_answer)))
        citations.extend(list((annual_payload.get("evidence_payload") or {}).get("citations") or []))
        score += max(-1, min(1, _announcement_text_score(annual_answer)))
    else:
        data_gaps.append("年报重点未拿到稳定结果。")

    forecast_answer = _extract_answer_text(forecast_payload)
    if _is_finance_payload_usable(forecast_payload) and forecast_answer:
        key_facts.append("业绩预告：{}".format(_truncate_text(forecast_answer)))
        citations.extend(list((forecast_payload.get("evidence_payload") or {}).get("citations") or []))
        score += max(-1, min(1, _announcement_text_score(forecast_answer)))
    else:
        data_gaps.append("业绩预告重点未拿到稳定结果。")

    status = _status_from_score(score, positive_threshold=1, negative_threshold=-1)
    if not key_facts:
        status = STATUS_NEUTRAL

    if not risk_flags and status == STATUS_NEGATIVE:
        risk_flags.append("公告/事件侧的正负面信号偏弱，当前结论更偏谨慎。")

    summary = "{} 的公告/事件维度综合年报和业绩预告信号后，当前判断为{}。".format(
        company_name,
        status,
    )
    return _build_dimension_result(
        DIMENSION_ANNOUNCEMENT,
        status=status,
        summary=summary,
        key_facts=key_facts[:5],
        citations=citations[:5],
        data_gap="；".join(data_gaps),
        score=score,
        risk_flags=risk_flags,
    )


def _fetch_price_history(stock_code: str) -> pd.DataFrame:
    if ak is None:
        raise RuntimeError("akshare_unavailable")
    end_date = date.today()
    start_date = end_date - timedelta(days=TECH_FETCH_BUFFER_DAYS)
    last_error: Exception | None = None
    for attempt in range(TECH_FETCH_RETRY_COUNT):
        try:
            return ak.stock_zh_a_hist(
                symbol=stock_code,
                period="daily",
                start_date=start_date.strftime("%Y%m%d"),
                end_date=end_date.strftime("%Y%m%d"),
                adjust="qfq",
            )
        except Exception as exc:  # pragma: no cover - network dependent
            last_error = exc
            if attempt + 1 >= TECH_FETCH_RETRY_COUNT:
                break
            time.sleep(1.0)
    daily_symbol = "sh{}".format(stock_code) if stock_code.startswith("6") else "sz{}".format(stock_code)
    try:
        fallback_frame = ak.stock_zh_a_daily(symbol=daily_symbol, adjust="qfq")
        if "date" in fallback_frame.columns:
            fallback_frame = fallback_frame.copy()
            fallback_frame["date"] = pd.to_datetime(fallback_frame["date"], errors="coerce")
            fallback_frame = fallback_frame[fallback_frame["date"] >= pd.Timestamp(start_date)]
        return fallback_frame
    except Exception as exc:  # pragma: no cover - network dependent
        last_error = exc
    if last_error is not None:  # pragma: no cover - defensive
        raise last_error
    raise RuntimeError("price_fetch_failed")


def _prepare_price_frame(raw_frame: pd.DataFrame) -> pd.DataFrame:
    frame = raw_frame.copy()
    english_column_map = {
        "date": "日期",
        "open": "开盘",
        "close": "收盘",
        "high": "最高",
        "low": "最低",
        "volume": "成交量",
        "amount": "成交额",
        "turnover": "换手率",
    }
    if "日期" not in frame.columns and "date" in frame.columns:
        frame = frame.rename(columns=english_column_map)
    if "日期" not in frame.columns or "收盘" not in frame.columns:
        raise RuntimeError("price_schema_invalid")
    numeric_columns = ["开盘", "收盘", "最高", "最低", "成交量", "成交额", "涨跌幅", "涨跌额", "换手率"]
    for column in numeric_columns:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["日期"] = pd.to_datetime(frame["日期"], errors="coerce")
    frame = frame.dropna(subset=["日期", "收盘"]).sort_values("日期").reset_index(drop=True)
    return frame


def _compute_rsi(close_series: pd.Series, period: int = 14) -> pd.Series:
    delta = close_series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, pd.NA)
    rsi = 100 - (100 / (1 + rs))
    rsi = rsi.fillna(100).where(avg_loss.ne(0), 100)
    return rsi


def _build_technical_chart_payload(company_name: str, recent_frame: pd.DataFrame) -> Dict[str, Any]:
    if recent_frame.empty:
        return {}

    ordered = recent_frame.sort_values("日期").reset_index(drop=True).copy()
    candles = [
        {
            "date": row["日期"].date().isoformat(),
            "open": float(row["开盘"]),
            "high": float(row["最高"]),
            "low": float(row["最低"]),
            "close": float(row["收盘"]),
        }
        for _, row in ordered.iterrows()
    ]
    moving_averages = [
        {
            "date": row["日期"].date().isoformat(),
            "ma20": float(row["MA20"]),
            "ma60": float(row["MA60"]),
        }
        for _, row in ordered.iterrows()
        if pd.notna(row["MA20"]) and pd.notna(row["MA60"])
    ]
    volume_series = [
        {
            "date": row["日期"].date().isoformat(),
            "volume": float(row["成交量"]) if pd.notna(row.get("成交量")) else 0.0,
            "turnover": float(row["成交额"]) if pd.notna(row.get("成交额")) else 0.0,
        }
        for _, row in ordered.iterrows()
    ]
    indicator_series = [
        {
            "date": row["日期"].date().isoformat(),
            "macd_dif": float(row["MACD"]),
            "macd_dea": float(row["MACD_SIGNAL"]),
            "macd_hist": float(row["MACD_HIST"]),
            "rsi14": float(row["RSI14"]),
        }
        for _, row in ordered.iterrows()
        if pd.notna(row["MACD"]) and pd.notna(row["MACD_SIGNAL"]) and pd.notna(row["MACD_HIST"]) and pd.notna(row["RSI14"])
    ]

    latest = ordered.iloc[-1]
    previous = ordered.iloc[-2] if len(ordered) >= 2 else latest
    previous_close = float(previous["收盘"])
    latest_close = float(latest["收盘"])
    change_pct = None
    if abs(previous_close) > 1e-12:
        change_pct = (latest_close / previous_close - 1.0) * 100.0

    if not candles or not moving_averages or not volume_series or not indicator_series:
        return {}

    return {
        "card_type": "technical_market_chart",
        "title": "{} 技术面图卡".format(company_name),
        "subtitle": "近阶段价格、量能与指标快照",
        "company_name": company_name,
        "window_start": candles[0]["date"],
        "window_end": candles[-1]["date"],
        "candles": candles,
        "moving_averages": moving_averages,
        "volume_series": volume_series,
        "indicator_series": indicator_series,
        "latest_snapshot": {
            "close": latest_close,
            "change_pct": round(change_pct, 4) if change_pct is not None else None,
            "ma20": float(latest["MA20"]) if pd.notna(latest["MA20"]) else None,
            "ma60": float(latest["MA60"]) if pd.notna(latest["MA60"]) else None,
            "volume": float(latest["成交量"]) if pd.notna(latest.get("成交量")) else None,
            "turnover": float(latest["成交额"]) if pd.notna(latest.get("成交额")) else None,
            "macd_hist": float(latest["MACD_HIST"]) if pd.notna(latest["MACD_HIST"]) else None,
            "rsi14": float(latest["RSI14"]) if pd.notna(latest["RSI14"]) else None,
        },
    }


def _run_technical_worker(company_name: str, user_query: str) -> Dict[str, Any]:
    del user_query
    stock_code = _reverse_stock_pool().get(company_name, "")
    if not stock_code:
        return _build_dimension_result(
            DIMENSION_TECHNICAL,
            status=STATUS_NEUTRAL,
            summary="当前未找到公司对应的行情代码，技术面维度暂不可用。",
            data_gap="缺少股票代码映射，无法拉取近 60 个交易日行情。",
        )

    try:
        price_frame = _prepare_price_frame(_fetch_price_history(stock_code))
    except Exception as exc:  # pragma: no cover - depends on runtime data source
        return _build_dimension_result(
            DIMENSION_TECHNICAL,
            status=STATUS_NEUTRAL,
            summary="行情数据暂时不可用，技术面维度本轮未参与综合打分。",
            data_gap="近 60 个交易日行情获取失败：{}。".format(exc),
        )

    if len(price_frame) < TECH_LOOKBACK_DAYS:
        return _build_dimension_result(
            DIMENSION_TECHNICAL,
            status=STATUS_NEUTRAL,
            summary="行情样本不足 60 个交易日，技术面维度暂按中性处理。",
            data_gap="近 60 个交易日有效行情不足。",
        )

    frame = price_frame.copy()
    frame["MA20"] = frame["收盘"].rolling(20).mean()
    frame["MA60"] = frame["收盘"].rolling(60).mean()
    frame["EMA12"] = frame["收盘"].ewm(span=12, adjust=False).mean()
    frame["EMA26"] = frame["收盘"].ewm(span=26, adjust=False).mean()
    frame["MACD"] = frame["EMA12"] - frame["EMA26"]
    frame["MACD_SIGNAL"] = frame["MACD"].ewm(span=9, adjust=False).mean()
    frame["MACD_HIST"] = frame["MACD"] - frame["MACD_SIGNAL"]
    frame["RSI14"] = _compute_rsi(frame["收盘"], period=14)

    recent = frame.tail(TECH_LOOKBACK_DAYS).reset_index(drop=True)
    latest = recent.iloc[-1]
    previous = recent.iloc[-2] if len(recent) >= 2 else latest

    score = 0
    risk_flags: List[str] = []
    key_facts: List[str] = []

    latest_close = float(latest["收盘"])
    ma20 = float(latest["MA20"])
    ma60 = float(latest["MA60"])
    macd_value = float(latest["MACD"])
    signal_value = float(latest["MACD_SIGNAL"])
    hist_value = float(latest["MACD_HIST"])
    rsi_value = float(latest["RSI14"])

    if latest_close > ma20 > ma60:
        score += 2
        key_facts.append("最新收盘价 {:.2f} 高于 MA20 {:.2f} 且 MA20 高于 MA60 {:.2f}。".format(latest_close, ma20, ma60))
    elif latest_close < ma20 < ma60:
        score -= 2
        key_facts.append("最新收盘价 {:.2f} 低于 MA20 {:.2f} 且 MA20 低于 MA60 {:.2f}。".format(latest_close, ma20, ma60))
    else:
        key_facts.append("最新收盘价 {:.2f}、MA20 {:.2f}、MA60 {:.2f} 呈分化状态。".format(latest_close, ma20, ma60))

    if macd_value >= signal_value and hist_value >= float(previous["MACD_HIST"]):
        score += 1
        key_facts.append("MACD {:.2f} 位于信号线 {:.2f} 上方，动能仍在改善。".format(macd_value, signal_value))
    elif macd_value < signal_value and hist_value <= float(previous["MACD_HIST"]):
        score -= 1
        key_facts.append("MACD {:.2f} 低于信号线 {:.2f}，短线动能偏弱。".format(macd_value, signal_value))
    else:
        key_facts.append("MACD 与信号线接近，短线动能暂未形成明确方向。")

    if rsi_value >= 70:
        risk_flags.append("RSI14 {:.1f} 已偏高，短线存在过热风险。".format(rsi_value))
    elif rsi_value <= 30:
        score -= 1
        risk_flags.append("RSI14 {:.1f} 偏低，说明短线仍处弱势区间。".format(rsi_value))
    elif rsi_value >= 55:
        score += 1
        key_facts.append("RSI14 {:.1f} 处在偏强区间，但尚未进入极端过热。".format(rsi_value))
    else:
        key_facts.append("RSI14 {:.1f} 处于中性偏弱区间。".format(rsi_value))

    status = _status_from_score(score, positive_threshold=2, negative_threshold=-2)
    if not risk_flags and status == STATUS_NEGATIVE:
        risk_flags.append("均线、MACD 与 RSI 未形成偏强共振，技术面仍偏弱。")

    summary = "{} 的近 {} 个交易日技术面以均线、MACD 和 RSI14 综合判断为{}。".format(
        company_name,
        TECH_LOOKBACK_DAYS,
        status,
    )
    result = _build_dimension_result(
        DIMENSION_TECHNICAL,
        status=status,
        summary=summary,
        key_facts=key_facts[:5],
        data_gap="",
        score=score,
        risk_flags=risk_flags,
    )
    chart_payload = _build_technical_chart_payload(company_name, recent)
    if chart_payload:
        result["chart_payload"] = chart_payload
    return result


def _apply_mcp_overlay_to_dimensions(dimensions: List[Dict[str, Any]], mcp_overlay: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not bool(mcp_overlay.get("mcp_enhanced")):
        return dimensions

    dimension_map = {item["dimension"]: item for item in dimensions}
    financial_excerpt = str(mcp_overlay.get("financial_excerpt", "")).strip()
    forecast_excerpt = str(mcp_overlay.get("forecast_excerpt", "")).strip()

    fundamentals = dimension_map.get(DIMENSION_FUNDAMENTALS)
    if fundamentals is not None and financial_excerpt:
        fundamentals.setdefault("key_facts", []).append("专业数据增强（财务指标）：{}".format(financial_excerpt))

    announcement = dimension_map.get(DIMENSION_ANNOUNCEMENT)
    if announcement is not None and forecast_excerpt:
        announcement.setdefault("key_facts", []).append("专业数据增强（业绩预告）：{}".format(forecast_excerpt))

    technical = dimension_map.get(DIMENSION_TECHNICAL)
    if technical is not None:
        technical_gap = str(technical.get("data_gap", "")).strip()
        if technical_gap:
            technical_snapshot_result = _build_mcp_technical_snapshot_result(mcp_overlay)
            if technical_snapshot_result is not None:
                technical.update(
                    {
                        "status": technical_snapshot_result["status"],
                        "summary": technical_snapshot_result["summary"],
                        "key_facts": list(technical_snapshot_result.get("key_facts") or []),
                        "data_gap": technical_snapshot_result.get("data_gap", ""),
                        "score": technical_snapshot_result.get("score", technical.get("score", 0)),
                        "risk_flags": list(technical_snapshot_result.get("risk_flags") or technical.get("risk_flags") or []),
                    }
                )

    return dimensions


def _build_consistency_note(company_name: str, dimensions: List[Dict[str, Any]], overall_state: str) -> str:
    status_values = {item["status"] for item in dimensions}
    if len(status_values) == 1:
        return "{} 的三维信号方向基本一致，整体判断可直接按{}理解。".format(company_name, overall_state)
    positive_dims = [item["dimension"] for item in dimensions if item["status"] == STATUS_POSITIVE]
    negative_dims = [item["dimension"] for item in dimensions if item["status"] == STATUS_NEGATIVE]
    if positive_dims and negative_dims:
        return "当前存在维度分化：{}偏强，但{}承压，整体只宜给出{}研判。".format(
            "、".join(positive_dims),
            "、".join(negative_dims),
            overall_state,
        )
    neutral_dims = [item["dimension"] for item in dimensions if item["status"] == STATUS_NEUTRAL]
    if neutral_dims:
        return "当前以{}为主，但{}仍偏中性，说明市场状况并未形成完全共振。".format(
            overall_state,
            "、".join(neutral_dims),
        )
    return "{} 当前整体判断为{}。".format(company_name, overall_state)


def _render_dimension_section(dimension_result: Dict[str, Any]) -> str:
    lines = [
        "{}（{}）".format(dimension_result["dimension"], dimension_result["status"]),
        "- {}".format(dimension_result["summary"]),
    ]
    for fact in list(dimension_result.get("key_facts") or [])[:4]:
        lines.append("- {}".format(fact))
    if str(dimension_result.get("data_gap", "")).strip():
        lines.append("- 信息缺口：{}".format(dimension_result["data_gap"]))
    return "\n".join(lines)


def _build_worker_exception_result(dimension: str, exc: Exception) -> Dict[str, Any]:
    return _build_dimension_result(
        dimension,
        status=STATUS_NEUTRAL,
        summary="{}维度执行异常，本轮暂按中性处理。".format(dimension),
        data_gap="{} worker 执行失败：{}。".format(dimension, str(exc).strip() or "unknown_error"),
        risk_flags=["{}维度本轮执行异常，相关结论需要后续补充验证。".format(dimension)],
    )


def _build_mcp_technical_snapshot_result(mcp_overlay: Dict[str, Any]) -> Dict[str, Any] | None:
    technical_snapshot = dict(mcp_overlay.get("technical_snapshot") or {})
    market_snapshot = dict(mcp_overlay.get("market_snapshot") or {})

    latest_close = _parse_optional_float(technical_snapshot.get("latest_close"))
    ma20 = _parse_optional_float(technical_snapshot.get("ma20"))
    ma60 = _parse_optional_float(technical_snapshot.get("ma60"))
    macd_hist = _parse_optional_float(technical_snapshot.get("macd_hist"))
    rsi14 = _parse_optional_float(technical_snapshot.get("rsi14"))
    volume_ratio = _parse_optional_float(market_snapshot.get("volume_ratio"))
    turnover_avg_20d = _parse_optional_float(market_snapshot.get("turnover_avg_20d"))
    if latest_close is None and ma20 is None and ma60 is None and macd_hist is None and rsi14 is None:
        return None

    latest_trade_date = (
        str(mcp_overlay.get("latest_trading_date", "")).strip()
        or str(market_snapshot.get("latest_trade_date", "")).strip()
        or "最新交易日"
    )
    enhancement_source = str(mcp_overlay.get("enhancement_source", "")).strip() or "MCP / Baostock"

    score = 0
    technical_view = "短线结构以震荡观察为主"
    if latest_close is not None and ma20 is not None and ma60 is not None:
        if latest_close > ma20 > ma60:
            score += 2
            technical_view = "短线结构偏强"
        elif latest_close < ma20 < ma60:
            score -= 2
            technical_view = "短线结构偏弱"
        else:
            technical_view = "短线结构分化"

    if rsi14 is not None:
        if rsi14 >= 55:
            score += 1
        elif rsi14 <= 30:
            score -= 1

    if score >= 2:
        final_status = STATUS_POSITIVE
        final_view = "短线结构偏强"
    elif score <= -2:
        final_status = STATUS_NEGATIVE
        final_view = "短线结构偏弱"
    else:
        final_status = STATUS_NEUTRAL
        final_view = "短线结构以震荡观察为主"

    activity_bits: List[str] = []
    if volume_ratio is not None:
        activity_bits.append("量比 {value}".format(value=_format_optional_number(volume_ratio)))
    if turnover_avg_20d is not None:
        activity_bits.append("近 20 日平均换手率 {value}".format(value=_format_optional_percent(turnover_avg_20d)))
    activity_text = "；".join(activity_bits)

    summary = (
        "{source} 技术快照显示，截至{date}收盘价 {close} 元，MA20 / MA60 为 {ma20} / {ma60} 元，{view}。"
        "{activity} MACD 柱值 {macd_hist}，RSI14 {rsi14}，短线动量与热度仍需结合后续行情继续验证。"
    ).format(
        source=enhancement_source,
        date=latest_trade_date,
        close=_format_optional_number(latest_close),
        ma20=_format_optional_number(ma20),
        ma60=_format_optional_number(ma60),
        view=final_view,
        activity=("成交活跃度上，{}。".format(activity_text) if activity_text else ""),
        macd_hist=_format_optional_number(macd_hist),
        rsi14=_format_optional_number(rsi14, digits=1),
    )

    key_facts: List[str] = []
    if latest_close is not None:
        key_facts.append("收盘价 {} 元，技术判断以 {} 为主。".format(_format_optional_number(latest_close), enhancement_source))
    if ma20 is not None or ma60 is not None:
        key_facts.append("MA20 / MA60 分别为 {} / {} 元。".format(_format_optional_number(ma20), _format_optional_number(ma60)))
    if macd_hist is not None or rsi14 is not None:
        key_facts.append("MACD 柱值 {}，RSI14 {}。".format(_format_optional_number(macd_hist), _format_optional_number(rsi14, digits=1)))
    if activity_text:
        key_facts.append("成交活跃度：{}。".format(activity_text))

    return _build_dimension_result(
        DIMENSION_TECHNICAL,
        status=final_status,
        summary=summary,
        key_facts=key_facts[:4],
        data_gap="",
        score=score,
    )


def _build_snapshot_based_mcp_summary(mcp_overlay: Dict[str, Any]) -> str:
    technical_snapshot = dict(mcp_overlay.get("technical_snapshot") or {})
    market_snapshot = dict(mcp_overlay.get("market_snapshot") or {})
    valuation_snapshot = dict(mcp_overlay.get("valuation_snapshot") or {})
    fundamental_snapshot = dict(mcp_overlay.get("fundamental_snapshot") or {})

    latest_trade_date = str(mcp_overlay.get("latest_trading_date", "")).strip() or str(market_snapshot.get("latest_trade_date", "")).strip()
    latest_close = _parse_optional_float(technical_snapshot.get("latest_close"))
    ma20 = _parse_optional_float(technical_snapshot.get("ma20"))
    ma60 = _parse_optional_float(technical_snapshot.get("ma60"))
    macd_hist = _parse_optional_float(technical_snapshot.get("macd_hist"))
    rsi14 = _parse_optional_float(technical_snapshot.get("rsi14"))

    trend_text = "趋势信息有限"
    if latest_close is not None and ma20 is not None and ma60 is not None:
        if latest_close > ma20 > ma60:
            trend_text = "价格位于 MA20 和 MA60 上方，短线结构偏强"
        elif latest_close < ma20 < ma60:
            trend_text = "价格位于 MA20 和 MA60 下方，短线结构偏弱"
        else:
            trend_text = "价格与均线关系分化，短线仍以震荡观察为主"

    change_20d = _parse_optional_float(market_snapshot.get("change_20d"))
    change_60d = _parse_optional_float(market_snapshot.get("change_60d"))
    volume_ratio = _parse_optional_float(market_snapshot.get("volume_ratio"))
    latest_pe_ttm = _parse_optional_float(valuation_snapshot.get("latest_pe_ttm"))
    latest_pb_mrq = _parse_optional_float(valuation_snapshot.get("latest_pb_mrq"))
    pe_position = _parse_optional_float(valuation_snapshot.get("pe_ttm_60d_position"))
    pb_position = _parse_optional_float(valuation_snapshot.get("pb_mrq_60d_position"))
    latest_period = str(fundamental_snapshot.get("latest_period", "")).strip()
    latest_quarter = next(iter(fundamental_snapshot.get("quarters") or []), {})
    roe_avg = _parse_optional_float(latest_quarter.get("roe_avg"))

    summary_parts: List[str] = []
    if latest_close is not None or ma20 is not None or ma60 is not None:
        summary_parts.append(
            "截至{}，收盘价 {} 元，MA20 / MA60 为 {} / {} 元，{}；MACD 柱值 {}，RSI14 {}。".format(
                latest_trade_date or "最新交易日",
                _format_optional_number(latest_close),
                _format_optional_number(ma20),
                _format_optional_number(ma60),
                trend_text,
                _format_optional_number(macd_hist),
                _format_optional_number(rsi14, digits=1),
            )
        )
    if change_20d is not None or change_60d is not None or volume_ratio is not None:
        summary_parts.append(
            "近 20 / 60 日涨跌幅为 {} / {}，量比约 {}，市场交易热度仍在本轮窗口内。".format(
                _format_optional_percent(change_20d),
                _format_optional_percent(change_60d),
                _format_optional_number(volume_ratio),
            )
        )
    if latest_pe_ttm is not None or latest_pb_mrq is not None:
        summary_parts.append(
            "估值层面 PE(TTM) / PB(MRQ) 为 {} / {}，分别{}、{}。".format(
                _format_optional_number(latest_pe_ttm),
                _format_optional_number(latest_pb_mrq),
                _describe_ratio_position(pe_position),
                _describe_ratio_position(pb_position),
            )
        )
    if latest_period or roe_avg is not None:
        summary_parts.append(
            "最新披露期 {} 的 ROE 均值为 {}，基本面判断仍需结合后续公告持续跟踪。".format(
                latest_period or "未返回",
                _format_optional_percent(roe_avg),
            )
        )

    computed_summary = " ".join(part for part in summary_parts if part).strip()
    caveat_parts: List[str] = []
    missing_tools = [str(item).strip() for item in mcp_overlay.get("mcp_missing_tools") or [] if str(item).strip()]
    missing_data = [str(item).strip() for item in mcp_overlay.get("missing_data") or [] if str(item).strip()]
    status = str(mcp_overlay.get("mcp_runtime_status", mcp_overlay.get("status", ""))).strip()
    if status == "partial" or missing_tools or missing_data:
        if missing_tools:
            caveat_parts.append("缺失工具 {}".format("、".join(missing_tools)))
        caveat_parts.extend(missing_data)

    raw_summary = str(mcp_overlay.get("mcp_analysis_summary", "")).strip()
    if computed_summary:
        if caveat_parts:
            return "{} 结构化补充仍有缺口：{}。".format(computed_summary, "；".join(caveat_parts)).strip()
        return computed_summary
    return raw_summary


def _synthesize_market_state_report(
    company_name: str,
    dimensions: List[Dict[str, Any]],
    *,
    mcp_overlay: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    normalized_mcp_overlay = dict(mcp_overlay or {})
    mcp_analysis_summary = _build_snapshot_based_mcp_summary(normalized_mcp_overlay)
    weights = {
        DIMENSION_FUNDAMENTALS: 2,
        DIMENSION_ANNOUNCEMENT: 2,
        DIMENSION_TECHNICAL: 1,
    }
    total_score = sum(_status_score(item["status"]) * weights.get(item["dimension"], 1) for item in dimensions)
    overall_state = _status_from_score(total_score, positive_threshold=2, negative_threshold=-2)
    consistency_note = _build_consistency_note(company_name, dimensions, overall_state)

    key_risks: List[str] = []
    missing_data: List[str] = []
    for item in dimensions:
        missing = str(item.get("data_gap", "")).strip()
        if missing:
            missing_data.append("{}：{}".format(item["dimension"], missing))
        for risk_flag in item.get("risk_flags") or []:
            key_risks.append("{}：{}".format(item["dimension"], risk_flag))

    if not key_risks:
        key_risks.append("当前三维未出现明显新增高风险信号，但仍需跟踪后续公告和价格变化。")
    if bool(normalized_mcp_overlay.get("mcp_enhanced")):
        for item in normalized_mcp_overlay.get("missing_data") or []:
            item_text = str(item).strip()
            if item_text:
                missing_data.append("专业数据增强：{}".format(item_text))
    if not missing_data:
        missing_data.append("当前三维都已拿到基础信号，暂无额外信息缺口。")

    planner_observation = "{} 当前市场状况整体{}；基本面{}、公告/事件{}、技术面{}。".format(
        company_name,
        overall_state,
        next(item["status"] for item in dimensions if item["dimension"] == DIMENSION_FUNDAMENTALS),
        next(item["status"] for item in dimensions if item["dimension"] == DIMENSION_ANNOUNCEMENT),
        next(item["status"] for item in dimensions if item["dimension"] == DIMENSION_TECHNICAL),
    )

    answer_lines = [
        "1. 总体判断",
        "{}".format(planner_observation),
    ]
    if bool(normalized_mcp_overlay.get("mcp_enhanced")):
        answer_lines.append(
            "- 专业数据增强：{}。".format(
                str(normalized_mcp_overlay.get("enhancement_source", "")).strip() or "a-share-mcp / Baostock"
            )
        )
        latest_trading_date = str(normalized_mcp_overlay.get("latest_trading_date", "")).strip()
        analysis_timeframe = str(normalized_mcp_overlay.get("analysis_timeframe", "")).strip()
        if latest_trading_date or analysis_timeframe:
            answer_lines.append(
                "- 最新交易日：{}；分析窗口：{}。".format(
                    latest_trading_date or "未返回",
                    analysis_timeframe or "未返回",
                )
            )
        if mcp_analysis_summary:
            answer_lines.append("- 专业数据增强视角：{}".format(mcp_analysis_summary))
    answer_lines.extend(
        [
            "",
            "2. 基本面",
            _render_dimension_section(next(item for item in dimensions if item["dimension"] == DIMENSION_FUNDAMENTALS)),
            "",
            "3. 公告/事件",
            _render_dimension_section(next(item for item in dimensions if item["dimension"] == DIMENSION_ANNOUNCEMENT)),
            "",
            "4. 技术面",
            _render_dimension_section(next(item for item in dimensions if item["dimension"] == DIMENSION_TECHNICAL)),
            "",
            "5. 三维一致性或冲突点",
            consistency_note,
            "",
            "6. 主要风险",
        ]
    )
    for risk in key_risks:
        answer_lines.append("- {}".format(risk))
    answer_lines.extend(["", "7. 信息缺口"])
    for item in missing_data:
        answer_lines.append("- {}".format(item))

    answer_text = "\n".join(answer_lines).strip()
    evidence_citations = _dedupe_citations(
        [citation for item in dimensions for citation in item.get("citations") or []]
    )
    analysis_payload = {
        "company_name": company_name,
        "analysis_date": str(date.today()),
        "overall_state": overall_state,
        "dimensions": [
            {
                "dimension": item["dimension"],
                "status": item["status"],
                "summary": item["summary"],
                "key_facts": list(item.get("key_facts") or []),
                "citations": list(item.get("citations") or []),
                "data_gap": item.get("data_gap", ""),
            }
            for item in dimensions
        ],
        "key_risks": key_risks,
        "missing_data": missing_data,
        "consistency_note": consistency_note,
        "mcp_enhanced": bool(normalized_mcp_overlay.get("mcp_enhanced")),
        "enhancement_source": str(normalized_mcp_overlay.get("enhancement_source", "")).strip(),
        "latest_trading_date": str(normalized_mcp_overlay.get("latest_trading_date", "")).strip(),
        "analysis_timeframe": str(normalized_mcp_overlay.get("analysis_timeframe", "")).strip(),
        "mcp_analysis_summary": mcp_analysis_summary,
        "snapshots": {
            "technical": dict(normalized_mcp_overlay.get("technical_snapshot") or {}),
            "market": dict(normalized_mcp_overlay.get("market_snapshot") or {}),
            "valuation": dict(normalized_mcp_overlay.get("valuation_snapshot") or {}),
            "fundamental": dict(normalized_mcp_overlay.get("fundamental_snapshot") or {}),
        },
        "series_window": dict(normalized_mcp_overlay.get("series_window") or {}),
        "mcp_runtime_status": str(normalized_mcp_overlay.get("mcp_runtime_status", normalized_mcp_overlay.get("status", ""))).strip(),
        "mcp_missing_tools": list(normalized_mcp_overlay.get("mcp_missing_tools") or []),
    }
    tool_status = "ok"
    if any(str(item.get("data_gap", "")).strip() for item in dimensions):
        tool_status = "partial"
    if str(normalized_mcp_overlay.get("status", "")).strip() == "partial":
        tool_status = "partial"
    summary_card = {
        "card_type": "market_state_summary",
        "title": "{} 市场状况综合研判".format(company_name),
        "subtitle": "固定覆盖基本面、公告/事件和技术面三维信号。",
        "company_name": company_name,
        "analysis_date": analysis_payload["analysis_date"],
        "overall_state": overall_state,
        "planner_observation": planner_observation,
        "dimensions": [
            {
                "dimension": item["dimension"],
                "status": item["status"],
                "summary": item["summary"],
                "data_gap": item.get("data_gap", ""),
            }
            for item in dimensions
        ],
        "consistency_note": consistency_note,
        "key_risks": key_risks,
        "missing_data": missing_data,
        "mcp_enhanced": bool(normalized_mcp_overlay.get("mcp_enhanced")),
        "enhancement_source": str(normalized_mcp_overlay.get("enhancement_source", "")).strip(),
        "latest_trading_date": str(normalized_mcp_overlay.get("latest_trading_date", "")).strip(),
        "analysis_timeframe": str(normalized_mcp_overlay.get("analysis_timeframe", "")).strip(),
        "mcp_analysis_summary": mcp_analysis_summary,
        "mcp_runtime_status": str(normalized_mcp_overlay.get("mcp_runtime_status", normalized_mcp_overlay.get("status", ""))).strip(),
        "mcp_missing_tools": list(normalized_mcp_overlay.get("mcp_missing_tools") or []),
    }
    technical_dimension = next(item for item in dimensions if item["dimension"] == DIMENSION_TECHNICAL)
    technical_chart_card = dict(technical_dimension.get("chart_payload") or {})
    cards: List[Dict[str, Any]] = [summary_card]
    if technical_chart_card:
        cards.append(technical_chart_card)
    display_blocks: List[Dict[str, Any]] = [
        {
            "block_type": "market_state_summary",
            "payload": summary_card,
        }
    ]
    if technical_chart_card:
        display_blocks.append(
            {
                "block_type": "technical_market_chart",
                "payload": technical_chart_card,
            }
        )
    display_blocks.append(
        {
            "block_type": "markdown",
            "content": answer_text,
        }
    )
    render_payload: Dict[str, Any] = {
        "cards": cards,
        "display_blocks": display_blocks,
    }
    return {
        "tool_name": "market_state_research",
        "success": True,
        "tool_status": tool_status,
        "planner_observation": planner_observation,
        "evidence_payload": {
            "tool_name": "market_state_research",
            "fact_type": FACT_TYPE_MARKET_STATE,
            "answer_text": answer_text,
            "key_facts": [
                planner_observation,
                next(item["summary"] for item in dimensions if item["dimension"] == DIMENSION_FUNDAMENTALS),
                next(item["summary"] for item in dimensions if item["dimension"] == DIMENSION_ANNOUNCEMENT),
                next(item["summary"] for item in dimensions if item["dimension"] == DIMENSION_TECHNICAL),
            ],
            "citations": evidence_citations,
        },
        "analysis_payload": analysis_payload,
        "render_payload": render_payload,
    }


def market_state_research(query: str) -> str:
    if not isinstance(query, str):
        return _build_ineligible_payload("", "", "invalid_query", "市场状况研判失败，原因：查询内容必须是字符串。")

    cleaned_query = query.strip()
    if not cleaned_query:
        return _build_ineligible_payload("", "", "empty_query", "市场状况研判失败，原因：查询内容不能为空。")

    if any(keyword in cleaned_query for keyword in OUT_OF_SCOPE_KEYWORDS):
        return _build_ineligible_payload(
            cleaned_query,
            "",
            "out_of_scope",
            "市场状况研判只提供研究型综合判断，不提供买卖建议、目标价或估值结论。",
        )

    if any(keyword in cleaned_query for keyword in MARKET_WIDE_KEYWORDS) and not find_company_mentions(cleaned_query):
        return _build_ineligible_payload(
            cleaned_query,
            "",
            "scope_not_supported",
            "当前市场状况研判仅支持股票池内单公司，不支持指数、板块或全市场扫描。",
        )

    mentions = find_company_mentions(cleaned_query)
    if len(mentions) > 1:
        return _build_ineligible_payload(
            cleaned_query,
            "",
            "company_scope_invalid",
            "市场状况研判当前仅支持单一股票池内公司，请在问题中明确一个公司。",
        )

    scope_error = company_scope_error(cleaned_query)
    if scope_error:
        return _build_ineligible_payload(cleaned_query, "", "company_scope_invalid", scope_error)

    company_name = mentions[0]
    with ThreadPoolExecutor(max_workers=3) as executor:
        future_map = {
            DIMENSION_FUNDAMENTALS: executor.submit(_run_fundamentals_worker, company_name, cleaned_query),
            DIMENSION_ANNOUNCEMENT: executor.submit(_run_announcement_worker, company_name, cleaned_query),
            DIMENSION_TECHNICAL: executor.submit(_run_technical_worker, company_name, cleaned_query),
        }
        dimension_results: Dict[str, Dict[str, Any]] = {}
        for dimension, future in future_map.items():
            try:
                dimension_results[dimension] = future.result()
            except Exception as exc:
                dimension_results[dimension] = _build_worker_exception_result(dimension, exc)

    ordered_dimensions = [
        dimension_results[DIMENSION_FUNDAMENTALS],
        dimension_results[DIMENSION_ANNOUNCEMENT],
        dimension_results[DIMENSION_TECHNICAL],
    ]
    stock_code = _reverse_stock_pool().get(company_name, "")
    try:
        mcp_overlay = build_market_state_mcp_overlay(company_name, stock_code) if stock_code else {}
    except Exception:
        mcp_overlay = {}
    payload = _synthesize_market_state_report(
        company_name,
        _apply_mcp_overlay_to_dimensions(ordered_dimensions, mcp_overlay),
        mcp_overlay=mcp_overlay,
    )
    payload["query"] = cleaned_query
    return json.dumps(payload, ensure_ascii=False)
