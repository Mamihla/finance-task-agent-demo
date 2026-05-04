from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from finance.structured_extractor import METRIC_PARENT_NET_PROFIT, METRIC_REVENUE
from tools.metric_trend_tool import metric_trend_lookup


def build_series(
    *,
    company_name: str,
    metric_name: str,
    values_by_year: dict[int, str],
    unit: str = "元",
    announcement_prefix: str = "annual",
) -> dict[str, object]:
    ordered_years = sorted(values_by_year)
    points = []
    source_refs = []
    for year in ordered_years:
        source_ref_id = f"{announcement_prefix}::{metric_name}::{year}"
        announcement_id = f"{announcement_prefix}-{year}"
        points.append(
            {
                "year": str(year),
                "value_raw": values_by_year[year],
                "value_numeric": float(values_by_year[year]),
                "value_display": values_by_year[year],
                "unit": unit,
                "source_ref_id": source_ref_id,
                "announcement_id": announcement_id,
                "announcement_title": f"{company_name} {year} 年年度报告",
                "announcement_date": f"{year + 1}-03-28",
                "page_number": 11,
            }
        )
        source_refs.append(
            {
                "source_ref_id": source_ref_id,
                "metric_name": metric_name,
                "year": str(year),
                "announcement_id": announcement_id,
                "announcement_title": f"{company_name} {year} 年年度报告",
                "announcement_date": f"{year + 1}-03-28",
                "page_number": 11,
                "source_text": f"{company_name} | {company_name} {year} 年年度报告 | {year + 1}-03-28 | 第 11 页",
                "content_preview": f"{metric_name} {values_by_year[year]}",
                "evidence_unit_id": f"{announcement_id}-unit",
            }
        )

    return {
        "series_id": f"000001::{metric_name}",
        "stock_code": "000001",
        "company_name": company_name,
        "metric_name": metric_name,
        "metric_label": metric_name,
        "metric_order": 0 if metric_name == METRIC_REVENUE else 1,
        "unit": unit,
        "default_enabled": True,
        "point_count": len(points),
        "start_year": ordered_years[0],
        "end_year": ordered_years[-1],
        "longest_consecutive_years": len(points),
        "points": points,
        "source_refs": source_refs,
    }


