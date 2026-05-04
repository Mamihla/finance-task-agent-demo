from __future__ import annotations

import unittest

from finance.metric_series_curator import (
    METRIC_ALIASES,
    build_metric_series_curated,
)
from finance.structured_extractor import (
    METRIC_DEDUCTED_NET_PROFIT,
    METRIC_PARENT_NET_PROFIT,
    METRIC_REVENUE,
)


def build_metric_record(
    *,
    announcement_id: str,
    metric_name: str,
    evidence_text: str,
    period_year: int = 2025,
    announcement_title: str = "示例公司 2025 年年度报告",
    company_name: str = "示例公司",
    stock_code: str = "000001",
    source_layer: str = "paragraph_unit",
    unit_normalized: str = "元",
    announcement_date: str = "2026-03-28",
    evidence_page: int = 11,
    confidence: float = 0.9,
) -> dict[str, object]:
    return {
        "announcement_id": announcement_id,
        "announcement_title": announcement_title,
        "announcement_date": announcement_date,
        "company_name": company_name,
        "stock_code": stock_code,
        "standard_metric_name": metric_name,
        "metric_name": metric_name,
        "period_year": str(period_year),
        "unit_normalized": unit_normalized,
        "source_layer": source_layer,
        "evidence_page": evidence_page,
        "evidence_unit_id": f"{announcement_id}-unit",
        "evidence_text": evidence_text,
        "confidence": confidence,
    }


class MetricSeriesCuratorTests(unittest.TestCase):
    def test_build_metric_series_curated_rejects_non_annual_and_invalid_values(self) -> None:
        records = [
            build_metric_record(
                announcement_id="annual-revenue",
                metric_name=METRIC_REVENUE,
                evidence_text="营业收入 1200000 1100000 1000000",
            ),
            build_metric_record(
                announcement_id="quarterly-revenue",
                metric_name=METRIC_REVENUE,
                announcement_title="示例公司 2025 年第一季度报告",
                evidence_text="营业收入 999999 888888 777777",
            ),
            build_metric_record(
                announcement_id="annual-profit-invalid",
                metric_name=METRIC_PARENT_NET_PROFIT,
                evidence_text="归属于上市公司股东的净利润 2025 2024 2023",
            ),
        ]

        series_records, report = build_metric_series_curated(records)

        self.assertEqual(len(series_records), 1)
        self.assertEqual(series_records[0]["metric_name"], METRIC_REVENUE)
        self.assertEqual(series_records[0]["point_count"], 3)
        self.assertEqual(report["rejection_reason_distribution"]["not_annual_report"], 1)
        self.assertEqual(report["rejection_reason_distribution"]["invalid_point_value"], 3)

    def test_build_metric_series_curated_prefers_table_row_records(self) -> None:
        records = [
            build_metric_record(
                announcement_id="paragraph-row",
                metric_name=METRIC_REVENUE,
                evidence_text="营业收入 1200000 1100000 1000000",
                source_layer="paragraph_unit",
                confidence=0.8,
            ),
            build_metric_record(
                announcement_id="table-row",
                metric_name=METRIC_REVENUE,
                evidence_text="营业收入 2200000 2100000 2000000",
                source_layer="table_row",
                confidence=0.7,
            ),
        ]

        series_records, _ = build_metric_series_curated(records)

        self.assertEqual(len(series_records), 1)
        series = series_records[0]
        self.assertEqual([point["value_display"] for point in series["points"]], ["2000000", "2100000", "2200000"])
        self.assertTrue(all(ref["source_ref_id"].startswith("table-row::") for ref in series["source_refs"]))

    def test_build_metric_series_curated_reports_company_chart_eligibility(self) -> None:
        revenue_alias = METRIC_ALIASES[METRIC_REVENUE][0]
        profit_alias = METRIC_ALIASES[METRIC_PARENT_NET_PROFIT][0]
        records = [
            build_metric_record(
                announcement_id="annual-revenue",
                metric_name=METRIC_REVENUE,
                evidence_text=f"{revenue_alias} 3000000 2000000 1000000",
            ),
            build_metric_record(
                announcement_id="annual-profit",
                metric_name=METRIC_PARENT_NET_PROFIT,
                evidence_text=f"{profit_alias} 900000 800000 700000",
            ),
            build_metric_record(
                announcement_id="annual-deducted",
                metric_name=METRIC_DEDUCTED_NET_PROFIT,
                evidence_text="扣除非经常性损益后的净利润 880000 770000 660000",
            ),
        ]

        _, report = build_metric_series_curated(records)

        company_summary = report["company_coverage"]["示例公司"]
        self.assertEqual(company_summary["eligible_metric_count"], 3)
        self.assertTrue(company_summary["eligible_for_chart"])


if __name__ == "__main__":
    unittest.main()
