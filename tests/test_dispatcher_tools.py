from __future__ import annotations

import unittest

from tools.dispatcher import build_openai_tool_definitions, extract_tool_input


class DispatcherToolSchemaTests(unittest.TestCase):
    def test_openai_tool_definitions_include_query_tools(self) -> None:
        tools = build_openai_tool_definitions()
        tool_map = {item["function"]["name"]: item for item in tools}

        self.assertIn("finance_kb_search", tool_map)
        self.assertIn("online_annual_report_search", tool_map)
        self.assertIn("online_periodic_report_search", tool_map)
        self.assertIn("online_forecast_notice_search", tool_map)
        self.assertIn("online_event_notice_search", tool_map)
        self.assertIn("calc", tool_map)
        self.assertIn("multi_metric_lookup", tool_map)
        self.assertIn("metric_trend_lookup", tool_map)
        self.assertEqual(
            tool_map["finance_kb_search"]["function"]["parameters"]["required"],
            ["query"],
        )
        self.assertEqual(
            tool_map["online_annual_report_search"]["function"]["parameters"]["required"],
            ["query"],
        )
        self.assertEqual(
            tool_map["multi_metric_lookup"]["function"]["parameters"]["required"],
            ["query"],
        )
        self.assertEqual(
            tool_map["calc"]["function"]["parameters"]["required"],
            ["expression"],
        )

    def test_extract_tool_input_uses_registered_argument_name(self) -> None:
        self.assertEqual(extract_tool_input("calc", {"expression": "12 * 34"}), "12 * 34")
        self.assertEqual(extract_tool_input("finance_kb_search", {"query": "比亚迪 年报重点"}), "比亚迪 年报重点")
        self.assertEqual(
            extract_tool_input("online_annual_report_search", {"query": "比亚迪 2025 年年报"}),
            "比亚迪 2025 年年报",
        )
        self.assertEqual(
            extract_tool_input("online_periodic_report_search", {"query": "比亚迪 2025 年半年报"}),
            "比亚迪 2025 年半年报",
        )
        self.assertEqual(
            extract_tool_input("online_forecast_notice_search", {"query": "比亚迪 2025 年第一季度业绩预告"}),
            "比亚迪 2025 年第一季度业绩预告",
        )
        self.assertEqual(
            extract_tool_input("online_event_notice_search", {"query": "宁德时代最近有没有关联交易公告？"}),
            "宁德时代最近有没有关联交易公告？",
        )
        self.assertEqual(
            extract_tool_input("multi_metric_lookup", {"query": "比亚迪 2025 年营业收入和归母净利润"}),
            "比亚迪 2025 年营业收入和归母净利润",
        )
        self.assertEqual(
            extract_tool_input("metric_trend_lookup", {"query": "比亚迪 2025 年年报重点趋势"}),
            "比亚迪 2025 年年报重点趋势",
        )


if __name__ == "__main__":
    unittest.main()