class MetricTrendToolTests(unittest.TestCase):
    def test_metric_trend_lookup_returns_eligible_chart_payload(self) -> None:
        curated_series = [
            build_series(
                company_name="比亚迪",
                metric_name=METRIC_REVENUE,
                values_by_year={2023: "1000000", 2024: "1200000", 2025: "1500000"},
                announcement_prefix="revenue",
            ),
            build_series(
                company_name="比亚迪",
                metric_name=METRIC_PARENT_NET_PROFIT,
                values_by_year={2023: "200000", 2024: "260000", 2025: "320000"},
                announcement_prefix="profit",
            ),
        ]

        with patch("tools.metric_trend_tool.load_runtime_metric_series_curated", return_value=curated_series):
            payload = json.loads(metric_trend_lookup("比亚迪 2025 年年报趋势分析"))

        self.assertTrue(payload["eligibility"]["eligible"])
        self.assertEqual(payload["eligibility"]["end_year"], 2025)
        self.assertEqual(payload["chart_payload"]["default_metric"], METRIC_REVENUE)
        source_ref_ids = [item["source_ref_id"] for item in payload["chart_payload"]["source_refs"]]
        self.assertEqual(len(source_ref_ids), len(set(source_ref_ids)))
        self.assertTrue(all(item["page_number"] == 11 for item in payload["chart_payload"]["source_refs"]))

    def test_metric_trend_lookup_rejects_invalid_curated_schema(self) -> None:
        malformed_series = [
            {
                "company_name": "比亚迪",
                "metric_name": METRIC_REVENUE,
                "unit": "元",
                "points": [{"year": "2025", "value_display": "1000000"}],
                "source_refs": [],
            }
        ]

        with patch("tools.metric_trend_tool.load_runtime_metric_series_curated", return_value=malformed_series):
            payload = json.loads(metric_trend_lookup("比亚迪 2025 年年报趋势分析"))

        self.assertFalse(payload["eligibility"]["eligible"])
        self.assertEqual(payload["eligibility"]["reason"], "series_unavailable")

    def test_metric_trend_lookup_reports_insufficient_consecutive_years(self) -> None:
        curated_series = [
            build_series(
                company_name="比亚迪",
                metric_name=METRIC_REVENUE,
                values_by_year={2024: "1200000", 2025: "1500000"},
                announcement_prefix="revenue",
            ),
            build_series(
                company_name="比亚迪",
                metric_name=METRIC_PARENT_NET_PROFIT,
                values_by_year={2024: "260000", 2025: "320000"},
                announcement_prefix="profit",
            ),
        ]

        with patch("tools.metric_trend_tool.load_runtime_metric_series_curated", return_value=curated_series):
            payload = json.loads(metric_trend_lookup("比亚迪 2025 年年报趋势分析"))

        self.assertFalse(payload["eligibility"]["eligible"])
        self.assertEqual(payload["eligibility"]["reason"], "insufficient_consecutive_years")

    def test_metric_trend_lookup_reports_requested_year_unavailable(self) -> None:
        curated_series = [
            build_series(
                company_name="比亚迪",
                metric_name=METRIC_REVENUE,
                values_by_year={2023: "1000000", 2024: "1200000", 2025: "1500000"},
                announcement_prefix="revenue",
            ),
            build_series(
                company_name="比亚迪",
                metric_name=METRIC_PARENT_NET_PROFIT,
                values_by_year={2023: "200000", 2024: "260000", 2025: "320000"},
                announcement_prefix="profit",
            ),
        ]

        with patch("tools.metric_trend_tool.load_runtime_metric_series_curated", return_value=curated_series):
            payload = json.loads(metric_trend_lookup("比亚迪 2022 年年报趋势怎么看？"))

        self.assertFalse(payload["eligibility"]["eligible"])
        self.assertEqual(payload["eligibility"]["reason"], "requested_year_unavailable")
        self.assertEqual(payload["eligibility"]["available_start_year"], 2023)
        self.assertEqual(payload["eligibility"]["available_end_year"], 2025)
        self.assertIn("暂未覆盖 2022 年", payload["planner_observation"])

    def test_metric_trend_lookup_uses_runtime_series_that_include_requested_year(self) -> None:
        curated_series = [
            build_series(
                company_name="比亚迪",
                metric_name=METRIC_REVENUE,
                values_by_year={2022: "900000", 2023: "1000000", 2024: "1200000", 2025: "1500000"},
                announcement_prefix="revenue",
            ),
            build_series(
                company_name="比亚迪",
                metric_name=METRIC_PARENT_NET_PROFIT,
                values_by_year={2022: "160000", 2023: "200000", 2024: "260000", 2025: "320000"},
                announcement_prefix="profit",
            ),
        ]

        with patch("tools.metric_trend_tool.load_runtime_metric_series_curated", return_value=curated_series):
            payload = json.loads(metric_trend_lookup("比亚迪 2022 年年报趋势怎么看？"))

        self.assertTrue(payload["eligibility"]["eligible"])
        self.assertEqual(payload["chart_payload"]["start_year"], 2022)
        self.assertEqual(payload["chart_payload"]["end_year"], 2025)

    def test_metric_trend_lookup_rejects_multi_company_query(self) -> None:
        payload = json.loads(metric_trend_lookup("比亚迪 和 宁德时代 2025 年年报趋势对比"))

        self.assertFalse(payload["eligibility"]["eligible"])
        self.assertEqual(payload["eligibility"]["reason"], "company_scope_invalid")


if __name__ == "__main__":
    unittest.main()
