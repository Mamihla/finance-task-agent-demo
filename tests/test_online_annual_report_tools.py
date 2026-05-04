from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from tools.glossary_tool import glossary_lookup
from tools.metric_tool import metric_lookup
from tools.table_metric_tool import table_metric_lookup


RAW_METRIC_RECORD = {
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

NORMALIZED_METRIC_RECORD = {
    "normalized_metric_id": "002594::2025::扣非净利润",
    "standard_metric_name": "扣非净利润",
    "metric_value_raw": "40,254,000,000.00",
    "metric_value_numeric_text": "40254000000.00",
    "unit_normalized": "元",
    "period_year": "2025",
    "stock_code": "002594",
    "company_name": "比亚迪",
    "announcement_id": "1225045351",
    "announcement_title": "2025年年度报告",
    "announcement_date": "2026-03-28",
    "evidence_page": 12,
    "evidence_unit_id": "u2",
    "evidence_text": "归属于上市公司股东的扣除非经常性损益的净利润",
    "source_layer": "online_annual_cache",
}

GLOSSARY_RECORD = {
    "term": "本公司",
    "definition": "比亚迪股份有限公司",
    "announcement_id": "1225045351",
    "stock_code": "002594",
    "company_name": "比亚迪",
    "announcement_title": "2025年年度报告",
    "announcement_date": "2026-03-28",
    "evidence_page": 4,
    "evidence_unit_id": "u3",
    "evidence_text": "本公司 指 比亚迪股份有限公司",
    "source_type": "table_row",
}


class OnlineAnnualReportToolFallbackTests(unittest.TestCase):
    def test_metric_lookup_uses_runtime_cache_without_triggering_network(self) -> None:
        with patch(
            "tools.metric_tool.load_all_metric_records",
            return_value=[RAW_METRIC_RECORD],
        ):
            answer = metric_lookup("比亚迪 2025 年营业收入是多少？")

        self.assertIn("比亚迪 2025 年营业收入为803964958000.00 元", answer)

    def test_metric_lookup_does_not_trigger_network_on_local_miss(self) -> None:
        with patch(
            "tools.metric_tool.load_all_metric_records",
            return_value=[],
        ):
            answer = metric_lookup("比亚迪 2025 年营业收入是多少？")

        payload = json.loads(answer)
        self.assertEqual(payload["tool_name"], "metric_lookup")
        self.assertFalse(payload["success"])
        self.assertEqual(payload["tool_status"], "local_data_missing")
        self.assertEqual(payload["next_tool_hint"], "online_annual_report_search")
        self.assertTrue(payload["requires_followup"])
        self.assertIn("如需联网补抓年报，请先调用 online_annual_report_search", payload["planner_observation"])

    def test_table_metric_lookup_uses_runtime_cache_without_triggering_network(self) -> None:
        with patch(
            "tools.table_metric_tool.load_all_normalized_metric_records",
            return_value=[NORMALIZED_METRIC_RECORD],
        ):
            answer = table_metric_lookup("比亚迪 2025 年扣非净利润是多少？")

        self.assertIn("比亚迪 2025 年扣非净利润为40254000000.00 元", answer)

    def test_table_metric_lookup_does_not_trigger_network_on_local_miss(self) -> None:
        with patch(
            "tools.table_metric_tool.load_all_normalized_metric_records",
            return_value=[],
        ):
            answer = table_metric_lookup("比亚迪 2025 年扣非净利润是多少？")

        payload = json.loads(answer)
        self.assertEqual(payload["tool_name"], "table_metric_lookup")
        self.assertFalse(payload["success"])
        self.assertEqual(payload["tool_status"], "local_data_missing")
        self.assertEqual(payload["next_tool_hint"], "online_annual_report_search")
        self.assertTrue(payload["requires_followup"])
        self.assertIn("如需联网补抓年报，请先调用 online_annual_report_search", payload["planner_observation"])

    def test_glossary_lookup_uses_runtime_cache_without_triggering_network(self) -> None:
        with patch("tools.glossary_tool.pick_best_glossary_record", return_value=(GLOSSARY_RECORD, [GLOSSARY_RECORD])):
            answer = glossary_lookup("比亚迪 2025 年年报里本公司指什么？")

        self.assertIn("比亚迪年报中“本公司”指比亚迪股份有限公司", answer)

    def test_glossary_lookup_does_not_trigger_network_on_local_miss(self) -> None:
        with patch("tools.glossary_tool.pick_best_glossary_record", return_value=(None, [])):
            answer = glossary_lookup("比亚迪 2025 年年报里本公司指什么？")

        payload = json.loads(answer)
        self.assertEqual(payload["tool_name"], "glossary_lookup")
        self.assertFalse(payload["success"])
        self.assertEqual(payload["tool_status"], "local_data_missing")
        self.assertEqual(payload["next_tool_hint"], "online_annual_report_search")
        self.assertTrue(payload["requires_followup"])
        self.assertIn("如需联网补抓年报，请先调用 online_annual_report_search", payload["planner_observation"])


if __name__ == "__main__":
    unittest.main()
