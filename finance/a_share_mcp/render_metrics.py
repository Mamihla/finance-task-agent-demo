"""Metric-card render helpers."""

from __future__ import annotations

from typing import Any, Dict, Sequence

from finance.a_share_mcp.data_metrics import _parse_float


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
    return {
        "metric_key": metric_key,
        "label": label,
        "value": numeric_value if numeric_value is not None else 0.0,
        "unit": unit,
        "value_display": value_display,
        "period": period,
        "comparison": {
            "basis": basis,
            "value": comparison_numeric if comparison_numeric is not None else 0.0,
            "value_display": comparison_value_display,
            "direction": comparison_direction,
        },
        "description": str(description or "").strip(),
        "takeaway": takeaway,
        "source_analyst_roles": list(source_analyst_roles),
    }


__all__ = ["build_metric_card"]
