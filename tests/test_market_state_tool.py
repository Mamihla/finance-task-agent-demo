from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from tools.market_state_tool import market_state_research


def build_dimension_result(
    dimension: str,
    *,
    status: str,
    summary: str,
    key_facts: list[str] | None = None,
    data_gap: str = "",
    chart_payload: dict[str, object] | None = None,
) -> dict[str, object]:
    payload = {
        "dimension": dimension,
        "status": status,
        "summary": summary,
        "key_facts": key_facts or [],
        "citations": [],
        "data_gap": data_gap,
        "score": 1 if status == "偏强" else -1 if status == "承压" else 0,
        "risk_flags": [],
    }
    if chart_payload is not None:
        payload["chart_payload"] = chart_payload
    return payload


def build_technical_chart_payload() -> dict[str, object]:
    return {
        "card_type": "technical_market_chart",
        "title": "比亚迪 技术面图卡",
        "subtitle": "近阶段价格、量能与指标快照",
        "company_name": "比亚迪",
        "window_start": "2026-03-01",
        "window_end": "2026-04-13",
        "candles": [
            {"date": "2026-04-09", "open": 220.1, "high": 225.0, "low": 218.8, "close": 223.5},
            {"date": "2026-04-10", "open": 223.8, "high": 228.2, "low": 222.4, "close": 227.1},
            {"date": "2026-04-13", "open": 227.0, "high": 231.5, "low": 226.1, "close": 230.2},
        ],
        "moving_averages": [
            {"date": "2026-04-09", "ma20": 219.5, "ma60": 214.3},
            {"date": "2026-04-10", "ma20": 220.4, "ma60": 214.9},
            {"date": "2026-04-13", "ma20": 221.8, "ma60": 215.6},
        ],
        "volume_series": [
            {"date": "2026-04-09", "volume": 18200000, "turnover": 4050000000},
            {"date": "2026-04-10", "volume": 19500000, "turnover": 4420000000},
            {"date": "2026-04-13", "volume": 22300000, "turnover": 5110000000},
        ],
        "indicator_series": [
            {"date": "2026-04-09", "macd_dif": 1.12, "macd_dea": 0.98, "macd_hist": 0.28, "rsi14": 61.2},
            {"date": "2026-04-10", "macd_dif": 1.35, "macd_dea": 1.08, "macd_hist": 0.54, "rsi14": 64.9},
            {"date": "2026-04-13", "macd_dif": 1.62, "macd_dea": 1.21, "macd_hist": 0.82, "rsi14": 68.4},
        ],
        "latest_snapshot": {
            "close": 230.2,
            "change_pct": 1.37,
            "ma20": 221.8,
            "ma60": 215.6,
            "volume": 22300000,
            "turnover": 5110000000,
            "macd_hist": 0.82,
            "rsi14": 68.4,
        },
    }


