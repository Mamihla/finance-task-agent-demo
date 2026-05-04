from __future__ import annotations

import unittest

from chat_presenter import (
    build_agent_metadata,
    build_answer_reference_blocks,
    build_assistant_message_payload,
    build_preview_blocks,
    build_reference_items,
    build_trace_panel_payload,
)


class FakeMemory:
    def __init__(self) -> None:
        self._messages = []

    def get_messages(self):
        return list(self._messages)


class FakeAgent:
    def __init__(self) -> None:
        self.memory = FakeMemory()
        self.last_run_trace = [
            {
                "step": 1,
                "type": "tool_call",
                "tool_name": "finance_kb_search",
                "observation": "Revenue reached 803964958000.00.",
                "evidence": {
                    "citation_markers": ["[资料1]", "[资料2]"],
                    "citations": [
                        {
                            "source_text": "BYD | BYD 2025 Annual Report | 2026-03-28 | Page 11",
                            "snippet": "Revenue 803964958000.00",
                        },
                        {
                            "source_text": "BYD | BYD 2025 Annual Report | 2026-03-28 | Page 40",
                            "snippet": "Revenue 803964958000.00",
                        },
                    ],
                    "key_facts": ["Revenue 803964958000.00"],
                },
            },
            {
                "step": 2,
                "type": "final_answer",
                "final_answer": "Final answer",
                "degraded_answer": True,
                "partial_success": True,
                "failed_tool_count": 1,
                "error_kind": "timeout",
                "retry_count": 2,
                "failure_details": {
                    "provider": "moonshot",
                    "stage": "agent_final_synthesis_kimi",
                    "model": "moonshot-v1-8k",
                    "timeout_seconds": 30.0,
                    "error_kind": "timeout",
                    "error_text": "upstream timeout",
                    "retry_count": 2,
                    "latency_seconds": 34.4,
                },
            },
        ]
        self.last_run_citations = [
            {
                "marker": "[资料1]",
                "source_text": "BYD | BYD 2025 Annual Report | 2026-03-28 | Page 11",
                "snippet": "Revenue 803964958000.00",
            },
            {
                "marker": "[资料2]",
                "source_text": "BYD | BYD 2025 Annual Report | 2026-03-28 | Page 40",
                "snippet": "Revenue 803964958000.00",
            },
        ]
        self.last_run_evidence_groups = [
            {
                "group_index": 0,
                "tool_name": "finance_kb_search",
                "steps": [1],
                "key_facts": ["Revenue 803964958000.00"],
                "citations": list(self.last_run_citations),
                    "citation_markers": ["[资料1]", "[资料2]"],
            }
        ]
        self.last_run_parse_error_count = 0
        self.last_run_final_answer = None


