from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from tools.online_event_notice_search_tool import _online_event_notice_search_with_runner
from tools.online_forecast_notice_search_tool import _online_forecast_notice_search_with_runner
from tools.online_periodic_report_search_tool import _online_periodic_report_search_with_runner


class OnlineNoticeSearchToolTests(unittest.TestCase):
    def test_online_event_notice_search_success_invalidates_caches(self) -> None:
        with patch("tools.online_event_notice_search_tool.invalidate_finance_tool_caches") as invalidate_mock:
            payload = _online_event_notice_search_with_runner(
                "宁德时代最近有没有关联交易公告？",
                lambda _query: {
                    "success": True,
                    "reason": "ok",
                    "company_name": "宁德时代",
                    "query_year": "",
                    "cache_hit": False,
                    "event_type": "关联交易",
                    "candidate_count": 1,
                    "processed_announcements": [
                        {
                            "announcement_title": "宁德时代关于关联交易的公告",
                            "announcement_date": "2026-04-08",
                        }
                    ],
                },
            )

        parsed = json.loads(payload)
        self.assertTrue(parsed["success"])
        self.assertEqual(parsed["tool_status"], "ok")
        self.assertEqual(parsed["online_fetch_reason"], "event_notice")
        self.assertIn("关联交易公告", parsed["planner_observation"])
        invalidate_mock.assert_called_once_with()

    def test_online_periodic_report_search_query_not_eligible(self) -> None:
        payload = _online_periodic_report_search_with_runner(
            "比亚迪 最近公告有哪些？",
            lambda _query: {
                "success": False,
                "reason": "query_not_eligible",
                "company_name": "比亚迪",
                "query_year": "",
                "period_label": "",
                "notice_kind": "periodic_report",
                "cache_hit": False,
            },
        )
        parsed = json.loads(payload)
        self.assertFalse(parsed["success"])
        self.assertEqual(parsed["tool_status"], "query_not_eligible")
        self.assertIn("一季报/半年报/三季报", parsed["planner_observation"])

    def test_online_forecast_notice_search_success_keeps_diagnostics(self) -> None:
        with patch("tools.online_forecast_notice_search_tool.invalidate_finance_tool_caches") as invalidate_mock:
            payload = _online_forecast_notice_search_with_runner(
                "比亚迪 2025 年第一季度业绩预告",
                lambda _query: {
                    "success": True,
                    "reason": "ok",
                    "company_name": "比亚迪",
                    "query_year": "2025",
                    "cache_hit": True,
                    "selected_pages": [1, 2],
                    "selected_document_title": "比亚迪2025年第一季度业绩预告",
                    "notice_kind": "forecast_notice",
                    "candidate_count": 1,
                },
            )

        parsed = json.loads(payload)
        self.assertTrue(parsed["success"])
        self.assertEqual(parsed["tool_status"], "ok")
        self.assertEqual(parsed["selected_document_title"], "比亚迪2025年第一季度业绩预告")
        self.assertEqual(parsed["online_fetch_reason"], "forecast_notice")
        invalidate_mock.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