class MarketStateToolTests(unittest.TestCase):
    def test_market_state_research_returns_complete_payload(self) -> None:
        with patch(
            "tools.market_state_tool._run_fundamentals_worker",
            return_value=build_dimension_result("基本面", status="偏强", summary="基本面偏强"),
        ), patch(
            "tools.market_state_tool._run_announcement_worker",
            return_value=build_dimension_result("公告/事件", status="中性", summary="公告/事件中性"),
        ), patch(
            "tools.market_state_tool._run_technical_worker",
            return_value=build_dimension_result("技术面", status="偏强", summary="技术面偏强"),
        ), patch(
            "tools.market_state_tool.build_market_state_mcp_overlay",
            return_value={"status": "disabled", "mcp_enhanced": False},
        ):
            payload = json.loads(
                market_state_research("帮我看下比亚迪当前市场状况，从基本面、公告和技术面综合研判。")
            )

        self.assertEqual(payload["tool_name"], "market_state_research")
        self.assertTrue(payload["success"])
        self.assertIn(payload["tool_status"], {"ok", "partial"})
        self.assertEqual(payload["analysis_payload"]["company_name"], "比亚迪")
        self.assertEqual(len(payload["analysis_payload"]["dimensions"]), 3)
        self.assertIn("总体判断", payload["evidence_payload"]["answer_text"])
        self.assertEqual(payload["render_payload"]["cards"][0]["card_type"], "market_state_summary")
        self.assertEqual(payload["render_payload"]["cards"][0]["overall_state"], payload["analysis_payload"]["overall_state"])
        self.assertEqual(len(payload["render_payload"]["cards"][0]["dimensions"]), 3)
        self.assertEqual(len(payload["render_payload"]["cards"]), 1)

    def test_market_state_research_handles_technical_gap_without_failing_overall(self) -> None:
        with patch(
            "tools.market_state_tool._run_fundamentals_worker",
            return_value=build_dimension_result("基本面", status="偏强", summary="基本面偏强"),
        ), patch(
            "tools.market_state_tool._run_announcement_worker",
            return_value=build_dimension_result("公告/事件", status="中性", summary="公告/事件中性"),
        ), patch(
            "tools.market_state_tool._run_technical_worker",
            return_value=build_dimension_result(
                "技术面",
                status="中性",
                summary="技术面暂按中性处理",
                data_gap="近 60 个交易日行情获取失败。",
            ),
        ), patch(
            "tools.market_state_tool.build_market_state_mcp_overlay",
            return_value={"status": "disabled", "mcp_enhanced": False},
        ):
            payload = json.loads(
                market_state_research("帮我看下比亚迪当前市场状况，从基本面、公告和技术面综合研判。")
            )

        technical_dimension = next(
            item for item in payload["analysis_payload"]["dimensions"] if item["dimension"] == "技术面"
        )
        self.assertEqual(payload["tool_status"], "partial")
        self.assertEqual(technical_dimension["status"], "中性")
        self.assertIn("行情获取失败", technical_dimension["data_gap"])

    def test_market_state_research_degrades_when_worker_raises(self) -> None:
        with patch(
            "tools.market_state_tool._run_fundamentals_worker",
            return_value=build_dimension_result("基本面", status="偏强", summary="基本面偏强"),
        ), patch(
            "tools.market_state_tool._run_announcement_worker",
            side_effect=RuntimeError("announcement worker boom"),
        ), patch(
            "tools.market_state_tool._run_technical_worker",
            return_value=build_dimension_result("技术面", status="偏强", summary="技术面偏强"),
        ), patch(
            "tools.market_state_tool.build_market_state_mcp_overlay",
            return_value={"status": "disabled", "mcp_enhanced": False},
        ):
            payload = json.loads(
                market_state_research("帮我看下比亚迪当前市场状况，从基本面、公告和技术面综合研判。")
            )

        announcement_dimension = next(
            item for item in payload["analysis_payload"]["dimensions"] if item["dimension"] == "公告/事件"
        )
        self.assertTrue(payload["success"])
        self.assertEqual(payload["tool_status"], "partial")
        self.assertEqual(announcement_dimension["status"], "中性")
        self.assertIn("announcement worker boom", announcement_dimension["data_gap"])

    def test_market_state_research_degrades_when_overlay_raises(self) -> None:
        with patch(
            "tools.market_state_tool._run_fundamentals_worker",
            return_value=build_dimension_result("基本面", status="偏强", summary="基本面偏强"),
        ), patch(
            "tools.market_state_tool._run_announcement_worker",
            return_value=build_dimension_result("公告/事件", status="中性", summary="公告/事件中性"),
        ), patch(
            "tools.market_state_tool._run_technical_worker",
            return_value=build_dimension_result("技术面", status="偏强", summary="技术面偏强"),
        ), patch(
            "tools.market_state_tool.build_market_state_mcp_overlay",
            side_effect=RuntimeError("overlay boom"),
        ):
            payload = json.loads(
                market_state_research("帮我看下比亚迪当前市场状况，从基本面、公告和技术面综合研判。")
            )

        self.assertTrue(payload["success"])
        self.assertIn(payload["tool_status"], {"ok", "partial"})
        self.assertFalse(payload["analysis_payload"]["mcp_enhanced"])
        self.assertEqual(payload["render_payload"]["cards"][0]["card_type"], "market_state_summary")
        self.assertEqual(len(payload["render_payload"]["cards"]), 1)

    def test_market_state_research_exposes_announcement_gap(self) -> None:
        with patch(
            "tools.market_state_tool._run_fundamentals_worker",
            return_value=build_dimension_result("基本面", status="偏强", summary="基本面偏强"),
        ), patch(
            "tools.market_state_tool._run_announcement_worker",
            return_value=build_dimension_result(
                "公告/事件",
                status="中性",
                summary="公告/事件暂按中性处理",
                data_gap="年报重点未拿到稳定结果。",
            ),
        ), patch(
            "tools.market_state_tool._run_technical_worker",
            return_value=build_dimension_result("技术面", status="偏强", summary="技术面偏强"),
        ), patch(
            "tools.market_state_tool.build_market_state_mcp_overlay",
            return_value={"status": "disabled", "mcp_enhanced": False},
        ):
            payload = json.loads(
                market_state_research("帮我看下比亚迪当前市场状况，从基本面、公告和技术面综合研判。")
            )

        self.assertEqual(payload["tool_status"], "partial")
        self.assertTrue(
            any("年报重点未拿到稳定结果" in item for item in payload["analysis_payload"]["missing_data"])
        )

    def test_market_state_research_emits_mcp_enhancement_fields_when_available(self) -> None:
        with patch(
            "tools.market_state_tool._run_fundamentals_worker",
            return_value=build_dimension_result("基本面", status="偏强", summary="基本面偏强"),
        ), patch(
            "tools.market_state_tool._run_announcement_worker",
            return_value=build_dimension_result("公告/事件", status="中性", summary="公告/事件中性"),
        ), patch(
            "tools.market_state_tool._run_technical_worker",
            return_value=build_dimension_result(
                "技术面",
                status="偏强",
                summary="技术面偏强",
                chart_payload=build_technical_chart_payload(),
            ),
        ), patch(
            "tools.market_state_tool.build_market_state_mcp_overlay",
            return_value={
                "status": "ok",
                "mcp_enhanced": True,
                "enhancement_source": "a-share-mcp / Baostock",
                "latest_trading_date": "2026-04-13",
                "analysis_timeframe": "2026-03-01 至 2026-04-13",
                "mcp_analysis_summary": "专业数据增强视角认为，技术与估值信号均显示短线偏强，但成交活跃度仍需后续确认。",
                "financial_excerpt": "最新披露期盈利能力仍处相对稳健区间。",
                "forecast_excerpt": "业绩预告显示利润同比仍保持较快增长。",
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
                    "quarters": [{"period": "2025Q4", "roe_avg": 18.6, "net_profit": 4020000000.0}],
                },
                "series_window": {
                    "history_start_date": "2025-01-20",
                    "history_end_date": "2026-04-13",
                    "timeframe_start_date": "2026-03-01",
                    "timeframe_end_date": "2026-04-13",
                    "kline_points": 180,
                    "fundamental_quarters": 4,
                },
                "missing_data": [],
            },
        ):
            payload = json.loads(
                market_state_research("帮我看下比亚迪当前市场状况，从基本面、公告和技术面综合研判。")
            )

        self.assertTrue(payload["analysis_payload"]["mcp_enhanced"])
        self.assertEqual(payload["render_payload"]["cards"][0]["card_type"], "market_state_summary")
        self.assertEqual(payload["render_payload"]["cards"][1]["card_type"], "technical_market_chart")
        self.assertEqual(
            [item["block_type"] for item in payload["render_payload"]["display_blocks"]],
            ["market_state_summary", "technical_market_chart", "markdown"],
        )
        self.assertEqual(
            payload["render_payload"]["display_blocks"][2]["content"],
            payload["evidence_payload"]["answer_text"],
        )
        self.assertEqual(payload["render_payload"]["cards"][0]["enhancement_source"], "a-share-mcp / Baostock")
        self.assertEqual(payload["render_payload"]["cards"][0]["latest_trading_date"], "2026-04-13")
        self.assertEqual(payload["render_payload"]["cards"][1]["window_start"], "2026-03-01")
        self.assertIn("专业数据增强视角", payload["evidence_payload"]["answer_text"])
        self.assertEqual(
            payload["evidence_payload"]["answer_text"].count(payload["render_payload"]["cards"][0]["mcp_analysis_summary"]),
            1,
        )
        technical_dimension = next(
            item for item in payload["analysis_payload"]["dimensions"] if item["dimension"] == "技术面"
        )
        self.assertNotIn("专业数据增强（综合分析）", "\n".join(technical_dimension["key_facts"]))
        self.assertNotIn(payload["render_payload"]["cards"][0]["mcp_analysis_summary"], "\n".join(technical_dimension["key_facts"]))
        self.assertEqual(payload["analysis_payload"]["snapshots"]["technical"]["ma20"], 221.8)
        self.assertEqual(payload["analysis_payload"]["snapshots"]["market"]["change_20d"], 8.5)
        self.assertEqual(payload["analysis_payload"]["snapshots"]["valuation"]["latest_pe_ttm"], 25.4)
        self.assertEqual(payload["analysis_payload"]["snapshots"]["fundamental"]["latest_period"], "2025Q4")
        self.assertEqual(payload["analysis_payload"]["series_window"]["history_start_date"], "2025-01-20")

    def test_market_state_research_marks_partial_when_mcp_overlay_is_partial(self) -> None:
        with patch(
            "tools.market_state_tool._run_fundamentals_worker",
            return_value=build_dimension_result("基本面", status="偏强", summary="基本面偏强"),
        ), patch(
            "tools.market_state_tool._run_announcement_worker",
            return_value=build_dimension_result("公告/事件", status="中性", summary="公告/事件中性"),
        ), patch(
            "tools.market_state_tool._run_technical_worker",
            return_value=build_dimension_result(
                "技术面",
                status="偏强",
                summary="技术面偏强",
                chart_payload=build_technical_chart_payload(),
            ),
        ), patch(
            "tools.market_state_tool.build_market_state_mcp_overlay",
            return_value={
                "status": "partial",
                "mcp_enhanced": True,
                "enhancement_source": "a-share-mcp / Baostock",
                "latest_trading_date": "2026-04-13",
                "analysis_timeframe": "2026-03-01 至 2026-04-13",
                "mcp_analysis_summary": "旧薄句：不应直接出现在最终增强摘要中。",
                "financial_excerpt": "最新披露期盈利能力仍处相对稳健区间。",
                "forecast_excerpt": "业绩预告显示利润同比仍保持较快增长。",
                "missing_data": ["MCP 市场交易维度补充暂未返回稳定结果。"],
                "mcp_runtime_status": "partial",
                "mcp_missing_tools": ["get_stock_analysis"],
                "technical_snapshot": {"rsi14": 68.4},
                "market_snapshot": {"change_20d": 8.5},
                "valuation_snapshot": {"latest_pe_ttm": 25.4},
                "fundamental_snapshot": {"latest_period": "2025Q4", "quarters": [{"period": "2025Q4"}]},
                "series_window": {
                    "history_start_date": "2025-01-20",
                    "history_end_date": "2026-04-13",
                    "timeframe_start_date": "2026-03-01",
                    "timeframe_end_date": "2026-04-13",
                    "kline_points": 180,
                    "fundamental_quarters": 4,
                },
            },
        ):
            payload = json.loads(
                market_state_research("帮我看下比亚迪当前市场状况，从基本面、公告和技术面综合研判。")
            )

        self.assertEqual(payload["tool_status"], "partial")
        self.assertTrue(payload["analysis_payload"]["mcp_enhanced"])
        self.assertEqual(payload["analysis_payload"]["mcp_runtime_status"], "partial")
        self.assertEqual(payload["analysis_payload"]["mcp_missing_tools"], ["get_stock_analysis"])
        self.assertIn("结构化补充仍有缺口", payload["render_payload"]["cards"][0]["mcp_analysis_summary"])
        self.assertIn("get_stock_analysis", payload["render_payload"]["cards"][0]["mcp_analysis_summary"])
        self.assertIn("MCP 市场交易维度补充暂未返回稳定结果", payload["render_payload"]["cards"][0]["mcp_analysis_summary"])
        self.assertNotIn("旧薄句", payload["render_payload"]["cards"][0]["mcp_analysis_summary"])
        self.assertEqual(payload["analysis_payload"]["series_window"]["kline_points"], 180)

    def test_market_state_research_falls_back_to_raw_mcp_summary_when_snapshots_cannot_summarize(self) -> None:
        with patch(
            "tools.market_state_tool._run_fundamentals_worker",
            return_value=build_dimension_result("基本面", status="偏强", summary="基本面偏强"),
        ), patch(
            "tools.market_state_tool._run_announcement_worker",
            return_value=build_dimension_result("公告/事件", status="中性", summary="公告/事件中性"),
        ), patch(
            "tools.market_state_tool._run_technical_worker",
            return_value=build_dimension_result(
                "技术面",
                status="偏强",
                summary="技术面偏强",
                chart_payload=build_technical_chart_payload(),
            ),
        ), patch(
            "tools.market_state_tool.build_market_state_mcp_overlay",
            return_value={
                "status": "partial",
                "mcp_enhanced": True,
                "enhancement_source": "a-share-mcp / Baostock",
                "latest_trading_date": "",
                "analysis_timeframe": "",
                "mcp_analysis_summary": "专业数据增强视角认为，当前可用信息有限。",
                "financial_excerpt": "",
                "forecast_excerpt": "",
                "missing_data": [],
                "mcp_runtime_status": "partial",
                "mcp_missing_tools": [],
                "technical_snapshot": {},
                "market_snapshot": {},
                "valuation_snapshot": {},
                "fundamental_snapshot": {"quarters": []},
                "series_window": {},
            },
        ):
            payload = json.loads(
                market_state_research("帮我看下比亚迪当前市场状况，从基本面、公告和技术面综合研判。")
            )

        self.assertEqual(
            payload["render_payload"]["cards"][0]["mcp_analysis_summary"],
            "专业数据增强视角认为，当前可用信息有限。",
        )

    def test_market_state_research_switches_technical_dimension_to_mcp_summary_when_local_gap_exists(self) -> None:
        with patch(
            "tools.market_state_tool._run_fundamentals_worker",
            return_value=build_dimension_result("基本面", status="偏强", summary="基本面偏强"),
        ), patch(
            "tools.market_state_tool._run_announcement_worker",
            return_value=build_dimension_result("公告/事件", status="中性", summary="公告/事件中性"),
        ), patch(
            "tools.market_state_tool._run_technical_worker",
            return_value=build_dimension_result(
                "技术面",
                status="中性",
                summary="行情数据暂时不可用，技术面维度本轮未参与综合打分。",
                data_gap="近 60 个交易日行情获取失败：akshare_unavailable。",
            ),
        ), patch(
            "tools.market_state_tool.build_market_state_mcp_overlay",
            return_value={
                "status": "ok",
                "mcp_enhanced": True,
                "enhancement_source": "a-share-mcp / Baostock",
                "latest_trading_date": "2026-04-13",
                "analysis_timeframe": "2026-03-01 至 2026-04-13",
                "mcp_analysis_summary": "专业数据增强视角认为，技术和交易热度仍需结合最新快照持续验证。",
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
                },
                "valuation_snapshot": {
                    "latest_pe_ttm": 25.4,
                    "latest_pb_mrq": 4.2,
                    "pe_ttm_60d_position": 0.66,
                    "pb_mrq_60d_position": 0.58,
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
                "mcp_runtime_status": "ok",
                "mcp_missing_tools": [],
                "missing_data": [],
            },
        ):
            payload = json.loads(
                market_state_research("帮我看下比亚迪当前市场状况，从基本面、公告和技术面综合研判。")
            )

        technical_dimension = next(
            item for item in payload["analysis_payload"]["dimensions"] if item["dimension"] == "技术面"
        )
        self.assertEqual(technical_dimension["status"], "偏强")
        self.assertNotIn("暂时不可用", technical_dimension["summary"])
        self.assertIn("Baostock", technical_dimension["summary"])
        self.assertIn("技术快照", technical_dimension["summary"])
        self.assertNotIn("近 60 个交易日行情获取失败", technical_dimension["summary"])
        self.assertFalse(technical_dimension["data_gap"])
        self.assertTrue(any("收盘价" in fact for fact in technical_dimension["key_facts"]))

    def test_market_state_research_keeps_technical_summary_consistent_when_rsi_softens_status(self) -> None:
        with patch(
            "tools.market_state_tool._run_fundamentals_worker",
            return_value=build_dimension_result("基本面", status="偏强", summary="基本面偏强"),
        ), patch(
            "tools.market_state_tool._run_announcement_worker",
            return_value=build_dimension_result("公告/事件", status="中性", summary="公告/事件中性"),
        ), patch(
            "tools.market_state_tool._run_technical_worker",
            return_value=build_dimension_result(
                "技术面",
                status="中性",
                summary="行情数据暂时不可用，技术面维度本轮未参与综合打分。",
                data_gap="近 60 个交易日行情获取失败：akshare_unavailable。",
            ),
        ), patch(
            "tools.market_state_tool.build_market_state_mcp_overlay",
            return_value={
                "status": "ok",
                "mcp_enhanced": True,
                "enhancement_source": "a-share-mcp / Baostock",
                "latest_trading_date": "2026-04-13",
                "analysis_timeframe": "2026-03-01 至 2026-04-13",
                "technical_snapshot": {
                    "latest_close": 230.2,
                    "ma20": 221.8,
                    "ma60": 215.6,
                    "macd_hist": 0.82,
                    "rsi14": 24.0,
                },
                "market_snapshot": {
                    "latest_close": 230.2,
                    "latest_trade_date": "2026-04-13",
                    "change_20d": 8.5,
                    "change_60d": 15.4,
                    "volume_ratio": 1.2,
                    "turnover_avg_20d": 3.4,
                },
                "valuation_snapshot": {},
                "fundamental_snapshot": {"latest_period": "2025Q4", "quarters": [{"period": "2025Q4", "roe_avg": 18.6}]},
                "series_window": {},
                "mcp_runtime_status": "ok",
                "mcp_missing_tools": [],
                "missing_data": [],
            },
        ):
            payload = json.loads(
                market_state_research("帮我看下比亚迪当前市场状况，从基本面、公告和技术面综合研判。")
            )

        technical_dimension = next(
            item for item in payload["analysis_payload"]["dimensions"] if item["dimension"] == "技术面"
        )
        self.assertEqual(technical_dimension["status"], "中性")
        self.assertNotIn("偏强", technical_dimension["summary"])
        self.assertNotIn("偏弱", technical_dimension["summary"])
        self.assertIn("Baostock", technical_dimension["summary"])
        self.assertIn("成交", technical_dimension["summary"])
        self.assertTrue(
            any(
                "量比" in fact or "换手" in fact or "成交" in fact
                for fact in technical_dimension["key_facts"]
            )
        )

    def test_market_state_research_allows_technical_queries_that_mention_stock_price(self) -> None:
        with patch(
            "tools.market_state_tool._run_fundamentals_worker",
            return_value=build_dimension_result("基本面", status="偏强", summary="基本面偏强"),
        ), patch(
            "tools.market_state_tool._run_announcement_worker",
            return_value=build_dimension_result("公告/事件", status="中性", summary="公告/事件中性"),
        ), patch(
            "tools.market_state_tool._run_technical_worker",
            return_value=build_dimension_result("技术面", status="偏强", summary="技术面偏强"),
        ), patch(
            "tools.market_state_tool.build_market_state_mcp_overlay",
            return_value={"status": "disabled", "mcp_enhanced": False},
        ):
            payload = json.loads(
                market_state_research("比亚迪最近股价技术面怎么看？请从均线和动量角度研判。")
            )

        self.assertTrue(payload["success"])
        self.assertEqual(payload["tool_name"], "market_state_research")

    def test_market_state_research_rejects_out_of_scope_query(self) -> None:
        payload = json.loads(market_state_research("请给我特斯拉的买入建议"))

        self.assertEqual(payload["tool_name"], "market_state_research")
        self.assertFalse(payload["success"])
        self.assertIn(payload["tool_status"], {"out_of_scope", "company_scope_invalid"})


if __name__ == "__main__":
    unittest.main()
