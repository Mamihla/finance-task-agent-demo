from __future__ import annotations

from tests.a_share_mcp_test_helpers import *  # noqa: F403,F401


class AShareMCPRuntimeTests(unittest.TestCase):
    def test_professional_research_uses_injected_llm_and_chief_dependencies(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            llm_prompts: list[str] = []

            def fake_call_finance_llm(prompt: str, **_kwargs: object) -> dict[str, object]:
                llm_prompts.append(prompt)
                if "基本面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("基本面分析师"), "error_text": ""}
                if "估值/同业分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("估值/同业分析师"), "error_text": ""}
                if "预期差/事件分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("预期差/事件分析师"), "error_text": ""}
                if "交易面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("交易面分析师"), "error_text": ""}
                raise AssertionError("unexpected prompt: {}".format(prompt))

            chief_payload = json.loads(build_chief_writer_answer())
            chief_step3_output = build_step3_output_from_chief_sections(list(chief_payload.get("sections") or []))
            dependencies = AShareMCPDependencies(
                llm_client=fake_call_finance_llm,
                chief_chain_runner=lambda *_args, **_kwargs: {
                    "step1_output": build_mock_step1_output(),
                    "step2_output": build_mock_step2_output(),
                    "step3_output": chief_step3_output,
                },
                notice_list_fetcher=lambda *_args, **_kwargs: [],
                notice_detail_fetcher=lambda *_args, **_kwargs: {},
                env_loader=lambda *_args, **_kwargs: None,
            )
            client = AShareMCPClient(
                config=build_config_for_tempdir(tempdir),
                dependencies=dependencies,
            )

            with patch.object(
                client,
                "_build_professional_research_context",
                return_value=build_professional_research_context(),
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

            self.assertEqual(report["chief_report"]["writer_mode"], "llm")
            self.assertGreaterEqual(len(llm_prompts), 4)

    def test_runtime_status_reports_not_configured_when_sidecar_is_missing(self) -> None:
        client = AShareMCPClient(
            config=AShareMCPConfig(
                enabled=True,
                server_root=Path("C:/missing/a-share-mcp"),
                server_python=Path("C:/missing/a-share-mcp/.venv/Scripts/python.exe"),
                timeout_seconds=20.0,
                detail_timeout_seconds=45.0,
            )
        )

        status = client.get_runtime_status()

        self.assertEqual(status["status"], MCP_STATUS_NOT_CONFIGURED)

    def test_open_mcp_session_returns_async_context_manager(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))

            session_manager = client._open_mcp_session()

        self.assertTrue(hasattr(session_manager, "__aenter__"))
        self.assertTrue(hasattr(session_manager, "__aexit__"))

    def test_call_tools_retries_once_after_broken_pipe(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            tool_calls = [MCPToolCall(name="normalize_stock_code", arguments={"code": "002594"})]
            with patch.object(
                AShareMCPClient,
                "_call_tools_async",
                new=AsyncMock(
                    side_effect=[
                        RuntimeError("broken pipe"),
                        {
                            "normalize_stock_code": {
                                "tool_name": "normalize_stock_code",
                                "status": MCP_STATUS_OK,
                                "text": "sz.002594",
                                "error_text": "",
                            }
                        },
                    ]
                ),
            ) as async_mock:
                result = client.call_tools(tool_calls)

        self.assertEqual(result["status"], MCP_STATUS_OK)
        self.assertEqual(result["retry_count"], 1)
        self.assertEqual(async_mock.await_count, 2)

    def test_call_tools_retries_after_transport_cleanup_race_exception_group(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            tool_calls = [MCPToolCall(name="normalize_stock_code", arguments={"code": "002594"})]
            with patch.object(
                AShareMCPClient,
                "_call_tools_async",
                new=AsyncMock(
                    side_effect=[
                        ExceptionGroup("unhandled errors in a TaskGroup", [anyio.BrokenResourceError()]),
                        {
                            "normalize_stock_code": {
                                "tool_name": "normalize_stock_code",
                                "status": MCP_STATUS_OK,
                                "text": "sz.002594",
                                "error_text": "",
                            }
                        },
                    ]
                ),
            ) as async_mock:
                result = client.call_tools(tool_calls)

        self.assertEqual(result["status"], MCP_STATUS_OK)
        self.assertEqual(result["retry_count"], 1)
        self.assertEqual(async_mock.await_count, 2)

    def test_call_tools_returns_temporary_failure_after_retry_exhausted(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            tool_calls = [MCPToolCall(name="normalize_stock_code", arguments={"code": "002594"})]
            with patch.object(
                AShareMCPClient,
                "_call_tools_async",
                new=AsyncMock(side_effect=[RuntimeError("broken pipe"), RuntimeError("broken pipe")]),
            ) as async_mock:
                result = client.call_tools(tool_calls)

        self.assertEqual(result["status"], MCP_STATUS_TEMPORARY_FAILURE)
        self.assertEqual(result["retry_count"], 1)
        self.assertEqual(async_mock.await_count, 2)

    def test_collect_recent_announcement_event_facts_fetches_notice_lists_concurrently(self) -> None:
        active_calls = 0
        max_active_calls = 0
        active_lock = threading.Lock()
        announcement_row = {
            "stock_code": "002594",
            "company_name": "比亚迪",
            "announcement_title": "比亚迪:2026年3月产销快报",
            "announcement_type_raw": "月度经营情况",
            "announcement_date": "2026-04-02",
            "detail_url": "https://example.com/AN202604020001.html",
            "list_symbol": "重大事项",
        }

        def fake_fetch_notice_list(symbol: str, date_yyyymmdd: str) -> list[dict[str, object]]:
            nonlocal active_calls, max_active_calls
            with active_lock:
                active_calls += 1
                max_active_calls = max(max_active_calls, active_calls)
            try:
                time.sleep(0.02)
                if symbol == "重大事项" and date_yyyymmdd == "20260402":
                    return [announcement_row]
                return []
            finally:
                with active_lock:
                    active_calls -= 1

        with patch(
            "finance.a_share_mcp.runtime.fetch_notice_list",
            side_effect=fake_fetch_notice_list,
        ), patch(
            "finance.a_share_mcp.runtime.fetch_notice_detail",
            return_value={
                "notice_content": "2026年3月新能源汽车销量300,222辆，同比下降20.0%。",
                "notice_title": "比亚迪:2026年3月产销快报",
                "attach_url_web": "https://example.com/detail",
            },
        ), patch(
            "finance.a_share_mcp.runtime.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(
                    {
                        "announcement_type": "月度经营情况",
                        "key_metrics": ["新能源汽车销量 300,222 辆，同比下降 20.0%。"],
                        "expectation_signal": "符合预期",
                        "signal_reason": "销量延续既有下行节奏。",
                        "key_events": ["出口销量保持高位。"],
                    },
                    ensure_ascii=False,
                ),
                "error_text": "",
            },
        ):
            summary = asyncio.run(
                _collect_recent_announcement_event_facts(
                    "sz.002594",
                    "2026-04-17",
                    request_timeout_seconds=20.0,
                )
            )

        self.assertEqual(len(summary["event_facts"]), 1)
        self.assertGreaterEqual(max_active_calls, 2)

    def test_build_professional_research_context_limits_byd_controlled_peers_and_uses_extended_peer_timeouts(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            observed_peer_kline_calls: list[dict[str, object]] = []
            observed_peer_fina_calls: list[dict[str, object]] = []
            observed_peer_profit_calls: list[dict[str, object]] = []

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
                    self.assertEqual(tool_calls[0].arguments["start_date"], "2023-01-01")
                    self.assertEqual(tool_calls[0].arguments["end_date"], "2026-04-13")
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
                if tool_name == "get_profit_data":
                    if str(arguments.get("code", "")) != "sz.002594":
                        observed_peer_profit_calls.append(
                            {
                                "code": str(arguments.get("code", "")),
                                "year": str(arguments.get("year", "")),
                                "quarter": str(arguments.get("quarter", "")),
                                "timeout_seconds": timeout_seconds,
                            }
                        )
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_profit_data_text(), "error_text": ""}
                if tool_name == "get_dupont_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_dupont_data_text(), "error_text": ""}
                if tool_name == "get_balance_data":
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_balance_data_text(), "error_text": ""}
                if tool_name == "get_historical_k_data":
                    if str(arguments.get("code", "")) == "sz.002594":
                        self.assertIn(arguments["start_date"], {"2026-03-30", "2025-12-14"})
                        self.assertEqual(arguments["end_date"], "2026-04-13")
                        return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""}
                    observed_peer_kline_calls.append(
                        {
                            "code": str(arguments.get("code", "")),
                            "start_date": str(arguments.get("start_date", "")),
                            "end_date": str(arguments.get("end_date", "")),
                            "timeout_seconds": timeout_seconds,
                        }
                    )
                    return {"tool_name": tool_name, "status": MCP_STATUS_OK, "text": build_historical_k_data_text(), "error_text": ""}
                if tool_name == "get_fina_indicator":
                    observed_peer_fina_calls.append(
                        {
                            "code": str(arguments.get("code", "")),
                            "start_date": str(arguments.get("start_date", "")),
                            "end_date": str(arguments.get("end_date", "")),
                            "timeout_seconds": timeout_seconds,
                        }
                    )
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
        self.assertEqual(len(comparable_companies), 5)
        self.assertEqual(len(observed_peer_kline_calls), 5)
        self.assertEqual(len(observed_peer_fina_calls), 5)
        self.assertEqual(len(observed_peer_profit_calls), 5)
        self.assertEqual(
            [call["code"] for call in observed_peer_kline_calls],
            [call["code"] for call in observed_peer_fina_calls],
        )
        self.assertEqual(
            [call["code"] for call in observed_peer_kline_calls],
            [call["code"] for call in observed_peer_profit_calls],
        )
        self.assertTrue(
            set(call["code"] for call in observed_peer_kline_calls).issubset(
                {"sh.601633", "sz.000625", "sh.601127", "sh.601238", "sh.600104"}
            )
        )
        for call in observed_peer_kline_calls:
            self.assertEqual(call["timeout_seconds"], 90.0)
            self.assertEqual(call["start_date"], "2025-11-04")
            self.assertEqual(call["end_date"], "2026-04-13")
        for call in observed_peer_fina_calls:
            self.assertEqual(call["timeout_seconds"], 90.0)
            self.assertEqual(call["start_date"], "2025-11-04")
            self.assertEqual(call["end_date"], "2026-04-13")
        for call in observed_peer_profit_calls:
            self.assertEqual(call["timeout_seconds"], 90.0)
            self.assertEqual(call["year"], "2025")
            self.assertEqual(call["quarter"], "4")

    def test_build_professional_research_report_uses_extended_llm_timeout_for_analysts_and_chief(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            observed_timeouts: list[float | None] = []

            def fake_call_finance_llm(prompt: str, **kwargs) -> dict[str, object]:
                observed_timeouts.append(kwargs.get("timeout_seconds"))
                if "基本面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("基本面分析师"), "error_text": ""}
                if "估值/同业分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("估值/同业分析师"), "error_text": ""}
                if "预期差/事件分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("预期差/事件分析师"), "error_text": ""}
                if "交易面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("交易面分析师"), "error_text": ""}
                raise AssertionError("unexpected prompt: {}".format(prompt))

            with patch.object(client, "_build_professional_research_context", return_value=context_payload), patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                side_effect=fake_call_finance_llm,
            ), patch(
                "finance.a_share_mcp.runtime.run_chief_report_chain",
                return_value={
                    "step1_output": build_mock_step1_output(),
                    "step2_output": build_mock_step2_output(),
                    "step3_output": build_mock_step3_output(),
                },
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        self.assertEqual(report["status"], MCP_STATUS_OK)
        self.assertEqual(len(observed_timeouts), 4)
        self.assertTrue(all(timeout == 90.0 for timeout in observed_timeouts))

    def test_build_professional_research_context_retries_request_scoped_collection_once(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            attempts = {"count": 0}
            expected_context = build_professional_research_context()

            async def fake_collect(company_name: str, stock_code: str) -> dict[str, object]:
                self.assertEqual(company_name, "比亚迪")
                self.assertEqual(stock_code, "002594")
                attempts["count"] += 1
                if attempts["count"] == 1:
                    raise ExceptionGroup("cleanup", [anyio.BrokenResourceError()])
                return expected_context

            with patch.object(client, "_collect_professional_research_context_async", side_effect=fake_collect):
                context_payload = client._build_professional_research_context("比亚迪", "002594")

        self.assertEqual(attempts["count"], 2)
        self.assertEqual(context_payload["status"], MCP_STATUS_OK)
        self.assertEqual(context_payload["company_name"], "比亚迪")
