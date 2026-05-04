from __future__ import annotations

from tests.a_share_mcp_test_helpers import *  # noqa: F403,F401


class AShareMCPDataTests(unittest.TestCase):
    def test_normalize_metric_numeric_value_uses_field_specific_percentage_semantics(self) -> None:
        self.assertEqual(_normalize_metric_numeric_value("profit_roeAvg", 0.9, "pct"), 90.0)
        self.assertAlmostEqual(_normalize_metric_numeric_value("profit_roeAvg", 0.009, "pct"), 0.9)
        self.assertAlmostEqual(_normalize_metric_numeric_value("cashflow_CFOToOR", 0.22, "pct"), 22.0)
        self.assertEqual(_normalize_metric_numeric_value("cashflow_CFOToNP", 1.15, "ratio"), 1.15)
        self.assertAlmostEqual(_normalize_metric_numeric_value("balance_liabilityToAsset", 4.8, "pct"), 4.8)

    def test_build_financial_and_forecast_facts_support_json_only_input(self) -> None:
        financial_facts = _build_financial_facts(
            build_json_payload(
                [
                    {
                        "code": "sz.002594",
                        "year": "2025",
                        "quarter": "3",
                        "profit_roeAvg": 22.0,
                        "growth_YOYNI": 18.4,
                        "balance_liabilityToAsset": 74.6,
                        "cashflow_CFOToNP": 1.08,
                    },
                    {
                        "code": "sz.002594",
                        "year": "2025",
                        "quarter": "4",
                        "profit_roeAvg": 23.7,
                        "growth_YOYNI": 31.2,
                        "balance_liabilityToAsset": 72.8,
                        "cashflow_CFOToNP": 1.12,
                    },
                ]
            )
        )
        forecast_facts = _build_forecast_facts(
            build_json_payload(
                [
                    {
                        "code": "sz.002594",
                        "profitForcastExpPubDate": "2026-04-08",
                        "profitForcastType": "预增",
                        "profitForcastAbstract": "预计一季度净利润同比保持高增长。",
                        "profitForcastChgPctUp": 118.88,
                        "profitForcastChgPctDwn": 86.04,
                    }
                ]
            )
        )

        self.assertTrue(financial_facts)
        self.assertIn("23.70%", " ".join(financial_facts))
        self.assertNotIn("{", " ".join(financial_facts))
        self.assertTrue(forecast_facts)
        self.assertIn("2026-04-08", " ".join(forecast_facts))
        self.assertIn("预增", " ".join(forecast_facts))
        self.assertNotIn("{", " ".join(forecast_facts))

    def test_build_financial_facts_uses_field_specific_display_rules(self) -> None:
        financial_facts = _build_financial_facts(
            build_json_payload(
                [
                    {
                        "code": "sz.002594",
                        "year": "2025",
                        "quarter": "3",
                        "profit_roeAvg": 0.204,
                        "cashflow_CFOToNP": 1.08,
                        "cashflow_CFOToOR": 0.19,
                    },
                    {
                        "code": "sz.002594",
                        "year": "2025",
                        "quarter": "4",
                        "profit_roeAvg": 0.216,
                        "cashflow_CFOToNP": 1.15,
                        "cashflow_CFOToOR": 0.22,
                    },
                ]
            )
        )

        joined_facts = " ".join(financial_facts)
        self.assertIn("ROE均值", joined_facts)
        self.assertIn("21.60%", joined_facts)
        self.assertIn("经营现金流/净利润", joined_facts)
        self.assertIn("1.15 倍", joined_facts)
        self.assertIn("经营现金流/营收", joined_facts)
        self.assertIn("22.00%", joined_facts)

    def test_build_market_facts_from_snapshots_formats_large_money_amounts_in_billions(self) -> None:
        facts = _build_market_facts_from_snapshots(
            technical_snapshot={"latest_close": 11.0, "ma20": 10.5, "ma60": 9.8},
            market_snapshot={
                "latest_trade_date": "2026-04-13",
                "latest_close": 11.0,
                "change_20d": 12.5,
                "change_60d": 18.75,
                "volume_ratio": 1.02,
                "turnover_avg_20d": 5.4,
                "total_market_cap": 88800000000.0,
                "float_market_cap": 66600000000.0,
            },
            valuation_snapshot={"latest_pe_ttm": 30.5, "latest_pb_mrq": 2.4},
            supplemental_summary="",
        )

        joined_facts = " ".join(facts)
        self.assertIn("888.0亿元", joined_facts)
        self.assertIn("666.0亿元", joined_facts)

    def test_extract_text_excerpt_strips_meta_and_markdown_table_noise(self) -> None:
        raw_text = (
            "Meta:\n"
            "- code: sz.002594\n"
            "- dataset: Financial Indicators\n\n"
            "| code | year | quarter | profit_roeAvg |\n"
            "|:-----|-----:|--------:|--------------:|\n"
            "| sz.002594 | 2025 | 4 | 23.7 |\n"
            "ROE 维持高位，盈利质量整体稳健。\n"
            "免责声明：仅供参考。"
        )

        excerpt = _extract_text_excerpt(raw_text, max_chars=200)

        self.assertIn("ROE 维持高位", excerpt)
        self.assertNotIn("Meta:", excerpt)
        self.assertNotIn("| code |", excerpt)
        self.assertNotIn("免责声明", excerpt)

    def test_build_market_state_overlay_computes_technical_and_market_snapshots_from_raw_k_data(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            with patch.object(
                client,
                "call_tools",
                side_effect=[
                    {
                        "status": MCP_STATUS_OK,
                        "tool_results": {
                            "normalize_stock_code": {
                                "tool_name": "normalize_stock_code",
                                "status": MCP_STATUS_OK,
                                "text": "sz.002594",
                                "error_text": "",
                            },
                            "get_latest_trading_date": {
                                "tool_name": "get_latest_trading_date",
                                "status": MCP_STATUS_OK,
                                "text": "2026-04-13",
                                "error_text": "",
                            },
                            "get_market_analysis_timeframe": {
                                "tool_name": "get_market_analysis_timeframe",
                                "status": MCP_STATUS_OK,
                                "text": "2026-03-01 至 2026-04-13",
                                "error_text": "",
                            },
                        },
                        "error_text": "",
                        "retry_count": 0,
                    },
                    build_tool_result("get_historical_k_data", MCP_STATUS_OK, build_historical_k_data_text()),
                    build_tool_result("get_stock_analysis", MCP_STATUS_OK, "近 180 日趋势延续。"),
                    build_tool_result("get_fina_indicator", MCP_STATUS_OK, build_fina_indicator_text()),
                    build_tool_result("get_forecast_report", MCP_STATUS_OK, build_forecast_report_text()),
                ],
            ) as call_mock, patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                return_value={"success": False, "answer": "", "error_text": "llm unavailable"},
            ):
                overlay = client.build_market_state_overlay("比亚迪", "002594")

        self.assertEqual(overlay["status"], MCP_STATUS_OK)
        self.assertTrue(overlay["mcp_enhanced"])
        self.assertEqual(overlay["stock_code"], "sz.002594")
        technical_snapshot = overlay["technical_snapshot"]
        market_snapshot = overlay["market_snapshot"]
        valuation_snapshot = overlay["valuation_snapshot"]
        self.assertAlmostEqual(technical_snapshot["ma20"], 64.5)
        self.assertAlmostEqual(technical_snapshot["ma60"], 44.5)
        self.assertGreater(technical_snapshot["macd_dif"], 0.0)
        self.assertGreater(technical_snapshot["macd_dea"], 0.0)
        self.assertGreater(technical_snapshot["macd_hist"], 0.0)
        self.assertGreaterEqual(technical_snapshot["rsi14"], 99.0)
        self.assertAlmostEqual(market_snapshot["turnover_avg_20d"], 6.45)
        self.assertAlmostEqual(market_snapshot["volume_ratio"], 1.0186, places=4)
        self.assertEqual(valuation_snapshot["pe_ttm_60d_position"], 1.0)
        self.assertEqual(valuation_snapshot["pb_mrq_60d_position"], 1.0)
        self.assertEqual(valuation_snapshot["pe_ttm_1y_position"], 1.0)
        self.assertEqual(valuation_snapshot["pe_ttm_3y_position"], 1.0)
        self.assertEqual(valuation_snapshot["pb_mrq_1y_position"], 1.0)
        self.assertEqual(valuation_snapshot["pb_mrq_3y_position"], 1.0)
        self.assertEqual(valuation_snapshot["pe_ttm_3y_high"], 74.0)
        self.assertEqual(valuation_snapshot["pe_ttm_3y_low"], 10.0)
        self.assertEqual(valuation_snapshot["pe_ttm_3y_median"], 42.0)
        self.assertEqual(overlay["dimension_status"]["market"], MCP_STATUS_OK)
        self.assertEqual(overlay["dimension_status"]["fundamental"], MCP_STATUS_OK)
        self.assertEqual(overlay["dimension_status"]["forecast"], MCP_STATUS_OK)
        self.assertEqual(overlay["series_window"]["kline_points"], 65)
        self.assertEqual(overlay["series_window"]["fundamental_quarters"], 4)
        self.assertTrue(overlay["financial_excerpt"])
        self.assertTrue(overlay["forecast_excerpt"])
        self.assertEqual(call_mock.call_count, 5)
        self.assertIsNone(call_mock.call_args_list[0].kwargs.get("timeout_seconds"))
        self.assertEqual(call_mock.call_args_list[1].kwargs.get("timeout_seconds"), 45.0)
        self.assertEqual(call_mock.call_args_list[2].kwargs.get("timeout_seconds"), 45.0)
        self.assertEqual(call_mock.call_args_list[3].kwargs.get("timeout_seconds"), 45.0)
        self.assertEqual(call_mock.call_args_list[4].kwargs.get("timeout_seconds"), 45.0)
        second_call_tools = call_mock.call_args_list[1].args[0]
        self.assertEqual(len(second_call_tools), 1)
        self.assertEqual(second_call_tools[0].name, "get_historical_k_data")
        self.assertEqual(second_call_tools[0].arguments["adjust_flag"], "2")
        self.assertLess(call_mock.call_args_list[3].args[0][0].arguments["start_date"], "2026-03-01")

    def test_build_market_state_overlay_derives_period_returns_and_market_caps(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            with patch.object(
                client,
                "call_tools",
                side_effect=[
                    {
                        "status": MCP_STATUS_OK,
                        "tool_results": {
                            "normalize_stock_code": {
                                "tool_name": "normalize_stock_code",
                                "status": MCP_STATUS_OK,
                                "text": "sz.002594",
                                "error_text": "",
                            },
                            "get_latest_trading_date": {
                                "tool_name": "get_latest_trading_date",
                                "status": MCP_STATUS_OK,
                                "text": "2026-04-13",
                                "error_text": "",
                            },
                            "get_market_analysis_timeframe": {
                                "tool_name": "get_market_analysis_timeframe",
                                "status": MCP_STATUS_OK,
                                "text": "2026-03-01 至 2026-04-13",
                                "error_text": "",
                            },
                        },
                        "error_text": "",
                        "retry_count": 0,
                    },
                    build_tool_result("get_historical_k_data", MCP_STATUS_OK, build_historical_k_data_text()),
                    build_tool_result("get_stock_analysis", MCP_STATUS_OK, "近 180 日趋势延续。"),
                    build_tool_result("get_fina_indicator", MCP_STATUS_OK, build_fina_indicator_text()),
                    build_tool_result("get_forecast_report", MCP_STATUS_OK, build_forecast_report_text()),
                ],
            ), patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                return_value={"success": False, "answer": "", "error_text": "llm unavailable"},
            ):
                overlay = client.build_market_state_overlay("比亚迪", "002594")

        market_snapshot = overlay["market_snapshot"]
        valuation_snapshot = overlay["valuation_snapshot"]
        self.assertAlmostEqual(market_snapshot["change_20d"], 37.037037, places=5)
        self.assertAlmostEqual(market_snapshot["change_60d"], 428.571429, places=5)
        self.assertEqual(market_snapshot["cap_basis"], "derived_from_close_and_share_count")
        self.assertAlmostEqual(market_snapshot["total_market_cap"], 88800000000.0)
        self.assertAlmostEqual(market_snapshot["float_market_cap"], 66600000000.0)
        self.assertAlmostEqual(valuation_snapshot["latest_pe_ttm"], 74.0)
        self.assertAlmostEqual(valuation_snapshot["latest_pb_mrq"], 4.2)

    def test_build_market_and_valuation_snapshots_prefers_short_window_for_latest_pe_and_pb(self) -> None:
        long_window_rows = _normalize_kline_rows(
            _parse_tool_table_rows(
                build_markdown_table(
                    [
                        {
                            "date": "2023-01-03",
                            "code": "sz.002594",
                            "open": "83.07",
                            "high": "84.85",
                            "low": "80.99",
                            "close": "84.39",
                            "volume": "12137430",
                            "amount": "3108609040.59",
                            "turn": "1.04",
                            "pctChg": "1.3659",
                            "peTTM": "76.4908",
                            "pbMRQ": "7.39701",
                        },
                        {
                            "date": "2024-01-11",
                            "code": "sz.002594",
                            "open": "61.89",
                            "high": "64.66",
                            "low": "61.44",
                            "close": "64.03",
                            "volume": "15986174",
                            "amount": "3120350000.00",
                            "turn": "1.37",
                            "pctChg": "3.4106",
                            "peTTM": "19.9755",
                            "pbMRQ": "4.41147",
                        },
                    ]
                )
            )
        )
        short_window_rows = _normalize_kline_rows(
            _parse_tool_table_rows(
                build_markdown_table(
                    [
                        {
                            "date": "2026-04-15",
                            "code": "sz.002594",
                            "open": "102.00",
                            "high": "103.00",
                            "low": "101.00",
                            "close": "102.50",
                            "volume": "10000000",
                            "amount": "1025000000.00",
                            "turn": "1.10",
                            "pctChg": "0.50",
                            "peTTM": "28.5000",
                            "pbMRQ": "4.1000",
                        },
                        {
                            "date": "2026-04-17",
                            "code": "sz.002594",
                            "open": "103.20",
                            "high": "104.00",
                            "low": "102.80",
                            "close": "103.78",
                            "volume": "12000000",
                            "amount": "1245360000.00",
                            "turn": "1.20",
                            "pctChg": "1.25",
                            "peTTM": "29.0071",
                            "pbMRQ": "4.1583",
                        },
                    ]
                )
            )
        )

        market_snapshot, valuation_snapshot = _build_market_and_valuation_snapshots(
            long_window_rows,
            {
                "quarters": [
                    {
                        "total_share": 1200000000,
                        "liqa_share": 900000000,
                    }
                ]
            },
            short_window_rows,
        )

        self.assertAlmostEqual(market_snapshot["latest_close"], 103.78)
        self.assertEqual(market_snapshot["latest_trade_date"], "2026-04-17")
        self.assertAlmostEqual(market_snapshot["total_market_cap"], 124536000000.0)
        self.assertAlmostEqual(market_snapshot["float_market_cap"], 93402000000.0)
        self.assertAlmostEqual(valuation_snapshot["latest_pe_ttm"], 29.0071)
        self.assertAlmostEqual(valuation_snapshot["latest_pb_mrq"], 4.1583)
        self.assertAlmostEqual(valuation_snapshot["pe_ttm_3y_high"], 76.4908)
        self.assertAlmostEqual(valuation_snapshot["pe_ttm_3y_low"], 19.9755)
        self.assertAlmostEqual(valuation_snapshot["pe_ttm_3y_position"], 0.0)
        self.assertAlmostEqual(valuation_snapshot["pb_mrq_3y_position"], 0.0)

    def test_build_market_and_valuation_snapshots_falls_back_to_long_window_when_short_window_missing(self) -> None:
        long_window_rows = _normalize_kline_rows(
            _parse_tool_table_rows(
                build_markdown_table(
                    [
                        {
                            "date": "2023-01-03",
                            "code": "sz.002594",
                            "open": "83.07",
                            "high": "84.85",
                            "low": "80.99",
                            "close": "84.39",
                            "volume": "12137430",
                            "amount": "3108609040.59",
                            "turn": "1.04",
                            "pctChg": "1.3659",
                            "peTTM": "76.4908",
                            "pbMRQ": "7.39701",
                        },
                        {
                            "date": "2024-01-11",
                            "code": "sz.002594",
                            "open": "61.89",
                            "high": "64.66",
                            "low": "61.44",
                            "close": "64.03",
                            "volume": "15986174",
                            "amount": "3120350000.00",
                            "turn": "1.37",
                            "pctChg": "3.4106",
                            "peTTM": "19.9755",
                            "pbMRQ": "4.41147",
                        },
                    ]
                )
            )
        )

        _market_snapshot, valuation_snapshot = _build_market_and_valuation_snapshots(
            long_window_rows,
            {"quarters": []},
            [],
        )

        self.assertAlmostEqual(valuation_snapshot["latest_pe_ttm"], 19.9755)
        self.assertAlmostEqual(valuation_snapshot["latest_pb_mrq"], 4.41147)

    def test_build_market_state_overlay_stops_when_normalized_stock_code_is_blank(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            with patch.object(
                client,
                "call_tools",
                side_effect=[
                    {
                        "status": MCP_STATUS_OK,
                        "tool_results": {
                            "normalize_stock_code": {
                                "tool_name": "normalize_stock_code",
                                "status": MCP_STATUS_OK,
                                "text": "",
                                "error_text": "",
                            },
                            "get_latest_trading_date": {
                                "tool_name": "get_latest_trading_date",
                                "status": MCP_STATUS_OK,
                                "text": "2026-04-13",
                                "error_text": "",
                            },
                            "get_market_analysis_timeframe": {
                                "tool_name": "get_market_analysis_timeframe",
                                "status": MCP_STATUS_OK,
                                "text": "2026-03-01 至 2026-04-13",
                                "error_text": "",
                            },
                        },
                        "error_text": "",
                        "retry_count": 0,
                    },
                    AssertionError("downstream MCP calls should not run when the stock code is blank"),
                ],
            ) as call_mock:
                overlay = client.build_market_state_overlay("比亚迪", "002594")

        self.assertEqual(call_mock.call_count, 1)
        self.assertEqual(overlay["status"], MCP_STATUS_TEMPORARY_FAILURE)
        self.assertFalse(overlay["mcp_enhanced"])
        self.assertEqual(overlay["stock_code"], "")

    def test_build_fundamental_snapshot_normalizes_field_specific_metric_semantics(self) -> None:
        snapshot = _build_fundamental_snapshot(
            [
                {
                    "year": "2025",
                    "quarter": "4",
                    "profit_roeAvg": "0.216",
                    "profit_netProfit": "2100000000",
                    "cashflow_CFOToNP": "1.15",
                    "cashflow_CFOToOR": "0.22",
                    "profit_totalShare": "1200000000",
                    "profit_liqaShare": "900000000",
                }
            ]
        )

        self.assertEqual(snapshot["latest_period"], "2025Q4")
        self.assertEqual(len(snapshot["quarters"]), 1)
        self.assertAlmostEqual(snapshot["quarters"][0]["roe_avg"], 21.6)
        self.assertAlmostEqual(snapshot["quarters"][0]["cfo_to_np"], 1.15)
        self.assertAlmostEqual(snapshot["quarters"][0]["cfo_to_or"], 22.0)

    def test_build_market_state_overlay_builds_latest_four_quarter_fundamental_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            with patch.object(
                client,
                "call_tools",
                side_effect=[
                    {
                        "status": MCP_STATUS_OK,
                        "tool_results": {
                            "normalize_stock_code": {
                                "tool_name": "normalize_stock_code",
                                "status": MCP_STATUS_OK,
                                "text": "sz.002594",
                                "error_text": "",
                            },
                            "get_latest_trading_date": {
                                "tool_name": "get_latest_trading_date",
                                "status": MCP_STATUS_OK,
                                "text": "2026-04-13",
                                "error_text": "",
                            },
                            "get_market_analysis_timeframe": {
                                "tool_name": "get_market_analysis_timeframe",
                                "status": MCP_STATUS_OK,
                                "text": "2026-03-01 至 2026-04-13",
                                "error_text": "",
                            },
                        },
                        "error_text": "",
                        "retry_count": 0,
                    },
                    build_tool_result("get_historical_k_data", MCP_STATUS_OK, build_historical_k_data_text()),
                    build_tool_result("get_stock_analysis", MCP_STATUS_OK, "近 180 日趋势延续。"),
                    build_tool_result("get_fina_indicator", MCP_STATUS_OK, build_fina_indicator_text()),
                    build_tool_result("get_forecast_report", MCP_STATUS_TEMPORARY_FAILURE, error_text="tool_timeout"),
                ],
            ), patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                return_value={"success": False, "answer": "", "error_text": "llm unavailable"},
            ):
                overlay = client.build_market_state_overlay("比亚迪", "002594")

        self.assertEqual(overlay["status"], MCP_STATUS_PARTIAL)
        self.assertEqual(overlay["dimension_status"]["forecast"], MCP_STATUS_PARTIAL)
        quarters = overlay["fundamental_snapshot"]["quarters"]
        self.assertEqual(len(quarters), 4)
        self.assertEqual(
            quarters[0],
            {
                "period": "2025Q4",
                "roe_avg": 21.6,
                "net_profit": 2100000000.0,
                "cfo_to_np": 1.15,
                "cfo_to_or": 22.0,
                "total_share": 1200000000.0,
                "liqa_share": 900000000.0,
            },
        )
        self.assertEqual(quarters[-1]["period"], "2025Q1")

    def test_build_market_state_overlay_keeps_enhancement_when_stock_analysis_fails_but_raw_data_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            with patch.object(
                client,
                "call_tools",
                side_effect=[
                    {
                        "status": MCP_STATUS_OK,
                        "tool_results": {
                            "normalize_stock_code": {
                                "tool_name": "normalize_stock_code",
                                "status": MCP_STATUS_OK,
                                "text": "sz.002594",
                                "error_text": "",
                            },
                            "get_latest_trading_date": {
                                "tool_name": "get_latest_trading_date",
                                "status": MCP_STATUS_OK,
                                "text": "2026-04-13",
                                "error_text": "",
                            },
                            "get_market_analysis_timeframe": {
                                "tool_name": "get_market_analysis_timeframe",
                                "status": MCP_STATUS_OK,
                                "text": "2026-03-01 至 2026-04-13",
                                "error_text": "",
                            },
                        },
                        "error_text": "",
                        "retry_count": 0,
                    },
                    build_tool_result("get_historical_k_data", MCP_STATUS_OK, build_historical_k_data_text()),
                    build_tool_result("get_stock_analysis", MCP_STATUS_TEMPORARY_FAILURE, error_text="tool_timeout"),
                    build_tool_result("get_fina_indicator", MCP_STATUS_OK, build_fina_indicator_text()),
                    build_tool_result("get_forecast_report", MCP_STATUS_TEMPORARY_FAILURE, error_text="tool_timeout"),
                ],
            ), patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                return_value={"success": False, "answer": "", "error_text": "llm unavailable"},
            ):
                overlay = client.build_market_state_overlay("比亚迪", "002594")

        self.assertEqual(overlay["status"], MCP_STATUS_PARTIAL)
        self.assertTrue(overlay["mcp_enhanced"])
        self.assertEqual(overlay["dimension_status"]["market"], MCP_STATUS_OK)
        self.assertEqual(overlay["dimension_status"]["supplemental_analysis"], MCP_STATUS_PARTIAL)
        self.assertEqual(overlay["dimension_status"]["forecast"], MCP_STATUS_PARTIAL)
        self.assertEqual(overlay["mcp_missing_tools"], ["get_forecast_report", "get_stock_analysis"])
        self.assertEqual(overlay["missing_data_by_dimension"]["supplemental_analysis"], ["get_stock_analysis"])
        self.assertEqual(overlay["missing_data_by_dimension"]["forecast"], ["get_forecast_report"])
        self.assertIn("tool_timeout", overlay["dimension_payloads"]["supplemental_analysis"]["error_text"])
        self.assertTrue(overlay["technical_snapshot"])

    def test_build_market_state_overlay_returns_failure_when_all_detail_tools_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            with patch.object(
                client,
                "call_tools",
                side_effect=[
                    {
                        "status": MCP_STATUS_OK,
                        "tool_results": {
                            "normalize_stock_code": {
                                "tool_name": "normalize_stock_code",
                                "status": MCP_STATUS_OK,
                                "text": "sz.002594",
                                "error_text": "",
                            },
                            "get_latest_trading_date": {
                                "tool_name": "get_latest_trading_date",
                                "status": MCP_STATUS_OK,
                                "text": "2026-04-13",
                                "error_text": "",
                            },
                            "get_market_analysis_timeframe": {
                                "tool_name": "get_market_analysis_timeframe",
                                "status": MCP_STATUS_OK,
                                "text": "2026-03-01 至 2026-04-13",
                                "error_text": "",
                            },
                        },
                        "error_text": "",
                        "retry_count": 0,
                    },
                    build_tool_result("get_historical_k_data", MCP_STATUS_TEMPORARY_FAILURE, error_text="tool_timeout"),
                    build_tool_result("get_stock_analysis", MCP_STATUS_TEMPORARY_FAILURE, error_text="tool_timeout"),
                    build_tool_result("get_fina_indicator", MCP_STATUS_TEMPORARY_FAILURE, error_text="tool_timeout"),
                    build_tool_result("get_forecast_report", MCP_STATUS_TEMPORARY_FAILURE, error_text="tool_timeout"),
                ],
            ):
                overlay = client.build_market_state_overlay("比亚迪", "002594")

        self.assertEqual(overlay["status"], MCP_STATUS_TEMPORARY_FAILURE)
        self.assertFalse(overlay["mcp_enhanced"])

    def test_build_professional_research_context_backfills_byd_peers_when_industry_members_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            observed_peer_codes: list[str] = []

            @asynccontextmanager
            async def fake_open_session():
                yield object()

            async def fake_call_tools_with_session(session, tool_calls, *, timeout_seconds=None):
                del session
                del timeout_seconds
                tool_names = [tool_call.name for tool_call in tool_calls]
                if tool_names == ["normalize_stock_code", "get_latest_trading_date", "get_market_analysis_timeframe"]:
                    return {
                        "normalize_stock_code": {"tool_name": "normalize_stock_code", "status": MCP_STATUS_OK, "text": "sz.002594", "error_text": ""},
                        "get_latest_trading_date": {"tool_name": "get_latest_trading_date", "status": MCP_STATUS_OK, "text": "2026-04-13", "error_text": ""},
                        "get_market_analysis_timeframe": {"tool_name": "get_market_analysis_timeframe", "status": MCP_STATUS_OK, "text": "2026-03-01 至 2026-04-13", "error_text": ""},
                    }
                if tool_names == [
                    "get_historical_k_data",
                    "get_fina_indicator",
                    "get_forecast_report",
                    "get_stock_basic_info",
                    "get_stock_industry",
                ]:
                    return {
                        "get_historical_k_data": {"tool_name": "get_historical_k_data", "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""},
                        "get_fina_indicator": {"tool_name": "get_fina_indicator", "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""},
                        "get_forecast_report": {"tool_name": "get_forecast_report", "status": MCP_STATUS_OK, "text": build_forecast_report_text(), "error_text": ""},
                        "get_stock_basic_info": {
                            "tool_name": "get_stock_basic_info",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload(
                                [{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业", "listingDate": "2011-06-30"}]
                            ),
                            "error_text": "",
                        },
                        "get_stock_industry": {
                            "tool_name": "get_stock_industry",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload([{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业"}]),
                            "error_text": "",
                        },
                    }
                raise AssertionError("unexpected tool batch: {}".format(tool_names))

            async def fake_call_tool_with_session(session, tool_name, arguments, *, timeout_seconds):
                del session
                del timeout_seconds
                if tool_name == "get_profit_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_profit_data_text(), "error_text": ""}
                if tool_name == "get_dupont_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_dupont_data_text(), "error_text": ""}
                if tool_name == "get_balance_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_balance_data_text(), "error_text": ""}
                if tool_name == "get_industry_members":
                    return {
                        "tool_name": tool_name,
                        "status": MCP_STATUS_OK,
                        "text": json.dumps({"data": [], "meta": {"columns": ["code", "code_name", "industry"]}, "total_rows": 0}, ensure_ascii=False),
                        "error_text": "",
                    }
                if tool_name == "get_historical_k_data":
                    if str(arguments.get("code", "")) == "sz.002594":
                        self.assertIn(arguments["start_date"], {"2026-03-30", "2025-12-14"})
                        self.assertEqual(arguments["end_date"], "2026-04-13")
                        return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""}
                    observed_peer_codes.append(str(arguments.get("code", "")))
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""}
                if tool_name == "get_fina_indicator":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""}
                raise AssertionError("unexpected tool: {}".format(tool_name))

            with patch.object(client, "_open_mcp_session", side_effect=fake_open_session), patch.object(
                client,
                "_call_tools_with_session",
                side_effect=fake_call_tools_with_session,
            ), patch.object(
                client,
                "_call_tool_with_session",
                side_effect=fake_call_tool_with_session,
            ), patch(
                "finance.a_share_mcp.runtime.fetch_notice_list",
                return_value=[],
            ):
                context_payload = client._build_professional_research_context("比亚迪", "002594")

        comparable_companies = context_payload["comparable_companies"]
        valuation_package = context_payload["analyst_data_packages"]["估值/同业分析师"]
        self.assertGreaterEqual(len(comparable_companies), 2)
        self.assertLessEqual(len(comparable_companies), 5)
        self.assertEqual(valuation_package["comparable_depth_status"], "ok")
        self.assertEqual(valuation_package["comparable_depth_gap"], "")
        self.assertEqual(len(comparable_companies), len(observed_peer_codes))
        self.assertEqual(
            set(peer["code"] for peer in comparable_companies),
            set(observed_peer_codes),
        )
        self.assertTrue(
            set(observed_peer_codes).issubset({"sh.601633", "sz.000625", "sh.601127", "sh.601238", "sh.600104"})
        )
        for peer in comparable_companies:
            self.assertIsNotNone(peer["pe_ttm"])
            self.assertIsNotNone(peer["pb_mrq"])
            self.assertIsNotNone(peer["roe_avg"])
            self.assertIsNotNone(peer["change_20d"])
        saic_peer = next(peer for peer in comparable_companies if peer["code"] == "sh.600104")
        self.assertEqual(saic_peer["peer_type"], "traditional_peer")

    def test_build_professional_research_context_uses_peer_profit_data_for_roe_basis(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))

            @asynccontextmanager
            async def fake_open_session():
                yield object()

            async def fake_call_tools_with_session(session, tool_calls, *, timeout_seconds=None):
                del session
                del timeout_seconds
                tool_names = [tool_call.name for tool_call in tool_calls]
                if tool_names == ["normalize_stock_code", "get_latest_trading_date", "get_market_analysis_timeframe"]:
                    return {
                        "normalize_stock_code": {"tool_name": "normalize_stock_code", "status": MCP_STATUS_OK, "text": "sz.002594", "error_text": ""},
                        "get_latest_trading_date": {"tool_name": "get_latest_trading_date", "status": MCP_STATUS_OK, "text": "2026-04-13", "error_text": ""},
                        "get_market_analysis_timeframe": {"tool_name": "get_market_analysis_timeframe", "status": MCP_STATUS_OK, "text": "2026-03-01 至 2026-04-13", "error_text": ""},
                    }
                if tool_names == [
                    "get_historical_k_data",
                    "get_fina_indicator",
                    "get_forecast_report",
                    "get_stock_basic_info",
                    "get_stock_industry",
                ]:
                    return {
                        "get_historical_k_data": {"tool_name": "get_historical_k_data", "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""},
                        "get_fina_indicator": {"tool_name": "get_fina_indicator", "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""},
                        "get_forecast_report": {"tool_name": "get_forecast_report", "status": MCP_STATUS_OK, "text": build_forecast_report_text(), "error_text": ""},
                        "get_stock_basic_info": {
                            "tool_name": "get_stock_basic_info",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload(
                                [{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业", "listingDate": "2011-06-30"}]
                            ),
                            "error_text": "",
                        },
                        "get_stock_industry": {
                            "tool_name": "get_stock_industry",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload([{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业"}]),
                            "error_text": "",
                        },
                    }
                raise AssertionError("unexpected tool batch: {}".format(tool_names))

            async def fake_call_tool_with_session(session, tool_name, arguments, *, timeout_seconds):
                del session
                del timeout_seconds
                code = str(arguments.get("code", ""))
                if tool_name == "get_profit_data":
                    if code == "sz.002594":
                        return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_profit_data_text(quarter=int(arguments["quarter"])), "error_text": ""}
                    if code == "sh.601633":
                        return {
                            "tool_name": tool_name,
                            "status": MCP_STATUS_OK,
                            "text": build_peer_profit_data_text(code, roe_avg=0.118232, net_profit=2345000000.0),
                            "error_text": "",
                        }
                    return {
                        "tool_name": tool_name,
                        "status": MCP_STATUS_OK,
                        "text": build_peer_profit_data_text(code, roe_avg=0.0525, net_profit=1200000000.0),
                        "error_text": "",
                    }
                if tool_name == "get_dupont_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_dupont_data_text(), "error_text": ""}
                if tool_name == "get_balance_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_balance_data_text(), "error_text": ""}
                if tool_name == "get_industry_members":
                    return {
                        "tool_name": tool_name,
                        "status": MCP_STATUS_OK,
                        "text": json.dumps({"data": [], "meta": {"columns": ["code", "code_name", "industry"]}, "total_rows": 0}, ensure_ascii=False),
                        "error_text": "",
                    }
                if tool_name == "get_historical_k_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""}
                if tool_name == "get_fina_indicator":
                    if code == "sh.601633":
                        return {
                            "tool_name": tool_name,
                            "status": MCP_STATUS_OK,
                            "text": build_peer_fina_indicator_text(code, roe_avg=9.99, net_profit=1234000000.0),
                            "error_text": "",
                        }
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""}
                raise AssertionError("unexpected tool: {}".format(tool_name))

            with patch.object(client, "_open_mcp_session", side_effect=fake_open_session), patch.object(
                client,
                "_call_tools_with_session",
                side_effect=fake_call_tools_with_session,
            ), patch.object(
                client,
                "_call_tool_with_session",
                side_effect=fake_call_tool_with_session,
            ), patch(
                "finance.a_share_mcp.runtime.fetch_notice_list",
                return_value=[],
            ):
                context_payload = client._build_professional_research_context("比亚迪", "002594")

        peer = next(item for item in context_payload["comparable_companies"] if item["code"] == "sh.601633")
        self.assertAlmostEqual(peer["roe_avg"], 11.8232, places=4)

    def test_build_comparable_depth_meta_marks_loss_peers_excluded_but_keeps_them_visible(self) -> None:
        comparable_meta = _build_comparable_depth_meta(
            [
                {"code": "sh.601633", "name": "长城汽车", "industry": "C36汽车制造业", "pe_ttm": 17.9, "pb_mrq": 2.0, "roe_avg": 11.8, "change_20d": -1.0},
                {"code": "sz.000625", "name": "长安汽车", "industry": "C36汽车制造业", "pe_ttm": 24.4, "pb_mrq": 1.2, "roe_avg": 3.9, "change_20d": -5.2},
                {"code": "sh.601238", "name": "广汽集团", "industry": "C36汽车制造业", "pe_ttm": -8.4, "pb_mrq": 0.7, "roe_avg": -8.0, "change_20d": -4.7},
            ]
        )

        self.assertEqual(comparable_meta["comparable_depth_status"], "ok")
        self.assertEqual(len(comparable_meta["comparable_companies"]), 3)
        self.assertEqual(len(comparable_meta["valuation_comparable_companies"]), 2)
        excluded_peer = next(peer for peer in comparable_meta["comparable_companies"] if peer["code"] == "sh.601238")
        self.assertEqual(excluded_peer["peer_type"], "excluded_loss")
        self.assertNotIn(excluded_peer, comparable_meta["valuation_comparable_companies"])

    def test_derive_professional_analyst_data_packages_exposes_event_facts_and_event_count(self) -> None:
        packages = _derive_professional_analyst_data_packages(build_professional_research_context())

        event_package = packages["预期差/事件分析师"]

        self.assertIn("event_facts", event_package)
        self.assertEqual(len(event_package["event_facts"]), 1)
        self.assertEqual(event_package["signal_snapshot"]["forecast_count"], 1)
        self.assertTrue(event_package["forecast_facts"])

    def test_event_must_use_facts_normalize_yuan_amounts_to_yi(self) -> None:
        context_payload = build_professional_research_context()
        context_payload["research_facts"] = {
            **dict(context_payload["research_facts"]),
            "event_facts": [],
            "forecast_facts": [
                "一季度报告：核心数字：营业收入150,225,314,000元；归母净利润4,084,551,000元。"
            ],
        }

        event_package = _derive_professional_analyst_data_packages(context_payload)["预期差/事件分析师"]
        joined_facts = "\n".join(event_package["must_use_facts"])

        self.assertIn("1502.25亿元", joined_facts)
        self.assertIn("40.85亿元", joined_facts)
        self.assertNotIn("4,084,551,000元", joined_facts)

    def test_build_professional_research_context_extracts_event_facts_from_recent_announcements(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))

            @asynccontextmanager
            async def fake_open_session():
                yield object()

            async def fake_call_tools_with_session(session, tool_calls, *, timeout_seconds=None):
                del session
                del timeout_seconds
                tool_names = [tool_call.name for tool_call in tool_calls]
                if tool_names == ["normalize_stock_code", "get_latest_trading_date", "get_market_analysis_timeframe"]:
                    return {
                        "normalize_stock_code": {"tool_name": "normalize_stock_code", "status": MCP_STATUS_OK, "text": "sz.002594", "error_text": ""},
                        "get_latest_trading_date": {"tool_name": "get_latest_trading_date", "status": MCP_STATUS_OK, "text": "2026-04-17", "error_text": ""},
                        "get_market_analysis_timeframe": {"tool_name": "get_market_analysis_timeframe", "status": MCP_STATUS_OK, "text": "2026-04-01 至 2026-04-18", "error_text": ""},
                    }
                if tool_names == [
                    "get_historical_k_data",
                    "get_fina_indicator",
                    "get_forecast_report",
                    "get_stock_basic_info",
                    "get_stock_industry",
                ]:
                    return {
                        "get_historical_k_data": {"tool_name": "get_historical_k_data", "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""},
                        "get_fina_indicator": {"tool_name": "get_fina_indicator", "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""},
                        "get_forecast_report": {"tool_name": "get_forecast_report", "status": MCP_STATUS_TEMPORARY_FAILURE, "text": "", "error_text": "tool_timeout"},
                        "get_stock_basic_info": {
                            "tool_name": "get_stock_basic_info",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload(
                                [{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业", "listingDate": "2011-06-30"}]
                            ),
                            "error_text": "",
                        },
                        "get_stock_industry": {
                            "tool_name": "get_stock_industry",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload([{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业"}]),
                            "error_text": "",
                        },
                    }
                raise AssertionError("unexpected tool batch: {}".format(tool_names))

            async def fake_call_tool_with_session(session, tool_name, arguments, *, timeout_seconds):
                del session
                del timeout_seconds
                if tool_name == "get_profit_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_profit_data_text(quarter=int(arguments["quarter"])), "error_text": ""}
                if tool_name == "get_dupont_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_dupont_data_text(), "error_text": ""}
                if tool_name == "get_balance_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_balance_data_text(), "error_text": ""}
                if tool_name == "get_historical_k_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""}
                if tool_name == "get_fina_indicator":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""}
                if tool_name == "get_industry_members":
                    return {
                        "tool_name": tool_name,
                        "status": MCP_STATUS_OK,
                        "text": json.dumps({"data": [], "meta": {"columns": ["code", "code_name", "industry"]}, "total_rows": 0}, ensure_ascii=False),
                        "error_text": "",
                    }
                raise AssertionError("unexpected tool: {}".format(tool_name))

            announcement_row = {
                "stock_code": "002594",
                "company_name": "比亚迪",
                "announcement_title": "比亚迪:2026年3月产销快报",
                "announcement_type_raw": "月度经营情况",
                "announcement_date": "2026-04-02",
                "detail_url": "https://example.com/AN202604020001.html",
                "list_symbol": "重大事项",
            }

            detail_payload = {
                "notice_content": "2026年3月新能源汽车销量300,222辆，同比下降20.0%。出口120,083辆。",
                "notice_title": "比亚迪:2026年3月产销快报",
                "attach_url_web": "https://example.com/detail",
            }

            def fake_call_finance_llm(prompt: str, **kwargs) -> dict[str, object]:
                del prompt
                del kwargs
                return {
                    "success": True,
                    "answer": json.dumps(
                        {
                            "announcement_type": "月度经营情况",
                            "key_metrics": ["新能源汽车销量 300,222 辆，同比下降 20.0%。", "出口 120,083 辆。"],
                            "expectation_signal": "符合预期",
                            "signal_reason": "销量延续既有下行节奏，未出现新的超预期变化。",
                            "key_events": ["出口销量保持高位。"],
                        },
                        ensure_ascii=False,
                    ),
                    "error_text": "",
                }

            with patch.object(client, "_open_mcp_session", side_effect=fake_open_session), patch.object(
                client,
                "_call_tools_with_session",
                side_effect=fake_call_tools_with_session,
            ), patch.object(
                client,
                "_call_tool_with_session",
                side_effect=fake_call_tool_with_session,
            ), patch(
                "finance.a_share_mcp.runtime.fetch_notice_list",
                side_effect=lambda symbol, date_yyyymmdd: [announcement_row] if symbol == "重大事项" and date_yyyymmdd == "20260402" else [],
            ), patch(
                "finance.a_share_mcp.runtime.fetch_notice_detail",
                return_value=detail_payload,
            ), patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                side_effect=fake_call_finance_llm,
            ):
                context_payload = client._build_professional_research_context("比亚迪", "002594")

        event_facts = context_payload["research_facts"]["event_facts"]
        self.assertEqual(len(event_facts), 1)
        self.assertEqual(event_facts[0]["announcement_type"], "月度经营情况")
        self.assertEqual(event_facts[0]["expectation_signal"], "符合预期")
        self.assertEqual(event_facts[0]["key_metrics"][:2], ["新能源汽车销量 300,222 辆，同比下降 20.0%。", "出口 120,083 辆。"])
        self.assertTrue(context_payload["research_facts"]["forecast_facts"])
        self.assertIn("比亚迪:2026年3月产销快报", context_payload["research_facts"]["forecast_facts"][0])
        self.assertEqual(
            context_payload["analyst_data_packages"]["预期差/事件分析师"]["signal_snapshot"]["forecast_count"],
            1,
        )

    def test_build_professional_research_context_adds_event_risk_when_announcement_extraction_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))

            @asynccontextmanager
            async def fake_open_session():
                yield object()

            async def fake_call_tools_with_session(session, tool_calls, *, timeout_seconds=None):
                del session
                del timeout_seconds
                tool_names = [tool_call.name for tool_call in tool_calls]
                if tool_names == ["normalize_stock_code", "get_latest_trading_date", "get_market_analysis_timeframe"]:
                    return {
                        "normalize_stock_code": {"tool_name": "normalize_stock_code", "status": MCP_STATUS_OK, "text": "sz.002594", "error_text": ""},
                        "get_latest_trading_date": {"tool_name": "get_latest_trading_date", "status": MCP_STATUS_OK, "text": "2026-04-17", "error_text": ""},
                        "get_market_analysis_timeframe": {"tool_name": "get_market_analysis_timeframe", "status": MCP_STATUS_OK, "text": "2026-04-01 至 2026-04-18", "error_text": ""},
                    }
                if tool_names == [
                    "get_historical_k_data",
                    "get_fina_indicator",
                    "get_forecast_report",
                    "get_stock_basic_info",
                    "get_stock_industry",
                ]:
                    return {
                        "get_historical_k_data": {"tool_name": "get_historical_k_data", "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""},
                        "get_fina_indicator": {"tool_name": "get_fina_indicator", "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""},
                        "get_forecast_report": {"tool_name": "get_forecast_report", "status": MCP_STATUS_OK, "text": build_forecast_report_text(), "error_text": ""},
                        "get_stock_basic_info": {
                            "tool_name": "get_stock_basic_info",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload(
                                [{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业", "listingDate": "2011-06-30"}]
                            ),
                            "error_text": "",
                        },
                        "get_stock_industry": {
                            "tool_name": "get_stock_industry",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload([{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业"}]),
                            "error_text": "",
                        },
                    }
                raise AssertionError("unexpected tool batch: {}".format(tool_names))

            async def fake_call_tool_with_session(session, tool_name, arguments, *, timeout_seconds):
                del session
                del timeout_seconds
                if tool_name == "get_profit_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_profit_data_text(quarter=int(arguments["quarter"])), "error_text": ""}
                if tool_name == "get_dupont_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_dupont_data_text(), "error_text": ""}
                if tool_name == "get_balance_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_balance_data_text(), "error_text": ""}
                if tool_name == "get_historical_k_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""}
                if tool_name == "get_fina_indicator":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""}
                if tool_name == "get_industry_members":
                    return {
                        "tool_name": tool_name,
                        "status": MCP_STATUS_OK,
                        "text": json.dumps({"data": [], "meta": {"columns": ["code", "code_name", "industry"]}, "total_rows": 0}, ensure_ascii=False),
                        "error_text": "",
                    }
                raise AssertionError("unexpected tool: {}".format(tool_name))

            announcement_row = {
                "stock_code": "002594",
                "company_name": "比亚迪",
                "announcement_title": "比亚迪:2026年3月产销快报",
                "announcement_type_raw": "月度经营情况",
                "announcement_date": "2026-04-02",
                "detail_url": "https://example.com/AN202604020001.html",
                "list_symbol": "重大事项",
            }

            with patch.object(client, "_open_mcp_session", side_effect=fake_open_session), patch.object(
                client,
                "_call_tools_with_session",
                side_effect=fake_call_tools_with_session,
            ), patch.object(
                client,
                "_call_tool_with_session",
                side_effect=fake_call_tool_with_session,
            ), patch(
                "finance.a_share_mcp.runtime.fetch_notice_list",
                side_effect=lambda symbol, date_yyyymmdd: [announcement_row] if symbol == "重大事项" and date_yyyymmdd == "20260402" else [],
            ), patch(
                "finance.a_share_mcp.runtime.fetch_notice_detail",
                return_value={"notice_content": "销量数据更新。", "notice_title": "比亚迪:2026年3月产销快报"},
            ), patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                return_value={"success": True, "answer": "not-json", "error_text": ""},
            ):
                context_payload = client._build_professional_research_context("比亚迪", "002594")

        self.assertEqual(context_payload["research_facts"]["event_facts"], [])
        self.assertEqual(context_payload["research_facts"]["forecast_facts"], [])
        joined_risks = " ".join(context_payload["research_facts"]["risk_facts"])
        self.assertIn("结构化提取失败", joined_risks)
        self.assertIn("近30天已发现公告，但结构化提取失败", joined_risks)

    def test_collect_recent_announcement_event_facts_keeps_sorted_order_under_parallel_extraction(self) -> None:
        newer_row = {
            "stock_code": "002594",
            "company_name": "比亚迪",
            "announcement_title": "比亚迪:2026年3月产销快报",
            "announcement_type_raw": "月度经营情况",
            "announcement_date": "2026-04-03",
            "detail_url": "https://example.com/AN202604030001.html",
            "list_symbol": "重大事项",
        }
        older_row = {
            "stock_code": "002594",
            "company_name": "比亚迪",
            "announcement_title": "比亚迪:关于2025年度利润分配方案的公告",
            "announcement_type_raw": "分配预案",
            "announcement_date": "2026-04-02",
            "detail_url": "https://example.com/AN202604020001.html",
            "list_symbol": "财务报告",
        }

        def fake_fetch_notice_list(symbol: str, date_yyyymmdd: str) -> list[dict[str, object]]:
            if symbol == "重大事项" and date_yyyymmdd == "20260403":
                return [newer_row]
            if symbol == "财务报告" and date_yyyymmdd == "20260402":
                return [older_row]
            return []

        def fake_fetch_notice_detail(announcement_id: str, session: object, config: object) -> dict[str, object]:
            del session
            del config
            if announcement_id == "AN202604030001":
                time.sleep(0.05)
                return {
                    "notice_content": "2026年3月新能源汽车销量300,222辆，同比下降20.0%。",
                    "notice_title": newer_row["announcement_title"],
                    "attach_url_web": "https://example.com/detail/newer",
                }
            time.sleep(0.01)
            return {
                "notice_content": "2025年度每10股派发现金红利3.58元，现金分红总额约为人民币3,263,957千元。",
                "notice_title": older_row["announcement_title"],
                "attach_url_web": "https://example.com/detail/older",
            }

        def fake_call_finance_llm(prompt: str, **kwargs) -> dict[str, object]:
            del kwargs
            if "2026年3月产销快报" in prompt:
                time.sleep(0.01)
                return {
                    "success": True,
                    "answer": json.dumps(
                        {
                            "announcement_type": "月度经营情况",
                            "key_metrics": ["新能源汽车销量 300,222 辆，同比下降 20.0%。"],
                            "expectation_signal": "低于预期",
                            "signal_reason": "销量同比明显下滑。",
                            "key_events": ["销量承压。"],
                        },
                        ensure_ascii=False,
                    ),
                    "error_text": "",
                }
            time.sleep(0.04)
            return {
                "success": True,
                "answer": json.dumps(
                    {
                        "announcement_type": "利润分配方案",
                        "key_metrics": ["每10股派发现金红利3.58元。"],
                        "expectation_signal": "低于预期",
                        "signal_reason": "分红力度偏弱。",
                        "key_events": ["分红率偏低。"],
                    },
                    ensure_ascii=False,
                ),
                "error_text": "",
            }

        with patch(
            "finance.a_share_mcp.runtime.fetch_notice_list",
            side_effect=fake_fetch_notice_list,
        ), patch(
            "finance.a_share_mcp.runtime.fetch_notice_detail",
            side_effect=fake_fetch_notice_detail,
        ), patch(
            "finance.a_share_mcp.runtime.call_finance_llm",
            side_effect=fake_call_finance_llm,
        ):
            summary = asyncio.run(
                _collect_recent_announcement_event_facts(
                    "sz.002594",
                    "2026-04-17",
                    request_timeout_seconds=20.0,
                )
            )

        self.assertEqual(
            [item["announcement_title"] for item in summary["event_facts"]],
            [
                "比亚迪:2026年3月产销快报",
                "比亚迪:关于2025年度利润分配方案的公告",
            ],
        )

    def test_event_analyst_must_use_facts_prioritizes_four_core_announcements(self) -> None:
        context_payload = build_professional_research_context()
        context_payload["research_facts"]["event_facts"] = [
            {
                "announcement_title": "比亚迪:2026年3月产销快报",
                "announcement_date": "2026-04-02",
                "announcement_type_raw": "月度经营情况",
                "detail_url": "https://example.com/1",
                "announcement_type": "月度产销快报",
                "key_metrics": ["新能源汽车累计同比-30.01%"],
                "expectation_signal": "低于预期",
                "signal_reason": "销量同比大幅下滑。",
                "key_events": ["出口销量保持高位。"],
            },
            {
                "announcement_title": "比亚迪:关于2025年度利润分配方案的公告",
                "announcement_date": "2026-03-28",
                "announcement_type_raw": "分配预案",
                "detail_url": "https://example.com/2",
                "announcement_type": "利润分配方案",
                "key_metrics": ["现金分红总额约为人民币 3,263,957 千元"],
                "expectation_signal": "低于预期",
                "signal_reason": "分红率明显走低。",
                "key_events": ["留存利润用于扩产和研发。"],
            },
            {
                "announcement_title": "比亚迪:2025年年度报告摘要",
                "announcement_date": "2026-03-28",
                "announcement_type_raw": "年度报告摘要",
                "detail_url": "https://example.com/3",
                "announcement_type": "年度报告摘要",
                "key_metrics": ["归母净利润同比减少18.97%"],
                "expectation_signal": "低于预期",
                "signal_reason": "利润下滑明显。",
                "key_events": ["现金流显著承压。"],
            },
            {
                "announcement_title": "比亚迪:2025年年度报告",
                "announcement_date": "2026-03-28",
                "announcement_type_raw": "年度报告全文",
                "detail_url": "https://example.com/4",
                "announcement_type": "年度报告",
                "key_metrics": ["全球新能源汽车销量连续四年榜首"],
                "expectation_signal": "低于预期",
                "signal_reason": "财务结果弱于运营亮点。",
                "key_events": ["海外扩张延续。"],
            },
            {
                "announcement_title": "比亚迪:第八届董事会第二十二次会议决议公告",
                "announcement_date": "2026-03-28",
                "announcement_type_raw": "分配预案",
                "detail_url": "https://example.com/5",
                "announcement_type": "董事会决议公告",
                "key_metrics": ["担保额度不超过1500亿元"],
                "expectation_signal": "无法判断",
                "signal_reason": "程序性公告。",
                "key_events": ["审议通过若干议案。"],
            },
            {
                "announcement_title": "比亚迪:关于利用自有闲置资金进行委托理财的公告",
                "announcement_date": "2026-03-28",
                "announcement_type_raw": "委托（受托）事项",
                "detail_url": "https://example.com/6",
                "announcement_type": "委托理财公告",
                "key_metrics": ["不超过人民币600亿元"],
                "expectation_signal": "无法判断",
                "signal_reason": "程序性公告。",
                "key_events": ["提高资金使用效率。"],
            },
        ]
        context_payload["research_facts"]["forecast_facts"] = [
            "程序性公告摘要 1",
            "程序性公告摘要 2",
            "程序性公告摘要 3",
        ]

        event_package = _derive_professional_analyst_data_packages(context_payload)["预期差/事件分析师"]

        self.assertEqual(len(event_package["must_use_facts"]), 4)
        joined = "\n".join(event_package["must_use_facts"])
        self.assertIn("比亚迪:2026年3月产销快报", joined)
        self.assertIn("比亚迪:关于2025年度利润分配方案的公告", joined)
        self.assertIn("比亚迪:2025年年度报告摘要", joined)
        self.assertIn("比亚迪:2025年年度报告", joined)
        self.assertNotIn("第八届董事会第二十二次会议决议公告", joined)
        self.assertNotIn("利用自有闲置资金进行委托理财", joined)

    def test_build_professional_research_context_uses_short_window_for_latest_valuation_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            observed_latest_valuation_calls: list[dict[str, object]] = []

            long_window_kline_text = build_markdown_table(
                [
                    {
                        "date": "2023-01-03",
                        "code": "sz.002594",
                        "open": "83.07",
                        "high": "84.85",
                        "low": "80.99",
                        "close": "84.39",
                        "volume": "12137430",
                        "amount": "3108609040.59",
                        "turn": "1.04",
                        "pctChg": "1.3659",
                        "peTTM": "76.4908",
                        "pbMRQ": "7.39701",
                    },
                    {
                        "date": "2024-01-11",
                        "code": "sz.002594",
                        "open": "61.89",
                        "high": "64.66",
                        "low": "61.44",
                        "close": "64.03",
                        "volume": "15986174",
                        "amount": "3120350000.00",
                        "turn": "1.37",
                        "pctChg": "3.4106",
                        "peTTM": "19.9755",
                        "pbMRQ": "4.41147",
                    },
                ]
            )
            short_window_kline_text = build_markdown_table(
                [
                    {
                        "date": "2026-04-15",
                        "code": "sz.002594",
                        "open": "102.00",
                        "high": "103.00",
                        "low": "101.00",
                        "close": "102.50",
                        "volume": "10000000",
                        "amount": "1025000000.00",
                        "turn": "1.10",
                        "pctChg": "0.50",
                        "peTTM": "28.5000",
                        "pbMRQ": "4.1000",
                    },
                    {
                        "date": "2026-04-17",
                        "code": "sz.002594",
                        "open": "103.20",
                        "high": "104.00",
                        "low": "102.80",
                        "close": "103.78",
                        "volume": "12000000",
                        "amount": "1245360000.00",
                        "turn": "1.20",
                        "pctChg": "1.25",
                        "peTTM": "29.0071",
                        "pbMRQ": "4.1583",
                    },
                ]
            )

            @asynccontextmanager
            async def fake_open_session():
                yield object()

            async def fake_call_tools_with_session(session, tool_calls, *, timeout_seconds=None):
                del session
                tool_names = [tool_call.name for tool_call in tool_calls]
                if tool_names == ["normalize_stock_code", "get_latest_trading_date", "get_market_analysis_timeframe"]:
                    return {
                        "normalize_stock_code": {"tool_name": "normalize_stock_code", "status": MCP_STATUS_OK, "text": "sz.002594", "error_text": ""},
                        "get_latest_trading_date": {"tool_name": "get_latest_trading_date", "status": MCP_STATUS_OK, "text": "2026-04-17", "error_text": ""},
                        "get_market_analysis_timeframe": {"tool_name": "get_market_analysis_timeframe", "status": MCP_STATUS_OK, "text": "2026-04-01 至 2026-04-18", "error_text": ""},
                    }
                if tool_names == [
                    "get_historical_k_data",
                    "get_fina_indicator",
                    "get_forecast_report",
                    "get_stock_basic_info",
                    "get_stock_industry",
                ]:
                    self.assertEqual(tool_calls[0].arguments["start_date"], "2023-01-01")
                    self.assertEqual(tool_calls[0].arguments["end_date"], "2026-04-17")
                    return {
                        "get_historical_k_data": {"tool_name": "get_historical_k_data", "status": MCP_STATUS_OK, "text": long_window_kline_text, "error_text": ""},
                        "get_fina_indicator": {"tool_name": "get_fina_indicator", "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""},
                        "get_forecast_report": {"tool_name": "get_forecast_report", "status": MCP_STATUS_OK, "text": build_forecast_report_text(), "error_text": ""},
                        "get_stock_basic_info": {
                            "tool_name": "get_stock_basic_info",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload(
                                [{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业", "listingDate": "2011-06-30"}]
                            ),
                            "error_text": "",
                        },
                        "get_stock_industry": {
                            "tool_name": "get_stock_industry",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload([{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业"}]),
                            "error_text": "",
                        },
                    }
                raise AssertionError("unexpected batched tools: {}".format(tool_names))

            async def fake_call_tool_with_session(session, tool_name, arguments, *, timeout_seconds=None):
                del session
                code = str(arguments.get("code", ""))
                if tool_name == "get_profit_data":
                    year = int(arguments["year"])
                    quarter = int(arguments["quarter"])
                    if code == "sz.002594":
                        return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_profit_data_text(year=year, quarter=quarter), "error_text": ""}
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_peer_profit_data_text(code, year=str(year), quarter=quarter), "error_text": ""}
                if tool_name == "get_dupont_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_dupont_data_text(), "error_text": ""}
                if tool_name == "get_balance_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_balance_data_text(), "error_text": ""}
                if tool_name == "get_historical_k_data" and code == "sz.002594":
                    if arguments["start_date"] == "2026-04-03":
                        observed_latest_valuation_calls.append(dict(arguments))
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": short_window_kline_text, "error_text": ""}
                if tool_name == "get_historical_k_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""}
                if tool_name == "get_fina_indicator":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_peer_fina_indicator_text(code), "error_text": ""}
                raise AssertionError("unexpected tool: {}".format(tool_name))

            with patch.object(client, "_open_mcp_session", side_effect=fake_open_session), patch.object(
                client,
                "_call_tools_with_session",
                side_effect=fake_call_tools_with_session,
            ), patch.object(
                client,
                "_call_tool_with_session",
                side_effect=fake_call_tool_with_session,
            ), patch(
                "finance.a_share_mcp.runtime.fetch_notice_list",
                return_value=[],
            ):
                context_payload = client._build_professional_research_context("比亚迪", "002594")

        valuation_package = context_payload["analyst_data_packages"]["估值/同业分析师"]
        valuation = valuation_package["valuation"]
        market_profile = valuation_package["market_profile"]
        signal_snapshot = valuation_package["signal_snapshot"]
        growth_data = context_payload["analyst_data_packages"]["估值/同业分析师"]["growth_data"]
        self.assertEqual(len(observed_latest_valuation_calls), 1)
        self.assertEqual(observed_latest_valuation_calls[0]["start_date"], "2026-04-03")
        self.assertEqual(observed_latest_valuation_calls[0]["end_date"], "2026-04-17")
        self.assertEqual(market_profile["latest_trade_date"], "2026-04-17")
        self.assertAlmostEqual(market_profile["latest_close"], 103.78)
        self.assertAlmostEqual(market_profile["total_market_cap"], 124536000000.0)
        self.assertAlmostEqual(market_profile["float_market_cap"], 93402000000.0)
        self.assertEqual(signal_snapshot["latest_trade_date"], "2026-04-17")
        self.assertAlmostEqual(signal_snapshot["total_market_cap"], 124536000000.0)
        self.assertAlmostEqual(signal_snapshot["float_market_cap"], 93402000000.0)
        self.assertAlmostEqual(valuation["latest_pe_ttm"], 29.0071)
        self.assertAlmostEqual(valuation["latest_pb_mrq"], 4.1583)
        self.assertAlmostEqual(valuation["pe_ttm_3y_high"], 76.4908)
        self.assertEqual(
            growth_data["implied_market_view"],
            "PE 29x 配合净利润同比 -18.82%，市场定价隐含利润反转预期",
        )

    def test_build_professional_research_context_uses_short_window_for_trading_technical_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            observed_latest_technical_calls: list[dict[str, object]] = []

            long_window_kline_text = build_markdown_table(
                [
                    {
                        "date": "2023-01-03",
                        "code": "sz.002594",
                        "open": "83.07",
                        "high": "84.85",
                        "low": "80.99",
                        "close": "84.39",
                        "volume": "12137430",
                        "amount": "3108609040.59",
                        "turn": "1.04",
                        "pctChg": "1.3659",
                        "peTTM": "76.4908",
                        "pbMRQ": "7.39701",
                    },
                    {
                        "date": "2024-01-11",
                        "code": "sz.002594",
                        "open": "61.89",
                        "high": "64.66",
                        "low": "61.44",
                        "close": "64.03",
                        "volume": "15986174",
                        "amount": "3120350000.00",
                        "turn": "1.37",
                        "pctChg": "3.4106",
                        "peTTM": "19.9755",
                        "pbMRQ": "4.41147",
                    },
                ]
            )
            short_window_kline_text = build_markdown_table(
                [
                    {
                        "date": "2026-04-15",
                        "code": "sz.002594",
                        "open": "102.00",
                        "high": "103.00",
                        "low": "101.00",
                        "close": "102.50",
                        "volume": "10000000",
                        "amount": "1025000000.00",
                        "turn": "1.10",
                        "pctChg": "0.50",
                        "peTTM": "28.5000",
                        "pbMRQ": "4.1000",
                    },
                    {
                        "date": "2026-04-17",
                        "code": "sz.002594",
                        "open": "103.20",
                        "high": "104.00",
                        "low": "102.80",
                        "close": "103.78",
                        "volume": "12000000",
                        "amount": "1245360000.00",
                        "turn": "1.20",
                        "pctChg": "1.25",
                        "peTTM": "29.0071",
                        "pbMRQ": "4.1583",
                    },
                ]
            )
            short_technical_kline_text = build_markdown_table(
                [
                    {
                        "date": (date(2025, 12, 18) + timedelta(days=offset)).isoformat(),
                        "code": "sz.002594",
                        "close": f"{43.78 + (offset * 0.5):.2f}",
                        "volume": str(1000000 + offset),
                    }
                    for offset in range(121)
                ]
            )

            @asynccontextmanager
            async def fake_open_session():
                yield object()

            async def fake_call_tools_with_session(session, tool_calls, *, timeout_seconds=None):
                del session
                tool_names = [tool_call.name for tool_call in tool_calls]
                if tool_names == ["normalize_stock_code", "get_latest_trading_date", "get_market_analysis_timeframe"]:
                    return {
                        "normalize_stock_code": {"tool_name": "normalize_stock_code", "status": MCP_STATUS_OK, "text": "sz.002594", "error_text": ""},
                        "get_latest_trading_date": {"tool_name": "get_latest_trading_date", "status": MCP_STATUS_OK, "text": "2026-04-17", "error_text": ""},
                        "get_market_analysis_timeframe": {"tool_name": "get_market_analysis_timeframe", "status": MCP_STATUS_OK, "text": "2026-04-01 至 2026-04-18", "error_text": ""},
                    }
                if tool_names == [
                    "get_historical_k_data",
                    "get_fina_indicator",
                    "get_forecast_report",
                    "get_stock_basic_info",
                    "get_stock_industry",
                ]:
                    return {
                        "get_historical_k_data": {"tool_name": "get_historical_k_data", "status": MCP_STATUS_OK, "text": long_window_kline_text, "error_text": ""},
                        "get_fina_indicator": {"tool_name": "get_fina_indicator", "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""},
                        "get_forecast_report": {"tool_name": "get_forecast_report", "status": MCP_STATUS_OK, "text": build_forecast_report_text(), "error_text": ""},
                        "get_stock_basic_info": {
                            "tool_name": "get_stock_basic_info",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload(
                                [{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业", "listingDate": "2011-06-30"}]
                            ),
                            "error_text": "",
                        },
                        "get_stock_industry": {
                            "tool_name": "get_stock_industry",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload([{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业"}]),
                            "error_text": "",
                        },
                    }
                raise AssertionError("unexpected batched tools: {}".format(tool_names))

            async def fake_call_tool_with_session(session, tool_name, arguments, *, timeout_seconds=None):
                del session
                code = str(arguments.get("code", ""))
                if tool_name == "get_profit_data":
                    year = int(arguments["year"])
                    quarter = int(arguments["quarter"])
                    if code == "sz.002594":
                        return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_profit_data_text(year=year, quarter=quarter), "error_text": ""}
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_peer_profit_data_text(code, year=str(year), quarter=quarter), "error_text": ""}
                if tool_name == "get_dupont_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_dupont_data_text(), "error_text": ""}
                if tool_name == "get_balance_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_balance_data_text(), "error_text": ""}
                if tool_name == "get_historical_k_data" and code == "sz.002594":
                    if arguments["start_date"] == "2026-04-03":
                        return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": short_window_kline_text, "error_text": ""}
                    if arguments["start_date"] == "2025-12-18":
                        observed_latest_technical_calls.append(dict(arguments))
                        return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": short_technical_kline_text, "error_text": ""}
                if tool_name == "get_historical_k_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""}
                if tool_name == "get_fina_indicator":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_peer_fina_indicator_text(code), "error_text": ""}
                raise AssertionError("unexpected tool: {}".format(tool_name))

            with patch.object(client, "_open_mcp_session", side_effect=fake_open_session), patch.object(
                client,
                "_call_tools_with_session",
                side_effect=fake_call_tools_with_session,
            ), patch.object(
                client,
                "_call_tool_with_session",
                side_effect=fake_call_tool_with_session,
            ), patch(
                "finance.a_share_mcp.runtime.fetch_notice_list",
                return_value=[],
            ):
                context_payload = client._build_professional_research_context("比亚迪", "002594")

        trading_package = context_payload["analyst_data_packages"]["交易面分析师"]
        technical = trading_package["technical"]
        price_series = trading_package["price_series"]
        signal_snapshot = trading_package["signal_snapshot"]
        self.assertEqual(len(observed_latest_technical_calls), 1)
        self.assertEqual(observed_latest_technical_calls[0]["start_date"], "2025-12-18")
        self.assertEqual(observed_latest_technical_calls[0]["end_date"], "2026-04-17")
        self.assertAlmostEqual(technical["latest_close"], 103.78)
        self.assertAlmostEqual(technical["ma20"], 99.03)
        self.assertAlmostEqual(technical["ma60"], 89.03)
        self.assertGreater(technical["macd_dif"], 0.0)
        self.assertGreater(technical["macd_dea"], 0.0)
        self.assertGreater(technical["macd_hist"], 0.0)
        self.assertGreaterEqual(technical["rsi14"], 99.0)
        self.assertAlmostEqual(signal_snapshot["latest_close"], 103.78)
        self.assertAlmostEqual(signal_snapshot["ma20"], 99.03)
        self.assertAlmostEqual(signal_snapshot["ma60"], 89.03)
        self.assertGreater(signal_snapshot["macd_hist"], 0.0)
        self.assertGreaterEqual(signal_snapshot["rsi14"], 99.0)
        self.assertEqual(len(price_series), 20)
        self.assertEqual(price_series[0]["date"], "2026-03-29")
        self.assertAlmostEqual(price_series[0]["close"], 94.28)
        self.assertEqual(price_series[0]["volume"], 1000101)
        self.assertEqual(price_series[-1]["date"], "2026-04-17")
        self.assertAlmostEqual(price_series[-1]["close"], 103.78)
        self.assertEqual(price_series[-1]["volume"], 1000120)

    def test_build_professional_research_context_includes_direct_financial_data_in_fundamental_package(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            observed_direct_calls: list[dict[str, object]] = []

            @asynccontextmanager
            async def fake_open_session():
                yield object()

            async def fake_call_tools_with_session(session, tool_calls, *, timeout_seconds=None):
                del session
                tool_names = [tool_call.name for tool_call in tool_calls]
                if tool_names == ["normalize_stock_code", "get_latest_trading_date", "get_market_analysis_timeframe"]:
                    return {
                        "normalize_stock_code": {"tool_name": "normalize_stock_code", "status": MCP_STATUS_OK, "text": "sz.002594", "error_text": ""},
                        "get_latest_trading_date": {"tool_name": "get_latest_trading_date", "status": MCP_STATUS_OK, "text": "2026-04-13", "error_text": ""},
                        "get_market_analysis_timeframe": {"tool_name": "get_market_analysis_timeframe", "status": MCP_STATUS_OK, "text": "2026-03-01 至 2026-04-13", "error_text": ""},
                    }
                if tool_names == [
                    "get_historical_k_data",
                    "get_fina_indicator",
                    "get_forecast_report",
                    "get_stock_basic_info",
                    "get_stock_industry",
                ]:
                    self.assertEqual(timeout_seconds, 90.0)
                    return {
                        "get_historical_k_data": {"tool_name": "get_historical_k_data", "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""},
                        "get_fina_indicator": {"tool_name": "get_fina_indicator", "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""},
                        "get_forecast_report": {"tool_name": "get_forecast_report", "status": MCP_STATUS_OK, "text": build_forecast_report_text(), "error_text": ""},
                        "get_stock_basic_info": {
                            "tool_name": "get_stock_basic_info",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload(
                                [{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业", "listingDate": "2011-06-30"}]
                            ),
                            "error_text": "",
                        },
                        "get_stock_industry": {
                            "tool_name": "get_stock_industry",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload([{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业"}]),
                            "error_text": "",
                        },
                    }
                raise AssertionError("unexpected tool batch: {}".format(tool_names))

            async def fake_call_tool_with_session(session, tool_name, arguments, *, timeout_seconds):
                del session
                if tool_name in {"get_profit_data", "get_dupont_data", "get_balance_data"}:
                    observed_direct_calls.append(
                        {
                            "tool_name": tool_name,
                            "code": str(arguments.get("code", "")),
                            "year": str(arguments.get("year", "")),
                            "quarter": int(arguments.get("quarter", 0)),
                            "timeout_seconds": timeout_seconds,
                        }
                    )
                if tool_name == "get_profit_data":
                    return {
                        "tool_name": tool_name,
                        "status": MCP_STATUS_OK,
                        "text": build_profit_data_text(
                            year=int(arguments.get("year", 0)),
                            quarter=int(arguments.get("quarter", 0)),
                        ),
                        "error_text": "",
                    }
                if tool_name == "get_dupont_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_dupont_data_text(), "error_text": ""}
                if tool_name == "get_balance_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_balance_data_text(), "error_text": ""}
                if tool_name == "get_historical_k_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""}
                if tool_name == "get_fina_indicator":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""}
                raise AssertionError("unexpected tool: {}".format(tool_name))

            with patch.object(client, "_open_mcp_session", side_effect=fake_open_session), patch.object(
                client,
                "_call_tools_with_session",
                side_effect=fake_call_tools_with_session,
            ), patch.object(
                client,
                "_call_tool_with_session",
                side_effect=fake_call_tool_with_session,
            ), patch(
                "finance.a_share_mcp.runtime.fetch_notice_list",
                return_value=[],
            ):
                context_payload = client._build_professional_research_context("比亚迪", "002594")

        fundamental_package = context_payload["analyst_data_packages"]["基本面分析师"]
        company_direct_calls = [call for call in observed_direct_calls if call["code"] == "sz.002594"]
        self.assertEqual(
            [call["tool_name"] for call in company_direct_calls],
            [
                "get_profit_data",
                "get_profit_data",
                "get_profit_data",
                "get_profit_data",
                "get_profit_data",
                "get_dupont_data",
                "get_balance_data",
            ],
        )
        self.assertTrue(all(call["code"] == "sz.002594" for call in company_direct_calls))
        self.assertEqual(
            [call["year"] for call in company_direct_calls],
            ["2025", "2025", "2025", "2025", "2024", "2025", "2025"],
        )
        self.assertEqual(
            [call["quarter"] for call in company_direct_calls],
            [4, 3, 2, 1, 4, 4, 4],
        )
        self.assertTrue(all(call["timeout_seconds"] == 90.0 for call in company_direct_calls))
        self.assertEqual(
            fundamental_package["profit_data"],
            {
                "period": "2025Q4",
                "revenue": 803965000000.0,
                "np_margin": 4.1993,
                "gp_margin": 17.7445,
                "quarters": [
                    {
                        "period": "2025Q4",
                        "revenue": 803965000000.0,
                        "np_margin": 4.1993,
                        "gp_margin": 17.7445,
                    },
                    {
                        "period": "2025Q3",
                        "revenue": 520481000000.0,
                        "np_margin": 3.4611,
                        "gp_margin": 17.3982,
                    },
                    {
                        "period": "2025Q2",
                        "revenue": 301127000000.0,
                        "np_margin": 2.7334,
                        "gp_margin": 16.9551,
                    },
                    {
                        "period": "2025Q1",
                        "revenue": 170360000000.0,
                        "np_margin": 1.8112,
                        "gp_margin": 16.1224,
                    },
                ],
            },
        )
        self.assertEqual(
            fundamental_package["dupont_data"],
            {
                "period": "2025Q4",
                "asset_to_equity": 3.86324,
                "asset_turn": 0.964515,
                "np_to_gr": 4.1993,
            },
        )
        self.assertEqual(
            fundamental_package["balance_data"],
            {
                "period": "2025Q4",
                "liability_to_asset": 74.6,
                "current_ratio": 0.792969,
                "quick_ratio": 0.497484,
                "cash_ratio": 0.277419,
            },
        )
        self.assertEqual(fundamental_package["fundamental"]["quarters"][0]["net_profit"], 33760758000.0)
        self.assertAlmostEqual(fundamental_package["fundamental"]["quarters"][0]["roe_avg"], 15.118)
        self.assertEqual(fundamental_package["signal_snapshot"]["net_profit"], 33760758000.0)
        self.assertAlmostEqual(fundamental_package["signal_snapshot"]["roe_avg"], 15.118)
        self.assertNotIn("profit_data", context_payload["analyst_data_packages"]["估值/同业分析师"])
        self.assertEqual(
            context_payload["analyst_data_packages"]["估值/同业分析师"]["growth_data"],
            {
                "revenue_yoy": 0.0346,
                "net_profit_yoy": -0.1882,
                "note": "基于全年累计口径，2025Q4 vs 2024Q4",
                "implied_market_view": "PE 74x 配合净利润同比 -18.82%，市场定价隐含利润反转预期",
            },
        )
        self.assertNotIn("dupont_data", context_payload["analyst_data_packages"]["预期差/事件分析师"])
        self.assertNotIn("balance_data", context_payload["analyst_data_packages"]["交易面分析师"])

    def test_build_professional_research_context_sets_missing_direct_financial_blocks_to_null(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))

            @asynccontextmanager
            async def fake_open_session():
                yield object()

            async def fake_call_tools_with_session(session, tool_calls, *, timeout_seconds=None):
                del session
                tool_names = [tool_call.name for tool_call in tool_calls]
                if tool_names == ["normalize_stock_code", "get_latest_trading_date", "get_market_analysis_timeframe"]:
                    return {
                        "normalize_stock_code": {"tool_name": "normalize_stock_code", "status": MCP_STATUS_OK, "text": "sz.002594", "error_text": ""},
                        "get_latest_trading_date": {"tool_name": "get_latest_trading_date", "status": MCP_STATUS_OK, "text": "2026-04-13", "error_text": ""},
                        "get_market_analysis_timeframe": {"tool_name": "get_market_analysis_timeframe", "status": MCP_STATUS_OK, "text": "2026-03-01 至 2026-04-13", "error_text": ""},
                    }
                if tool_names == [
                    "get_historical_k_data",
                    "get_fina_indicator",
                    "get_forecast_report",
                    "get_stock_basic_info",
                    "get_stock_industry",
                ]:
                    return {
                        "get_historical_k_data": {"tool_name": "get_historical_k_data", "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""},
                        "get_fina_indicator": {"tool_name": "get_fina_indicator", "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""},
                        "get_forecast_report": {"tool_name": "get_forecast_report", "status": MCP_STATUS_OK, "text": build_forecast_report_text(), "error_text": ""},
                        "get_stock_basic_info": {
                            "tool_name": "get_stock_basic_info",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload(
                                [{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业", "listingDate": "2011-06-30"}]
                            ),
                            "error_text": "",
                        },
                        "get_stock_industry": {
                            "tool_name": "get_stock_industry",
                            "status": MCP_STATUS_OK,
                            "text": build_json_payload([{"code": "sz.002594", "code_name": "比亚迪", "industry": "C36汽车制造业"}]),
                            "error_text": "",
                        },
                    }
                raise AssertionError("unexpected tool batch: {}".format(tool_names))

            async def fake_call_tool_with_session(session, tool_name, arguments, *, timeout_seconds):
                del session
                del arguments
                del timeout_seconds
                if tool_name == "get_profit_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_TEMPORARY_FAILURE, "text": "", "error_text": "tool_timeout"}
                if tool_name == "get_dupont_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_dupont_data_text(), "error_text": ""}
                if tool_name == "get_balance_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_TEMPORARY_FAILURE, "text": "", "error_text": "tool_timeout"}
                if tool_name == "get_historical_k_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""}
                if tool_name == "get_fina_indicator":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_fina_indicator_text(), "error_text": ""}
                raise AssertionError("unexpected tool: {}".format(tool_name))

            with patch.object(client, "_open_mcp_session", side_effect=fake_open_session), patch.object(
                client,
                "_call_tools_with_session",
                side_effect=fake_call_tools_with_session,
            ), patch.object(
                client,
                "_call_tool_with_session",
                side_effect=fake_call_tool_with_session,
            ), patch(
                "finance.a_share_mcp.runtime.fetch_notice_list",
                return_value=[],
            ):
                context_payload = client._build_professional_research_context("比亚迪", "002594")

        fundamental_package = context_payload["analyst_data_packages"]["基本面分析师"]
        valuation_package = context_payload["analyst_data_packages"]["估值/同业分析师"]
        self.assertIsNone(fundamental_package["profit_data"])
        self.assertEqual(
            fundamental_package["dupont_data"],
            {
                "period": "2025Q4",
                "asset_to_equity": 3.86324,
                "asset_turn": 0.964515,
                "np_to_gr": 4.1993,
            },
        )
        self.assertIsNone(fundamental_package["balance_data"])
        self.assertIsNone(valuation_package["growth_data"])

    def test_expectation_analyst_output_quality_rejects_internal_priority_and_unsupported_attribution(self) -> None:
        package = _derive_professional_analyst_data_packages(build_professional_research_context())["预期差/事件分析师"]
        output = {
            "analyst_role": "预期差/事件分析师",
            "reported_analyst_role": "预期差/事件分析师",
            "headline": "比亚迪一季报低于预期",
            "thesis": "利润韧性预期锚被打破，方向差叠加幅度差形成负面信号链。",
            "body_paragraphs": [
                "比亚迪2026年一季报是本次分析窗口内唯一一份高优先级公告，揭示盈利弹性被成本费用端或产品结构变化极度压缩。",
                "收入下滑确认需求端疲软，利润降幅更深确认盈利弹性恶化，现金流降幅进一步验证利润质量承压。",
            ],
            "evidence_items": [
                "营业收入1502.25亿元，同比-11.82%。",
                "净利润40.85亿元，同比-55.38%。",
                "经营活动现金流净额27.90亿元，同比-67.48%。",
            ],
            "risk_notes": [
                "若二季度利润降幅收窄，则当前信号可能被重新解读为短期扰动。"
            ],
            "chief_analyst_memo": "单公告内部已形成收入、利润、现金流递进链。",
        }

        self.assertFalse(_professional_analyst_output_is_usable("预期差/事件分析师", output, package))

    def test_professional_analyst_packages_include_explicit_briefing_contract_fields(self) -> None:
        packages = _derive_professional_analyst_data_packages(build_professional_research_context())

        fundamental_package = packages["基本面分析师"]
        valuation_package = packages["估值/同业分析师"]
        event_package = packages["预期差/事件分析师"]
        trading_package = packages["交易面分析师"]

        for payload in [fundamental_package, valuation_package, event_package, trading_package]:
            self.assertIn("role_objective", payload)
            self.assertIn("time_window", payload)
            self.assertIn("must_use_facts", payload)
            self.assertIn("must_answer", payload)
            self.assertIn("forbidden_claims", payload)
            self.assertTrue(payload["role_objective"])
            self.assertTrue(payload["time_window"])
            self.assertTrue(payload["must_use_facts"])
            self.assertTrue(payload["must_answer"])
            self.assertTrue(payload["forbidden_claims"])

        self.assertIn("comparison_table", valuation_package)
        self.assertGreaterEqual(len(valuation_package["comparison_table"]), 2)
        self.assertIn("derived_valuation", valuation_package)
        self.assertAlmostEqual(valuation_package["derived_valuation"]["peer_pe_median"], 19.2)
        self.assertAlmostEqual(valuation_package["derived_valuation"]["pe_premium_pct"], 58.85)
        self.assertIn("profit_reference", valuation_package)
        self.assertAlmostEqual(valuation_package["profit_reference"]["latest_net_profit_yi"], 21.0)
        self.assertIn("signal_snapshot", trading_package)
        self.assertTrue(trading_package["signal_snapshot"])
        self.assertIn("signal_snapshot", event_package)
        self.assertTrue(event_package["signal_snapshot"])
        self.assertIn("signal_snapshot", fundamental_package)
        self.assertTrue(fundamental_package["signal_snapshot"])
        self.assertIn("profit_data", fundamental_package)
        self.assertEqual(fundamental_package["profit_data"]["period"], "2025Q4")
        self.assertIn("dupont_data", fundamental_package)
        self.assertEqual(fundamental_package["dupont_data"]["period"], "2025Q4")
        self.assertIn("balance_data", fundamental_package)
        self.assertEqual(fundamental_package["balance_data"]["period"], "2025Q4")
        self.assertEqual(
            fundamental_package["must_answer"],
            [
                "本期最核心的基本面主线是什么？请用一句经营画像概括。",
                "哪一个指标最能支撑该主线？它对应的业务含义是什么？",
                "ROE 主要由利润率、资产周转还是杠杆驱动？杜邦结果如何验证这一点？",
                "现金流质量与利润率趋势如何共同解释盈利质量？",
                "杠杆和流动性是支撑项、风险项还是需要观察的条件项？",
            ],
        )
        self.assertIn("growth_data", valuation_package)
        self.assertEqual(
            valuation_package["growth_data"],
            {
                "revenue_yoy": 0.0346,
                "net_profit_yoy": -0.1882,
                "note": "基于全年累计口径，2025Q4 vs 2024Q4",
                "implied_market_view": "PE 30x 配合净利润同比 -18.82%，市场定价隐含利润反转预期",
            },
        )
        self.assertEqual(
            valuation_package["valuation"],
            {
                "latest_pe_ttm": 30.5,
                "latest_pb_mrq": 2.4,
                "pe_ttm_1y_position": 0.74,
                "pe_ttm_3y_position": 0.68,
                "pb_mrq_1y_position": 0.71,
                "pb_mrq_3y_position": 0.64,
                "pe_ttm_3y_high": 35.8,
                "pe_ttm_3y_low": 14.2,
                "pe_ttm_3y_median": 24.6,
            },
        )
        self.assertNotIn("profit_data", valuation_package)
        self.assertNotIn("dupont_data", event_package)
        self.assertNotIn("balance_data", trading_package)
