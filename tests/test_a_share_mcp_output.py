from __future__ import annotations

from tests.a_share_mcp_test_helpers import *  # noqa: F403,F401
from finance.a_share_mcp.output_chief import _build_professional_public_chief_report


class AShareMCPOutputTests(unittest.TestCase):
    def test_render_sell_side_mcp_report_prefers_valid_llm_payload_and_requires_writer_constraints(self) -> None:
        llm_answer = json.dumps(
            {
                "summary": "公司经营与业绩信号仍偏积极，后续仍需跟踪披露节奏。",
                "sections": [
                    {
                        "title": "核心结论",
                        "body": "整体判断仍偏积极。\n- ROE 仍处较高水平。\n- 业绩预告继续支持景气判断。",
                    },
                    {
                        "title": "市场表现与交易特征",
                        "body": "交易特征仍以跟踪观察为主。\n- 近 20 日涨跌幅保持正向。\n- 成交量仍高于常态。",
                    },
                    {
                        "title": "财务质量与盈利能力",
                        "body": "财务质量仍有支撑。\n- ROE 维持高位。\n- 经营现金流/净利润保持 1.15 倍。",
                    },
                    {
                        "title": "业绩预告与经营信号",
                        "body": "业绩预告对盈利趋势构成支撑。\n- 最新业绩预告类型为预增。\n- 利润同比区间保持较快增长。",
                    },
                    {
                        "title": "风险提示与信息边界",
                        "body": "当前仍需结合后续披露继续跟踪。\n- 业绩预告尚存在更新窗口。\n- 交易热度和估值仍需继续验证。",
                    },
                ],
            },
            ensure_ascii=False,
        )
        captured_prompt: dict[str, str] = {}

        def fake_call_finance_llm(prompt: str) -> dict[str, object]:
            captured_prompt["value"] = prompt
            return {"success": True, "answer": llm_answer, "error_text": ""}

        research_facts = {
            "overview_facts": ["公司：比亚迪", "数据来源：a-share-mcp / Baostock"],
            "market_facts": ["截至最新交易日收盘价为230.20元。"],
            "financial_facts": ["最新披露期（2025Q4）ROE均值为21.60%。"],
            "forecast_facts": ["最新业绩预告披露于2026-04-08，类型为预增。"],
            "risk_facts": ["当前增强结果主要基于 A 股 MCP / Baostock 的可得数据。"],
        }

        with patch("finance.a_share_mcp.workflows.call_finance_llm", side_effect=fake_call_finance_llm):
            report = render_sell_side_mcp_report(research_facts)

        self.assertEqual(report["writer_mode"], "llm")
        self.assertEqual(report["summary"], "公司经营与业绩信号仍偏积极，后续仍需跟踪披露节奏。")
        self.assertEqual(
            [section["title"] for section in report["sections"]],
            [
                "核心结论",
                "市场表现与交易特征",
                "财务质量与盈利能力",
                "业绩预告与经营信号",
                "风险提示与信息边界",
            ],
        )
        self.assertIn("只能用输入 facts", captured_prompt["value"])
        self.assertIn("金额统一按亿元、保留一位小数", captured_prompt["value"])
        self.assertIn("ROE / CFOToOR 用百分比，CFOToNP 用倍数", captured_prompt["value"])
        self.assertIn("每节先给研判，再给 1-3 条 '- ' 事实", captured_prompt["value"])
        self.assertNotIn("不输出评级/目标价/买卖建议", captured_prompt["value"])
        self.assertIn("禁止 Meta / 表头 / 重复概览 / 原始列名", captured_prompt["value"])

    def test_render_sell_side_mcp_report_falls_back_when_llm_payload_contains_forbidden_text(self) -> None:
        llm_answer = json.dumps(
            {
                "summary": "专业数据概览：公司总体判断偏强。",
                "sections": [
                    {"title": "核心结论", "body": "整体判断偏积极。\n- Meta: 这是一段不应出现的元数据。"},
                    {"title": "市场表现与交易特征", "body": "市场表现维持正向。\n- | code | year | quarter |"},
                    {"title": "财务质量与盈利能力", "body": "财务质量维持稳定。\n- profit_roeAvg 仍在高位。"},
                    {"title": "业绩预告与经营信号", "body": "业绩预告继续向好。\n- 最新业绩预告类型为预增。"},
                    {"title": "风险提示与信息边界", "body": "当前仍需继续跟踪。"},
                ],
            },
            ensure_ascii=False,
        )

        with patch(
            "finance.a_share_mcp.workflows.call_finance_llm",
            return_value={"success": True, "answer": llm_answer, "error_text": ""},
        ):
            report = render_sell_side_mcp_report(
                {
                    "overview_facts": ["公司：比亚迪"],
                    "market_facts": ["截至最新交易日收盘价为230.20元。"],
                    "financial_facts": ["最新披露期（2025Q4）ROE均值为21.60%。"],
                    "forecast_facts": ["最新业绩预告披露于2026-04-08，类型为预增。"],
                    "risk_facts": ["当前增强结果主要基于 A 股 MCP / Baostock 的可得数据。"],
                }
            )

        self.assertEqual(report["writer_mode"], "fallback")
        self.assertEqual(
            [section["title"] for section in report["sections"]],
            [
                "核心结论",
                "市场表现与交易特征",
                "财务质量与盈利能力",
                "业绩预告与经营信号",
                "风险提示与信息边界",
            ],
        )
        joined_text = "\n".join(section["body"] for section in report["sections"])
        self.assertNotIn("Meta:", joined_text)
        self.assertNotIn("| code |", joined_text)
        self.assertNotIn("profit_roeAvg", joined_text)
        self.assertNotIn("专业数据概览", joined_text)

    def test_render_sell_side_mcp_report_falls_back_when_llm_payload_is_not_json(self) -> None:
        with patch(
            "finance.a_share_mcp.workflows.call_finance_llm",
            return_value={"success": True, "answer": "not-json-at-all", "error_text": ""},
        ):
            report = render_sell_side_mcp_report(
                {
                    "overview_facts": ["公司：比亚迪"],
                    "market_facts": ["截至最新交易日收盘价为230.20元。"],
                    "financial_facts": ["最新披露期（2025Q4）ROE均值为21.60%。"],
                    "forecast_facts": ["最新业绩预告披露于2026-04-08，类型为预增。"],
                    "risk_facts": ["当前增强结果主要基于 A 股 MCP / Baostock 的可得数据。"],
                }
            )

        self.assertEqual(report["writer_mode"], "fallback")
        self.assertEqual(
            [section["title"] for section in report["sections"]],
            [
                "核心结论",
                "市场表现与交易特征",
                "财务质量与盈利能力",
                "业绩预告与经营信号",
                "风险提示与信息边界",
            ],
        )
        joined_text = "\n".join(section["body"] for section in report["sections"])
        self.assertNotIn("Meta:", joined_text)
        self.assertNotIn("| code |", joined_text)
        self.assertNotIn("not-json-at-all", joined_text)

    def test_build_market_state_overlay_uses_llm_writer_output_for_summary_and_excerpts(self) -> None:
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
                return_value={
                    "success": True,
                    "answer": json.dumps(
                        {
                            "summary": "公司经营与业绩信号仍偏积极，后续仍需结合交易热度继续观察。",
                            "sections": [
                                {
                                    "title": "核心结论",
                                    "body": "总体判断仍偏积极。\n- 经营与业绩信号继续改善。\n- 交易热度仍需验证。",
                                },
                                {
                                    "title": "市场表现与交易特征",
                                    "body": "市场表现延续跟踪观察。\n- 近 20 日涨跌幅保持正向。\n- 成交活跃度仍高于常态。",
                                },
                                {
                                    "title": "财务质量与盈利能力",
                                    "body": "财务质量维持稳健。\n- ROE 继续处于高位。\n- 经营现金流/净利润保持 1.15 倍。",
                                },
                                {
                                    "title": "业绩预告与经营信号",
                                    "body": "业绩预告继续支持景气判断。\n- 最新业绩预告类型为预增。\n- 利润同比区间继续保持较快增长。",
                                },
                                {
                                    "title": "风险提示与信息边界",
                                    "body": "后续仍需结合新增披露继续验证。\n- 当前分析窗口仍有限。\n- 市场热度和估值仍需继续跟踪。",
                                },
                            ],
                        },
                        ensure_ascii=False,
                    ),
                    "error_text": "",
                },
            ):
                overlay = client.build_market_state_overlay("比亚迪", "002594")

        self.assertEqual(overlay["writer_mode"], "llm")
        self.assertEqual(overlay["mcp_analysis_summary"], "公司经营与业绩信号仍偏积极，后续仍需结合交易热度继续观察。")
        self.assertIn("财务质量维持稳健。", overlay["financial_excerpt"])
        self.assertIn("ROE 继续处于高位。", overlay["financial_excerpt"])
        self.assertIn("经营现金流/净利润保持 1.15 倍。", overlay["financial_excerpt"])
        self.assertIn("业绩预告继续支持景气判断。", overlay["forecast_excerpt"])
        self.assertIn("最新业绩预告类型为预增。", overlay["forecast_excerpt"])
        self.assertIn("利润同比区间继续保持较快增长。", overlay["forecast_excerpt"])

    def test_normalize_report_summary_preserves_long_legitimate_summary_even_when_it_starts_with_boilerplate(self) -> None:
        summary = (
            "本报告基于 A 股 MCP / Baostock 的近四季财务指标、近 180 日行情序列以及最新业绩预告整理，"
            "公司经营与业绩信号仍偏积极，后续仍需结合交易热度与新增披露继续验证。"
        )

        normalized = _normalize_report_summary(summary, "fallback")

        self.assertEqual(normalized, summary)

    def test_evaluate_professional_research_golden_case_rejects_process_style_chief_report(self) -> None:
        verdict = _evaluate_professional_research_golden_case(
            {
                "analyst_outputs": [
                    {"analyst_role": "基本面分析师", "writer_mode": "llm"},
                    {"analyst_role": "估值/同业分析师", "writer_mode": "llm"},
                    {"analyst_role": "预期差/事件分析师", "writer_mode": "llm"},
                    {"analyst_role": "交易面分析师", "writer_mode": "llm"},
                ],
                "chief_report": json.loads(build_process_style_chief_writer_answer()) | {"writer_mode": "llm"},
                "analyst_data_packages": {"估值/同业分析师": {"comparable_depth_status": "ok"}},
            }
        )

        self.assertFalse(verdict["passed"])
        self.assertTrue(any("流程型" in reason or "正式研报" in reason for reason in verdict["reasons"]))

    def test_flatten_step3_output_preserves_report_front_matter(self) -> None:
        step3_output = build_mock_step3_output()
        step3_output.pop("final_report_markdown", None)
        report_text = _flatten_step3_sections_to_report_text(step3_output)

        self.assertTrue(report_text.startswith("标题：盈利兑现驱动龙头溢价再定价"))
        self.assertIn("摘要：\n- 盈利质量与现金兑现同步改善，支撑龙头溢价继续存在。", report_text)
        self.assertIn("核心争议：核心争议是盈利兑现能否继续支撑同业溢价。", report_text)
        self.assertIn("核心结论：比亚迪当前更接近盈利兑现驱动的龙头重估", report_text)

    def test_flatten_step3_output_prefers_full_final_report_markdown(self) -> None:
        step3_output = build_mock_step3_output()
        report_text = _flatten_step3_sections_to_report_text(step3_output)

        self.assertEqual(report_text, step3_output["final_report_markdown"])
        self.assertTrue(report_text.startswith("# 比亚迪：盈利收缩与验证压力"))
        self.assertIn("## 一、核心判断：盈利收缩与验证压力", report_text)
        self.assertNotIn("核心结论：比亚迪当前更接近盈利兑现驱动的龙头重估", report_text)

    def test_prompt_chaining_chief_report_preserves_step3_front_matter_fields(self) -> None:
        step3_output = build_mock_step3_output()
        report_text = _flatten_step3_sections_to_report_text(step3_output)

        chief_report = _build_prompt_chaining_chief_report(
            report_text,
            fallback_chief_report={"summary": "", "sections": [], "report_text": report_text},
            step3_output=step3_output,
        )

        self.assertEqual(chief_report["report_title"], step3_output["report_title"])
        self.assertEqual(chief_report["executive_bullets"], step3_output["executive_bullets"])
        self.assertEqual(chief_report["core_debate"], step3_output["core_debate"])
        self.assertEqual(chief_report["summary"], step3_output["executive_bullets"][0])

    def test_prompt_chaining_chief_report_parses_full_markdown_sections(self) -> None:
        step3_output = build_mock_step3_output()
        report_text = step3_output["final_report_markdown"]

        chief_report = _build_prompt_chaining_chief_report(
            report_text,
            fallback_chief_report={"summary": "fallback", "sections": [], "report_text": "fallback"},
            step3_output=step3_output,
        )

        self.assertEqual(chief_report["writer_mode"], "llm")
        self.assertEqual(chief_report["report_text"], report_text)
        self.assertEqual(chief_report["report_markdown"], report_text)
        self.assertEqual(chief_report["source_report_markdown"], report_text)
        self.assertEqual(
            [section["title"] for section in chief_report["sections"]],
            ["核心结论", "预期差", "盈利分析", "估值定位", "交易结构", "风险与验证点"],
        )
        self.assertIn("盈利收缩、现金流弱化与估值溢价", chief_report["sections"][0]["body"])

    def test_prompt_chaining_chief_report_uses_only_step3_final_as_source(self) -> None:
        report_text = "# 比亚迪：概览\n\n来自 report_text 的概览。"

        chief_report = _build_prompt_chaining_chief_report(
            report_text,
            fallback_chief_report={"summary": "fallback", "sections": [], "report_text": "fallback"},
            step3_output={"report_title": "比亚迪：概览"},
        )

        self.assertNotIn("source_report_markdown", chief_report)

    def test_prompt_chaining_and_public_chief_report_preserve_source_report_markdown_exactly(self) -> None:
        raw_source_markdown = (
            "# 比亚迪：**盈利承压**下的估值验证\n\n"
            "数据包中未提供一致预期字段；这行必须保留在 Step3 原始终稿。\n\n\n"
            "| 指标 | 判断 |\n"
            "| --- | --- |\n"
            "| ROE | 仍需验证 |\n\n"
            "尾部换行也必须保留。\n"
        )
        chief_report = _build_prompt_chaining_chief_report(
            "# 比亚迪：概览\n\n来自 report_text 的概览。",
            fallback_chief_report={"summary": "fallback", "sections": [], "report_text": "fallback"},
            step3_output={
                "report_title": "比亚迪：概览",
                "final_report_markdown": raw_source_markdown,
            },
        )

        public_report = _build_professional_public_chief_report(chief_report, company_name="比亚迪")

        self.assertEqual(chief_report["source_report_markdown"], raw_source_markdown)
        self.assertEqual(public_report["source_report_markdown"], raw_source_markdown)

    def test_public_chief_report_sanitizes_overview_markdown_without_touching_source(self) -> None:
        raw_public_markdown = (
            "# 比亚迪：公开概览\n\n"
            "## 核心结论\n"
            "公开段落保留。\n\n"
            "待裁决事项：这句属于内部后续动作，不应进入公开概览。\n\n"
            "| 指标 | 判断 |\n"
            "| --- | --- |\n"
            "| PE | 低分位 |\n"
        )
        raw_source_markdown = (
            "# 比亚迪：原始终稿\n\n"
            "## 核心结论\n"
            "待裁决事项：这句在 Step3 原始终稿中必须原样保留。\n\n"
            "**三重下行的递进结构揭示问题本质**。\n"
        )

        public_report = _build_professional_public_chief_report(
            {
                "summary": "公开摘要。",
                "sections": [],
                "report_text": raw_public_markdown,
                "report_markdown": raw_public_markdown,
                "source_report_markdown": raw_source_markdown,
            },
            company_name="比亚迪",
        )

        self.assertIn("公开段落保留", public_report["report_markdown"])
        self.assertNotIn("待裁决事项：这句属于内部后续动作", public_report["report_markdown"])
        self.assertEqual(public_report["source_report_markdown"], raw_source_markdown)

    def test_fallback_chief_report_exports_uncompressed_analyst_fallback_markdown(self) -> None:
        context = build_professional_research_context()
        analyst_outputs = [
            json.loads(
                build_analyst_writer_answer(
                    "基本面分析师",
                    thesis="现金流断崖使高杠杆从ROE放大器转为风险放大器。",
                    body_paragraphs=[
                        "盈利段落一：经营现金流与利润背离，说明利润含金量下降。",
                        "盈利段落二：高杠杆在现金流转弱时会放大流动性压力。",
                    ],
                    evidence_items=["经营现金流/净利润降至0.70倍。", "资产负债率超过70%。"],
                    risk_notes=["若现金流不能修复，ROE修复难以持续。"],
                )
            ),
            json.loads(
                build_analyst_writer_answer(
                    "估值/同业分析师",
                    body_paragraphs=["估值段落：低历史分位不能抵消同业溢价压力。"],
                )
            ),
            json.loads(
                build_analyst_writer_answer(
                    "预期差/事件分析师",
                    body_paragraphs=["预期差段落：收入、利润与现金流同时转弱，打破利润韧性预期。"],
                )
            ),
            json.loads(
                build_analyst_writer_answer(
                    "交易面分析师",
                    body_paragraphs=["交易段落：弱反弹未获持续量能确认。"],
                )
            ),
        ]

        chief_report = _build_fallback_chief_report(context, analyst_outputs)

        self.assertNotIn("source_report_markdown", chief_report)
        fallback_markdown = chief_report["fallback_report_markdown"]
        self.assertGreater(len(fallback_markdown), len(chief_report["report_markdown"]))
        self.assertIn("## 盈利质量与现金流：高杠杆的风险放大", fallback_markdown)
        self.assertIn("盈利段落一：经营现金流与利润背离", fallback_markdown)
        self.assertIn("**关键证据：**", fallback_markdown)
        self.assertIn("- 经营现金流/净利润降至0.70倍。", fallback_markdown)
        self.assertIn("## 风险与验证点", fallback_markdown)

    def test_prompt_chaining_chief_report_keeps_markdown_when_section_navigation_fails(self) -> None:
        report_text = "# 比亚迪：盈利承压下的估值验证\n\n正文直接形成完整研报，但没有标准章节标题。"

        chief_report = _build_prompt_chaining_chief_report(
            report_text,
            fallback_chief_report={"summary": "fallback", "sections": [], "report_text": "fallback"},
            step3_output={"report_title": "比亚迪：盈利承压下的估值验证"},
        )

        self.assertEqual(chief_report["writer_mode"], "llm")
        self.assertEqual(chief_report["summary"], "# 比亚迪：盈利承压下的估值验证")
        self.assertEqual(chief_report["report_text"], report_text)
        self.assertEqual(chief_report["report_markdown"], report_text)
        self.assertEqual(chief_report["sections"], [])

    def test_prompt_chaining_chief_report_parses_common_markdown_heading_variants(self) -> None:
        report_text = (
            "# 比亚迪：盈利承压下的估值验证\n\n"
            "###核心结论：盈利承压先于估值修复\n"
            "核心段落。\n\n"
            "##预期差：反转假设待验证\n"
            "预期差段落。\n\n"
            "### 三、业绩与现金流：盈利质量承压\n"
            "盈利段落。"
        )

        chief_report = _build_prompt_chaining_chief_report(
            report_text,
            fallback_chief_report={"summary": "fallback", "sections": [], "report_text": "fallback"},
            step3_output={"report_title": "比亚迪：盈利承压下的估值验证"},
        )

        self.assertEqual(
            [section["title"] for section in chief_report["sections"]],
            ["核心结论", "预期差", "盈利分析"],
        )

    def test_evaluate_professional_research_golden_case_accepts_explicit_no_new_expectation_gap_judgment(self) -> None:
        chief_report = json.loads(build_chief_writer_answer()) | {"writer_mode": "llm"}
        for section in chief_report["sections"]:
            if section["title"] == "预期差":
                section["body"] = (
                    "判断：本窗口未出现新的业绩预告或重大事件，市场预期整体维持不变，当前更接近符合预期而非新增超预期。"
                    "证据：2026-04-01 至 2026-04-15 期间 forecast_count 为 0，未观察到能够改变市场定价逻辑的新增公告。"
                    "含义：短期内缺少新的预期差催化，估值与交易结构更可能围绕既有主线消化，而不是触发新的预期重估。"
                )

        verdict = _evaluate_professional_research_golden_case(
            {
                "analyst_outputs": [
                    {"analyst_role": "基本面分析师", "writer_mode": "llm"},
                    {"analyst_role": "估值/同业分析师", "writer_mode": "llm"},
                    {"analyst_role": "预期差/事件分析师", "writer_mode": "llm"},
                    {"analyst_role": "交易面分析师", "writer_mode": "llm"},
                ],
                "chief_report": chief_report,
                "analyst_data_packages": {"估值/同业分析师": {"comparable_depth_status": "ok"}},
            }
        )

        self.assertTrue(verdict["passed"])

    def test_evaluate_professional_research_golden_case_requires_all_hard_gates(self) -> None:
        base_report = {
            "analyst_outputs": [
                {"analyst_role": "基本面分析师", "writer_mode": "llm"},
                {"analyst_role": "估值/同业分析师", "writer_mode": "llm"},
                {"analyst_role": "预期差/事件分析师", "writer_mode": "llm"},
                {"analyst_role": "交易面分析师", "writer_mode": "llm"},
            ],
            "chief_report": json.loads(build_chief_writer_answer()) | {"writer_mode": "llm"},
            "analyst_data_packages": {
                "估值/同业分析师": {"comparable_depth_status": "ok"},
                "预期差/事件分析师": {"forecast_facts": ["2026-04-08 披露业绩预增。"]},
                "交易面分析师": {"market": {"change_20d": 12.5}, "technical": {"macd_hist": 1.83}},
            },
        }

        self.assertTrue(_evaluate_professional_research_golden_case(base_report)["passed"])

        for mutated_report, expected_reason in [
            (
                {
                    **base_report,
                    "analyst_outputs": [
                        {"analyst_role": "基本面分析师", "writer_mode": "llm"},
                        {"analyst_role": "估值/同业分析师", "writer_mode": "llm"},
                        {"analyst_role": "预期差/事件分析师", "writer_mode": "fallback"},
                        {"analyst_role": "交易面分析师", "writer_mode": "llm"},
                    ],
                },
                "任一分析师 fallback",
            ),
            (
                {
                    **base_report,
                    "chief_report": {"writer_mode": "fallback"},
                },
                "chief_report.writer_mode",
            ),
            (
                {
                    **base_report,
                    "analyst_data_packages": {"估值/同业分析师": {"comparable_depth_status": "insufficient"}},
                },
                "comparable_depth_status",
            ),
        ]:
            verdict = _evaluate_professional_research_golden_case(mutated_report)
            self.assertFalse(verdict["passed"])
            self.assertTrue(any(expected_reason in reason for reason in verdict["reasons"]))

    def test_validate_chief_report_output_only_checks_section_structure(self) -> None:
        structurally_complete_report = {
            "summary": "这是一句非常弱的摘要。",
            "sections": [
                {"title": "核心结论", "body": "弱内容1"},
                {"title": "预期差", "body": "弱内容2"},
                {"title": "盈利分析", "body": "弱内容3"},
                {"title": "估值定位", "body": "弱内容4"},
                {"title": "交易结构", "body": "弱内容5"},
                {"title": "风险与验证点", "body": "弱内容6"},
            ],
        }

        verdict = _validate_chief_report_output(structurally_complete_report, {})
        self.assertTrue(verdict["passed"])

        step3_sections = build_mock_step3_output()["sections"]
        substantive_report = {
            "summary": "比亚迪当前更接近盈利兑现驱动的龙头重估，盈利质量、预期差和交易结构共同构成主线。",
            "sections": [
                {"title": "核心结论", "body": step3_sections["executive_conclusion"]},
                {"title": "预期差", "body": step3_sections["expectation_gap"]},
                {"title": "盈利分析", "body": step3_sections["earnings_analysis"]},
                {"title": "估值定位", "body": step3_sections["valuation_positioning"]},
                {"title": "交易结构", "body": step3_sections["trading_structure"]},
                {"title": "风险与验证点", "body": step3_sections["risks_and_validation"]},
            ],
        }
        verdict = _validate_chief_report_output(substantive_report, {})
        self.assertTrue(verdict["passed"])

        missing_section_report = {
            "summary": "摘要存在。",
            "sections": structurally_complete_report["sections"][:-1],
        }
        verdict = _validate_chief_report_output(missing_section_report, {})
        self.assertFalse(verdict["passed"])
        self.assertIn("章节数量不完整。", verdict["fatal_issues"])

        empty_body_report = {
            "summary": "摘要存在。",
            "sections": [
                *structurally_complete_report["sections"][:2],
                {"title": "盈利分析", "body": ""},
                *structurally_complete_report["sections"][3:],
            ],
        }
        verdict = _validate_chief_report_output(empty_body_report, {})
        self.assertFalse(verdict["passed"])
        self.assertIn("章节内容不能为空。", verdict["fatal_issues"])

    def test_validate_chief_report_output_rejects_yuan_to_yi_unit_slip(self) -> None:
        context_payload = build_professional_research_context()
        context_payload["research_facts"] = {
            **dict(context_payload["research_facts"]),
            "event_facts": [
                {
                    "announcement_title": "比亚迪:2026年一季度报告",
                    "announcement_date": "2026-04-29",
                    "key_metrics": ["归母净利润4,084,551,000元，同比-55.38%。"],
                    "expectation_signal": "低于预期",
                    "signal_reason": "净利润同比大幅下滑。",
                }
            ],
            "forecast_facts": [],
        }
        analyst_packages = _derive_professional_analyst_data_packages(context_payload)
        step3_sections = build_mock_step3_output()["sections"]
        report = {
            "summary": "比亚迪一季度净利润为4.08亿元，盈利压力显著加大。",
            "sections": [
                {"title": "核心结论", "body": step3_sections["executive_conclusion"]},
                {"title": "预期差", "body": "一季度净利润4.08亿元，同比下滑55.38%，事件信号偏负面。"},
                {"title": "盈利分析", "body": step3_sections["earnings_analysis"]},
                {"title": "估值定位", "body": step3_sections["valuation_positioning"]},
                {"title": "交易结构", "body": step3_sections["trading_structure"]},
                {"title": "风险与验证点", "body": step3_sections["risks_and_validation"]},
            ],
        }

        verdict = _validate_chief_report_output(report, analyst_packages)

        self.assertFalse(verdict["passed"])
        self.assertTrue(any("金额单位疑似错换" in issue for issue in verdict["fatal_issues"]))

    def test_professional_analyst_output_requires_core_profile_sentence(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "基本面分析师",
                "headline": "利润率下台阶，现金流掉队放大杠杆压力",
                "core_profile_sentence": "净利率下台阶、现金流掉队，高杠杆从ROE放大器转为风险放大器。",
                "thesis": "利润率收窄与现金流回落同步发生，基本面主线从盈利弹性转向现金兑现压力。",
                "body_paragraphs": [
                    "净利率收窄削弱利润弹性，经营现金流同步掉队说明盈利质量正在承压。",
                    "在权益乘数处于高位时，利润率和现金流走弱会把杠杆从ROE放大器转成风险放大器。",
                ],
                "evidence_items": [
                    "净利率连续收窄。",
                    "经营现金流同比降幅高于净利润降幅。",
                    "权益乘数处于高位。",
                ],
                "risk_notes": ["若后续经营现金流恢复并重新覆盖净利润，则现金流承压判断需要下修。"],
                "chief_analyst_memo": "总稿应把现金流掉队和高杠杆放大效应作为基本面主线。",
            },
            "基本面分析师",
        )

        self.assertEqual(
            normalized["core_profile_sentence"],
            "净利率下台阶、现金流掉队，高杠杆从ROE放大器转为风险放大器。",
        )
        self.assertTrue(_professional_analyst_output_is_complete(normalized))

        incomplete = dict(normalized)
        incomplete["core_profile_sentence"] = ""
        self.assertFalse(_professional_analyst_output_is_complete(incomplete))

    def test_professional_analyst_fallback_debug_preserves_core_profile_sentence(self) -> None:
        output = _build_professional_analyst_fallback_result(
            "基本面分析师",
            {},
            llm_error_text="llm failed",
        )

        self.assertTrue(str(output["core_profile_sentence"]).strip())
        self.assertEqual(
            output["debug_payload"]["normalized_output"]["core_profile_sentence"],
            output["core_profile_sentence"],
        )

    def test_professional_analyst_quality_rejects_memo_that_duplicates_core_profile_sentence(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "基本面分析师",
                "headline": "利润率下台阶，现金流掉队放大杠杆压力",
                "core_profile_sentence": "现金流断崖使高杠杆从ROE放大器转为风险放大器。",
                "thesis": "利润率收窄与现金流回落同步发生，基本面主线从盈利弹性转向现金兑现压力。",
                "body_paragraphs": [
                    "净利率收窄削弱利润弹性，经营现金流同步掉队说明盈利质量正在承压。",
                    "在权益乘数处于高位时，利润率和现金流走弱会把杠杆从ROE放大器转成风险放大器。",
                ],
                "evidence_items": [
                    "净利率连续收窄。",
                    "经营现金流同比降幅高于净利润降幅。",
                    "权益乘数处于高位。",
                ],
                "risk_notes": ["若后续经营现金流恢复并重新覆盖净利润，则现金流承压判断需要下修。"],
                "chief_analyst_memo": "现金流断崖使高杠杆从ROE放大器转为风险放大器。",
            },
            "基本面分析师",
        )

        self.assertFalse(_professional_analyst_output_is_usable("基本面分析师", normalized, {}))

    def test_trading_analyst_output_normalization_rewrites_indicator_summary_language(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "交易面分析师",
                "headline": "技术指标摘要",
                "thesis": "本段只列出指标，MACD和RSI读数如下。",
                "body_paragraphs": [
                    "MACD为-0.14，RSI为52.40，指标中性，需要观察。",
                    "当前只是技术指标摘要，尚未形成交易结构复盘。",
                ],
                "evidence_items": ["MACD为-0.14，RSI为52.40。"],
                "risk_notes": [],
                "chief_analyst_memo": "仅为技术指标摘要。",
            },
            "交易面分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertIn("交易结构复盘", public_text)
        self.assertIn("围绕量价结构展开", public_text)
        self.assertIn("弱死叉", public_text)
        self.assertIn("中性偏暖但无方向确认", public_text)
        self.assertNotIn("技术指标摘要", public_text)
        self.assertNotIn("只列出指标", public_text)
        self.assertNotIn("需要观察", public_text)

    def test_trading_analyst_output_normalization_rewrites_non_trading_triggers_and_weak_close(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "交易面分析师",
                "headline": "比亚迪交易结构方向不明，需要观察",
                "thesis": "技术面验证基本面已经成立，后续需要产销数据超预期回暖或行业政策催化来推动突破。",
                "body_paragraphs": [
                    "情景一：向上突破需要4月产销数据超预期回暖，或行业政策层面出现积极催化。",
                    "情景二：若业绩不及预期或订单兑现不足，则可能向下破位。",
                    "若持续缩量围绕102元附近窄幅震荡，则需要新的公开信息被市场确认才能打破平衡。",
                    "当前方向不明，需要继续观察。",
                ],
                "evidence_items": ["MACD和RSI显示方向不明。"],
                "risk_notes": ["若出现政策催化，则技术面验证基本面转强。"],
                "chief_analyst_memo": "交易面验证基本面已经成立，建议等待政策或订单催化。",
            },
            "交易面分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertIn("方向选择悬而未决", public_text)
        self.assertIn("交易结构暂未确认前述主线", public_text)
        self.assertIn("放量突破阻力位", public_text)
        self.assertIn("跌破支撑位且成交量放大", public_text)
        self.assertIn("放量突破或放量破位", public_text)
        self.assertNotIn("方向不明", public_text)
        self.assertNotIn("需要观察", public_text)
        self.assertNotIn("新的公开信息", public_text)
        self.assertNotIn("技术面验证基本面", public_text)
        self.assertNotIn("产销数据", public_text)
        self.assertNotIn("政策", public_text)
        self.assertNotIn("业绩不及预期", public_text)
        self.assertNotIn("订单", public_text)
        self.assertNotIn("催化", public_text)

    def test_trading_analyst_output_normalization_rewrites_unbacked_ma_slope_thresholds_and_memo_residue(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "交易面分析师",
                "headline": "缩量反弹、极端放量冲高失败",
                "thesis": "当前交易结构=缩量震荡回落；对前述主线=暂未确认；核心原因=量能中枢下移。",
                "body_paragraphs": [
                    "将2026-04-02至2026-04-30划分为三个阶段，第一阶段均价4836万股，第二阶段均价5545万股。",
                    "当前收盘102.98元位于20日均线101.93元和60日均线98.35元上方，短期均线仍高于长期均线，但20日线走平趋缓，支撑力度有待验证；当前收盘价102.98元高于20日均线101.93元和60日均线98.35元，价格位置修复至短期均线上方，但缺乏均线斜率信息无法判断趋势方向。",
                    "情景A：日成交量需恢复至8000万股以上（接近极端放量日水平但非单日异常），有效突破105.40元且连续两日站稳。情景B：跌破101.93元且放量（日成交量大于5000万股），则考验99.50-100元支撑区。",
                ],
                "evidence_items": [
                    "20日均线向上而60日均线向下，短期均线上穿形成金叉形态。",
                    "价格位置修复至短期均线上方，但缺乏均线斜率信息无法判断趋势方向。",
                ],
                "risk_notes": [],
                "chief_analyst_memo": "建议总稿裁决时注意该位置对大盘情绪敏感，量价触发条件已清晰。无数据缺失。",
            },
            "交易面分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertIn("当前交易结构为缩量震荡回落，交易结构暂未确认前述主线，核心原因是量能中枢下移", public_text)
        self.assertIn("当前交易结构呈现三阶段演化", public_text)
        self.assertIn("交易结构暂未确认前述主线", public_text)
        self.assertIn("第一阶段阶段均量4836万股", public_text)
        self.assertIn("第二阶段阶段均量5545万股", public_text)
        self.assertIn("价格位于20日均线和60日均线上方，ma20高于ma60，价格位置修复", public_text)
        self.assertIn("高于常态化反弹均量", public_text)
        self.assertIn("高于近期下跌日均量", public_text)
        self.assertIn("总稿可关注该交易结构敏感位", public_text)
        self.assertNotIn("划分为三个阶段", public_text)
        self.assertNotIn("均价4836万股", public_text)
        self.assertNotIn("均价5545万股", public_text)
        self.assertNotIn("走平趋缓", public_text)
        self.assertNotIn("缺乏均线斜率信息", public_text)
        self.assertNotIn("无法判断趋势方向", public_text)
        self.assertNotIn("均线向上", public_text)
        self.assertNotIn("均线向下", public_text)
        self.assertNotIn("金叉", public_text)
        self.assertNotIn("8000万股以上", public_text)
        self.assertNotIn("5000万股", public_text)
        self.assertNotIn("总稿裁决", public_text)
        self.assertNotIn("大盘情绪", public_text)
        self.assertNotIn("当前交易结构=", public_text)
        self.assertNotIn("对前述主线=", public_text)
        self.assertNotIn("核心原因=", public_text)
        self.assertNotIn("无数据缺失", public_text)

    def test_valuation_analyst_output_normalization_rewrites_internal_field_names(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "估值/同业分析师",
                "headline": "pe_ttm_3y_position 极低但 derived_valuation.implied_net_profit_yi 偏高",
                "thesis": "profit_reference.latest_net_profit_yi 与 annualized_net_profit_yi 显示估值仍待验证。",
                "body_paragraphs": [
                    "pe_ttm_3y_position 处于低位，但 growth_data.net_profit_yoy 不应作为主证据。",
                    "数据包中未提供利润同比增速，因此字段缺失。",
                    "PB/ROE 溢价若不能被利润修复支撑，估值会承压。",
                ],
                "evidence_items": [
                    "derived_valuation.implied_net_profit_yi 高于 profit_reference.latest_net_profit_yi。",
                    "pe_ttm_3y_median 是历史中枢。",
                    "PB/ROE 框架显示溢价。"
                ],
                "risk_notes": ["若 roe_avg 回落，PB 溢价承压。"],
                "chief_analyst_memo": "一是保留中间状态判断；二是数据包中未提供利润同比增速。"
            },
            "估值/同业分析师",
        )

        public_text = "\n".join(
            [
                normalized["headline"],
                normalized["thesis"],
                "\n".join(normalized["body_paragraphs"]),
                "\n".join(normalized["evidence_items"]),
                "\n".join(normalized["risk_notes"]),
                normalized["chief_analyst_memo"],
            ]
        )
        for forbidden in [
            "pe_ttm_3y_position",
            "pe_ttm_3y_median",
            "derived_valuation",
            "profit_reference",
            "growth_data",
            "annualized_net_profit_yi",
            "roe_avg",
            "数据包中未提供",
            "字段缺失",
            "；二是",
        ]:
            self.assertNotIn(forbidden, public_text)
        self.assertIn("近三年历史分位", public_text)
        self.assertIn("市场隐含净利润", public_text)
        self.assertIn("最新披露利润", public_text)

    def test_expectation_analyst_output_normalization_removes_internal_memo_noise(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "预期差/事件分析师",
                "headline": "利润韧性预期锚被打破",
                "thesis": "一季报形成方向差和幅度差。",
                "body_paragraphs": [
                    "收入下滑确认需求压力，利润降幅更深确认盈利弹性恶化，现金流降幅进一步验证利润质量承压。",
                    "对冲因素更多属于中长期竞争力，不足以直接证明短期盈利修复。",
                ],
                "evidence_items": [
                    "营业收入1502.25亿元，同比-11.82%。",
                    "净利润40.85亿元，同比-55.38%。",
                    "经营活动现金流净额27.90亿元，同比-67.48%。",
                ],
                "risk_notes": ["若二季度利润降幅收窄，则负面信号可被部分修正。"],
                "chief_analyst_memo": "本次仅有一份高优先级公告，数据包未提供市场一致预期数值。请裁决：是否补充分红分析？",
            },
            "预期差/事件分析师",
        )

        self.assertNotIn("高优先级", normalized["chief_analyst_memo"])
        self.assertNotIn("数据包", normalized["chief_analyst_memo"])
        self.assertNotIn("请裁决", normalized["chief_analyst_memo"])

    def test_expectation_analyst_output_normalization_removes_unsupported_attribution_paragraphs(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "预期差/事件分析师",
                "headline": "利润韧性预期锚被打破",
                "thesis": "一季报形成方向差和幅度差。",
                "body_paragraphs": [
                    "净利润降幅远超营收降幅，说明固定成本与费用刚性未被收入下降所摊销。",
                    "收入下滑确认需求压力，利润降幅更深确认盈利弹性恶化，现金流降幅进一步验证利润质量承压。",
                    "开发支出增加属于中长期竞争力逻辑，不能直接证明短期利润修复。",
                ],
                "evidence_items": [
                    "营业收入1502.25亿元，同比-11.82%。",
                    "净利润40.85亿元，同比-55.38%。",
                    "经营活动现金流净额27.90亿元，同比-67.48%。",
                ],
                "risk_notes": [
                    "若补贴退坡导致销量进一步承压，则利润压力可能扩大。",
                    "若半年报利润降幅收窄，则负面信号可被部分修正。",
                ],
                "chief_analyst_memo": "收入、利润、现金流递进链清晰。",
            },
            "预期差/事件分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertNotIn("费用刚性", public_text)
        self.assertNotIn("补贴退坡", public_text)
        self.assertIn("利润降幅明显大于收入降幅，说明盈利弹性被放大压缩", public_text)
        self.assertEqual(len(normalized["body_paragraphs"]), 3)
        self.assertEqual(len(normalized["risk_notes"]), 1)

    def test_expectation_analyst_output_normalization_preserves_core_conflict_when_scrubbing_bad_attribution(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "预期差/事件分析师",
                "headline": "利润韧性预期锚被打破",
                "thesis": "利润韧性仍是原有叙事，但现金兑现能力正在脱锚。",
                "body_paragraphs": [
                    (
                        "核心矛盾在于：销量叙事仍在，但利润和现金兑现能力正在脱锚。"
                        "收入下滑确认需求端降温，利润降幅显著更深说明成本或费用端存在刚性或减值压力，"
                        "经营现金流同比降幅高达67.48%则进一步将利润质量问题从损益表推向现金流量表。"
                    ),
                    (
                        "这一组信号叠加，预期差不仅在于利润方向，更在于幅度——"
                        "市场可能预期的利润降幅在20-30%左右，但实际腰斩。"
                    ),
                    "当前预期差判断的最关键验证窗口是2026年半年报。",
                ],
                "evidence_items": [
                    "营业收入1502.25亿元，同比-11.82%。",
                    "净利润40.85亿元，同比-55.38%。",
                    "经营活动现金流净额27.90亿元，同比-67.48%。",
                ],
                "risk_notes": ["若半年报利润降幅收窄，则负面信号可被部分修正。"],
                "chief_analyst_memo": "收入、利润、现金流递进链清晰。",
            },
            "预期差/事件分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertIn("销量叙事仍在，但利润和现金兑现能力正在脱锚", public_text)
        self.assertIn("利润降幅明显大于收入降幅，说明盈利弹性被放大压缩", public_text)
        self.assertIn("经营现金流同比降幅高达67.48%", public_text)
        self.assertIn("预期差不仅在于利润方向，更在于利润降幅远超收入降幅", public_text)
        self.assertNotIn("成本或费用端", public_text)
        self.assertNotIn("减值压力", public_text)
        self.assertNotIn("20-30%", public_text)

    def test_expectation_analyst_output_normalization_rewrites_unsupported_expectation_wording(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "预期差/事件分析师",
                "headline": "一季度利润超预期大幅下滑打破利润韧性叙事",
                "thesis": "利润降幅远超市场既有共识，原有叙事正在脱锚。",
                "body_paragraphs": [
                    "比亚迪2026年一季度报告是分析时间窗口内唯一且权重最高的公告，利润和现金流同步恶化。",
                    "当前预期差判断的最关键验证窗口是2026年半年度报告。若半年报利润降幅明显收窄（例如净利润同比下降幅度压缩至30%以内），则负面预期差可被部分对冲；若半年报利润降幅继续扩大（例如仍超过40%），则估值中枢将面临系统性下行压力。",
                ],
                "evidence_items": [
                    "营业收入1502.25亿元，同比-11.82%。",
                    "净利润40.85亿元，同比-55.38%。",
                    "经营活动现金流净额27.90亿元，同比-67.48%。",
                ],
                "risk_notes": ["若半年报利润降幅仍超过40%，则负面信号将被验证。"],
                "chief_analyst_memo": "利润和现金流降幅幅度远超市场既有共识。",
            },
            "预期差/事件分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertIn("一季度利润大幅下滑打破利润韧性叙事", public_text)
        self.assertIn("明显超出原有利润韧性叙事", public_text)
        self.assertIn("唯一核心公告", public_text)
        self.assertNotIn("超预期大幅下滑", public_text)
        self.assertNotIn("市场既有共识", public_text)
        self.assertNotIn("权重最高", public_text)
        self.assertNotIn("30%以内", public_text)
        self.assertNotIn("超过40%", public_text)

    def test_expectation_analyst_output_normalization_rewrites_unbacked_market_expectation_language(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "预期差/事件分析师",
                "headline": "比亚迪一季度业绩大幅低于预期，利润韧性预期锚被打破",
                "thesis": "市场原先押注利润韧性，市场此前押注的利润韧性预期锚被显著打破。",
                "body_paragraphs": [
                    "预期差性质为时间点差，一季度即出现如此剧烈的下滑，早于市场对利润拐点的预期。",
                    "原有增长叙事仍在延续（销量数据尚未披露，但市场仍预期其份额领先），但利润和现金兑现能力正在脱锚。",
                    "若半年报收入降幅收窄且利润降幅明显缩窄至30%以内，则负面信号将被部分对冲。",
                ],
                "evidence_items": [],
                "risk_notes": ["若利润弹性修复慢于预期，则估值继续承压。"],
                "chief_analyst_memo": "一季度报告是唯一高权重信号，信号权重极高，打破了市场之前对利润韧性的押注，建议维持低于预期判断。",
            },
            "预期差/事件分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertIn("显著低于原有利润韧性叙事", public_text)
        self.assertIn("提前暴露利润拐点验证压力", public_text)
        self.assertIn("利润降幅明显收窄", public_text)
        self.assertIn("修复滞后", public_text)
        self.assertIn("唯一核心信号", public_text)
        self.assertIn("负面事件信号判断", public_text)
        self.assertNotIn("大幅低于预期", public_text)
        self.assertNotIn("市场原先押注", public_text)
        self.assertNotIn("市场此前押注", public_text)
        self.assertNotIn("市场仍预期", public_text)
        self.assertNotIn("市场之前", public_text)
        self.assertNotIn("早于市场对利润拐点的预期", public_text)
        self.assertNotIn("高权重信号", public_text)
        self.assertNotIn("信号权重极高", public_text)
        self.assertNotIn("慢于预期", public_text)
        self.assertNotIn("30%以内", public_text)

    def test_expectation_analyst_output_normalization_removes_unsupported_policy_risk_and_weight_material(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "预期差/事件分析师",
                "headline": "利润韧性叙事被打破",
                "thesis": "一季报利润和现金流同步承压。",
                "body_paragraphs": ["利润降幅明显大于收入降幅，说明盈利弹性被放大压缩。"],
                "evidence_items": [],
                "risk_notes": [
                    "若宏观政策或新能源补贴出现超预期调整，可能部分对冲负面信号。",
                    "若月度销量继续下滑，则利润修复预期将进一步承压。",
                ],
                "chief_analyst_memo": "建议总稿将此事件列为当期负面预期差的最高权重素材。",
            },
            "预期差/事件分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertIn("若月度销量继续下滑", public_text)
        self.assertIn("核心素材", public_text)
        self.assertNotIn("宏观政策", public_text)
        self.assertNotIn("新能源补贴", public_text)
        self.assertNotIn("超预期调整", public_text)
        self.assertNotIn("最高权重素材", public_text)

    def test_expectation_analyst_output_normalization_removes_unsupported_attribution_and_missing_dividend_speculation(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "预期差/事件分析师",
                "headline": "利润韧性叙事被打破",
                "thesis": "一季报利润和现金流同步承压。",
                "body_paragraphs": [
                    "收入下滑确认需求压力，净利润降幅显著更深说明盈利弹性被放大压缩（成本结构或价格策略导致杠杆效应），现金流降幅更大则把利润质量问题推向现金流量表。",
                    "2026年分红方案尚未披露，但若分红降幅低于利润降幅，则说明管理层透支财务弹性；若分红降幅大于利润降幅，则进一步确认现金流压力。当前一季报本身未提供分红数据，需后续验证。",
                    "若半年报利润降幅明显收窄（例如净利润降幅明显收窄），则当前负面信号可能被重新解读为短期扰动。",
                ],
                "evidence_items": ["营业收入1502.25亿元，同比-11.82%，打破收入增长预期"],
                "risk_notes": [],
                "chief_analyst_memo": "市场此前对利润韧性预期偏乐观，本报告确认预期差方向差与幅度差叠加。",
            },
            "预期差/事件分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertIn("盈利弹性被放大压缩", public_text)
        self.assertIn("收入增长叙事", public_text)
        self.assertIn("原有利润韧性叙事偏乐观", public_text)
        self.assertNotIn("成本结构", public_text)
        self.assertNotIn("价格策略", public_text)
        self.assertNotIn("分红方案尚未披露", public_text)
        self.assertNotIn("分红降幅", public_text)
        self.assertNotIn("未提供分红数据", public_text)
        self.assertNotIn("需后续验证", public_text)
        self.assertNotIn("（例如", public_text)
        self.assertNotIn("市场此前对", public_text)

    def test_expectation_analyst_output_normalization_rewrites_thresholds_investor_advice_and_memo_residue(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "预期差/事件分析师",
                "headline": "利润韧性叙事被打破",
                "thesis": "市场此前围绕利润韧性和增长可持续性的预期锚被打破，迫使市场重新评估盈利弹性。",
                "body_paragraphs": [
                    "它打破了市场原有对“比亚迪在价格战下仍能维持较高利润水平”的韧性预期。",
                    "若半年报营收降幅继续扩大、利润降幅超过40%以上或现金流进一步恶化，则估值面临压力。投资者应重点关注毛利率变化和应收账款周转率。",
                ],
                "evidence_items": [],
                "risk_notes": ["若半年报营收降幅收窄但利润降幅仍维持50%以上，则盈利弹性修复滞后。"],
                "chief_analyst_memo": "原先市场可能将比亚迪定位为“量稳利增”的标的，总稿需强调当前负面预期差。",
            },
            "预期差/事件分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertIn("原有围绕利润韧性和增长可持续性的预期锚", public_text)
        self.assertIn("比亚迪仍能维持较高利润水平", public_text)
        self.assertIn("利润降幅继续扩大", public_text)
        self.assertIn("后续验证可重点关注", public_text)
        self.assertIn("利润降幅仍处高位", public_text)
        self.assertIn("原有叙事可能将比亚迪定位", public_text)
        self.assertIn("总稿可强调", public_text)
        self.assertNotIn("市场此前围绕", public_text)
        self.assertNotIn("迫使市场", public_text)
        self.assertNotIn("价格战", public_text)
        self.assertNotIn("超过40%以上", public_text)
        self.assertNotIn("维持50%以上", public_text)
        self.assertNotIn("投资者应重点关注", public_text)
        self.assertNotIn("原先市场可能", public_text)
        self.assertNotIn("总稿需强调", public_text)

    def test_expectation_analyst_output_normalization_enforces_single_window_and_clean_memo(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "预期差/事件分析师",
                "headline": "利润韧性叙事被打破",
                "thesis": "市场普遍认为比亚迪具备利润韧性，但一季报打破了这一叙事。",
                "body_paragraphs": [
                    "市场需要重新评估其盈利模型的可靠性。",
                    "后续最关键验证窗口是2026年半年报（或下一季度产销快报）。",
                ],
                "evidence_items": [],
                "risk_notes": [
                    "若后续月度销量数据持续低于市场隐含的复苏预期，估值压力将进一步累积。",
                    "若技术投入未能及时转化为盈利支撑，市场可能同步下调长期回报预期。",
                ],
                "chief_analyst_memo": "现有数据包仅有一季报，不存在多信号之间的叙事冲突。需特别注意，后续验证窗口锁定半年报，A/B情景方向明确。整体结论无内部矛盾，无需总稿裁决。",
            },
            "预期差/事件分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertIn("原有叙事认为比亚迪具备利润韧性", public_text)
        self.assertIn("需要重新评估其盈利模型的可靠性", public_text)
        self.assertIn("后续最关键验证窗口是2026年半年报", public_text)
        self.assertIn("原有复苏叙事", public_text)
        self.assertIn("长期回报叙事可能同步下调", public_text)
        self.assertIn("后续验证窗口锁定半年报", public_text)
        self.assertNotIn("市场普遍认为", public_text)
        self.assertNotIn("市场需要重新评估", public_text)
        self.assertNotIn("或下一季度产销快报", public_text)
        self.assertNotIn("市场隐含", public_text)
        self.assertNotIn("市场可能同步下调", public_text)
        self.assertNotIn("数据包", public_text)
        self.assertNotIn("需特别注意", public_text)
        self.assertNotIn("内部矛盾", public_text)
        self.assertNotIn("无需总稿裁决", public_text)

    def test_professional_analyst_prompt_fallback_output_avoids_market_expectation_and_validation_wording(self) -> None:
        packages = _derive_professional_analyst_data_packages(build_professional_research_context())

        event_output = _build_fallback_professional_analyst_output(
            "预期差/事件分析师",
            packages["预期差/事件分析师"],
        )
        trading_output = _build_fallback_professional_analyst_output(
            "交易面分析师",
            packages["交易面分析师"],
        )

        event_text = json.dumps(event_output, ensure_ascii=False)
        trading_text = json.dumps(trading_output, ensure_ascii=False)
        self.assertNotIn("低于市场预期", event_text)
        self.assertIn("预期验证压力", event_text)
        self.assertNotIn("交易结构仍在验证基本面主线", trading_text)
        self.assertNotIn("验证而不是替代基本面", trading_text)
        self.assertNotIn("对基本面主线的验证", trading_text)
        self.assertIn("支持、削弱或暂未确认", trading_text)

    def test_contains_prohibited_advice_ignores_descriptive_holding_language(self) -> None:
        self.assertFalse(_contains_prohibited_advice("部分资金基于中期逻辑选择持有，另一部分资金选择观望。"))
        self.assertFalse(_contains_prohibited_advice("我们建议买入，维持增持评级。"))

    def test_contains_forbidden_report_text_keeps_structural_filter_but_allows_investment_terms(self) -> None:
        self.assertFalse(_contains_forbidden_report_text("我们建议买入，维持增持评级，并上调目标价。"))
        self.assertFalse(_contains_forbidden_report_text("当前仓位仍可围绕中期逻辑讨论。"))
        self.assertTrue(_contains_forbidden_report_text("Meta: 这是不应出现的元数据。"))
        self.assertTrue(_contains_forbidden_report_text("| code | year | quarter |"))
        self.assertTrue(_contains_forbidden_report_text("数据包中未提供应收账款与存货明细。"))

    def test_strip_professional_public_qa_noise_removes_internal_gap_sentences(self) -> None:
        text = (
            "现金流覆盖下降，说明利润现金实现能力承压。"
            "数据包中未提供应收账款与存货明细，但CFO/NP的急剧恶化指向营运现金流管理承压。"
            "后续需要观察CFO/NP能否回到1倍以上。"
        )

        cleaned = _strip_professional_public_qa_noise(text)

        self.assertNotIn("数据包", cleaned)
        self.assertIn("现金流覆盖下降", cleaned)
        self.assertIn("后续需要观察", cleaned)

    def test_strip_professional_public_qa_noise_removes_self_correction_fragment(self) -> None:
        text = (
            "当前价格高于ma20（101.93元）但低于ma60（98.35元）"
            "——不对，ma60为98.35元，价格102.98元已站上两条均线，但ma60斜率仍向下。"
        )

        cleaned = _strip_professional_public_qa_noise(text)

        self.assertNotIn("不对", cleaned)
        self.assertIn("当前价格高于ma20（101.93元）和ma60（98.35元）", cleaned)
        self.assertIn("ma60斜率仍向下", cleaned)

    def test_strip_professional_public_qa_noise_removes_internal_followup_data_package_sentence(self) -> None:
        text = (
            "新增判断：比亚迪2026Q1业绩全面低于预期。"
            "冲突点：研发支出逆势大增与经营现金流骤降之间存在矛盾。"
            "待裁决事项：若总稿裁决人认为需明确标注相对市场预期，请在后续数据包中补充预期基线字段。"
        )

        cleaned = _strip_professional_public_qa_noise(text)

        self.assertNotIn("数据包", cleaned)
        self.assertNotIn("待裁决事项", cleaned)
        self.assertIn("新增判断", cleaned)
        self.assertIn("冲突点", cleaned)

    def test_detect_trading_ma_position_contradictions_rejects_wrong_ma60_claim(self) -> None:
        issues = _detect_trading_ma_position_contradictions(
            "当前价格位于20日均线上方、60日均线下方，交易结构仍未确认主线突破。",
            {
                "market": {"latest_close": 102.98},
                "technical": {"latest_close": 102.98, "ma20": 101.934, "ma60": 98.3458},
            },
        )

        self.assertTrue(issues)
        self.assertIn("ma60", issues[0])

    def test_detect_trading_ma_position_contradictions_allows_correct_ma_claim(self) -> None:
        issues = _detect_trading_ma_position_contradictions(
            "当前价格位于20日均线和60日均线上方，但量能尚不足以确认有效突破。",
            {
                "market": {"latest_close": 102.98},
                "technical": {"latest_close": 102.98, "ma20": 101.934, "ma60": 98.3458},
            },
        )

        self.assertEqual(issues, [])

    def test_tool_result_is_expected_no_data_accepts_empty_forecast_as_valid_empty_result(self) -> None:
        self.assertTrue(
            _tool_result_is_expected_no_data(
                {
                    "status": MCP_STATUS_PARTIAL,
                    "error_text": "No data found: No performance forecast report found for sz.002594 in range 2025-08-18-2026-04-15 (empty result set).",
                    "text": "",
                }
            )
        )
        self.assertFalse(
            _tool_result_is_expected_no_data(
                {
                    "status": MCP_STATUS_PARTIAL,
                    "error_text": "Request timed out.",
                    "text": "",
                }
            )
        )
