from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from tools.a_share_mcp_tool import a_share_mcp_research


class AShareMCPToolTests(unittest.TestCase):
    def test_a_share_mcp_research_returns_structured_payload_for_single_company(self) -> None:
        with patch(
            "tools.a_share_mcp_tool.build_a_share_mcp_research_report",
            return_value={
                "status": "ok",
                "company_name": "比亚迪",
                "stock_code": "sz.002594",
                "latest_trading_date": "2026-04-13",
                "analysis_timeframe": "2026-03-01 至 2026-04-13",
                "analysis_source": "a-share-mcp / Baostock",
                "analysis_type": "comprehensive",
                "sections": [
                    {"title": "核心结论", "body": "比亚迪当前经营与业绩信号维持偏积极。", "tool_name": "mcp_writer", "status": "ok"},
                    {"title": "市场表现与交易特征", "body": "近期股价表现偏整理，市场交易信号并未显著转弱。", "tool_name": "mcp_writer", "status": "ok"},
                    {"title": "财务质量与盈利能力", "body": "盈利质量和现金流匹配度仍处可跟踪区间。", "tool_name": "mcp_writer", "status": "ok"},
                    {"title": "业绩预告与经营信号", "body": "最新业绩预告显示利润延续较快增长。", "tool_name": "mcp_writer", "status": "ok"},
                    {"title": "风险提示与信息边界", "body": "当前市场交易维度信息有限，后续仍需跟踪新增披露。", "tool_name": "mcp_writer", "status": "ok"},
                ],
                "technical_snapshot": {
                    "latest_close": 230.2,
                    "ma20": 221.8,
                    "ma60": 215.6,
                    "macd_dif": 1.62,
                    "macd_dea": 1.21,
                    "macd_hist": 0.82,
                    "rsi14": 68.4,
                },
                "market_snapshot": {
                    "latest_close": 230.2,
                    "latest_trade_date": "2026-04-13",
                    "change_20d": 8.5,
                    "change_60d": 15.4,
                    "volume_ratio": 1.2,
                    "turnover_avg_20d": 3.4,
                    "total_market_cap": 820000000000.0,
                    "float_market_cap": 510000000000.0,
                },
                "valuation_snapshot": {
                    "latest_pe_ttm": 25.4,
                    "latest_pb_mrq": 4.2,
                    "pe_ttm_60d_position": 0.66,
                    "pb_mrq_60d_position": 0.58,
                },
                "fundamental_snapshot": {
                    "latest_period": "2025Q4",
                    "quarters": [
                        {
                            "period": "2025Q4",
                            "roe_avg": 18.6,
                            "net_profit": 4020000000.0,
                            "cfo_to_np": 1.15,
                            "cfo_to_or": 22.0,
                        }
                    ],
                },
                "series_window": {
                    "history_start_date": "2025-01-20",
                    "history_end_date": "2026-04-13",
                    "timeframe_start_date": "2026-03-01",
                    "timeframe_end_date": "2026-04-13",
                    "kline_points": 180,
                    "fundamental_quarters": 4,
                },
                "error_text": "",
            },
        ):
            payload = json.loads(a_share_mcp_research("基于 A 股 MCP / Baostock 专业分析一下比亚迪当前情况。"))

        self.assertEqual(payload["tool_name"], "a_share_mcp_research")
        self.assertTrue(payload["success"])
        self.assertEqual(payload["tool_status"], "ok")
        self.assertEqual(payload["analysis_payload"]["stock_code"], "sz.002594")
        answer_text = payload["evidence_payload"]["answer_text"]
        self.assertIn("1. 技术面", answer_text)
        self.assertIn("2. 市场表现", answer_text)
        self.assertIn("3. 估值", answer_text)
        self.assertIn("4. 基本面", answer_text)
        self.assertIn("5. 风险与数据边界", answer_text)
        self.assertNotIn("报告概览", answer_text)
        technical_section = answer_text.split("1. 技术面", 1)[1].split("2. 市场表现", 1)[0]
        market_section = answer_text.split("2. 市场表现", 1)[1].split("3. 估值", 1)[0]
        fundamental_section = answer_text.split("4. 基本面", 1)[1].split("5. 风险与数据边界", 1)[0]
        self.assertNotIn("近期股价表现偏整理，市场交易信号并未显著转弱。", technical_section)
        self.assertIn("近期股价表现偏整理，市场交易信号并未显著转弱。", market_section)
        self.assertIn("最新业绩预告显示利润延续较快增长。", answer_text)
        self.assertIn("比亚迪当前经营与业绩信号维持偏积极。", fundamental_section)
        self.assertIn("1.15倍", fundamental_section)
        self.assertIn("22.00%", fundamental_section)
        self.assertEqual(payload["analysis_payload"]["snapshots"]["technical"]["ma20"], 221.8)
        self.assertEqual(payload["analysis_payload"]["snapshots"]["market"]["change_20d"], 8.5)
        self.assertEqual(payload["analysis_payload"]["snapshots"]["valuation"]["latest_pe_ttm"], 25.4)
        self.assertEqual(payload["analysis_payload"]["snapshots"]["fundamental"]["latest_period"], "2025Q4")
        self.assertEqual(payload["analysis_payload"]["series_window"]["history_start_date"], "2025-01-20")

    def test_a_share_mcp_research_rejects_out_of_scope_request(self) -> None:
        payload = json.loads(a_share_mcp_research("请给我特斯拉的买入建议"))

        self.assertFalse(payload["success"])
        self.assertIn(payload["tool_status"], {"out_of_scope", "company_scope_invalid"})

    def test_a_share_mcp_research_reports_not_configured_cleanly(self) -> None:
        with patch(
            "tools.a_share_mcp_tool.build_a_share_mcp_research_report",
            return_value={
                "status": "not_configured",
                "company_name": "比亚迪",
                "stock_code": "",
                "latest_trading_date": "",
                "analysis_timeframe": "",
                "analysis_source": "a-share-mcp / Baostock",
                "analysis_type": "comprehensive",
                "sections": [],
                "error_text": "missing sidecar",
            },
        ):
            payload = json.loads(a_share_mcp_research("基于 Baostock 专业分析一下比亚迪当前情况。"))

        self.assertFalse(payload["success"])
        self.assertEqual(payload["tool_status"], "not_configured")
        self.assertIn("install-a-share-mcp.ps1", payload["planner_observation"])

    def test_a_share_mcp_research_returns_partial_success_when_detail_tools_are_missing(self) -> None:
        with patch(
            "tools.a_share_mcp_tool.build_a_share_mcp_research_report",
            return_value={
                "status": "partial",
                "company_name": "比亚迪",
                "stock_code": "sz.002594",
                "latest_trading_date": "2026-04-13",
                "analysis_timeframe": "2026-03-01 至 2026-04-13",
                "analysis_source": "a-share-mcp / Baostock",
                "analysis_type": "comprehensive",
                "sections": [
                    {"title": "核心结论", "body": "经营与业绩线索仍偏积极。", "tool_name": "mcp_writer", "status": "ok"},
                    {"title": "市场表现与交易特征", "body": "当前可用信息有限。", "tool_name": "mcp_writer", "status": "ok"},
                    {"title": "财务质量与盈利能力", "body": "盈利能力仍处可跟踪区间。", "tool_name": "mcp_writer", "status": "ok"},
                    {"title": "业绩预告与经营信号", "body": "利润同比仍保持增长。", "tool_name": "mcp_writer", "status": "ok"},
                    {"title": "风险提示与信息边界", "body": "市场交易维度当前可用信息有限。", "tool_name": "mcp_writer", "status": "ok"},
                ],
                "technical_snapshot": {
                    "latest_close": 230.2,
                    "ma20": 221.8,
                    "ma60": 215.6,
                    "macd_dif": 1.62,
                    "macd_dea": 1.21,
                    "macd_hist": 0.82,
                    "rsi14": 68.4,
                },
                "market_snapshot": {
                    "latest_close": 230.2,
                    "latest_trade_date": "2026-04-13",
                    "change_20d": 8.5,
                    "change_60d": 15.4,
                },
                "valuation_snapshot": {
                    "latest_pe_ttm": 25.4,
                    "latest_pb_mrq": 4.2,
                },
                "fundamental_snapshot": {
                    "latest_period": "2025Q4",
                    "quarters": [{"period": "2025Q4", "roe_avg": 18.6}],
                },
                "series_window": {
                    "history_start_date": "2025-01-20",
                    "history_end_date": "2026-04-13",
                    "timeframe_start_date": "2026-03-01",
                    "timeframe_end_date": "2026-04-13",
                    "kline_points": 180,
                    "fundamental_quarters": 4,
                },
                "mcp_runtime_status": "partial",
                "mcp_missing_tools": ["get_stock_analysis"],
                "error_text": "",
            },
        ):
            payload = json.loads(a_share_mcp_research("基于 Baostock 专业分析一下比亚迪当前情况。"))

        self.assertTrue(payload["success"])
        self.assertEqual(payload["tool_status"], "partial")
        self.assertEqual(payload["analysis_payload"]["mcp_runtime_status"], "partial")
        self.assertEqual(payload["analysis_payload"]["mcp_missing_tools"], ["get_stock_analysis"])
        self.assertEqual(payload["analysis_payload"]["snapshots"]["technical"]["rsi14"], 68.4)
        self.assertEqual(payload["analysis_payload"]["series_window"]["kline_points"], 180)

    def test_a_share_mcp_research_returns_structured_failure_when_runtime_raises(self) -> None:
        with patch(
            "tools.a_share_mcp_tool.build_a_share_mcp_research_report",
            side_effect=RuntimeError("mcp runtime boom"),
        ):
            payload = json.loads(a_share_mcp_research("基于 Baostock 专业分析一下比亚迪当前情况。"))

        self.assertFalse(payload["success"])
        self.assertIn(payload["tool_status"], {"temporary_failure", "runtime_error"})
        self.assertIn("mcp runtime boom", payload["planner_observation"])
        self.assertEqual(payload["tool_name"], "a_share_mcp_research")


if __name__ == "__main__":
    unittest.main()
