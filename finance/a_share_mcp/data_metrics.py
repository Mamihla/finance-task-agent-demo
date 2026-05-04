"""Numeric, date-window, market, and technical metric helpers."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any, Dict, List, Sequence

from finance.a_share_mcp.contracts import *

def _parse_timeframe_bounds(timeframe: str, latest_trading_date: str) -> tuple[str, str]:
    match = re.search(r"(\d{4}-\d{2}-\d{2})\s*至\s*(\d{4}-\d{2}-\d{2})", str(timeframe or ""))
    if match:
        return match.group(1), match.group(2)

    if latest_trading_date:
        try:
            end_date = datetime.strptime(latest_trading_date, "%Y-%m-%d").date()
        except ValueError:
            end_date = date.today()
    else:
        end_date = date.today()
    start_date = end_date - timedelta(days=90)
    return start_date.isoformat(), end_date.isoformat()

def _build_historical_window(latest_trading_date: str, *, lookback_days: int = 450) -> tuple[str, str]:
    if latest_trading_date:
        try:
            end_date = datetime.strptime(latest_trading_date, "%Y-%m-%d").date()
        except ValueError:
            end_date = date.today()
    else:
        end_date = date.today()
    start_date = end_date - timedelta(days=lookback_days)
    return start_date.isoformat(), end_date.isoformat()

def _build_recent_trading_window(latest_trading_date: str, *, lookback_days: int = 14) -> tuple[str, str]:
    return _build_historical_window(latest_trading_date, lookback_days=lookback_days)

def _parse_float(value: Any) -> float | None:
    text = str(value or "").strip().replace(",", "").replace("%", "")
    if not text or text in {"--", "nan", "None", "null"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None

def _pick_first_present(row: Dict[str, Any], candidates: Sequence[str]) -> Any:
    for candidate in candidates:
        if candidate in row:
            value = row.get(candidate)
            if str(value or "").strip():
                return value
    return None

def _pick_first_float(row: Dict[str, Any], candidates: Sequence[str]) -> float | None:
    return _parse_float(_pick_first_present(row, candidates))

def _mean(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)

def _moving_average(values: Sequence[float], window: int) -> float | None:
    if len(values) < window:
        return None
    return _mean(list(values[-window:]))

def _ema_series(values: Sequence[float], window: int) -> List[float]:
    if not values:
        return []
    multiplier = 2.0 / (window + 1)
    ema_values: List[float] = [float(values[0])]
    for value in values[1:]:
        ema_values.append((float(value) - ema_values[-1]) * multiplier + ema_values[-1])
    return ema_values

def _compute_macd(values: Sequence[float]) -> Dict[str, float | None]:
    if len(values) < 26:
        return {"macd_dif": None, "macd_dea": None, "macd_hist": None}
    ema12 = _ema_series(values, 12)
    ema26 = _ema_series(values, 26)
    dif_series = [short - long for short, long in zip(ema12, ema26)]
    dea_series = _ema_series(dif_series, 9)
    macd_dif = dif_series[-1]
    macd_dea = dea_series[-1] if dea_series else None
    macd_hist = None if macd_dea is None else (macd_dif - macd_dea) * 2
    return {
        "macd_dif": macd_dif,
        "macd_dea": macd_dea,
        "macd_hist": macd_hist,
    }

def _compute_rsi(values: Sequence[float], window: int = 14) -> float | None:
    if len(values) <= window:
        return None

    gains: List[float] = []
    losses: List[float] = []
    for current, previous in zip(values[1:], values[:-1]):
        delta = float(current) - float(previous)
        gains.append(max(delta, 0.0))
        losses.append(abs(min(delta, 0.0)))

    average_gain = sum(gains[:window]) / window
    average_loss = sum(losses[:window]) / window
    for gain, loss in zip(gains[window:], losses[window:]):
        average_gain = ((average_gain * (window - 1)) + gain) / window
        average_loss = ((average_loss * (window - 1)) + loss) / window

    if average_loss == 0:
        return 100.0 if average_gain > 0 else 0.0
    rs = average_gain / average_loss
    return 100.0 - (100.0 / (1.0 + rs))

def _compute_period_change(values: Sequence[float], days: int) -> float | None:
    if len(values) <= days:
        return None
    base_value = float(values[-days - 1])
    latest_value = float(values[-1])
    if abs(base_value) < 1e-12:
        return None
    return (latest_value / base_value - 1.0) * 100.0

def _compute_ratio_position(values: Sequence[float], window: int) -> float | None:
    filtered_values = [float(value) for value in values if value is not None]
    if len(filtered_values) < window:
        return None
    window_values = filtered_values[-window:]
    min_value = min(window_values)
    max_value = max(window_values)
    latest_value = window_values[-1]
    if abs(max_value - min_value) < 1e-12:
        return 1.0
    return (latest_value - min_value) / (max_value - min_value)

def _collect_metric_values_since(
    kline_rows: Sequence[Dict[str, Any]],
    metric_key: str,
    start_date: str,
) -> List[float]:
    start_text = str(start_date or "").strip()
    try:
        cutoff = datetime.strptime(start_text, "%Y-%m-%d").date() if start_text else None
    except ValueError:
        cutoff = None

    values: List[float] = []
    for row in kline_rows:
        trading_date_text = str(row.get("date", "")).strip()
        if cutoff is not None and trading_date_text:
            try:
                trading_date = datetime.strptime(trading_date_text, "%Y-%m-%d").date()
            except ValueError:
                continue
            if trading_date < cutoff:
                continue
        metric_value = _parse_float(row.get(metric_key))
        if metric_value is not None:
            values.append(float(metric_value))
    return values

def _round_optional(value: float | None, digits: int = 4) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)

def _quarter_label(row: Dict[str, str]) -> str:
    year = str(row.get("year", "")).strip()
    quarter = str(row.get("quarter", "")).strip()
    if year and quarter:
        return "{}Q{}".format(year, quarter)
    return year or quarter or "最新披露期"

def _format_metric_value(value: float, unit_kind: str) -> str:
    if unit_kind == "pct":
        return "{:.2f}%".format(value)
    return "{:.2f} 倍".format(value)

def _normalize_metric_numeric_value(column_name: str, value: Any, unit_kind: str) -> float:
    normalized = float(value)
    if unit_kind == "pct" and column_name in {
        "profit_roeAvg",
        "profit_npMargin",
        "profit_gpMargin",
        "growth_YOYNI",
        "cashflow_CFOToOR",
        "balance_liabilityToAsset",
        "dupontNitogr",
    } and abs(normalized) <= 1:
        normalized *= 100
    if column_name == "balance_liabilityToAsset" and abs(normalized) <= 5:
        raw_text = str(value or "").strip()
        if re.fullmatch(r"-?\d+", raw_text):
            return float("nan")
    return normalized

def _format_billions_amount(value: float | None) -> str:
    if value is None:
        return "未返回"
    return "{:.1f}亿元".format(value / 100000000.0)

def _format_yuan_as_yi_amount(value: float | None, *, digits: int = 2) -> str:
    if value is None:
        return "未返回"
    rendered = ("{:.%df}" % digits).format(value / 100000000.0).rstrip("0").rstrip(".")
    return "{}亿元".format(rendered)

def _normalize_yuan_amounts_to_yi(text: str) -> str:
    normalized = str(text or "")
    if not normalized:
        return ""

    def replace_amount(match: re.Match[str]) -> str:
        raw_amount = match.group("amount").replace(",", "")
        value = _parse_float(raw_amount)
        if value is None:
            return match.group(0)
        return _format_yuan_as_yi_amount(value)

    return re.sub(
        r"(?P<amount>(?:\d{1,3}(?:,\d{3})+|\d{9,})(?:\.\d+)?)元",
        replace_amount,
        normalized,
    )

def _format_metric_delta(current: float, previous: float, unit_kind: str) -> str:
    delta = current - previous
    if abs(delta) < 1e-9:
        return "与上期基本持平"
    direction = "上升" if delta > 0 else "下降"
    if unit_kind == "pct":
        return "较上期{} {:.2f} 个百分点".format(direction, abs(delta))
    return "较上期{} {:.2f} 倍".format(direction, abs(delta))

def _format_professional_metric(value: Any, *, suffix: str = "", digits: int = 2) -> str:
    numeric = _parse_float(value)
    if numeric is None:
        return "未返回"
    rendered = ("{:.%df}" % digits).format(numeric)
    return "{}{}".format(rendered, suffix)

def _positive_float(value: Any) -> float | None:
    numeric = _parse_float(value)
    if numeric is None or numeric <= 0:
        return None
    return numeric

__all__ = [
    '_parse_timeframe_bounds',
    '_build_historical_window',
    '_build_recent_trading_window',
    '_parse_float',
    '_pick_first_present',
    '_pick_first_float',
    '_mean',
    '_moving_average',
    '_ema_series',
    '_compute_macd',
    '_compute_rsi',
    '_compute_period_change',
    '_compute_ratio_position',
    '_collect_metric_values_since',
    '_round_optional',
    '_quarter_label',
    '_format_metric_value',
    '_normalize_metric_numeric_value',
    '_format_billions_amount',
    '_format_yuan_as_yi_amount',
    '_normalize_yuan_amounts_to_yi',
    '_format_metric_delta',
    '_format_professional_metric',
    '_positive_float'
]
