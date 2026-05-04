from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from tools.multi_metric_tool import multi_metric_lookup


RAW_REVENUE_RECORD = {
    "metric_name": "营业收入",
    "metric_value": "803,964,958,000.00",
    "metric_unit": "元",
    "period": "2025",
    "stock_code": "002594",
    "company_name": "比亚迪",
    "announcement_id": "1225045351",
    "announcement_title": "2025年年度报告",
    "announcement_date": "2026-03-28",
    "evidence_unit_id": "u1",
    "evidence_page": 11,
    "evidence_text": "营业收入（元）803,964,958,000.00",
}

RAW_PROFIT_RECORD = {
    **RAW_REVENUE_RECORD,
    "metric_name": "归母净利润",
    "metric_value": "40,254,000,000.00",
    "evidence_unit_id": "u2",
    "evidence_page": 12,
    "evidence_text": "归属于上市公司股东的净利润40,254,000,000.00",
}

TABLE_DEDUCTED_RECORD = {
    "normalized_metric_id": "002594::2025::扣非净利润",
    "standard_metric_name": "扣非净利润",
    "metric_value_raw": "29,445,703,000.00",
    "metric_value_numeric_text": "29445703000.00",
    "unit_normalized": "元",
    "period_year": "2025",
    "stock_code": "002594",
    "company_name": "比亚迪",
    "announcement_id": "1225045351",
    "announcement_title": "2025年年度报告",
    "announcement_date": "2026-03-28",
    "evidence_page": 12,
    "evidence_unit_id": "u3",
    "evidence_text": "归属于上市公司股东的扣除非经常性损益的净利润",
    "source_layer": "online_annual_cache",
}


class MultiMetricToolTests(unittest.TestCase):
    def test_multi_metric_lookup_resolves_all_metrics(self) -> None:
        with patch(
            "tools.multi_metric_tool.load_all_metric_records",
            return_value=[RAW_REVENUE_RECORD, RAW_PROFIT_RECORD],
        ), patch(
            "tools.multi_metric_tool.load_all_normalized_metric_records",
            return_value=[TABLE_DEDUCTED_RECORD],
        ):
            payload = multi_metric_lookup("比亚迪 2025 年营业收入、归母净利润和扣非净利润是多少？")

        parsed = json.loads(payload)
        self.assertEqual(parsed["tool_name"], "multi_metric_lookup")
        self.assertTrue(parsed["success"])
        self.assertEqual(parsed["tool_status"], "ok")
        self.assertEqual(len(parsed["resolved_metrics"]), 3)
        self.assertEqual(parsed["missing_metrics"], [])
        self.assertIn("营业收入", parsed["evidence_payload"]["answer_text"])
        self.assertIn("扣非净利润", parsed["evidence_payload"]["answer_text"])

    def test_multi_metric_lookup_returns_partial_success_with_followup(self) -> None:
        with patch(
            "tools.multi_metric_tool.load_all_metric_records",
            return_value=[RAW_REVENUE_RECORD, RAW_PROFIT_RECORD],
        ), patch(
            "tools.multi_metric_tool.load_all_normalized_metric_records",
            return_value=[],
        ):
            payload = multi_metric_lookup("比亚迪 2025 年营业收入、归母净利润和扣非净利润是多少？")

        parsed = json.loads(payload)
        self.assertTrue(parsed["success"])
        self.assertEqual(parsed["tool_status"], "partial_success")
        self.assertTrue(parsed["partial_success"])
        self.assertEqual(parsed["next_tool_hint"], "online_annual_report_search")
        self.assertEqual(parsed["next_tool_query"], "比亚迪 2025 年年报")
        self.assertEqual(parsed["retry_query"], "比亚迪 2025 年营业收入、归母净利润和扣非净利润是多少？")
        self.assertIn("扣非净利润", parsed["missing_metrics"])

    def test_multi_metric_lookup_returns_local_data_missing_when_nothing_is_found(self) -> None:
        with patch(
            "tools.multi_metric_tool.load_all_metric_records",
            return_value=[],
        ), patch(
            "tools.multi_metric_tool.load_all_normalized_metric_records",
            return_value=[],
        ):
            payload = multi_metric_lookup("比亚迪 2025 年营业收入和归母净利润是多少？")

        parsed = json.loads(payload)
        self.assertFalse(parsed["success"])
        self.assertEqual(parsed["tool_status"], "local_data_missing")
        self.assertEqual(parsed["next_tool_hint"], "online_annual_report_search")
        self.assertEqual(parsed["next_tool_query"], "比亚迪 2025 年年报")
        self.assertTrue(parsed["requires_followup"])


if __name__ == "__main__":
    unittest.main()
