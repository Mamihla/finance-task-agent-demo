from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from tools.professional_research_tool import professional_research

GOLDEN_CASE_QUERY = "请给我做一份比亚迪专业研报分析，重点做同业比较、预期差和核心驱动拆解。"


def assert_no_debug_fields(test_case: unittest.TestCase, value: object) -> None:
    forbidden_keys = {"professional_research_debug", "debug_payload", "prompt", "raw_llm_text", "raw_payload"}
    if isinstance(value, dict):
        for key, item in value.items():
            test_case.assertNotIn(key, forbidden_keys)
            assert_no_debug_fields(test_case, item)
    elif isinstance(value, list):
        for item in value:
            assert_no_debug_fields(test_case, item)


class ProfessionalResearchToolTests(unittest.TestCase):
    def test_professional_research_returns_json_string_with_backend_payload(self) -> None:
        original_source_report_markdown = (
            "  # 比亚迪**专业研报原稿**\n\n\n"
            "## 核心结论\n"
            "quality_gaps：未通过质检，仅可低可信参考。\n\n"
            "| 项目 | 值 |\n"
            "| --- | --- |\n"
            "| ROE | 维持高位 |\n\n"
            "正文不满足 2-3 段，thesis 过短。\n"
        )
        backend_payload = {
            "status": "ok",
            "company_name": "比亚迪",
            "stock_code": "sz.002594",
            "latest_trading_date": "2026-04-13",
            "analysis_timeframe": "2026-03-01 至 2026-04-13",
            "analysis_source": "a-share-mcp / Baostock",
            "analysis_type": "professional_research",
            "chief_report": {
                "summary": "专业研报综合判断认为，公司当前具备继续跟踪价值，但不构成投资建议。",
                "sections": [
                    {"title": "核心结论", "body": "综合判断仍偏积极。"},
                    {"title": "预期差", "body": "事件催化仍以业绩披露为主。"},
                    {"title": "盈利分析", "body": "经营质量维持稳健。"},
                    {"title": "估值定位", "body": "估值仍需与同业分位联动观察。"},
                    {"title": "交易结构", "body": "交易结构尚可，但仍需继续验证。"},
                    {"title": "风险与验证点", "body": "后续需跟踪订单兑现与交易热度。"},
                ],
                "conflict_adjudication_summary": {
                    "main_thesis": "公司当前仍具继续跟踪价值，但不构成投资建议。",
                    "main_thesis_rationale": "裁决优先级按前瞻经营数据、绝对规模数据和完整多维数据链排序。",
                    "conflict_resolutions": [
                        {
                            "conflict_id": "C1",
                            "decision": "站基本面分析师",
                            "rationale": "现金流质量改善与经营稳健可以并存。",
                            "new_conflicts_found": None,
                            "report_structure": {
                                "winner_content": "盈利质量改善的结构性解释。",
                                "loser_content": "被降级的表述保留为风险提示。",
                                "level": "第二层级",
                            },
                        }
                    ],
                    "content_plan": {
                        "headline": "专业研报总稿",
                        "section_order": [
                            "核心结论",
                            "预期差",
                            "盈利分析",
                            "估值定位",
                            "交易结构",
                            "风险与验证点",
                        ],
                        "key_risk_notes": [
                            "后续继续跟踪订单兑现与交易热度。",
                        ],
                    },
                },
            },
            "analyst_outputs": [
                {
                    "analyst_role": "基本面分析师",
                    "headline": "基本面结论维持重点跟踪",
                    "thesis": "基本面判断明确，当前仍需结合后续验证。",
                    "body_paragraphs": ["段落一", "段落二"],
                    "evidence_items": ["证据一", "证据二", "证据三"],
                    "risk_notes": ["若需求低于预期，则盈利兑现可能放缓。"],
                    "chief_analyst_memo": "需跟踪现金流质量。",
                    "debug_payload": {
                        "prompt": "完整 analyst prompt",
                        "raw_llm_text": "{\"analyst_role\":\"基本面分析师\"}",
                        "raw_payload": {"analyst_role": "基本面分析师"},
                    },
                }
            ],
            "analyst_data_packages": {"基本面分析师": {"financial_facts": ["ROE 维持高位。"]}},
            "comparable_companies": [
                {
                    "code": "sz.300750",
                    "name": "宁德时代",
                    "industry": "新能源整车",
                    "pe_ttm": 24.6,
                    "pb_mrq": 4.3,
                    "roe_avg": 18.4,
                    "change_20d": 8.1,
                },
                {
                    "code": "sh.601633",
                    "name": "长城汽车",
                    "industry": "新能源整车",
                    "pe_ttm": 19.2,
                    "pb_mrq": 2.2,
                    "roe_avg": 13.8,
                    "change_20d": 5.4,
                },
            ],
            "render_payload": {
                "analyst_cards": [
                    {
                        "analyst_key": "fundamental",
                        "display_order": 1,
                        "analyst_role": "基本面分析师",
                        "debug_payload": {"prompt": "card prompt", "raw_llm_text": "card raw"},
                    },
                    {"analyst_key": "valuation_peer", "display_order": 2, "analyst_role": "估值/同业分析师"},
                    {"analyst_key": "expectation_event", "display_order": 3, "analyst_role": "预期差/事件分析师"},
                    {"analyst_key": "trading", "display_order": 4, "analyst_role": "交易面分析师"},
                ],
                "chief_report_card": {
                    "type": "chief_report_card",
                    "title": "比亚迪研报总览",
                    "company_name": "比亚迪",
                    "signal_direction": "positive",
                    "signal_label": "偏多",
                    "summary": "综合判断仍偏积极。",
                    "key_numbers_strip": [
                        {"metric_key": "net_profit_yoy", "label": "归母净利同比", "value": -18.82, "unit": "%", "value_display": "-18.82%", "period": "2025Q4", "description": "盈利承压"},
                        {"metric_key": "latest_pe_ttm", "label": "PE(TTM)", "value": 30.5, "unit": "倍", "value_display": "30.5倍", "period": "最新", "description": "历史分位68%"},
                        {"metric_key": "sales_yoy", "label": "累计销量同比", "value": -20.0, "unit": "%", "value_display": "-20.00%", "period": "2026-04-13", "description": "2026Q1"},
                        {"metric_key": "change_20d", "label": "近20日涨幅", "value": 2.6, "unit": "%", "value_display": "2.60%", "period": "最新", "description": "弱反弹"},
                    ],
                },
                "chief_report_block": {
                    "type": "chief_report",
                    "title": "总稿",
                    "sections": [
                        {
                            "section_key": "executive_conclusion",
                            "display_order": 1,
                            "title": "核心结论",
                            "body": "综合判断仍偏积极。",
                            "source_analyst_roles": ["基本面分析师"],
                            "related_conflict_ids": ["C1"],
                            "evidence_items": [
                                {
                                    "evidence_id": "executive_conclusion-e1",
                                    "text": "基本面分析师 evidence_items: ROE 维持高位。",
                                    "source": "section_reasoning",
                                    "analyst_role": "基本面分析师",
                                    "conflict_id": "C1",
                                }
                            ],
                        },
                        {"section_key": "expectation_gap", "display_order": 2, "title": "预期差", "body": "事件催化仍以业绩披露为主。", "source_analyst_roles": ["预期差/事件分析师"], "related_conflict_ids": []},
                        {"section_key": "earnings_analysis", "display_order": 3, "title": "盈利分析", "body": "经营质量维持稳健。", "source_analyst_roles": ["基本面分析师"], "related_conflict_ids": []},
                        {"section_key": "valuation_positioning", "display_order": 4, "title": "估值定位", "body": "估值仍需与同业分位联动观察。", "source_analyst_roles": ["估值/同业分析师"], "related_conflict_ids": []},
                        {"section_key": "trading_structure", "display_order": 5, "title": "交易结构", "body": "交易结构尚可，但仍需继续验证。", "source_analyst_roles": ["交易面分析师"], "related_conflict_ids": []},
                        {"section_key": "risks_and_validation", "display_order": 6, "title": "风险与验证点", "body": "后续需跟踪订单兑现与交易热度。", "source_analyst_roles": ["基本面分析师", "交易面分析师"], "related_conflict_ids": []},
                    ],
                    "report_markdown": "# 比亚迪专业研报\n\n## 核心结论\n综合判断仍偏积极。",
                    "source_report_markdown": original_source_report_markdown,
                },
                "conflict_adjudication_summary": [
                    {
                        "conflict_id": "C1",
                        "severity": "high",
                        "adjudication_status": "resolved",
                        "decision": "站基本面分析师，现金流质量改善作为第二层级保留。",
                        "impacted_analyst_roles": ["基本面分析师", "预期差/事件分析师"],
                        "impacted_section_keys": ["earnings_analysis", "risks_and_validation"],
                        "parties": [
                            {
                                "role": "基本面分析师",
                                "dimension": "基本面分析师",
                                "signal": "现金流质量改善",
                                "evidence_items": ["基本面分析师 evidence_items: ROE 维持高位。"],
                            },
                            {
                                "role": "预期差/事件分析师",
                                "dimension": "预期差/事件分析师",
                                "signal": "事件兑现仍需验证",
                                "evidence_items": ["预期差/事件分析师 evidence_items: 催化仍待兑现。"],
                            },
                        ],
                        "resolution": {
                            "decision_type": "采纳",
                            "decision": "站基本面分析师，现金流质量改善作为第二层级保留。",
                            "evidence_basis": ["基本面分析师 evidence_items: ROE 维持高位。"],
                            "judgment": "基本面证据权重更高。",
                            "conclusion": "公开结论保留盈利质量主线。",
                            "confidence_boundary": "后续公告不兑现则降低置信度。",
                        },
                        "impacted_sections": [
                            {"section_key": "earnings_analysis", "title": "盈利分析"},
                            {"section_key": "risks_and_validation", "title": "风险与验证点"},
                        ],
                    }
                ],
                "cards": [],
                "display_blocks": [],
            },
            "mcp_runtime_status": "ok",
            "mcp_missing_tools": [],
            "professional_research_debug": {
                "latency_breakdown": {
                    "data_collection": {"target_seconds": 1.0, "event_seconds": 2.0, "peers_seconds": 3.0},
                    "analysts": {
                        "fundamental_seconds": 4.0,
                        "valuation_seconds": 5.0,
                        "expectation_seconds": 6.0,
                        "trading_seconds": 7.0,
                    },
                    "chief": {
                        "step1_seconds": 8.0,
                        "step2_seconds": 9.0,
                        "step2_repair_seconds": 0.0,
                        "step3_seconds": 10.0,
                        "step3_repair_seconds": 0.0,
                        "prompt": "should not leak",
                    },
                    "render_seconds": 0.5,
                    "raw_llm_text": "should not leak",
                },
                "analyst_runs": [
                    {
                        "analyst_role": "基本面分析师",
                        "prompt": "完整 analyst prompt",
                        "raw_llm_text": "{\"analyst_role\":\"基本面分析师\"}",
                        "raw_payload": {"analyst_role": "基本面分析师"},
                    }
                ]
            },
        }

        with patch(
            "tools.professional_research_tool.build_professional_research_report",
            return_value=backend_payload,
        ):
            raw_result = professional_research(GOLDEN_CASE_QUERY)

        payload = json.loads(raw_result)
        expected_render_keys = [
            "analyst_cards",
            "cards",
            "chief_report_block",
            "chief_report_card",
            "conflict_adjudication_summary",
            "display_blocks",
        ]
        self.assertEqual(payload["tool_name"], "professional_research")
        self.assertTrue(payload["success"])
        self.assertEqual(payload["tool_status"], "ok")
        self.assertIn("比亚迪", payload["planner_observation"])
        self.assertEqual(payload["latency_breakdown"]["data_collection"]["target_seconds"], 1.0)
        self.assertEqual(payload["latency_breakdown"]["chief"]["step3_seconds"], 10.0)
        self.assertNotIn("prompt", payload["latency_breakdown"]["chief"])
        self.assertNotIn("raw_llm_text", payload["latency_breakdown"])
        self.assertIn("1. 核心结论", payload["evidence_payload"]["answer_text"])
        self.assertEqual(payload["analysis_payload"]["company_name"], "比亚迪")
        self.assertEqual(payload["analysis_payload"]["chief_report"]["sections"][0]["title"], "核心结论")
        self.assertEqual(
            payload["analysis_payload"]["chief_report"]["conflict_adjudication_summary"]["content_plan"]["section_order"],
            [
                "核心结论",
                "预期差",
                "盈利分析",
                "估值定位",
                "交易结构",
                "风险与验证点",
            ],
        )
        self.assertIn("analyst_outputs", payload["analysis_payload"])
        self.assertEqual(len(payload["analysis_payload"]["render_payload"]["analyst_cards"]), 4)
        self.assertEqual(payload["analysis_payload"]["render_payload"]["chief_report_card"]["title"], "比亚迪研报总览")
        self.assertEqual(payload["analysis_payload"]["render_payload"]["chief_report_card"]["type"], "chief_report_card")
        self.assertEqual(payload["analysis_payload"]["render_payload"]["chief_report_card"]["company_name"], "比亚迪")
        self.assertEqual(payload["analysis_payload"]["render_payload"]["chief_report_card"]["signal_direction"], "positive")
        self.assertEqual(payload["analysis_payload"]["render_payload"]["chief_report_card"]["signal_label"], "偏多")
        self.assertEqual(
            [item["metric_key"] for item in payload["analysis_payload"]["render_payload"]["chief_report_card"]["key_numbers_strip"][:4]],
            ["net_profit_yoy", "latest_pe_ttm", "sales_yoy", "change_20d"],
        )
        self.assertEqual(
            [item["description"] for item in payload["analysis_payload"]["render_payload"]["chief_report_card"]["key_numbers_strip"][:4]],
            ["盈利承压", "历史分位68%", "2026Q1", "弱反弹"],
        )
        self.assertEqual(
            payload["analysis_payload"]["render_payload"]["analyst_cards"][0]["analyst_key"],
            "fundamental",
        )
        self.assertEqual(
            payload["analysis_payload"]["render_payload"]["analyst_cards"][0]["display_order"],
            1,
        )
        self.assertEqual(len(payload["analysis_payload"]["render_payload"]["chief_report_block"]["sections"]), 6)
        self.assertEqual(
            payload["analysis_payload"]["render_payload"]["chief_report_block"]["sections"][0]["section_key"],
            "executive_conclusion",
        )
        self.assertEqual(
            payload["analysis_payload"]["render_payload"]["chief_report_block"]["sections"][0]["display_order"],
            1,
        )
        self.assertEqual(
            payload["analysis_payload"]["render_payload"]["chief_report_block"]["sections"][0]["evidence_items"][0]["text"],
            "基本面分析师 evidence_items: ROE 维持高位。",
        )
        self.assertIn(
            "# 比亚迪专业研报",
            payload["analysis_payload"]["render_payload"]["chief_report_block"]["report_markdown"],
        )
        self.assertIn(
            "\n\n## 核心结论\n",
            payload["analysis_payload"]["render_payload"]["chief_report_block"]["report_markdown"],
        )
        self.assertEqual(
            payload["analysis_payload"]["render_payload"]["chief_report_block"]["source_report_markdown"],
            original_source_report_markdown,
        )
        self.assertEqual(
            [section["title"] for section in payload["analysis_payload"]["render_payload"]["chief_report_block"]["sections"]],
            [
                "核心结论",
                "预期差",
                "盈利分析",
                "估值定位",
                "交易结构",
                "风险与验证点",
            ],
        )
        self.assertEqual(len(payload["analysis_payload"]["render_payload"]["conflict_adjudication_summary"]), 1)
        self.assertEqual(
            payload["analysis_payload"]["render_payload"]["conflict_adjudication_summary"][0]["conflict_id"],
            "C1",
        )
        self.assertEqual(
            payload["analysis_payload"]["render_payload"]["conflict_adjudication_summary"][0]["parties"][0]["role"],
            "基本面分析师",
        )
        self.assertEqual(
            payload["analysis_payload"]["render_payload"]["conflict_adjudication_summary"][0]["resolution"]["judgment"],
            "基本面证据权重更高。",
        )
        self.assertEqual(
            payload["analysis_payload"]["render_payload"]["conflict_adjudication_summary"][0]["impacted_sections"][0]["title"],
            "盈利分析",
        )
        self.assertEqual(sorted(payload["analysis_payload"]["render_payload"].keys()), expected_render_keys)
        self.assertNotIn("debug_render_payload", payload["analysis_payload"])
        self.assertNotIn("professional_research_debug", payload["analysis_payload"])
        assert_no_debug_fields(self, payload["analysis_payload"])
        self.assertNotIn("failed_analysts", payload["analysis_payload"])
        self.assertNotIn("quality_gaps", payload["analysis_payload"]["chief_report"])
        self.assertNotIn("status", payload["analysis_payload"]["render_payload"]["analyst_cards"][0])

    def test_professional_research_hides_internal_qa_text_from_public_copy(self) -> None:
        backend_payload = {
            "status": "ok",
            "company_name": "比亚迪",
            "stock_code": "sz.002594",
            "latest_trading_date": "2026-04-13",
            "analysis_timeframe": "2026-03-01 至 2026-04-13",
            "analysis_source": "a-share-mcp / Baostock",
            "analysis_type": "professional_research",
            "chief_report": {
                "summary": "quality_gaps：未通过质检，仅可低可信参考。",
                "sections": [
                    {"title": "核心结论", "body": "综合判断仍偏积极。\n结构化跟踪为主，thesis 过短。"},
                    {"title": "预期差", "body": "事件催化仍以业绩披露为主。"},
                    {"title": "盈利分析", "body": "经营质量维持稳健。\nquality_gaps：内部质检结论。"},
                    {"title": "估值定位", "body": "估值仍需与同业分位联动观察。"},
                    {"title": "交易结构", "body": "交易结构尚可，但仍需继续验证。"},
                    {"title": "风险与验证点", "body": "后续仍需结合披露继续验证。\n正文不满足 2-3 段，低可信参考。"},
                ],
                "writer_mode": "llm",
                "conflict_adjudication_summary": {
                    "main_thesis": "综合判断仍偏积极。",
                    "main_thesis_rationale": "quality_gaps：未通过质检，仅可低可信参考。",
                    "conflict_resolutions": [],
                    "content_plan": {
                        "headline": "首席分析师总稿",
                        "section_order": [
                            "核心结论",
                            "预期差",
                            "盈利分析",
                            "估值定位",
                            "交易结构",
                            "风险与验证点",
                        ],
                        "key_risk_notes": ["正文不满足 2-3 段，低可信参考。"],
                    },
                },
            },
            "analyst_outputs": [
                {
                    "analyst_role": "基本面分析师",
                    "headline": "基本面结论维持重点跟踪",
                    "thesis": "基本面判断明确，当前仍需结合后续验证。",
                    "body_paragraphs": ["段落一", "段落二"],
                    "evidence_items": ["证据一", "证据二", "证据三"],
                    "risk_notes": ["若需求低于预期，则盈利兑现可能放缓。"],
                    "chief_analyst_memo": "需跟踪现金流质量。",
                }
            ],
            "analyst_data_packages": {"基本面分析师": {"financial_facts": ["ROE 维持高位。"]}},
            "comparable_companies": [
                {
                    "code": "sz.300750",
                    "name": "宁德时代",
                    "industry": "新能源整车",
                    "pe_ttm": 24.6,
                    "pb_mrq": 4.3,
                    "roe_avg": 18.4,
                    "change_20d": 8.1,
                },
                {
                    "code": "sh.601633",
                    "name": "长城汽车",
                    "industry": "新能源整车",
                    "pe_ttm": 19.2,
                    "pb_mrq": 2.2,
                    "roe_avg": 13.8,
                    "change_20d": 5.4,
                },
            ],
            "render_payload": {
                "analyst_cards": [
                    {
                        "analyst_key": "fundamental",
                        "display_order": 1,
                        "analyst_role": "基本面分析师",
                        "headline": "基本面结论维持重点跟踪",
                        "thesis": "基本面判断明确，当前仍需结合后续验证。",
                    },
                ],
                "chief_report_card": {
                    "type": "chief_report_card",
                    "title": "比亚迪研报总览",
                    "company_name": "比亚迪",
                    "signal_direction": "positive",
                    "signal_label": "偏多",
                    "summary": "quality_gaps：未通过质检，仅可低可信参考。",
                    "key_numbers_strip": [],
                },
                "chief_report_block": {
                    "type": "chief_report",
                    "title": "总稿",
                    "sections": [
                        {"section_key": "executive_conclusion", "display_order": 1, "title": "核心结论", "body": "综合判断仍偏积极。\n结构化跟踪为主，thesis 过短。", "source_analyst_roles": ["基本面分析师"], "related_conflict_ids": []},
                        {"section_key": "expectation_gap", "display_order": 2, "title": "预期差", "body": "事件催化仍以业绩披露为主。", "source_analyst_roles": ["预期差/事件分析师"], "related_conflict_ids": []},
                        {"section_key": "earnings_analysis", "display_order": 3, "title": "盈利分析", "body": "经营质量维持稳健。\nquality_gaps：内部质检结论。", "source_analyst_roles": ["基本面分析师"], "related_conflict_ids": []},
                        {"section_key": "valuation_positioning", "display_order": 4, "title": "估值定位", "body": "估值仍需与同业分位联动观察。", "source_analyst_roles": ["估值/同业分析师"], "related_conflict_ids": []},
                        {"section_key": "trading_structure", "display_order": 5, "title": "交易结构", "body": "交易结构尚可，但仍需继续验证。", "source_analyst_roles": ["交易面分析师"], "related_conflict_ids": []},
                        {"section_key": "risks_and_validation", "display_order": 6, "title": "风险与验证点", "body": "后续仍需结合披露继续验证。\n正文不满足 2-3 段，低可信参考。", "source_analyst_roles": ["基本面分析师"], "related_conflict_ids": []},
                    ],
                },
                "conflict_adjudication_summary": [
                    {
                        "conflict_id": "C1",
                        "severity": "medium",
                        "adjudication_status": "resolved",
                        "decision": "quality_gaps：内部质检结论，应保留盈利分析主线。",
                        "impacted_analyst_roles": ["基本面分析师"],
                        "impacted_section_keys": ["earnings_analysis"],
                    }
                ],
                "cards": [],
                "display_blocks": [],
            },
            "mcp_runtime_status": "ok",
            "mcp_missing_tools": [],
        }

        with patch(
            "tools.professional_research_tool.build_professional_research_report",
            return_value=backend_payload,
        ):
            raw_result = professional_research(GOLDEN_CASE_QUERY)

        payload = json.loads(raw_result)
        answer_text = payload["evidence_payload"]["answer_text"]
        public_render = payload["analysis_payload"]["render_payload"]

        self.assertNotIn("quality_gaps", answer_text)
        self.assertNotIn("未通过质检", answer_text)
        self.assertNotIn("低可信参考", answer_text)
        self.assertNotIn("thesis 过短", answer_text)
        self.assertNotIn("正文不满足 2-3 段", answer_text)
        self.assertNotIn("结构化跟踪为主", answer_text)
        self.assertEqual(
            payload["analysis_payload"]["chief_report"]["conflict_adjudication_summary"]["content_plan"]["section_order"],
            [
                "核心结论",
                "预期差",
                "盈利分析",
                "估值定位",
                "交易结构",
                "风险与验证点",
            ],
        )
        self.assertNotIn("未通过质检", public_render["chief_report_card"]["summary"])
        self.assertEqual(public_render["chief_report_card"]["company_name"], "比亚迪")
        self.assertEqual(public_render["chief_report_card"]["signal_direction"], "positive")
        self.assertEqual(public_render["chief_report_card"]["signal_label"], "偏多")
        self.assertEqual(len(public_render["chief_report_block"]["sections"]), 6)
        self.assertNotIn("thesis 过短", public_render["chief_report_block"]["sections"][0]["body"])
        self.assertNotIn("quality_gaps", public_render["chief_report_block"]["sections"][1]["body"])
        self.assertNotIn("正文不满足 2-3 段", public_render["chief_report_block"]["sections"][5]["body"])
        self.assertEqual(public_render["chief_report_block"]["sections"][0]["section_key"], "executive_conclusion")
        self.assertEqual(public_render["analyst_cards"][0]["analyst_key"], "fundamental")
        self.assertEqual(public_render["analyst_cards"][0]["display_order"], 1)
        self.assertNotIn("quality_gap", public_render["analyst_cards"][0])
        self.assertEqual(len(public_render["conflict_adjudication_summary"]), 1)
        self.assertNotIn("quality_gaps", public_render["conflict_adjudication_summary"][0]["decision"])
        self.assertNotIn("quality_gaps", payload["analysis_payload"]["chief_report"])

    def test_professional_research_out_of_scope_payload_keeps_non_rendering_contract(self) -> None:
        payload = json.loads(professional_research("请给我比亚迪的买入建议和目标价"))

        self.assertFalse(payload["success"])
        self.assertEqual(payload["tool_name"], "professional_research")
        self.assertEqual(payload["tool_status"], "out_of_scope")
        self.assertEqual(payload["analysis_payload"]["company_name"], "比亚迪")
        render_payload = payload["analysis_payload"]["render_payload"]
        self.assertEqual(
            sorted(render_payload.keys()),
            ["analyst_cards", "cards", "chief_report_block", "chief_report_card", "display_blocks"],
        )
        self.assertEqual(render_payload["analyst_cards"], [])
        self.assertEqual(render_payload["chief_report_card"], {})
        self.assertEqual(render_payload["chief_report_block"], {})
        self.assertEqual(render_payload["cards"], [])
        self.assertEqual(render_payload["display_blocks"], [])

    def test_professional_research_unavailable_backend_keeps_non_rendering_contract(self) -> None:
        backend_payload = {
            "status": "not_configured",
            "company_name": "比亚迪",
            "stock_code": "sz.002594",
            "latest_trading_date": "",
            "analysis_timeframe": "",
            "analysis_source": "a-share-mcp / Baostock",
            "analysis_type": "professional_research",
            "chief_report": {"summary": "", "sections": []},
            "analyst_outputs": [],
            "render_payload": {
                "analyst_cards": [],
                "chief_report_card": {
                    "type": "chief_report_card",
                    "title": "比亚迪",
                    "company_name": "比亚迪",
                    "signal_direction": "mixed",
                    "signal_label": "分化",
                    "summary": "",
                    "key_numbers_strip": [],
                },
                "chief_report_block": {
                    "type": "chief_report",
                    "title": "首席分析师总稿",
                    "sections": [],
                },
                "cards": [],
                "display_blocks": [],
            },
        }

        with patch(
            "tools.professional_research_tool.build_professional_research_report",
            return_value=backend_payload,
        ):
            payload = json.loads(professional_research(GOLDEN_CASE_QUERY))

        self.assertFalse(payload["success"])
        self.assertEqual(payload["tool_status"], "not_configured")
        self.assertIn("sidecar", payload["planner_observation"])
        render_payload = payload["analysis_payload"]["render_payload"]
        self.assertEqual(render_payload["analyst_cards"], [])
        self.assertEqual(render_payload["chief_report_card"], {})
        self.assertEqual(render_payload["chief_report_block"], {})
        self.assertEqual(render_payload["cards"], [])
        self.assertEqual(render_payload["display_blocks"], [])


if __name__ == "__main__":
    unittest.main()
