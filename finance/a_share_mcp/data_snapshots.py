"""Snapshot builders for A-share MCP market and financial data."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from statistics import median
from typing import Any, Dict, List, Sequence

from finance.a_share_mcp.contracts import *
from finance.a_share_mcp.data_text import _parse_tool_table_rows
from finance.a_share_mcp.data_metrics import *

def _sort_quarter_rows_desc(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    def sort_key(row: Dict[str, Any]) -> tuple[int, int]:
        return (
            int(_parse_float(row.get("year")) or 0),
            int(_parse_float(row.get("quarter")) or 0),
        )

    return sorted(rows, key=sort_key, reverse=True)

def _normalize_kline_rows(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    normalized_rows: List[Dict[str, Any]] = []
    ordered_rows = sorted(rows, key=lambda row: str(row.get("date", "")).strip())
    for row in ordered_rows:
        trading_date = str(row.get("date", "")).strip()
        close = _pick_first_float(row, ["close"])
        if not trading_date or close is None:
            continue
        normalized_rows.append(
            {
                "date": trading_date,
                "close": close,
                "volume": _pick_first_float(row, ["volume"]),
                "amount": _pick_first_float(row, ["amount"]),
                "turn": _pick_first_float(row, ["turn"]),
                "pct_chg": _pick_first_float(row, ["pctChg"]),
                "pe_ttm": _pick_first_float(row, ["peTTM"]),
                "pb_mrq": _pick_first_float(row, ["pbMRQ"]),
            }
        )
    return normalized_rows

def _build_technical_snapshot(kline_rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    closes = [float(row["close"]) for row in kline_rows if row.get("close") is not None]
    macd = _compute_macd(closes)
    return {
        "latest_close": closes[-1] if closes else None,
        "ma20": _round_optional(_moving_average(closes, 20), 4),
        "ma60": _round_optional(_moving_average(closes, 60), 4),
        "macd_dif": _round_optional(macd["macd_dif"], 4),
        "macd_dea": _round_optional(macd["macd_dea"], 4),
        "macd_hist": _round_optional(macd["macd_hist"], 4),
        "rsi14": _round_optional(_compute_rsi(closes, 14), 4),
    }

def _build_price_series(kline_rows: Sequence[Dict[str, Any]], limit: int = 20) -> List[Dict[str, Any]]:
    series: List[Dict[str, Any]] = []
    if limit <= 0:
        return series
    for row in list(kline_rows)[-limit:]:
        trading_date = str(row.get("date", "")).strip()
        close = _parse_float(row.get("close"))
        volume = _parse_float(row.get("volume"))
        if not trading_date or close is None or volume is None:
            continue
        series.append(
            {
                "date": trading_date,
                "close": close,
                "volume": int(round(volume)),
            }
        )
    return series

def _build_fundamental_snapshot(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    quarters: List[Dict[str, Any]] = []
    ordered_rows = _sort_quarter_rows_desc(rows)
    for row in ordered_rows[:4]:
        period = _quarter_label({str(key): str(value) for key, value in row.items()})
        roe_avg = _pick_first_float(row, ["profit_roeAvg", "roeAvg"])
        if roe_avg is not None:
            roe_avg = _normalize_metric_numeric_value("profit_roeAvg", roe_avg, "pct")
        cfo_to_or = _pick_first_float(row, ["cashflow_CFOToOR", "CFOToOR"])
        if cfo_to_or is not None:
            cfo_to_or = _normalize_metric_numeric_value("cashflow_CFOToOR", cfo_to_or, "pct")
        quarter_payload = {
            "period": period,
            "roe_avg": roe_avg,
            "net_profit": _pick_first_float(row, ["profit_netProfit", "netProfit"]),
            "cfo_to_np": _pick_first_float(row, ["cashflow_CFOToNP", "CFOToNP"]),
            "cfo_to_or": cfo_to_or,
            "total_share": _pick_first_float(
                row,
                ["profit_totalShare", "balance_totalShare", "totalShare"],
            ),
            "liqa_share": _pick_first_float(
                row,
                ["profit_liqaShare", "balance_liqaShare", "liqaShare"],
            ),
        }
        if any(value is not None for key, value in quarter_payload.items() if key != "period"):
            quarters.append(quarter_payload)
    return {
        "quarters": quarters,
        "latest_period": quarters[0]["period"] if quarters else "",
    }

def _parse_year_and_quarter(period: str) -> tuple[str, int] | None:
    matched = re.fullmatch(r"(\d{4})Q([1-4])", str(period or "").strip())
    if not matched:
        return None
    return matched.group(1), int(matched.group(2))

def _first_quarter_row(text: str) -> Dict[str, Any]:
    rows = _sort_quarter_rows_desc(_parse_tool_table_rows(text))
    return dict(rows[0]) if rows else {}

def _build_profit_data_snapshot(text: str, period: str) -> Dict[str, Any] | None:
    row = _first_quarter_row(text)
    if not row:
        return None
    np_margin = _pick_first_float(row, ["profit_npMargin", "npMargin"])
    gp_margin = _pick_first_float(row, ["profit_gpMargin", "gpMargin"])
    if np_margin is not None:
        np_margin = _normalize_metric_numeric_value("profit_npMargin", np_margin, "pct")
    if gp_margin is not None:
        gp_margin = _normalize_metric_numeric_value("profit_gpMargin", gp_margin, "pct")
    payload = {
        "period": str(period or "").strip(),
        "revenue": _pick_first_float(row, ["profit_MBRevenue", "MBRevenue", "revenue"]),
        "np_margin": np_margin,
        "gp_margin": gp_margin,
    }
    return payload if any(payload.get(key) is not None for key in ("revenue", "np_margin", "gp_margin")) else None

def _build_profit_growth_reference_snapshot(text: str, period: str) -> Dict[str, Any] | None:
    row = _first_quarter_row(text)
    if not row:
        return None
    payload = {
        "period": str(period or "").strip(),
        "revenue": _pick_first_float(row, ["profit_MBRevenue", "MBRevenue", "revenue"]),
        "net_profit": _pick_first_float(row, ["profit_netProfit", "netProfit"]),
    }
    return payload if any(payload.get(key) is not None for key in ("revenue", "net_profit")) else None

def _merge_profit_data_snapshots(
    snapshots: Sequence[Dict[str, Any] | None],
    latest_period: str,
) -> Dict[str, Any] | None:
    ordered_snapshots: List[Dict[str, Any]] = []
    for snapshot in snapshots:
        if not isinstance(snapshot, dict):
            continue
        if any(snapshot.get(key) is not None for key in ("revenue", "np_margin", "gp_margin")):
            ordered_snapshots.append(dict(snapshot))
    if not ordered_snapshots:
        return None
    latest_period = str(latest_period or "").strip()
    latest_snapshot = next(
        (dict(snapshot) for snapshot in ordered_snapshots if str(snapshot.get("period", "")).strip() == latest_period),
        dict(ordered_snapshots[0]),
    )
    merged_payload = dict(latest_snapshot)
    merged_payload["quarters"] = ordered_snapshots
    return merged_payload

def _build_profit_metrics_snapshot(text: str, period: str) -> Dict[str, Any] | None:
    row = _first_quarter_row(text)
    if not row:
        return None
    roe_avg = _pick_first_float(row, ["profit_roeAvg", "roeAvg"])
    if roe_avg is not None:
        roe_avg = _normalize_metric_numeric_value("profit_roeAvg", roe_avg, "pct")
    payload = {
        "period": str(period or "").strip(),
        "roe_avg": roe_avg,
        "net_profit": _pick_first_float(row, ["profit_netProfit", "netProfit"]),
    }
    return payload if any(payload.get(key) is not None for key in ("roe_avg", "net_profit")) else None

def _build_growth_data_snapshot(
    latest_profit_reference: Dict[str, Any] | None,
    prior_profit_reference: Dict[str, Any] | None,
    latest_pe_ttm: Any,
) -> Dict[str, Any] | None:
    latest_reference = dict(latest_profit_reference or {})
    prior_reference = dict(prior_profit_reference or {})
    latest_revenue = _parse_float(latest_reference.get("revenue"))
    prior_revenue = _parse_float(prior_reference.get("revenue"))
    latest_net_profit = _parse_float(latest_reference.get("net_profit"))
    prior_net_profit = _parse_float(prior_reference.get("net_profit"))

    revenue_yoy = None
    if latest_revenue is not None and prior_revenue not in (None, 0):
        revenue_yoy = (latest_revenue - prior_revenue) / prior_revenue

    net_profit_yoy = None
    if latest_net_profit is not None and prior_net_profit not in (None, 0):
        net_profit_yoy = (latest_net_profit - prior_net_profit) / prior_net_profit

    if revenue_yoy is None and net_profit_yoy is None:
        return None

    latest_period = str(latest_reference.get("period", "")).strip()
    prior_period = str(prior_reference.get("period", "")).strip()
    latest_pe = _parse_float(latest_pe_ttm)
    if latest_pe is not None and net_profit_yoy is not None:
        implied_market_view = "PE {}x 配合净利润同比 {}，市场定价隐含利润反转预期".format(
            int(round(latest_pe)),
            "{:.2f}%".format(net_profit_yoy * 100),
        )
    elif net_profit_yoy is not None:
        implied_market_view = "净利润同比 {}，市场定价隐含利润反转预期".format(
            "{:.2f}%".format(net_profit_yoy * 100),
        )
    else:
        implied_market_view = ""

    return {
        "revenue_yoy": _round_optional(revenue_yoy, 4),
        "net_profit_yoy": _round_optional(net_profit_yoy, 4),
        "note": "基于全年累计口径，{} vs {}".format(latest_period or "最新年度", prior_period or "上年同期"),
        "implied_market_view": implied_market_view,
    }

def _build_dupont_data_snapshot(text: str, period: str) -> Dict[str, Any] | None:
    row = _first_quarter_row(text)
    if not row:
        return None
    np_to_gr = _pick_first_float(row, ["dupontNitogr", "npToGr", "np_to_gr"])
    if np_to_gr is not None:
        np_to_gr = _normalize_metric_numeric_value("dupontNitogr", np_to_gr, "pct")
    payload = {
        "period": str(period or "").strip(),
        "asset_to_equity": _pick_first_float(row, ["dupontAssetStoEquity", "assetToEquity", "asset_to_equity"]),
        "asset_turn": _pick_first_float(row, ["dupontAssetTurn", "assetTurn", "asset_turn"]),
        "np_to_gr": np_to_gr,
    }
    return payload if any(payload.get(key) is not None for key in ("asset_to_equity", "asset_turn", "np_to_gr")) else None

def _build_balance_data_snapshot(text: str, period: str) -> Dict[str, Any] | None:
    row = _first_quarter_row(text)
    if not row:
        return None
    liability_to_asset = _pick_first_float(row, ["balance_liabilityToAsset", "liabilityToAsset", "liability_to_asset"])
    if liability_to_asset is not None:
        liability_to_asset = _normalize_metric_numeric_value("balance_liabilityToAsset", liability_to_asset, "pct")
        if liability_to_asset != liability_to_asset:
            liability_to_asset = None
    payload = {
        "period": str(period or "").strip(),
        "liability_to_asset": liability_to_asset,
        "current_ratio": _pick_first_float(row, ["balance_currentRatio", "currentRatio", "current_ratio"]),
        "quick_ratio": _pick_first_float(row, ["balance_quickRatio", "quickRatio", "quick_ratio"]),
        "cash_ratio": _pick_first_float(row, ["balance_cashRatio", "cashRatio", "cash_ratio"]),
    }
    return payload if any(
        payload.get(key) is not None for key in ("liability_to_asset", "current_ratio", "quick_ratio", "cash_ratio")
    ) else None

def _overlay_profit_metrics_on_fundamental_snapshot(
    fundamental_snapshot: Dict[str, Any],
    profit_metrics: Dict[str, Any] | None,
) -> Dict[str, Any]:
    if not profit_metrics:
        return dict(fundamental_snapshot or {})
    snapshot = dict(fundamental_snapshot or {})
    quarters = [dict(item) for item in list(snapshot.get("quarters") or [])]
    if not quarters:
        return snapshot
    latest_period = str(snapshot.get("latest_period", "")).strip() or str(quarters[0].get("period", "")).strip()
    metric_period = str(profit_metrics.get("period", "")).strip()
    if metric_period and latest_period and metric_period != latest_period:
        return snapshot
    latest_quarter = dict(quarters[0])
    if profit_metrics.get("roe_avg") is not None:
        latest_quarter["roe_avg"] = _parse_float(profit_metrics.get("roe_avg"))
    if profit_metrics.get("net_profit") is not None:
        latest_quarter["net_profit"] = _parse_float(profit_metrics.get("net_profit"))
    quarters[0] = latest_quarter
    snapshot["quarters"] = quarters
    snapshot["latest_period"] = latest_period
    return snapshot

def _build_market_and_valuation_snapshots(
    long_window_kline_rows: Sequence[Dict[str, Any]],
    fundamental_snapshot: Dict[str, Any],
    latest_valuation_kline_rows: Sequence[Dict[str, Any]] | None = None,
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    closes = [float(row["close"]) for row in long_window_kline_rows if row.get("close") is not None]
    volumes = [float(row["volume"]) for row in long_window_kline_rows if row.get("volume") is not None]
    turns = [float(row["turn"]) for row in long_window_kline_rows if row.get("turn") is not None]
    pe_values = [float(row["pe_ttm"]) for row in long_window_kline_rows if row.get("pe_ttm") is not None]
    pb_values = [float(row["pb_mrq"]) for row in long_window_kline_rows if row.get("pb_mrq") is not None]
    latest_rows = list(latest_valuation_kline_rows or long_window_kline_rows)
    latest_market_row = latest_rows[-1] if latest_rows else {}
    latest_pe_values = [float(row["pe_ttm"]) for row in latest_rows if row.get("pe_ttm") is not None]
    latest_pb_values = [float(row["pb_mrq"]) for row in latest_rows if row.get("pb_mrq") is not None]

    latest_quarter = next(iter(fundamental_snapshot.get("quarters") or []), {})
    total_share = _parse_float(latest_quarter.get("total_share"))
    liqa_share = _parse_float(latest_quarter.get("liqa_share"))
    latest_market_close = _parse_float(latest_market_row.get("close"))
    total_market_cap = latest_market_close * total_share if latest_market_close is not None and total_share is not None else None
    float_market_cap = latest_market_close * liqa_share if latest_market_close is not None and liqa_share is not None else None

    previous_five_volumes = volumes[-6:-1] if len(volumes) >= 6 else []
    volume_ratio = None
    if volumes and previous_five_volumes:
        average_volume = _mean(previous_five_volumes)
        if average_volume and abs(average_volume) >= 1e-12:
            volume_ratio = volumes[-1] / average_volume

    market_snapshot = {
        "latest_close": latest_market_close,
        "latest_trade_date": str(latest_market_row.get("date", "")).strip(),
        "change_20d": _round_optional(_compute_period_change(closes, 20), 6),
        "change_60d": _round_optional(_compute_period_change(closes, 60), 6),
        "volume_ratio": _round_optional(volume_ratio, 4),
        "turnover_avg_20d": _round_optional(_moving_average(turns, 20), 4),
        "total_market_cap": _round_optional(total_market_cap, 4),
        "float_market_cap": _round_optional(float_market_cap, 4),
        "cap_basis": "derived_from_close_and_share_count" if total_market_cap is not None or float_market_cap is not None else "",
    }
    latest_trade_date = str(long_window_kline_rows[-1].get("date", "")).strip() if long_window_kline_rows else ""
    one_year_start = ""
    if latest_trade_date:
        try:
            one_year_start = (datetime.strptime(latest_trade_date, "%Y-%m-%d").date() - timedelta(days=365)).isoformat()
        except ValueError:
            one_year_start = ""
    pe_values_1y = _collect_metric_values_since(long_window_kline_rows, "pe_ttm", one_year_start)
    pe_values_3y = _collect_metric_values_since(long_window_kline_rows, "pe_ttm", "2023-01-01")
    pb_values_1y = _collect_metric_values_since(long_window_kline_rows, "pb_mrq", one_year_start)
    pb_values_3y = _collect_metric_values_since(long_window_kline_rows, "pb_mrq", "2023-01-01")

    valuation_snapshot = {
        "latest_pe_ttm": latest_pe_values[-1] if latest_pe_values else (pe_values[-1] if pe_values else None),
        "latest_pb_mrq": latest_pb_values[-1] if latest_pb_values else (pb_values[-1] if pb_values else None),
        "pe_ttm_60d_position": _round_optional(_compute_ratio_position(pe_values, 60), 4),
        "pb_mrq_60d_position": _round_optional(_compute_ratio_position(pb_values, 60), 4),
        "pe_ttm_1y_position": _round_optional(_compute_ratio_position(pe_values_1y, len(pe_values_1y)), 4) if pe_values_1y else None,
        "pe_ttm_3y_position": _round_optional(_compute_ratio_position(pe_values_3y, len(pe_values_3y)), 4) if pe_values_3y else None,
        "pb_mrq_1y_position": _round_optional(_compute_ratio_position(pb_values_1y, len(pb_values_1y)), 4) if pb_values_1y else None,
        "pb_mrq_3y_position": _round_optional(_compute_ratio_position(pb_values_3y, len(pb_values_3y)), 4) if pb_values_3y else None,
        "pe_ttm_3y_high": _round_optional(max(pe_values_3y), 6) if pe_values_3y else None,
        "pe_ttm_3y_low": _round_optional(min(pe_values_3y), 6) if pe_values_3y else None,
        "pe_ttm_3y_median": _round_optional(float(median(pe_values_3y)), 6) if pe_values_3y else None,
    }
    return market_snapshot, valuation_snapshot

def _build_professional_valuation_package_snapshot(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    valuation_snapshot = dict(snapshot or {})
    return {
        "latest_pe_ttm": _parse_float(valuation_snapshot.get("latest_pe_ttm")),
        "latest_pb_mrq": _parse_float(valuation_snapshot.get("latest_pb_mrq")),
        "pe_ttm_1y_position": _parse_float(valuation_snapshot.get("pe_ttm_1y_position")),
        "pe_ttm_3y_position": _parse_float(valuation_snapshot.get("pe_ttm_3y_position")),
        "pb_mrq_1y_position": _parse_float(valuation_snapshot.get("pb_mrq_1y_position")),
        "pb_mrq_3y_position": _parse_float(valuation_snapshot.get("pb_mrq_3y_position")),
        "pe_ttm_3y_high": _parse_float(valuation_snapshot.get("pe_ttm_3y_high")),
        "pe_ttm_3y_low": _parse_float(valuation_snapshot.get("pe_ttm_3y_low")),
        "pe_ttm_3y_median": _parse_float(valuation_snapshot.get("pe_ttm_3y_median")),
    }

def _build_valuation_market_profile(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "latest_trade_date": str(snapshot.get("latest_trade_date", "")).strip(),
        "latest_close": _parse_float(snapshot.get("latest_close")),
        "total_market_cap": _parse_float(snapshot.get("total_market_cap")),
        "float_market_cap": _parse_float(snapshot.get("float_market_cap")),
        "cap_basis": str(snapshot.get("cap_basis", "")).strip(),
    }

def _build_trading_market_snapshot(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "latest_trade_date": str(snapshot.get("latest_trade_date", "")).strip(),
        "latest_close": _parse_float(snapshot.get("latest_close")),
        "change_20d": _parse_float(snapshot.get("change_20d")),
        "change_60d": _parse_float(snapshot.get("change_60d")),
        "volume_ratio": _parse_float(snapshot.get("volume_ratio")),
        "turnover_avg_20d": _parse_float(snapshot.get("turnover_avg_20d")),
    }

def _build_valuation_profit_reference(snapshots: Dict[str, Any]) -> Dict[str, Any]:
    fundamental_snapshot = dict(snapshots.get("fundamental") or {})
    latest_quarter = next(iter(fundamental_snapshot.get("quarters") or []), {})
    latest_period = str(fundamental_snapshot.get("latest_period", "")).strip() or str(
        latest_quarter.get("period", "")
    ).strip()
    latest_net_profit = _parse_float(latest_quarter.get("net_profit"))
    reference = {
        "latest_period": latest_period,
        "latest_net_profit_yuan": latest_net_profit,
        "latest_net_profit_yi": _round_optional(latest_net_profit / 100000000.0, 4)
        if latest_net_profit is not None
        else None,
        "annualized_net_profit_yi": None,
        "annualization_note": "",
    }
    parsed_period = _parse_year_and_quarter(latest_period)
    if latest_net_profit is not None and parsed_period is not None:
        _, quarter = parsed_period
        if quarter > 0:
            annualized_yuan = latest_net_profit * (4.0 / float(quarter))
            reference["annualized_net_profit_yi"] = _round_optional(annualized_yuan / 100000000.0, 4)
            reference["annualization_note"] = "{}累计利润按 {} / {} 简单年化，仅用于估值压力测试。".format(
                latest_period,
                4,
                quarter,
            )
    return reference

__all__ = [
    '_sort_quarter_rows_desc',
    '_normalize_kline_rows',
    '_build_technical_snapshot',
    '_build_price_series',
    '_build_fundamental_snapshot',
    '_parse_year_and_quarter',
    '_first_quarter_row',
    '_build_profit_data_snapshot',
    '_build_profit_growth_reference_snapshot',
    '_merge_profit_data_snapshots',
    '_build_profit_metrics_snapshot',
    '_build_growth_data_snapshot',
    '_build_dupont_data_snapshot',
    '_build_balance_data_snapshot',
    '_overlay_profit_metrics_on_fundamental_snapshot',
    '_build_market_and_valuation_snapshots',
    '_build_professional_valuation_package_snapshot',
    '_build_valuation_market_profile',
    '_build_trading_market_snapshot',
    '_build_valuation_profit_reference'
]
