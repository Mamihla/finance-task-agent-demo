from __future__ import annotations

from tests.a_share_mcp_test_helpers import *  # noqa: F403,F401


class AShareMCPWorkflowTests(unittest.TestCase):
    def test_build_single_company_research_returns_five_sell_side_sections_when_writer_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            with patch.object(
                client,
                "build_market_state_overlay",
                return_value={
                    "status": MCP_STATUS_OK,
                    "mcp_enhanced": True,
                    "company_name": "比亚迪",
                    "stock_code": "sz.002594",
                    "enhancement_source": "a-share-mcp / Baostock",
                    "latest_trading_date": "2026-04-13",
                    "analysis_timeframe": "2026-03-01 至 2026-04-13",
                    "mcp_analysis_summary": "经营与业绩信号仍偏积极。",
                    "mcp_runtime_status": MCP_STATUS_PARTIAL,
                    "mcp_missing_tools": ["get_stock_analysis"],
                    "financial_excerpt": "最新披露期 ROE 维持较高水平。",
                    "forecast_excerpt": "业绩预告显示利润同比保持高增长。",
                    "missing_data": ["市场交易维度信息有限。"],
                    "sections": [
                        {"title": "核心结论", "body": "公司经营信号仍偏积极。", "tool_name": "mcp_writer", "status": "ok"},
                        {"title": "市场表现与交易特征", "body": "当前市场交易维度信息有限。", "tool_name": "mcp_writer", "status": "ok"},
                        {"title": "财务质量与盈利能力", "body": "ROE 维持较高水平。", "tool_name": "mcp_writer", "status": "ok"},
                        {"title": "业绩预告与经营信号", "body": "利润同比保持高增长。", "tool_name": "mcp_writer", "status": "ok"},
                        {"title": "风险提示与信息边界", "body": "当前仍需跟踪后续披露。", "tool_name": "mcp_writer", "status": "ok"},
                    ],
                    "research_facts": {},
                    "error_text": "",
                },
            ):
                result = client.build_single_company_research("比亚迪", "002594")

        self.assertEqual(result["status"], MCP_STATUS_PARTIAL)
        self.assertEqual(result["mcp_runtime_status"], MCP_STATUS_PARTIAL)
        self.assertEqual(result["mcp_missing_tools"], ["get_stock_analysis"])
        self.assertEqual(
            [section["title"] for section in result["sections"]],
            [
                "核心结论",
                "市场表现与交易特征",
                "财务质量与盈利能力",
                "业绩预告与经营信号",
                "风险提示与信息边界",
            ],
        )

    def test_build_professional_research_report_runs_parallel_analysts_with_single_retry(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            call_counts: dict[str, int] = {}
            lock = threading.Lock()

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
                self.assertIsInstance(prompt, str)
                if "基本面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("基本面分析师"), "error_text": ""}
                if "估值/同业分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("估值/同业分析师"), "error_text": ""}
                if "预期差/事件分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("预期差/事件分析师"), "error_text": ""}
                if "交易面分析师" in prompt:
                    with lock:
                        call_counts["交易面分析师"] = call_counts.get("交易面分析师", 0) + 1
                    return {
                        "success": True,
                        "answer": build_analyst_writer_answer(
                            "交易面分析师",
                            body_paragraphs=["只有一段，故意触发 fallback。"],
                            evidence_items=["证据 1", "证据 2"],
                            risk_notes=["风险提示不带条件句。"],
                            chief_analyst_memo="交易面分析师。",
                        ),
                        "error_text": "",
                    }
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

        self.assertEqual(report["status"], MCP_STATUS_PARTIAL)
        self.assertEqual(report["analysis_type"], "professional_research")
        self.assertEqual(report["company_name"], "比亚迪")
        self.assertEqual(len(report["analyst_outputs"]), 4)
        self.assertEqual(report["degraded_analyst_roles"], ["交易面分析师"])
        self.assertEqual(report["chief_report"]["writer_mode"], "llm")
        latency_breakdown = report["professional_research_debug"]["latency_breakdown"]
        self.assertIn("data_collection", latency_breakdown)
        self.assertIn("target_seconds", latency_breakdown["data_collection"])
        self.assertIn("event_seconds", latency_breakdown["data_collection"])
        self.assertIn("peers_seconds", latency_breakdown["data_collection"])
        self.assertEqual(
            sorted(latency_breakdown["analysts"].keys()),
            ["expectation_seconds", "fundamental_seconds", "trading_seconds", "valuation_seconds"],
        )
        for seconds_value in latency_breakdown["analysts"].values():
            self.assertGreaterEqual(seconds_value, 0.0)
        self.assertIn("step1_seconds", latency_breakdown["chief"])
        self.assertIn("step2_seconds", latency_breakdown["chief"])
        self.assertIn("step2_repair_seconds", latency_breakdown["chief"])
        self.assertIn("step3_seconds", latency_breakdown["chief"])
        self.assertIn("step3_repair_seconds", latency_breakdown["chief"])
        self.assertIn("render_seconds", latency_breakdown)
        for analyst_output in report["analyst_outputs"]:
            self.assertIn("analyst_role", analyst_output)
            self.assertIn("headline", analyst_output)
            self.assertIn("thesis", analyst_output)
            self.assertIn("body_paragraphs", analyst_output)
            self.assertIn("evidence_items", analyst_output)
            self.assertIn("risk_notes", analyst_output)
            self.assertIn("chief_analyst_memo", analyst_output)
            self.assertIn(analyst_output["writer_mode"], {"llm", "fallback"})
            self.assertGreaterEqual(len(analyst_output["body_paragraphs"]), 2)
            self.assertLessEqual(len(analyst_output["body_paragraphs"]), 3)
            self.assertGreaterEqual(len(analyst_output["evidence_items"]), 2)
            self.assertLessEqual(len(analyst_output["evidence_items"]), 6)
            self.assertGreaterEqual(len(analyst_output["risk_notes"]), 1)
            self.assertLessEqual(len(analyst_output["risk_notes"]), 2)
        outputs_by_role = {item["analyst_role"]: item for item in report["analyst_outputs"]}
        self.assertEqual(outputs_by_role["交易面分析师"]["writer_mode"], "fallback")
        self.assertEqual(
            [section["title"] for section in report["chief_report"]["sections"]],
            [
                "核心结论",
                "预期差",
                "盈利分析",
                "估值定位",
                "交易结构",
                "风险与验证点",
            ],
        )
        self.assertEqual(len(report["analyst_data_packages"]), 4)
        self.assertEqual(len(report["comparable_companies"]), 3)
        self.assertGreaterEqual(len(report["comparable_companies"]), 2)
        self.assertLessEqual(len(report["comparable_companies"]), 4)
        fundamental_package = report["analyst_data_packages"]["基本面分析师"]
        valuation_package = report["analyst_data_packages"]["估值/同业分析师"]
        event_package = report["analyst_data_packages"]["预期差/事件分析师"]
        trading_package = report["analyst_data_packages"]["交易面分析师"]
        self.assertTrue(fundamental_package["financial_facts"])
        self.assertTrue(fundamental_package["fundamental"])
        self.assertTrue(fundamental_package["fundamental"]["quarters"])
        self.assertTrue(event_package["forecast_facts"] or event_package["event_risks"])
        self.assertTrue(trading_package["technical"] or trading_package["market"])
        self.assertTrue(
            trading_package["market_facts"]
            or trading_package["technical"]
            or trading_package["market"]
        )
        self.assertEqual(len(valuation_package["comparable_companies"]), 3)
        self.assertGreaterEqual(len(valuation_package["comparable_companies"]), 2)
        self.assertLessEqual(len(valuation_package["comparable_companies"]), 4)
        self.assertEqual(valuation_package["comparable_depth_status"], "ok")
        self.assertEqual(valuation_package["comparable_depth_gap"], "")
        self.assertTrue(valuation_package["valuation"])
        self.assertTrue(valuation_package["market_profile"])
        first_peer = valuation_package["comparable_companies"][0]
        self.assertIn("code", first_peer)
        self.assertIn("name", first_peer)
        self.assertIn("industry", first_peer)
        self.assertIn("pe_ttm", first_peer)
        self.assertIn("pb_mrq", first_peer)
        self.assertIn("roe_avg", first_peer)
        self.assertIn("change_20d", first_peer)
        render_payload = report["render_payload"]
        self.assertEqual(
            [card["analyst_role"] for card in render_payload["analyst_cards"]],
            ["基本面分析师", "估值/同业分析师", "预期差/事件分析师", "交易面分析师"],
        )
        self.assertTrue(all("status" not in card for card in render_payload["analyst_cards"]))
        self.assertTrue(all("quality_gap" not in card for card in render_payload["analyst_cards"]))
        self.assertEqual(render_payload["chief_report_block"]["type"], "chief_report")
        self.assertEqual(render_payload["chief_report_card"]["title"], "比亚迪研报总览")
        self.assertIn("analyst_cards", render_payload)
        self.assertIn("chief_report_card", render_payload)
        self.assertIn("chief_report_block", render_payload)
        self.assertIn("cards", render_payload)
        self.assertIn("display_blocks", render_payload)
        golden_case_result = _evaluate_professional_research_golden_case(report)
        self.assertFalse(golden_case_result["passed"])
        self.assertTrue(golden_case_result["reasons"])

    def test_build_professional_research_report_accepts_chief_draft_without_quality_gate_on_success_path(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            chief_attempts = {"count": 0}
            process_style_step3_output = build_step3_output_from_chief_sections(
                list(json.loads(build_process_style_chief_writer_answer()).get("sections") or [])
            )

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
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
                side_effect=lambda *_args, **_kwargs: chief_attempts.__setitem__("count", chief_attempts["count"] + 1)
                or {
                    "step1_output": build_mock_step1_output(),
                    "step2_output": build_mock_step2_output(),
                    "step3_output": process_style_step3_output,
                },
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        self.assertEqual(chief_attempts["count"], 1)
        self.assertEqual(report["status"], MCP_STATUS_OK)
        self.assertEqual(report["chief_report"]["writer_mode"], "llm")
        self.assertEqual(report["chief_report"]["generation_mode"], "prompt_chaining")
        self.assertTrue(report["professional_research_debug"]["chief_validation"]["passed"])
        self.assertTrue(report["chief_report"]["summary"])
        valuation_section = next(section for section in report["chief_report"]["sections"] if section["title"] == "估值定位")
        event_section = next(section for section in report["chief_report"]["sections"] if section["title"] == "预期差")
        trading_section = next(section for section in report["chief_report"]["sections"] if section["title"] == "交易结构")
        self.assertTrue(valuation_section["body"])
        self.assertTrue(event_section["body"])
        self.assertTrue(trading_section["body"])

    def test_build_professional_research_report_marks_partial_when_chief_fallback_is_exhausted(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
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
                    "step1_output": {},
                    "step2_output": {},
                    "step3_output": {"sections": {}, "analyst_headlines": {}},
                },
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        self.assertEqual(report["status"], MCP_STATUS_PARTIAL)
        self.assertEqual(report["chief_report"]["writer_mode"], "fallback")
        self.assertEqual(
            [section["title"] for section in report["chief_report"]["sections"]],
            ["核心结论", "预期差", "盈利分析", "估值定位", "交易结构", "风险与验证点"],
        )
        trading_section = next(section for section in report["chief_report"]["sections"] if section["title"] == "交易结构")
        self.assertNotIn("验证基本面逻辑", trading_section["body"])
        self.assertNotIn("验证主线", trading_section["body"])
        self.assertIn("支持、削弱或暂未确认", trading_section["body"])
        self.assertEqual(report["degraded_analyst_roles"], [])
        self.assertEqual(report["professional_research_debug"]["chief_raw_llm_text"], "")

    def test_build_professional_research_report_allows_insufficient_peer_depth_claim_for_chief(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            context_payload["comparable_companies"] = [context_payload["comparable_companies"][0]]
            chief_attempts = {"count": 0}

            chief_payload = json.loads(build_chief_writer_answer())
            for section in chief_payload["sections"]:
                if section["title"] == "估值定位":
                    section["body"] = (
                        "当前可比样本不足 2 家，正式比较只能以宁德时代作为有限对照。"
                        "相较宁德时代 24.6 倍 PE，比亚迪 30.5 倍 PE 对应的是龙头溢价而非横向可比样本充分下的绝对低估，因此本章结论应降级为方向性定位。"
                    )
                    break
            chief_step3_output = build_step3_output_from_chief_sections(list(chief_payload.get("sections") or []))

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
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
                side_effect=lambda *_args, **_kwargs: chief_attempts.__setitem__("count", chief_attempts["count"] + 1)
                or {
                    "step1_output": build_mock_step1_output(),
                    "step2_output": build_mock_step2_output(),
                    "step3_output": chief_step3_output,
                },
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        self.assertEqual(chief_attempts["count"], 1)
        valuation_section = next(section for section in report["chief_report"]["sections"] if section["title"] == "估值定位")
        self.assertIn("可比样本不足 2 家", valuation_section["body"])

    def test_build_professional_research_report_marks_comparable_depth_gap_when_less_than_two_peers(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            context_payload["comparable_companies"] = [
                {
                    "code": "sz.300750",
                    "name": "宁德时代",
                    "industry": "新能源整车",
                    "pe_ttm": 24.6,
                    "pb_mrq": 4.3,
                    "roe_avg": 18.4,
                    "change_20d": 8.1,
                }
            ]

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
                if "首席分析师" in prompt:
                    return {"success": True, "answer": build_chief_writer_answer(), "error_text": ""}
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
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        valuation_package = report["analyst_data_packages"]["估值/同业分析师"]
        self.assertEqual(valuation_package["comparable_depth_status"], "insufficient")
        self.assertIn("不足 2 家", valuation_package["comparable_depth_gap"])
        self.assertEqual(len(valuation_package["comparable_companies"]), 1)
        self.assertLess(len(valuation_package["comparable_companies"]), 2)

    def test_build_professional_research_report_passes_golden_case_when_byd_peers_are_backfilled(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            context_payload["analyst_data_packages"] = _derive_professional_analyst_data_packages(context_payload)
            chief_payload = json.loads(build_chief_writer_answer())
            chief_step3_output = build_step3_output_from_chief_sections(list(chief_payload.get("sections") or []))

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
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
                    "step3_output": chief_step3_output,
                },
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        valuation_package = report["analyst_data_packages"]["估值/同业分析师"]
        golden_case_result = _evaluate_professional_research_golden_case(report)
        self.assertEqual(report["chief_report"]["writer_mode"], "llm")
        self.assertEqual(valuation_package["comparable_depth_status"], "ok")
        self.assertGreaterEqual(len(valuation_package["comparable_companies"]), 2)
        self.assertLessEqual(len(valuation_package["comparable_companies"]), 4)
        self.assertTrue(golden_case_result["passed"])
        self.assertEqual(golden_case_result["comparable_depth_status"], "ok")

    def test_build_professional_research_report_rewrites_when_model_returns_wrong_analyst_role(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            fundamental_attempts = {"count": 0}

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
                if "首席分析师" in prompt:
                    return {"success": True, "answer": build_chief_writer_answer(), "error_text": ""}
                if "基本面分析师" in prompt:
                    fundamental_attempts["count"] += 1
                    return {
                        "success": True,
                        "answer": build_analyst_writer_answer("交易面分析师"),
                        "error_text": "",
                    }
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
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        fundamental_output = next(item for item in report["analyst_outputs"] if item["analyst_role"] == "基本面分析师")
        self.assertEqual(fundamental_attempts["count"], 1)
        self.assertEqual(fundamental_output["writer_mode"], "fallback")

    def test_build_professional_research_report_rewrites_false_peer_gap_claims_when_comparable_companies_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            valuation_attempts = {"count": 0}
            chief_attempts = {"count": 0}
            chief_step3_output = build_mock_step3_output()

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
                if "估值/同业分析师" in prompt:
                    valuation_attempts["count"] += 1
                    if valuation_attempts["count"] == 1:
                        return {
                            "success": True,
                            "answer": build_analyst_writer_answer(
                                "估值/同业分析师",
                                thesis="当前可比样本不足，同业比较无法进行。",
                                body_paragraphs=[
                                    "当前可比样本不足，因此估值与同业比较暂时无法展开。",
                                    "在缺少同行样本的情况下，本章只能停留在方向性判断。",
                                ],
                                evidence_items=[
                                    "证据 1：当前可比样本不足。",
                                    "证据 2：同业比较无法进行。",
                                    "证据 3：缺少估值对照。",
                                ],
                                risk_notes=["若后续可比样本补齐，则估值判断可能明显修正。"],
                                chief_analyst_memo="当前同业样本不足，首席需谨慎处理估值结论。",
                            ),
                            "error_text": "",
                        }
                    return {"success": True, "answer": build_analyst_writer_answer("估值/同业分析师"), "error_text": ""}
                if "基本面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("基本面分析师"), "error_text": ""}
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
                side_effect=lambda *_args, **_kwargs: chief_attempts.__setitem__("count", chief_attempts["count"] + 1)
                or {
                    "step1_output": build_mock_step1_output(),
                    "step2_output": build_mock_step2_output(),
                    "step3_output": chief_step3_output,
                },
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        valuation_output = next(item for item in report["analyst_outputs"] if item["analyst_role"] == "估值/同业分析师")
        valuation_section = next(section for section in report["chief_report"]["sections"] if section["title"] == "估值定位")
        self.assertEqual(valuation_attempts["count"], 1)
        self.assertEqual(chief_attempts["count"], 1)
        self.assertEqual(valuation_output["writer_mode"], "fallback")
        self.assertNotIn("可比样本不足", valuation_output["thesis"])
        self.assertNotIn("无法进行", valuation_output["thesis"])
        self.assertEqual(report["chief_report"]["writer_mode"], "llm")
        self.assertEqual(report["chief_report"]["generation_mode"], "prompt_chaining")
        self.assertTrue(report["chief_report"]["summary"])
        self.assertTrue(valuation_section["body"])

    def test_build_professional_research_report_rewrites_false_trading_gap_claims_when_market_data_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            trading_attempts = {"count": 0}
            chief_attempts = {"count": 0}
            chief_step3_output = build_mock_step3_output()

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
                if "交易面分析师" in prompt:
                    trading_attempts["count"] += 1
                    if trading_attempts["count"] == 1:
                        return {
                            "success": True,
                            "answer": build_analyst_writer_answer(
                                "交易面分析师",
                                thesis="市场表现暂时无法评估，交易结构无法有效进行。",
                                body_paragraphs=[
                                    "当前市场表现暂时无法评估，因此交易结构也无法有效进行。",
                                    "在缺少交易与技术数据的情况下，本章只能保留空白判断。",
                                ],
                                evidence_items=[
                                    "证据 1：市场表现无法评估。",
                                    "证据 2：交易结构无法有效进行。",
                                    "证据 3：技术指标暂时缺失。",
                                ],
                                risk_notes=["若后续交易数据恢复完整，则交易判断可能明显修正。"],
                                chief_analyst_memo="当前交易面样本不足，首席需谨慎处理交易结论。",
                            ),
                            "error_text": "",
                        }
                    return {"success": True, "answer": build_analyst_writer_answer("交易面分析师"), "error_text": ""}
                if "基本面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("基本面分析师"), "error_text": ""}
                if "估值/同业分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("估值/同业分析师"), "error_text": ""}
                if "预期差/事件分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("预期差/事件分析师"), "error_text": ""}
                raise AssertionError("unexpected prompt: {}".format(prompt))

            with patch.object(client, "_build_professional_research_context", return_value=context_payload), patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                side_effect=fake_call_finance_llm,
            ), patch(
                "finance.a_share_mcp.runtime.run_chief_report_chain",
                side_effect=lambda *_args, **_kwargs: chief_attempts.__setitem__("count", chief_attempts["count"] + 1)
                or {
                    "step1_output": build_mock_step1_output(),
                    "step2_output": build_mock_step2_output(),
                    "step3_output": chief_step3_output,
                },
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        trading_output = next(item for item in report["analyst_outputs"] if item["analyst_role"] == "交易面分析师")
        trading_section = next(section for section in report["chief_report"]["sections"] if section["title"] == "交易结构")
        self.assertEqual(trading_attempts["count"], 1)
        self.assertEqual(chief_attempts["count"], 1)
        self.assertEqual(trading_output["writer_mode"], "fallback")
        self.assertNotIn("无法评估", trading_output["thesis"])
        self.assertNotIn("无法有效进行", trading_output["thesis"])
        self.assertEqual(report["chief_report"]["writer_mode"], "llm")
        self.assertEqual(report["chief_report"]["generation_mode"], "prompt_chaining")
        self.assertTrue(report["chief_report"]["summary"])
        self.assertTrue(trading_section["body"])

    def test_build_professional_research_report_rewrites_false_forecast_gap_claims_when_forecast_facts_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            event_attempts = {"count": 0}
            chief_attempts = {"count": 0}
            chief_step3_output = build_mock_step3_output()

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
                if "预期差/事件分析师" in prompt:
                    event_attempts["count"] += 1
                    if event_attempts["count"] == 1:
                        return {
                            "success": True,
                            "answer": build_analyst_writer_answer(
                                "预期差/事件分析师",
                                thesis="当前缺少预期差信号，事件催化仍待确认。",
                                body_paragraphs=[
                                    "当前缺少预期差信号，因此事件催化暂时无法展开。",
                                    "在缺少事件催化的情况下，本章只能保留方向性判断。",
                                ],
                                evidence_items=[
                                    "证据 1：缺少预期差信号。",
                                    "证据 2：缺少事件催化。",
                                    "证据 3：当前难以展开事件判断。",
                                ],
                                risk_notes=["若后续新的业绩预告披露落地，则预期差判断可能修正。"],
                                chief_analyst_memo="当前预期差信号不足，首席需谨慎处理事件结论。",
                            ),
                            "error_text": "",
                        }
                    return {"success": True, "answer": build_analyst_writer_answer("预期差/事件分析师"), "error_text": ""}
                if "基本面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("基本面分析师"), "error_text": ""}
                if "估值/同业分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("估值/同业分析师"), "error_text": ""}
                if "交易面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("交易面分析师"), "error_text": ""}
                raise AssertionError("unexpected prompt: {}".format(prompt))

            with patch.object(client, "_build_professional_research_context", return_value=context_payload), patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                side_effect=fake_call_finance_llm,
            ), patch(
                "finance.a_share_mcp.runtime.run_chief_report_chain",
                side_effect=lambda *_args, **_kwargs: chief_attempts.__setitem__("count", chief_attempts["count"] + 1)
                or {
                    "step1_output": build_mock_step1_output(),
                    "step2_output": build_mock_step2_output(),
                    "step3_output": chief_step3_output,
                },
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        event_output = next(item for item in report["analyst_outputs"] if item["analyst_role"] == "预期差/事件分析师")
        event_section = next(section for section in report["chief_report"]["sections"] if section["title"] == "预期差")
        self.assertEqual(event_attempts["count"], 1)
        self.assertEqual(chief_attempts["count"], 1)
        self.assertEqual(event_output["writer_mode"], "fallback")
        self.assertNotIn("缺少预期差信号", event_output["thesis"])
        self.assertNotIn("缺少事件催化", event_output["thesis"])
        self.assertEqual(report["chief_report"]["writer_mode"], "llm")
        self.assertEqual(report["chief_report"]["generation_mode"], "prompt_chaining")
        self.assertTrue(report["chief_report"]["summary"])
        self.assertTrue(event_section["body"])