class ChatPresenterTests(unittest.TestCase):
    def test_build_agent_metadata_exposes_degraded_run_fields(self) -> None:
        metadata = build_agent_metadata(FakeAgent())

        self.assertTrue(metadata["degraded_answer"])
        self.assertTrue(metadata["partial_success"])
        self.assertEqual(metadata["failed_tool_count"], 1)
        self.assertEqual(metadata["error_kind"], "timeout")
        self.assertEqual(metadata["retry_count"], 2)
        self.assertEqual(metadata["failure_details"]["stage"], "agent_final_synthesis_kimi")
        self.assertEqual(metadata["failure_details"]["error_text"], "upstream timeout")

    def test_trace_panel_describes_network_policy_corrections(self) -> None:
        metadata = {
            "trace": [
                {
                    "step": 1,
                    "type": "tool_call",
                    "tool_name": "online_annual_report_search",
                    "network_policy_action": "force_online_tool",
                    "evidence": {"structured_payload": {"tool_status": "ok"}},
                },
                {
                    "step": 2,
                    "type": "final_answer",
                    "final_answer": "当前不建议联网。",
                    "network_policy_action": "skip_online_low_yield",
                },
            ],
            "citations": [],
            "evidence_groups": [],
        }

        panel_payload = build_trace_panel_payload(metadata)

        self.assertIn("策略纠偏", panel_payload["rows"][0])
        self.assertIn("已跳过低收益联网", panel_payload["rows"][1])

    def test_reference_items_dedupe_markers(self) -> None:
        metadata = {
            "citations": [
                {
                "marker": "[资料1]",
                    "source_text": "BYD | BYD 2025 Annual Report | 2026-03-28 | Page 11",
                    "snippet": "Revenue 803964958000.00",
                },
                {
                "marker": "[资料2]",
                    "source_text": "BYD | BYD 2025 Annual Report | 2026-03-28 | Page 11",
                    "snippet": "Revenue 803964958000.00",
                },
            ],
            "trace": [],
            "evidence_groups": [],
        }

        reference_items = build_reference_items(metadata)

        self.assertEqual(len(reference_items), 1)
        self.assertEqual(reference_items[0]["markers"], ["[资料1]", "[资料2]"])

    def test_answer_blocks_keep_marker_groups(self) -> None:
        metadata = {
            "citations": [
                {"marker": "[资料1]", "source_text": "BYD | BYD 2025 Annual Report | 2026-03-28 | Page 11"},
                {"marker": "[资料2]", "source_text": "BYD | BYD 2025 Annual Report | 2026-03-28 | Page 40"},
            ],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "metric_lookup",
                    "steps": [1],
                    "key_facts": ["Revenue 803964958000.00"],
                    "citation_markers": ["[资料1]", "[资料2]"],
                }
            ],
        }

        blocks = build_answer_reference_blocks(
            "BYD 2025 revenue was 803964958000.00.[资料1][资料2]",
            metadata,
        )

        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["markers"], ["[资料1]", "[资料2]"])
        self.assertEqual(blocks[0]["reference_count"], 2)

    def test_answer_blocks_keep_table_as_single_markdown_block(self) -> None:
        metadata = {
            "citations": [
                {"marker": "[资料1]", "source_text": "BYD | BYD 2025 Annual Report | 2026-03-28 | Page 11"},
            ],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "finance_kb_search",
                    "steps": [1],
                    "key_facts": ["Revenue grew year over year."],
                    "citation_markers": ["[资料1]"],
                }
            ],
        }

        blocks = build_answer_reference_blocks(
            "## Core metrics [资料1]\n\n| Metric | Value |\n| --- | --- |\n| Revenue | 10 |\n\n[资料1]",
            metadata,
        )

        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0]["block_type"], "heading")
        self.assertEqual(blocks[1]["block_type"], "table")
        self.assertEqual(blocks[1]["markers"], ["[资料1]"])

    def test_answer_blocks_prepend_chart_block_for_render_payload(self) -> None:
        metadata = {
            "citations": [
                {
                    "marker": "[资料1]",
                    "source_text": "BYD | BYD 2025 Annual Report | 2026-03-28 | Page 11",
                    "expanded_preview": "Revenue 2025: 1500000",
                }
            ],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "metric_trend_lookup",
                    "steps": [1],
                    "key_facts": ["Revenue increased from 1000000 to 1500000"],
                    "citation_markers": ["[资料1]"],
                    "display_only": True,
                    "render_payload": {
                        "card_type": "financial_trend",
                        "title": "BYD Financial Trend",
                        "subtitle": "Multi-year core metrics extracted from annual reports",
                        "company_name": "BYD",
                        "query": "BYD 2025 annual report trend",
                        "start_year": 2023,
                        "end_year": 2025,
                        "default_metric": "Revenue",
                        "metrics": [
                            {
                                "metric_name": "Revenue",
                                "label": "Revenue",
                                "unit": "CNY",
                                "default_enabled": True,
                                "points": [
                                    {"year": "2023", "value": 1000000.0, "value_display": "1000000", "unit": "CNY", "source_ref_id": "revenue::2023"},
                                    {"year": "2024", "value": 1200000.0, "value_display": "1200000", "unit": "CNY", "source_ref_id": "revenue::2024"},
                                    {"year": "2025", "value": 1500000.0, "value_display": "1500000", "unit": "CNY", "source_ref_id": "revenue::2025"},
                                ],
                                "source_refs": [],
                            }
                        ],
                        "source_refs": [],
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("BYD annual report metrics remain on an uptrend.", metadata)
        preview_blocks = build_preview_blocks("BYD annual report metrics remain on an uptrend.")

        self.assertEqual(blocks[0]["block_type"], "chart")
        self.assertEqual(blocks[0]["chart_payload"]["company_name"], "BYD")
        self.assertEqual(blocks[1]["block_type"], "paragraph")
        self.assertEqual(len(preview_blocks), 1)
        self.assertEqual(preview_blocks[0]["block_type"], "paragraph")

    def test_answer_blocks_prepend_event_cards_block_for_render_payload(self) -> None:
        metadata = {
            "citations": [
                {
                    "marker": "[资料1]",
                    "source_text": "宁德时代 | 宁德时代关于关联交易的公告 | 2026-04-08 | 第 5 页",
                    "expanded_preview": "公司与关联方签署采购框架协议。",
                }
            ],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "event_lookup",
                    "steps": [1],
                    "key_facts": ["2026-04-08：公司与关联方签署采购框架协议。"],
                    "citation_markers": ["[资料1]"],
                    "render_payload": {
                        "card_type": "event_card_list",
                        "title": "宁德时代 关联交易公告",
                        "subtitle": "默认展示最近 1 条关联交易公告",
                        "company_name": "宁德时代",
                        "event_type": "关联交易",
                        "query": "宁德时代最近有没有关联交易公告？",
                        "total_hits": 1,
                        "display_count": 1,
                        "cards": [
                            {
                                "event_id": "notice-1_related_party",
                                "event_type": "关联交易",
                                "announcement_title": "宁德时代关于关联交易的公告",
                                "announcement_date": "2026-04-08",
                                "summary": "公司与关联方签署采购框架协议。",
                                "risk_tips": ["关注交易定价公允性。"],
                                "source_ref": {
                                    "announcement_title": "宁德时代关于关联交易的公告",
                                    "announcement_date": "2026-04-08",
                                    "page_number": 5,
                                    "unit_id": "notice-1_p5_paragraph_2",
                                    "content_preview": "公司与关联方签署采购框架协议。",
                                },
                                "detail_items": [
                                    {"field_key": "counterparty", "label": "交易方", "value": "香港瑞华投资有限公司", "is_missing": False},
                                    {"field_key": "amount", "label": "金额", "value": "1亿元", "is_missing": False},
                                ],
                            }
                        ],
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("宁德时代最近有 1 条关联交易公告。", metadata)

        self.assertEqual(blocks[0]["block_type"], "event_cards")
        self.assertEqual(blocks[0]["event_cards_payload"]["company_name"], "宁德时代")
        self.assertEqual(blocks[1]["block_type"], "paragraph")

    def test_answer_blocks_prepend_market_state_block_for_render_payload(self) -> None:
        metadata = {
            "citations": [
                {
                    "marker": "[资料1]",
                    "source_text": "比亚迪 | 比亚迪:2025年年度报告 | 2026-03-28 | 第 11 页",
                    "expanded_preview": "营业收入同比增长，经营活动现金流有所波动。",
                }
            ],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "market_state_research",
                    "steps": [1],
                    "key_facts": ["比亚迪当前市场状况整体偏强。"],
                    "citation_markers": ["[资料1]"],
                    "render_payload": {
                        "card_type": "market_state_summary",
                        "title": "比亚迪 市场状况综合研判",
                        "subtitle": "固定覆盖基本面、公告/事件和技术面三维信号。",
                        "company_name": "比亚迪",
                        "analysis_date": "2026-04-13",
                        "overall_state": "偏强",
                        "planner_observation": "比亚迪当前市场状况整体偏强；基本面中性、公告/事件偏强、技术面中性。",
                        "dimensions": [
                            {"dimension": "基本面", "status": "中性", "summary": "基本面判断为中性。", "data_gap": ""},
                            {"dimension": "公告/事件", "status": "偏强", "summary": "公告/事件判断为偏强。", "data_gap": ""},
                            {"dimension": "技术面", "status": "中性", "summary": "技术面判断为中性。", "data_gap": "行情短期波动较大。"},
                        ],
                        "consistency_note": "公告/事件更强，其余两维中性。",
                        "key_risks": ["需继续跟踪后续公告。"],
                        "missing_data": ["技术面：行情短期波动较大。"],
                        "mcp_enhanced": True,
                        "enhancement_source": "a-share-mcp / Baostock",
                        "latest_trading_date": "2026-04-13",
                        "analysis_timeframe": "2026-03-01 至 2026-04-13",
                        "mcp_analysis_summary": "比亚迪近阶段基本面与技术面均偏稳。",
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("1. 总体判断\n比亚迪当前市场状况整体偏强。", metadata)
        preview_blocks = build_preview_blocks("1. 总体判断\n比亚迪当前市场状况整体偏强。")

        self.assertEqual(blocks[0]["block_type"], "market_state")
        self.assertEqual(blocks[0]["market_state_payload"]["company_name"], "比亚迪")
        self.assertTrue(blocks[0]["market_state_payload"]["mcp_enhanced"])
        self.assertEqual(blocks[0]["market_state_payload"]["enhancement_source"], "a-share-mcp / Baostock")
        self.assertEqual(blocks[1]["block_type"], "list_item")
        self.assertEqual(len(preview_blocks), 2)
        self.assertEqual(preview_blocks[0]["block_type"], "list_item")

    def test_answer_blocks_prepend_professional_research_cards_before_markdown(self) -> None:
        original_source_report_markdown = (
            "  # Distinctive **source** report\n\n\n"
            "## Original Section\n"
            "quality_gaps: keep this source phrase\n\n"
            "| Metric | Value |\n"
            "| --- | --- |\n"
            "| ROE | High |\n\n"
            "正文不满足 2-3 段，thesis 过短。\n"
        )
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": ["专业研究结论已生成。"],
                    "citation_markers": [],
                    "render_payload": {
                        "analyst_cards": [
                            {
                                "type": "analyst_card",
                                "analyst_key": "fundamental",
                                "display_order": 1,
                                "analyst_role": "sell_side_analyst",
                                "headline": "Analyst headline",
                                "core_profile_sentence": "Cash flow pressure turns leverage from ROE amplifier into risk amplifier.",
                                "thesis": "Bullish thesis",
                                "body_paragraphs": ["Paragraph A", "Paragraph B"],
                                "evidence_items": ["Evidence 1"],
                                "risk_notes": ["Risk 1"],
                                "chief_analyst_memo": "Memo 1",
                            }
                        ],
                        "chief_report_card": {
                            "type": "chief_report_card",
                            "title": "Chief report summary",
                            "report_title": "Distinctive report title",
                            "executive_bullets": ["Judgment with evidence"],
                            "core_debate": "Core debate text",
                            "summary": "Summary text",
                            "company_name": "BYD",
                            "stock_code": "002594",
                            "signal_direction": "positive",
                            "signal_label": "偏多",
                            "key_numbers_strip": [
                                {
                                    "metric_key": "pe_ttm",
                                    "label": "PE",
                                    "value": 29.01,
                                    "unit": "倍",
                                    "value_display": "29.01倍",
                                    "period": "TTM",
                                    "comparison": {
                                        "basis": "vs_peer",
                                        "value": 37.2,
                                        "value_display": "+37.2%",
                                        "direction": "negative",
                                    },
                                    "takeaway": "同业溢价仍在。",
                                    "source_analyst_roles": ["估值/同业分析师"],
                                }
                            ],
                        },
                        "chief_report_block": {
                            "type": "chief_report",
                            "title": "Chief report block",
                            "report_title": "Distinctive report title",
                            "executive_bullets": ["Judgment with evidence"],
                            "core_debate": "Core debate text",
                            "sections": [
                                {
                                    "section_key": "executive_conclusion",
                                    "display_order": 1,
                                    "title": "Section 1",
                                    "body": "Section body",
                                    "source_analyst_roles": ["基本面分析师"],
                                    "related_conflict_ids": ["C1"],
                                    "evidence_items": [
                                        {
                                            "evidence_id": "executive_conclusion-e1",
                                            "text": "Evidence from section reasoning",
                                            "source": "section_reasoning",
                                            "analyst_role": "基本面分析师",
                                            "conflict_id": "C1",
                                        }
                                    ],
                                },
                            ],
                            "report_text": "Section 1: Section body",
                            "report_markdown": "# Distinctive report title\n\n## Section 1\nSection body",
                            "source_report_markdown": original_source_report_markdown,
                        },
                        "conflict_adjudication_summary": [
                            {
                                "conflict_id": "C1",
                                "severity": "high",
                                "adjudication_status": "resolved",
                                "decision": "Conflict resolved",
                                "impacted_analyst_roles": ["基本面分析师"],
                                "impacted_section_keys": ["executive_conclusion"],
                                "parties": [
                                    {
                                        "role": "基本面分析师",
                                        "dimension": "基本面分析师",
                                        "signal": "Signal A",
                                        "evidence_items": ["Evidence A"],
                                    }
                                ],
                                "resolution": {
                                    "decision_type": "采纳",
                                    "decision": "Conflict resolved",
                                    "evidence_basis": ["Evidence A"],
                                    "judgment": "Judgment text",
                                    "conclusion": "Conclusion text",
                                    "confidence_boundary": "Boundary text",
                                },
                                "impacted_sections": [
                                    {"section_key": "executive_conclusion", "title": "Section 1"},
                                ],
                            }
                        ],
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("最终正文段落。", metadata)

        self.assertEqual(
            [block["block_type"] for block in blocks[:5]],
            [
                "professional_research_chief_card",
                "professional_research_chief_report",
                "professional_research_analyst_card",
                "professional_research_conflict_summary",
                "paragraph",
            ],
        )
        self.assertEqual(blocks[0]["markdown"], "Chief report summary")
        self.assertEqual(blocks[1]["markdown"], "Chief report block")
        self.assertEqual(blocks[2]["markdown"], "Analyst headline")
        self.assertEqual(blocks[0]["professional_research_chief_card_payload"]["company_name"], "BYD")
        self.assertEqual(blocks[0]["professional_research_chief_card_payload"]["signal_direction"], "positive")
        self.assertEqual(blocks[0]["professional_research_chief_card_payload"]["report_title"], "Distinctive report title")
        self.assertEqual(blocks[0]["professional_research_chief_card_payload"]["executive_bullets"], ["Judgment with evidence"])
        self.assertEqual(blocks[0]["professional_research_chief_card_payload"]["core_debate"], "Core debate text")
        self.assertEqual(blocks[1]["professional_research_chief_report_payload"]["report_title"], "Distinctive report title")
        self.assertEqual(blocks[1]["professional_research_chief_report_payload"]["executive_bullets"], ["Judgment with evidence"])
        self.assertEqual(blocks[1]["professional_research_chief_report_payload"]["core_debate"], "Core debate text")
        self.assertEqual(blocks[1]["professional_research_chief_report_payload"]["sections"][0]["section_key"], "executive_conclusion")
        self.assertEqual(blocks[1]["professional_research_chief_report_payload"]["sections"][0]["evidence_items"][0]["text"], "Evidence from section reasoning")
        self.assertIn("# Distinctive report title", blocks[1]["professional_research_chief_report_payload"]["report_markdown"])
        self.assertEqual(
            blocks[1]["professional_research_chief_report_payload"]["source_report_markdown"],
            original_source_report_markdown,
        )
        self.assertEqual(blocks[2]["professional_research_analyst_card_payload"]["analyst_key"], "fundamental")
        self.assertEqual(
            blocks[2]["professional_research_analyst_card_payload"]["core_profile_sentence"],
            "Cash flow pressure turns leverage from ROE amplifier into risk amplifier.",
        )
        conflict_item = blocks[3]["professional_research_conflict_summary_payload"]["items"][0]
        self.assertEqual(conflict_item["parties"][0]["signal"], "Signal A")
        self.assertEqual(conflict_item["resolution"]["judgment"], "Judgment text")
        self.assertEqual(conflict_item["impacted_sections"][0]["title"], "Section 1")
        self.assertEqual(
            blocks[3]["professional_research_conflict_summary_payload"]["items"][0]["conflict_id"],
            "C1",
        )
        self.assertEqual(blocks[4]["text"], "最终正文段落。")

    def test_professional_research_render_payload_coexists_with_existing_cards_path(self) -> None:
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": ["专业研究结论已生成。"],
                    "citation_markers": [],
                    "render_payload": {
                        "chief_report_card": {
                            "type": "chief_report_card",
                            "title": "Chief report summary",
                            "summary": "Summary text",
                            "company_name": "BYD",
                            "signal_direction": "positive",
                            "signal_label": "偏多",
                            "key_numbers_strip": [],
                        },
                        "cards": [
                            {
                                "card_type": "technical_market_chart",
                                "title": "Existing technical chart",
                                "subtitle": "Existing subtitle",
                                "company_name": "BYD",
                                "window_start": "2026-03-01",
                                "window_end": "2026-04-13",
                                "candles": [
                                    {"date": "2026-04-09", "open": 1, "high": 2, "low": 0.5, "close": 1.5},
                                    {"date": "2026-04-10", "open": 1.5, "high": 2.5, "low": 1.2, "close": 2.0},
                                    {"date": "2026-04-13", "open": 2.0, "high": 2.8, "low": 1.8, "close": 2.4},
                                ],
                                "moving_averages": [
                                    {"date": "2026-04-09", "ma20": 1.0, "ma60": 0.9},
                                    {"date": "2026-04-10", "ma20": 1.1, "ma60": 1.0},
                                    {"date": "2026-04-13", "ma20": 1.2, "ma60": 1.1},
                                ],
                                "volume_series": [
                                    {"date": "2026-04-09", "volume": 10, "turnover": 100},
                                    {"date": "2026-04-10", "volume": 11, "turnover": 110},
                                    {"date": "2026-04-13", "volume": 12, "turnover": 120},
                                ],
                                "indicator_series": [
                                    {"date": "2026-04-09", "macd_dif": 0.1, "macd_dea": 0.2, "macd_hist": 0.3, "rsi14": 40.0},
                                    {"date": "2026-04-10", "macd_dif": 0.2, "macd_dea": 0.3, "macd_hist": 0.4, "rsi14": 45.0},
                                    {"date": "2026-04-13", "macd_dif": 0.3, "macd_dea": 0.4, "macd_hist": 0.5, "rsi14": 50.0},
                                ],
                                "latest_snapshot": {"close": 2.4, "change_pct": 1.0, "ma20": 1.2, "ma60": 1.1, "volume": 12, "turnover": 120, "macd_hist": 0.5, "rsi14": 50.0},
                            }
                        ],
                        "display_blocks": [
                            {
                                "type": "chief_report",
                                "title": "Chief report block",
                                "sections": [
                                    {
                                        "section_key": "executive_conclusion",
                                        "display_order": 1,
                                        "title": "Section 1",
                                        "body": "Body 1",
                                        "source_analyst_roles": ["基本面分析师"],
                                        "related_conflict_ids": [],
                                    }
                                ],
                            }
                        ],
                        "analyst_cards": [
                            {
                                "type": "analyst_card",
                                "analyst_key": "fundamental",
                                "display_order": 1,
                                "analyst_role": "sell_side_analyst",
                                "headline": "Analyst headline",
                                "thesis": "Bullish thesis",
                                "body_paragraphs": ["Paragraph A"],
                                "evidence_items": [],
                                "risk_notes": [],
                                "chief_analyst_memo": "",
                            }
                        ],
                        "conflict_adjudication_summary": [
                            {
                                "conflict_id": "C1",
                                "severity": "medium",
                                "adjudication_status": "resolved",
                                "decision": "Conflict resolved",
                                "impacted_analyst_roles": ["基本面分析师"],
                                "impacted_section_keys": ["executive_conclusion"],
                            }
                        ],
                    },
                },
            ],
        }

        blocks = build_answer_reference_blocks("综合正文。", metadata)

        self.assertEqual(
            [block["block_type"] for block in blocks[:5]],
            [
                "professional_research_chief_card",
                "professional_research_chief_report",
                "technical_chart",
                "professional_research_analyst_card",
                "professional_research_conflict_summary",
            ],
        )
        self.assertEqual(blocks[0]["markdown"], "Chief report summary")
        self.assertEqual(blocks[1]["markdown"], "Chief report block")
        self.assertEqual(blocks[2]["technical_chart_payload"]["title"], "Existing technical chart")
        self.assertEqual(
            blocks[4]["professional_research_conflict_summary_payload"]["items"][0]["severity"],
            "medium",
        )

    def test_professional_research_invalid_list_fields_are_rejected(self) -> None:
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": ["专业研究结论已生成。"],
                    "citation_markers": [],
                    "render_payload": {
                        "cards": [
                            {
                                "type": "analyst_card",
                                "analyst_role": "sell_side_analyst",
                                "headline": "Bad analyst",
                                "thesis": "Thesis",
                                "body_paragraphs": ["Paragraph A", {"bad": "value"}],
                                "evidence_items": ["Evidence 1"],
                                "risk_notes": ["Risk 1"],
                                "chief_analyst_memo": "Memo",
                            }
                        ]
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("只应保留正文。", metadata)

        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["block_type"], "paragraph")

    def test_professional_research_invalid_list_container_types_are_rejected(self) -> None:
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": [],
                    "citation_markers": [],
                    "render_payload": {
                        "analyst_cards": {
                            "type": "analyst_card",
                            "analyst_role": "sell_side_analyst",
                            "headline": "Should be rejected",
                            "thesis": "Thesis",
                            "body_paragraphs": ["Paragraph A"],
                            "evidence_items": [],
                            "risk_notes": [],
                            "chief_analyst_memo": "",
                        },
                        "display_blocks": {
                            "type": "chief_report",
                            "title": "Wrong container",
                            "sections": [{"title": "Section 1", "body": "Body 1"}],
                        },
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("只有正文。", metadata)

        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["block_type"], "paragraph")

    def test_professional_research_top_level_card_type_and_cards_can_coexist(self) -> None:
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": [],
                    "citation_markers": [],
                    "render_payload": {
                        "card_type": "technical_market_chart",
                        "title": "Top level technical chart",
                        "subtitle": "Top level subtitle",
                        "company_name": "BYD",
                        "window_start": "2026-03-01",
                        "window_end": "2026-04-13",
                        "candles": [
                            {"date": "2026-04-09", "open": 1, "high": 2, "low": 0.5, "close": 1.5},
                            {"date": "2026-04-10", "open": 1.5, "high": 2.5, "low": 1.2, "close": 2.0},
                            {"date": "2026-04-13", "open": 2.0, "high": 2.8, "low": 1.8, "close": 2.4},
                        ],
                        "moving_averages": [
                            {"date": "2026-04-09", "ma20": 1.0, "ma60": 0.9},
                            {"date": "2026-04-10", "ma20": 1.1, "ma60": 1.0},
                            {"date": "2026-04-13", "ma20": 1.2, "ma60": 1.1},
                        ],
                        "volume_series": [
                            {"date": "2026-04-09", "volume": 10, "turnover": 100},
                            {"date": "2026-04-10", "volume": 11, "turnover": 110},
                            {"date": "2026-04-13", "volume": 12, "turnover": 120},
                        ],
                        "indicator_series": [
                            {"date": "2026-04-09", "macd_dif": 0.1, "macd_dea": 0.2, "macd_hist": 0.3, "rsi14": 40.0},
                            {"date": "2026-04-10", "macd_dif": 0.2, "macd_dea": 0.3, "macd_hist": 0.4, "rsi14": 45.0},
                            {"date": "2026-04-13", "macd_dif": 0.3, "macd_dea": 0.4, "macd_hist": 0.5, "rsi14": 50.0},
                        ],
                        "latest_snapshot": {"close": 2.4, "change_pct": 1.0, "ma20": 1.2, "ma60": 1.1, "volume": 12, "turnover": 120, "macd_hist": 0.5, "rsi14": 50.0},
                        "cards": [
                            {
                                "type": "chief_report_card",
                                "title": "Chief report summary",
                                "summary": "Summary text",
                            }
                        ],
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("正文。", metadata)

        self.assertEqual(
            [block["block_type"] for block in blocks[:3]],
            ["professional_research_chief_card", "technical_chart", "paragraph"],
        )
        self.assertEqual(blocks[0]["markdown"], "Chief report summary")
        self.assertEqual(blocks[1]["technical_chart_payload"]["title"], "Top level technical chart")

    def test_professional_research_duplicate_blocks_are_deduplicated(self) -> None:
        shared_report = {
            "type": "chief_report",
            "title": "Chief report block",
            "sections": [{"title": "Section 1", "body": "Body 1"}],
        }
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": [],
                    "citation_markers": [],
                    "render_payload": {
                        "chief_report_block": shared_report,
                        "display_blocks": [shared_report],
                        "cards": [
                            {
                                "type": "chief_report_card",
                                "title": "Chief report summary",
                                "summary": "Summary text",
                            },
                            shared_report,
                        ],
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("正文。", metadata)

        self.assertEqual([block["block_type"] for block in blocks[:3]], ["professional_research_chief_card", "professional_research_chief_report", "paragraph"])
        self.assertEqual(len([block for block in blocks if block["block_type"] == "professional_research_chief_report"]), 1)

    def test_professional_research_markdown_only_reports_dedupe_by_markdown_content(self) -> None:
        first_report = {
            "type": "chief_report",
            "title": "Chief report block",
            "sections": [],
            "report_markdown": "# Report A\n\n## 核心结论\nA",
        }
        second_report = {
            "type": "chief_report",
            "title": "Chief report block",
            "sections": [],
            "report_markdown": "# Report B\n\n## 核心结论\nB",
        }
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": [],
                    "citation_markers": [],
                    "render_payload": {
                        "chief_report_block": first_report,
                        "display_blocks": [second_report],
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("正文。", metadata)

        chief_blocks = [block for block in blocks if block["block_type"] == "professional_research_chief_report"]
        self.assertEqual(len(chief_blocks), 2)
        self.assertIn("Report A", chief_blocks[0]["professional_research_chief_report_payload"]["report_markdown"])
        self.assertIn("Report B", chief_blocks[1]["professional_research_chief_report_payload"]["report_markdown"])

    def test_professional_research_keeps_source_only_chief_report_block_exactly(self) -> None:
        original_source_report_markdown = (
            "  # Source only **chief report**\n\n\n"
            "## Original Section\n"
            "quality_gaps: this source text must stay\n\n"
            "| Metric | Value |\n"
            "| --- | --- |\n"
            "| Cash | Strong |\n\n"
            "正文不满足 2-3 段，thesis 过短。\n"
        )
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": [],
                    "citation_markers": [],
                    "render_payload": {
                        "chief_report_block": {
                            "type": "chief_report",
                            "title": "Source only report",
                            "sections": [],
                            "source_report_markdown": original_source_report_markdown,
                        },
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("正文。", metadata)

        chief_blocks = [block for block in blocks if block["block_type"] == "professional_research_chief_report"]
        self.assertEqual(len(chief_blocks), 1)
        self.assertEqual(
            chief_blocks[0]["professional_research_chief_report_payload"]["source_report_markdown"],
            original_source_report_markdown,
        )

    def test_professional_research_does_not_backfill_source_from_report_markdown(self) -> None:
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": [],
                    "citation_markers": [],
                    "render_payload": {
                        "chief_report_block": {
                            "type": "chief_report",
                            "title": "Markdown only report",
                            "sections": [],
                            "report_markdown": "# Clean public report\n\n## Section\nBody",
                        },
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("正文。", metadata)

        chief_blocks = [block for block in blocks if block["block_type"] == "professional_research_chief_report"]
        self.assertEqual(len(chief_blocks), 1)
        self.assertEqual(
            chief_blocks[0]["professional_research_chief_report_payload"]["report_markdown"],
            "# Clean public report\n\n## Section\nBody",
        )
        self.assertNotIn("source_report_markdown", chief_blocks[0]["professional_research_chief_report_payload"])

    def test_professional_research_markdown_reports_dedupe_by_source_and_report_markdown(self) -> None:
        first_report = {
            "type": "chief_report",
            "title": "Chief report block",
            "sections": [],
            "report_markdown": "# Shared public report\n\n## Section\nBody",
            "source_report_markdown": "# Source report A\n\nOriginal A\n",
        }
        second_report = {
            "type": "chief_report",
            "title": "Chief report block",
            "sections": [],
            "report_markdown": "# Shared public report\n\n## Section\nBody",
            "source_report_markdown": "# Source report B\n\nOriginal B\n",
        }
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": [],
                    "citation_markers": [],
                    "render_payload": {
                        "chief_report_block": first_report,
                        "display_blocks": [second_report],
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("正文。", metadata)

        chief_blocks = [block for block in blocks if block["block_type"] == "professional_research_chief_report"]
        self.assertEqual(len(chief_blocks), 2)
        self.assertEqual(
            [block["professional_research_chief_report_payload"]["source_report_markdown"] for block in chief_blocks],
            ["# Source report A\n\nOriginal A\n", "# Source report B\n\nOriginal B\n"],
        )

    def test_professional_research_answer_blocks_degrade_to_plain_text_without_render_payload(self) -> None:
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": ["专业研究结论已生成。"],
                    "citation_markers": [],
                    "render_payload": {},
                }
            ],
        }

        blocks = build_answer_reference_blocks("专业研究的结论只有这一段正文。", metadata)

        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["block_type"], "paragraph")
        self.assertIsNone(blocks[0]["chart_payload"])

    def test_professional_research_placeholder_cards_degrade_to_plain_text(self) -> None:
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": ["A 股 MCP sidecar 尚未安装完成。"],
                    "citation_markers": [],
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
            ],
        }

        blocks = build_answer_reference_blocks("当前专业研报分析工具暂不可用。", metadata)

        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["block_type"], "paragraph")
        self.assertEqual(blocks[0]["text"], "当前专业研报分析工具暂不可用。")

    def test_professional_research_keeps_markdown_only_chief_report_block(self) -> None:
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "professional_research",
                    "steps": [1],
                    "key_facts": ["专业研究结论已生成。"],
                    "citation_markers": [],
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
                            "report_title": "比亚迪：盈利承压下的估值验证",
                            "sections": [],
                            "report_markdown": "# 比亚迪：盈利承压下的估值验证\n\n## 核心结论\n盈利承压需要验证。",
                        },
                        "cards": [],
                        "display_blocks": [],
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("正文。", metadata)

        chief_blocks = [block for block in blocks if block["block_type"] == "professional_research_chief_report"]
        self.assertEqual(len(chief_blocks), 1)
        self.assertEqual(chief_blocks[0]["professional_research_chief_report_payload"]["sections"], [])
        self.assertIn(
            "## 核心结论",
            chief_blocks[0]["professional_research_chief_report_payload"]["report_markdown"],
        )

    def test_answer_blocks_split_composite_render_payload_cards_with_summary_then_technical_chart(self) -> None:
        metadata = {
            "citations": [
                {
                    "marker": "[资料1]",
                    "source_text": "比亚迪 | 比亚迪:2025年年度报告 | 2026-03-28 | 第 11 页",
                    "expanded_preview": "营业收入同比增长，经营活动现金流有所波动。",
                }
            ],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "market_state_research",
                    "steps": [1],
                    "key_facts": ["比亚迪当前市场状况整体偏强。"],
                    "citation_markers": ["[资料1]"],
                    "render_payload": {
                        "cards": [
                            {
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
                            },
                            {
                                "card_type": "market_state_summary",
                                "title": "比亚迪 市场状况综合研判",
                                "subtitle": "固定覆盖基本面、公告/事件和技术面三维信号。",
                                "company_name": "比亚迪",
                                "analysis_date": "2026-04-13",
                                "overall_state": "偏强",
                                "planner_observation": "比亚迪当前市场状况整体偏强；基本面中性、公告/事件偏强、技术面中性。",
                                "dimensions": [
                                    {"dimension": "基本面", "status": "中性", "summary": "基本面判断为中性。", "data_gap": ""},
                                    {"dimension": "公告/事件", "status": "偏强", "summary": "公告/事件判断为偏强。", "data_gap": ""},
                                    {"dimension": "技术面", "status": "中性", "summary": "技术面判断为中性。", "data_gap": "行情短期波动较大。"},
                                ],
                                "consistency_note": "公告/事件更强，其余两维中性。",
                                "key_risks": ["需继续跟踪后续公告。"],
                                "missing_data": ["技术面：行情短期波动较大。"],
                                "mcp_enhanced": True,
                                "enhancement_source": "a-share-mcp / Baostock",
                                "latest_trading_date": "2026-04-13",
                                "analysis_timeframe": "2026-03-01 至 2026-04-13",
                                "mcp_analysis_summary": "比亚迪近阶段基本面与技术面均偏稳。",
                            },
                        ]
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("比亚迪当前市场状况整体偏强。", metadata)

        self.assertEqual([block["block_type"] for block in blocks[:3]], ["market_state", "technical_chart", "paragraph"])
        self.assertEqual(blocks[0]["market_state_payload"]["company_name"], "比亚迪")
        self.assertEqual(blocks[1]["technical_chart_payload"]["company_name"], "比亚迪")
        self.assertEqual(blocks[1]["technical_chart_payload"]["card_type"], "technical_market_chart")

    def test_technical_chart_payload_normalizes_reverse_order_series_to_ascending_dates(self) -> None:
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "market_state_research",
                    "steps": [1],
                    "key_facts": ["技术面维持偏强。"],
                    "citation_markers": [],
                    "render_payload": {
                        "card_type": "technical_market_chart",
                        "title": "比亚迪 技术面图卡",
                        "subtitle": "近阶段价格、量能与指标快照",
                        "company_name": "比亚迪",
                        "window_start": "2026-03-01",
                        "window_end": "2026-04-13",
                        "candles": [
                            {"date": "2026-04-13", "open": 227.0, "high": 231.5, "low": 226.1, "close": 230.2},
                            {"date": "2026-04-10", "open": 223.8, "high": 228.2, "low": 222.4, "close": 227.1},
                            {"date": "2026-04-09", "open": 220.1, "high": 225.0, "low": 218.8, "close": 223.5},
                        ],
                        "moving_averages": [
                            {"date": "2026-04-13", "ma20": 221.8, "ma60": 215.6},
                            {"date": "2026-04-10", "ma20": 220.4, "ma60": 214.9},
                            {"date": "2026-04-09", "ma20": 219.5, "ma60": 214.3},
                        ],
                        "volume_series": [
                            {"date": "2026-04-13", "volume": 22300000, "turnover": 5110000000},
                            {"date": "2026-04-10", "volume": 19500000, "turnover": 4420000000},
                            {"date": "2026-04-09", "volume": 18200000, "turnover": 4050000000},
                        ],
                        "indicator_series": [
                            {"date": "2026-04-13", "macd_dif": 1.62, "macd_dea": 1.21, "macd_hist": 0.82, "rsi14": 68.4},
                            {"date": "2026-04-10", "macd_dif": 1.35, "macd_dea": 1.08, "macd_hist": 0.54, "rsi14": 64.9},
                            {"date": "2026-04-09", "macd_dif": 1.12, "macd_dea": 0.98, "macd_hist": 0.28, "rsi14": 61.2},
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
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("技术面维持偏强。", metadata)
        technical_payload = blocks[0]["technical_chart_payload"]

        expected_dates = ["2026-04-09", "2026-04-10", "2026-04-13"]
        self.assertEqual([item["date"] for item in technical_payload["candles"]], expected_dates)
        self.assertEqual([item["date"] for item in technical_payload["moving_averages"]], expected_dates)
        self.assertEqual([item["date"] for item in technical_payload["volume_series"]], expected_dates)
        self.assertEqual([item["date"] for item in technical_payload["indicator_series"]], expected_dates)

    def test_technical_chart_payload_normalizes_latest_snapshot_numeric_strings(self) -> None:
        metadata = {
            "citations": [],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "market_state_research",
                    "steps": [1],
                    "key_facts": ["技术面维持偏强。"],
                    "citation_markers": [],
                    "render_payload": {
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
                            "close": "230.2",
                            "change_pct": "1.37",
                            "ma20": "221.8",
                            "ma60": "215.6",
                            "volume": "22300000",
                            "turnover": "5110000000",
                            "macd_hist": "0.82",
                            "rsi14": "68.4",
                        },
                    },
                }
            ],
        }

        blocks = build_answer_reference_blocks("技术面维持偏强。", metadata)
        latest_snapshot = blocks[0]["technical_chart_payload"]["latest_snapshot"]

        self.assertEqual(latest_snapshot["close"], 230.2)
        self.assertEqual(latest_snapshot["volume"], 22300000.0)
        self.assertIsInstance(latest_snapshot["rsi14"], float)

    def test_market_state_answer_blocks_degrade_to_plain_text_without_render_payload(self) -> None:
        metadata = {
            "citations": [
                {"marker": "[资料1]", "source_text": "比亚迪 | 比亚迪:2025年年度报告 | 2026-03-28 | 第 11 页"},
            ],
            "trace": [],
            "evidence_groups": [
                {
                    "group_index": 0,
                    "tool_name": "market_state_research",
                    "steps": [1],
                    "key_facts": ["比亚迪当前市场状况整体偏强。"],
                    "citation_markers": ["[资料1]"],
                }
            ],
        }

        blocks = build_answer_reference_blocks("比亚迪当前市场状况整体偏强。[资料1]", metadata)

        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["block_type"], "paragraph")
        self.assertIsNone(blocks[0]["market_state_payload"])

    def test_assistant_message_payload_contains_ui_ready_fields(self) -> None:
        fake_agent = FakeAgent()
        payload = build_assistant_message_payload(
            fake_agent,
            message_id=2,
            answer=(
                "BYD 2025 revenue was 803964958000.00.[资料1][资料2]\n\n"
                "References:\n"
                "[资料1] BYD | BYD 2025 Annual Report | 2026-03-28 | Page 11"
            ),
        )

        self.assertEqual(payload["role"], "assistant")
        self.assertTrue(payload["answer_blocks"])
        self.assertTrue(payload["reference_items"])
        self.assertIn("summary_text", payload["trace_summary"])
        self.assertEqual(payload["metadata"]["tool_count"], 1)
        self.assertEqual(payload["metadata"]["failure_details"]["provider"], "moonshot")
        self.assertEqual(payload["metadata"]["failure_details"]["error_text"], "upstream timeout")
        self.assertEqual(payload["trace_summary"]["failure_details"]["stage"], "agent_final_synthesis_kimi")
        self.assertEqual(payload["trace_summary"]["failure_details"]["retry_count"], 2)

    def test_preview_blocks_follow_final_block_structure(self) -> None:
        preview_blocks = build_preview_blocks("## Topic One\n\n1. Revenue improved.")
        final_blocks = build_answer_reference_blocks(
            "## Topic One\n\n1. Revenue improved.",
            {"citations": [], "trace": [], "evidence_groups": []},
        )

        self.assertEqual([block["text"] for block in preview_blocks], [block["text"] for block in final_blocks])
        self.assertTrue(preview_blocks[0]["is_heading"])
        self.assertEqual(preview_blocks[1]["block_type"], "list_item")

    def test_reference_items_prefer_expanded_preview(self) -> None:
        metadata = {
            "citations": [
                {
                    "marker": "[资料1]",
                    "source_text": "BYD | BYD 2025 Q1 Earnings Preview | 2025-04-08 | Page 1",
                    "snippet": "Short preview.",
                    "expanded_preview": "This is the expanded preview with more context for the drawer.",
                    "anchor_content_preview": "Matched excerpt.",
                    "expanded_unit_ids": ["a1", "a2", "a3"],
                }
            ],
            "trace": [],
            "evidence_groups": [],
        }

        reference_items = build_reference_items(metadata)

        self.assertEqual(reference_items[0]["preview_text"], metadata["citations"][0]["expanded_preview"])
        self.assertEqual(reference_items[0]["anchor_content_preview"], "Matched excerpt.")
        self.assertEqual(reference_items[0]["expanded_unit_ids"], ["a1", "a2", "a3"])


if __name__ == "__main__":
    unittest.main()
