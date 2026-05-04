from __future__ import annotations

from tests.a_share_mcp_test_helpers import *  # noqa: F403,F401


class AShareMCPRenderPayloadTests(unittest.TestCase):
    def test_professional_render_payload_exposes_section_evidence_rich_conflict_and_report_markdown(self) -> None:
        context_payload = build_professional_research_context()
        analyst_data_packages = _derive_professional_analyst_data_packages(context_payload)
        analyst_outputs = [
            json.loads(build_analyst_writer_answer(analyst_role))
            for analyst_role in ["基本面分析师", "估值/同业分析师", "预期差/事件分析师", "交易面分析师"]
        ]
        step3_output = build_mock_step3_output()
        report_text = _flatten_step3_sections_to_report_text(step3_output)
        chief_report = _build_prompt_chaining_chief_report(
            report_text,
            fallback_chief_report={"summary": "", "sections": [], "report_text": report_text},
            step3_output=step3_output,
        )
        conflict_id = "C1"

        render_payload = _build_professional_render_payload(
            "比亚迪",
            analyst_outputs,
            analyst_data_packages,
            chief_report,
            chief_chain_debug={
                "step1_output": {
                    "dominant_direction": "mixed",
                    "conflicts": [
                        {
                            "id": conflict_id,
                            "dimension_a": "基本面分析师",
                            "signal_a": "盈利质量改善",
                            "evidence_a": ["基本面分析师 evidence_items: 2025Q4 ROE 21.60%。"],
                            "dimension_b": "预期差/事件分析师",
                            "signal_b": "业绩预告仍需兑现",
                            "evidence_b": ["预期差/事件分析师 evidence_items: 一季度业绩预增披露。"],
                            "severity": "high",
                        }
                    ],
                },
                "step2_output": {
                    "conflict_resolutions": [
                        {
                            "conflict_id": conflict_id,
                            "decision": "采纳盈利质量改善作为主线，但把事件兑现降为验证窗口。",
                            "decision_type": "采纳",
                            "evidence_basis": ["基本面分析师 evidence_items: 2025Q4 ROE 21.60%。"],
                            "judgment": "盈利质量证据权重高于尚未连续验证的事件信号。",
                            "conclusion": "公开终稿采用盈利兑现主线。",
                            "confidence_boundary": "若后续业绩公告不兑现，则降低主线置信度。",
                            "report_structure": {
                                "winner_content": "盈利质量改善进入核心结论。",
                                "loser_content": "事件兑现作为风险验证。",
                                "level": "主线",
                            },
                        }
                    ]
                },
                "step3_output": step3_output,
            },
        )

        executive_section = render_payload["chief_report_block"]["sections"][0]
        self.assertEqual(executive_section["section_key"], "executive_conclusion")
        self.assertEqual(
            executive_section["evidence_items"][0]["text"],
            "基本面分析师 evidence_items: ROE 与现金流兑现同步改善。",
        )
        self.assertEqual(executive_section["evidence_items"][0]["source"], "section_reasoning")
        self.assertEqual(executive_section["evidence_items"][0]["analyst_role"], "基本面分析师")
        self.assertEqual(
            render_payload["chief_report_block"]["report_markdown"],
            step3_output["final_report_markdown"],
        )
        self.assertEqual(
            render_payload["chief_report_block"]["source_report_markdown"],
            step3_output["final_report_markdown"],
        )
        self.assertEqual(
            render_payload["chief_report_block"]["report_text"],
            step3_output["final_report_markdown"],
        )
        self.assertIn("# 比亚迪：盈利收缩与验证压力", render_payload["chief_report_block"]["report_markdown"])
        self.assertIn("## 一、核心判断：盈利收缩与验证压力", render_payload["chief_report_block"]["report_markdown"])

        conflict_summary = render_payload["conflict_adjudication_summary"][0]
        self.assertEqual(conflict_summary["parties"][0]["role"], "基本面分析师")
        self.assertEqual(conflict_summary["parties"][0]["signal"], "盈利质量改善")
        self.assertEqual(
            conflict_summary["parties"][0]["evidence_items"],
            ["基本面分析师 evidence_items: 2025Q4 ROE 21.60%。"],
        )
        self.assertEqual(conflict_summary["resolution"]["decision_type"], "采纳")
        self.assertEqual(conflict_summary["resolution"]["judgment"], "盈利质量证据权重高于尚未连续验证的事件信号。")
        self.assertIn(
            {"section_key": "executive_conclusion", "title": "核心结论"},
            conflict_summary["impacted_sections"],
        )

    def test_professional_render_payload_uses_only_step3_final_as_source_markdown(self) -> None:
        context_payload = build_professional_research_context()
        analyst_data_packages = _derive_professional_analyst_data_packages(context_payload)
        analyst_outputs = [
            json.loads(build_analyst_writer_answer(analyst_role))
            for analyst_role in ["基本面分析师", "估值/同业分析师", "预期差/事件分析师", "交易面分析师"]
        ]
        step3_source_markdown = (
            "# Step3 原始终稿\n\n"
            "数据包中未提供一致预期字段；这行必须保留。\n\n\n"
            "| 指标 | 判断 |\n"
            "| --- | --- |\n"
            "| ROE | 仍需验证 |\n"
        )
        chief_report = {
            "summary": "公开摘要",
            "sections": [],
            "report_text": "公开概览",
            "report_markdown": "公开 Markdown",
            "source_report_markdown": "# 伪 public source\n\n不应进入 render payload。",
            "writer_mode": "llm",
            "generation_mode": "prompt_chaining",
        }

        render_payload = _build_professional_render_payload(
            "比亚迪",
            analyst_outputs,
            analyst_data_packages,
            chief_report,
            chief_chain_debug={"step3_output": {"final_report_markdown": step3_source_markdown}},
        )

        self.assertEqual(
            render_payload["chief_report_block"]["source_report_markdown"],
            step3_source_markdown,
        )
        self.assertNotEqual(
            render_payload["chief_report_block"]["source_report_markdown"],
            chief_report["source_report_markdown"],
        )

    def test_professional_render_payload_omits_source_markdown_without_step3_final(self) -> None:
        context_payload = build_professional_research_context()
        analyst_data_packages = _derive_professional_analyst_data_packages(context_payload)
        analyst_outputs = [
            json.loads(build_analyst_writer_answer(analyst_role))
            for analyst_role in ["基本面分析师", "估值/同业分析师", "预期差/事件分析师", "交易面分析师"]
        ]

        render_payload = _build_professional_render_payload(
            "比亚迪",
            analyst_outputs,
            analyst_data_packages,
            {
                "summary": "公开摘要",
                "sections": [],
                "report_text": "公开概览",
                "report_markdown": "公开 Markdown",
                "source_report_markdown": "# 伪 public source\n\n不应进入 render payload。",
            },
            chief_chain_debug={"step3_output": {}},
        )

        self.assertNotIn("source_report_markdown", render_payload["chief_report_block"])

    def test_professional_render_payload_extracts_roles_from_composite_conflict_dimensions(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            conflict_id = "C-composite"
            step1_output = build_mock_step1_output(
                conflicts=[
                    {
                        "id": conflict_id,
                        "dimension_a": "空方（基本面分析师 + 预期差/事件分析师）",
                        "dimension_b": "估值/同业分析师",
                        "severity": "high",
                        "topic": "现金流风险与估值修复预期的主线层级",
                    }
                ]
            )
            step2_output = build_mock_step2_output(
                conflict_resolutions=[
                    {
                        "conflict_id": conflict_id,
                        "decision": "保留估值修复预期，但将现金流风险升为主线验证边界。",
                    }
                ]
            )
            chief_step3_output = build_step3_output_from_chief_sections(
                json.loads(build_chief_writer_answer()).get("sections") or []
            )

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
                for analyst_role in ["基本面分析师", "估值/同业分析师", "预期差/事件分析师", "交易面分析师"]:
                    if analyst_role in prompt:
                        return {"success": True, "answer": build_analyst_writer_answer(analyst_role), "error_text": ""}
                raise AssertionError("unexpected prompt: {}".format(prompt))

            with patch.object(client, "_build_professional_research_context", return_value=context_payload), patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                side_effect=fake_call_finance_llm,
            ), patch(
                "finance.a_share_mcp.runtime.run_chief_report_chain",
                return_value={
                    "step1_output": step1_output,
                    "step2_output": step2_output,
                    "step3_output": chief_step3_output,
                },
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        conflict_summary = report["render_payload"]["conflict_adjudication_summary"][0]
        self.assertEqual(
            conflict_summary["impacted_analyst_roles"],
            ["基本面分析师", "预期差/事件分析师", "估值/同业分析师"],
        )
        self.assertEqual(
            conflict_summary["impacted_section_keys"],
            [
                "executive_conclusion",
                "earnings_analysis",
                "risks_and_validation",
                "expectation_gap",
                "valuation_positioning",
            ],
        )

    def test_build_professional_research_report_keeps_internal_quality_data_out_of_public_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            event_attempts = {"count": 0}
            conflict_id = "conflict_event_quality"
            step1_output = build_mock_step1_output(
                conflicts=[
                    {
                        "id": conflict_id,
                        "dimension_a": "预期差/事件分析师",
                        "dimension_b": "基本面分析师",
                        "severity": "high",
                        "topic": "业绩预告兑现与盈利质量的优先级",
                    }
                ]
            )
            step2_output = build_mock_step2_output(
                conflict_resolutions=[
                    {
                        "conflict_id": conflict_id,
                        "decision": (
                            "公开裁决：保留预期差章节对业绩预告的正向判断，同时在风险段强调后续验证。"
                            "\n内部复盘：未通过质检，仅作返修记录。"
                        ),
                    }
                ]
            )
            chief_step3_output = build_step3_output_from_chief_sections(
                json.loads(build_chief_writer_answer()).get("sections") or []
            )

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
                if "预期差/事件分析师" in prompt:
                    event_attempts["count"] += 1
                    return {
                        "success": True,
                        "answer": build_analyst_writer_answer(
                            "预期差/事件分析师",
                            body_paragraphs=["仍然只有一段。"],
                            evidence_items=["证据 1", "证据 2"],
                            risk_notes=["这里仍然没有条件句"],
                            chief_analyst_memo="没有增量。",
                        ),
                        "error_text": "",
                    }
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
                return_value={
                    "step1_output": step1_output,
                    "step2_output": step2_output,
                    "step3_output": chief_step3_output,
                },
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        self.assertEqual(report["status"], MCP_STATUS_PARTIAL)
        self.assertEqual(event_attempts["count"], 1)
        self.assertEqual(report["degraded_analyst_roles"], ["预期差/事件分析师"])
        failed_entry = next(item for item in report["analyst_outputs"] if item["analyst_role"] == "预期差/事件分析师")
        self.assertEqual(failed_entry["writer_mode"], "fallback")
        risk_section = next(section for section in report["chief_report"]["sections"] if section["title"] == "风险与验证点")
        self.assertNotIn("质量缺口", risk_section["body"])
        render_payload = report["render_payload"]
        self.assertEqual(
            sorted(render_payload.keys()),
            [
                "analyst_cards",
                "cards",
                "chief_report_block",
                "chief_report_card",
                "conflict_adjudication_summary",
                "display_blocks",
            ],
        )
        self.assertEqual(render_payload["chief_report_card"]["company_name"], "比亚迪")
        self.assertEqual(render_payload["chief_report_card"]["stock_code"], "002594")
        self.assertEqual(render_payload["chief_report_card"]["report_title"], "盈利兑现驱动龙头溢价再定价")
        self.assertEqual(
            render_payload["chief_report_card"]["executive_bullets"],
            [
                "盈利质量与现金兑现同步改善，支撑龙头溢价继续存在。",
                "同业溢价需要后续利润兑现和交易结构共同验证。",
            ],
        )
        self.assertEqual(render_payload["chief_report_card"]["core_debate"], "核心争议是盈利兑现能否继续支撑同业溢价。")
        self.assertIn(render_payload["chief_report_card"]["signal_direction"], {"positive", "neutral", "negative", "mixed"})
        self.assertIn(render_payload["chief_report_card"]["signal_label"], {"偏多", "中性", "偏空", "分化"})
        self.assertEqual(
            [item["metric_key"] for item in render_payload["chief_report_card"]["key_numbers_strip"][:4]],
            ["net_profit_yoy", "latest_pe_ttm", "sales_yoy", "change_20d"],
        )
        self.assertTrue(
            all(str(item.get("description", "")).strip() for item in render_payload["chief_report_card"]["key_numbers_strip"][:4])
        )
        self.assertEqual(render_payload["chief_report_card"]["key_numbers_strip"][0]["description"], "符合预期")
        self.assertEqual(render_payload["chief_report_card"]["key_numbers_strip"][1]["description"], "历史分位68%")
        self.assertEqual(render_payload["chief_report_card"]["key_numbers_strip"][2]["description"], "2026Q1")
        self.assertEqual(render_payload["chief_report_card"]["key_numbers_strip"][3]["description"], "强反弹")
        self.assertEqual(len(render_payload["conflict_adjudication_summary"]), 1)
        conflict_summary = render_payload["conflict_adjudication_summary"][0]
        self.assertEqual(conflict_summary["conflict_id"], conflict_id)
        self.assertEqual(conflict_summary["adjudication_status"], "resolved")
        self.assertEqual(conflict_summary["impacted_analyst_roles"], ["预期差/事件分析师", "基本面分析师"])
        self.assertEqual(
            conflict_summary["impacted_section_keys"],
            ["executive_conclusion", "expectation_gap", "risks_and_validation", "earnings_analysis"],
        )
        self.assertNotIn("未通过质检", conflict_summary["decision"])
        self.assertNotIn("返修", conflict_summary["decision"])
        public_sections = render_payload["chief_report_block"]["sections"]
        self.assertEqual(render_payload["chief_report_block"]["report_title"], "盈利兑现驱动龙头溢价再定价")
        self.assertEqual(
            render_payload["chief_report_block"]["executive_bullets"],
            [
                "盈利质量与现金兑现同步改善，支撑龙头溢价继续存在。",
                "同业溢价需要后续利润兑现和交易结构共同验证。",
            ],
        )
        self.assertEqual(render_payload["chief_report_block"]["core_debate"], "核心争议是盈利兑现能否继续支撑同业溢价。")
        self.assertTrue(public_sections)
        self.assertEqual(public_sections[0]["title"], "核心结论")
        self.assertEqual(public_sections[-1]["title"], "风险与验证点")
        self.assertEqual(public_sections[0]["section_key"], "executive_conclusion")
        self.assertEqual(public_sections[-1]["section_key"], "risks_and_validation")
        self.assertEqual(public_sections[0]["display_order"], 1)
        self.assertEqual(public_sections[-1]["display_order"], 6)
        self.assertTrue(all("source_analyst_roles" in section for section in public_sections))
        self.assertTrue(all("related_conflict_ids" in section for section in public_sections))
        self.assertTrue(all("质量缺口" not in section["body"] for section in public_sections))
        self.assertTrue(all("未通过质检" not in section["body"] for section in public_sections))
        failed_card = next(card for card in render_payload["analyst_cards"] if card["analyst_role"] == "预期差/事件分析师")
        self.assertEqual(failed_card["analyst_key"], "expectation_event")
        self.assertEqual(failed_card["display_order"], 3)
        self.assertIn("core_profile_sentence", failed_card)
        self.assertTrue(str(failed_card["core_profile_sentence"]).strip())
        self.assertNotIn("status", failed_card)
        self.assertNotIn("quality_gap", failed_card)
        self.assertNotIn("未通过质检", render_payload["chief_report_card"]["summary"])

    def test_build_professional_research_report_exposes_debug_payload_without_public_leakage(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
                if "首席分析师" in prompt:
                    return {"success": True, "answer": build_chief_writer_answer(), "error_text": ""}
                for analyst_role in ["基本面分析师", "估值/同业分析师", "预期差/事件分析师", "交易面分析师"]:
                    if analyst_role in prompt:
                        return {
                            "success": True,
                            "answer": build_analyst_writer_answer(analyst_role),
                            "error_text": "",
                        }
                raise AssertionError("unexpected prompt: {}".format(prompt))

            with patch.object(client, "_build_professional_research_context", return_value=context_payload), patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                side_effect=fake_call_finance_llm,
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        debug_payload = report["professional_research_debug"]
        self.assertIn("context_payload", debug_payload)
        self.assertIn("analyst_runs", debug_payload)
        self.assertIn("chief_input_digest", debug_payload)
        self.assertIn("chief_raw_llm_text", debug_payload)
        self.assertEqual(len(debug_payload["analyst_runs"]), 4)
        expected_debug_keys = {
            "briefing",
            "prompt",
            "raw_llm_text",
            "raw_payload",
            "normalized_output",
            "llm_success",
            "llm_error_text",
            "quality_judgment",
            "usable",
            "writer_mode",
        }
        for analyst_run in debug_payload["analyst_runs"]:
            self.assertTrue(expected_debug_keys.issubset(analyst_run.keys()))
            self.assertIn(analyst_run["analyst_role"], analyst_run["prompt"])
            for schema_field in [
                "analyst_role",
                "headline",
                "thesis",
                "body_paragraphs",
                "evidence_items",
                "risk_notes",
                "chief_analyst_memo",
            ]:
                self.assertIn(schema_field, analyst_run["prompt"])
            self.assertIs(analyst_run["llm_success"], True)
            self.assertIsInstance(analyst_run["raw_payload"], dict)
            self.assertIsInstance(analyst_run["normalized_output"], dict)
            self.assertIsInstance(analyst_run["quality_judgment"], dict)
            self.assertIsInstance(analyst_run["usable"], bool)
            self.assertTrue(analyst_run["usable"])
            self.assertEqual(analyst_run["writer_mode"], "llm")
        for analyst_output in report["analyst_outputs"]:
            self.assertNotIn("debug_payload", analyst_output)
        for analyst_card in report["render_payload"]["analyst_cards"]:
            self.assertNotIn("debug_payload", analyst_card)
        self.assertNotIn("professional_research_debug", report["render_payload"])

    def test_build_professional_research_report_keeps_debug_payload_for_unusable_analyst_without_public_leakage(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
                for analyst_role in ["基本面分析师", "估值/同业分析师", "预期差/事件分析师", "交易面分析师"]:
                    if analyst_role in prompt:
                        if analyst_role == "交易面分析师":
                            return {
                                "success": True,
                                "answer": json.dumps(
                                    {
                                        "analyst_role": analyst_role,
                                        "headline": "过短",
                                        "thesis": "不足",
                                        "body_paragraphs": ["太短"],
                                        "evidence_items": ["证据不足"],
                                        "risk_notes": ["风险"],
                                        "chief_analyst_memo": "重复",
                                    },
                                    ensure_ascii=False,
                                ),
                                "error_text": "",
                            }
                        return {
                            "success": True,
                            "answer": build_analyst_writer_answer(analyst_role),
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

        trading_run = next(
            item for item in report["professional_research_debug"]["analyst_runs"] if item["analyst_role"] == "交易面分析师"
        )
        self.assertIn("交易面分析师", trading_run["prompt"])
        self.assertTrue(trading_run["raw_llm_text"])
        self.assertIsInstance(trading_run["raw_payload"], dict)
        self.assertIsInstance(trading_run["normalized_output"], dict)
        self.assertIsInstance(trading_run["quality_judgment"], dict)
        self.assertFalse(trading_run["quality_judgment"]["passed"])
        self.assertFalse(trading_run["usable"])
        trading_output = next(item for item in report["analyst_outputs"] if item["analyst_role"] == "交易面分析师")
        self.assertEqual(trading_output["writer_mode"], "fallback")
        self.assertNotIn("debug_payload", trading_output)

    def test_build_professional_research_report_exposes_debug_payload_raw_payload_when_llm_reports_failure(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            failed_answer = build_analyst_writer_answer("基本面分析师")

            with patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                return_value={"success": False, "answer": failed_answer, "error_text": "llm transport failed"},
            ):
                analyst_output = client._run_professional_analyst(
                    "基本面分析师",
                    _derive_professional_analyst_data_packages(build_professional_research_context())["基本面分析师"],
                )

        debug_payload = analyst_output["debug_payload"]
        self.assertEqual(analyst_output["writer_mode"], "fallback")
        self.assertFalse(debug_payload["llm_success"])
        self.assertEqual(debug_payload["llm_error_text"], "llm transport failed")
        self.assertEqual(debug_payload["raw_payload"]["analyst_role"], "基本面分析师")
        self.assertIsInstance(debug_payload["normalized_output"], dict)
        self.assertIsInstance(debug_payload["quality_judgment"], dict)
        self.assertFalse(debug_payload["usable"])

    def test_build_professional_research_report_exposes_debug_payload_for_analyst_exception_fallback(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()

            def fake_run_professional_analyst(analyst_role: str, data_package: dict[str, object]) -> dict[str, object]:
                if analyst_role == "交易面分析师":
                    raise RuntimeError("trading analyst failed")
                return {
                    **json.loads(build_analyst_writer_answer(analyst_role)),
                    "reported_analyst_role": analyst_role,
                    "writer_mode": "llm",
                    "debug_payload": {
                        "briefing": dict(data_package),
                        "prompt": _build_professional_analyst_prompt(analyst_role, dict(data_package)),
                        "raw_llm_text": build_analyst_writer_answer(analyst_role),
                        "raw_payload": json.loads(build_analyst_writer_answer(analyst_role)),
                        "normalized_output": json.loads(build_analyst_writer_answer(analyst_role)),
                        "llm_success": True,
                        "llm_error_text": "",
                        "quality_judgment": {"passed": True},
                        "usable": True,
                        "writer_mode": "llm",
                    },
                }

            with patch.object(client, "_build_professional_research_context", return_value=context_payload), patch.object(
                client,
                "_run_professional_analyst",
                side_effect=fake_run_professional_analyst,
            ), patch(
                "finance.a_share_mcp.runtime.run_chief_report_chain",
                return_value={
                    "step1_output": build_mock_step1_output(),
                    "step2_output": build_mock_step2_output(),
                    "step3_output": build_mock_step3_output(),
                },
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        trading_run = next(
            item for item in report["professional_research_debug"]["analyst_runs"] if item["analyst_role"] == "交易面分析师"
        )
        self.assertIn("交易面分析师", trading_run["prompt"])
        self.assertEqual(trading_run["raw_llm_text"], "")
        self.assertEqual(trading_run["raw_payload"], {})
        self.assertIsInstance(trading_run["normalized_output"], dict)
        self.assertFalse(trading_run["llm_success"])
        self.assertIn("trading analyst failed", trading_run["llm_error_text"])
        self.assertIsInstance(trading_run["quality_judgment"], dict)
        self.assertFalse(trading_run["usable"])
        self.assertEqual(trading_run["writer_mode"], "fallback")
        trading_output = next(item for item in report["analyst_outputs"] if item["analyst_role"] == "交易面分析师")
        self.assertNotIn("debug_payload", trading_output)
        for analyst_card in report["render_payload"]["analyst_cards"]:
            self.assertNotIn("debug_payload", analyst_card)
