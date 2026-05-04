from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from tools.online_annual_report_search_tool import _online_annual_report_search_with_runner


class OnlineAnnualReportSearchToolTests(unittest.TestCase):
    def test_success_payload_keeps_structured_observation(self) -> None:
        with patch("tools.online_annual_report_search_tool.invalidate_finance_tool_caches") as invalidate_finance_mock, patch(
            "tools.online_annual_report_search_tool.invalidate_runtime_metric_series_curated_cache"
        ) as invalidate_trend_mock:
            payload = _online_annual_report_search_with_runner(
                "比亚迪 2025 年年报",
                lambda query: {
                    "success": True,
                    "reason": "ok",
                    "company_name": "比亚迪",
                    "report_year": "2025",
                    "cache_hit": True,
                    "selected_pages": [10, 11],
                    "query": query,
                },
            )

        parsed = json.loads(payload)
        self.assertEqual(parsed["tool_name"], "online_annual_report_search")
        self.assertTrue(parsed["success"])
        self.assertEqual(parsed["tool_status"], "ok")
        self.assertEqual(parsed["company_name"], "比亚迪")
        self.assertEqual(parsed["report_year"], "2025")
        self.assertTrue(parsed["cache_hit"])
        self.assertEqual(parsed["selected_pages"], [10, 11])
        self.assertIn("已从官方入口获取并缓存比亚迪 2025 年年报", parsed["planner_observation"])
        self.assertIn("后续请继续调用本地工具查询", parsed["planner_observation"])
        invalidate_finance_mock.assert_called_once_with()
        invalidate_trend_mock.assert_called_once_with()

    def test_invalid_query_returns_stable_payload(self) -> None:
        parsed = json.loads(_online_annual_report_search_with_runner("   ", lambda _: {}))

        self.assertFalse(parsed["success"])
        self.assertEqual(parsed["tool_status"], "invalid_query")
        self.assertTrue(parsed["retry_hint"])

    def test_query_not_eligible_maps_to_expected_status(self) -> None:
        payload = _online_annual_report_search_with_runner(
            "比亚迪 2025 年第一季度业绩预告",
            lambda _: {
                "success": False,
                "reason": "query_not_eligible",
                "company_name": "比亚迪",
                "report_year": "2025",
                "cache_hit": False,
            },
        )

        parsed = json.loads(payload)
        self.assertFalse(parsed["success"])
        self.assertEqual(parsed["tool_status"], "query_not_eligible")
        self.assertIn("仅支持股票池内公司 + 年份的年报问题", parsed["planner_observation"])

    def test_annual_report_not_found_maps_to_expected_status(self) -> None:
        payload = _online_annual_report_search_with_runner(
            "比亚迪 2025 年年报",
            lambda _: {
                "success": False,
                "reason": "annual_report_not_found",
                "company_name": "比亚迪",
                "report_year": "2025",
                "cache_hit": False,
            },
        )

        parsed = json.loads(payload)
        self.assertFalse(parsed["success"])
        self.assertEqual(parsed["tool_status"], "annual_report_not_found")
        self.assertIn("未从官方入口找到比亚迪 2025 年年报", parsed["planner_observation"])


if __name__ == "__main__":
    unittest.main()
