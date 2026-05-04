from __future__ import annotations

import json
import unittest

from agent import (
    annotate_answer_with_groups,
    build_finance_kb_query_for_intent,
    normalize_finance_kb_action_input,
    parse_observation_evidence,
)


class AgentCitationParsingTests(unittest.TestCase):
    def test_annual_intent_query_builder_avoids_mixed_theme_prefix(self) -> None:
        query = build_finance_kb_query_for_intent(
            "帮我把比亚迪当前知识库里的业绩预告和年报重点分开整理，并分别概括重点。",
            "比亚迪 当前知识库里的业绩预告和年报重点",
            "annual_highlight",
        )

        self.assertEqual(query, "比亚迪 年报重点")

    def test_normalize_finance_kb_action_input_skips_failed_mixed_theme_attempt_when_selecting_intent(self) -> None:
        normalized = normalize_finance_kb_action_input(
            "帮我把比亚迪当前知识库里的业绩预告和年报重点分开整理，并分别概括重点。",
            "比亚迪 当前知识库里的业绩预告和年报重点",
            [
                {
                    "type": "tool_call",
                    "tool_name": "finance_kb_search",
                    "evidence": {
                        "structured_payload": {
                            "tool_status": "ok",
                        }
                    },
                },
                {
                    "type": "tool_call",
                    "tool_name": "finance_kb_search",
                    "evidence": {
                        "structured_payload": {
                            "tool_status": "mixed_theme_query",
                        }
                    },
                },
            ],
        )

        self.assertEqual(normalized, "比亚迪 年报重点")

    def test_finance_kb_observation_keeps_expanded_preview_fields(self) -> None:
        observation = (
            "主题一：业绩预告。比亚迪销量创新高。[资料1]\n\n"
            "参考来源：\n"
            "[资料1] 比亚迪 | 比亚迪:2025年第一季度业绩预告 | 2025-04-08 | 第 1 页 | unit_id=notice-1_p1_paragraph_2\n"
            "片段：这是扩窗后的更长上下文，包含命中段落前后的说明信息。\n"
            "命中片段：命中段落本身。\n"
            "扩展单元：notice-1_p1_paragraph_1,notice-1_p1_paragraph_2,notice-1_p1_paragraph_3"
        )

        evidence = parse_observation_evidence("finance_kb_search", "测试问题", observation)

        self.assertEqual(len(evidence["citations"]), 1)
        citation = evidence["citations"][0]
        self.assertEqual(citation["expanded_preview"], "这是扩窗后的更长上下文，包含命中段落前后的说明信息。")
        self.assertEqual(citation["anchor_content_preview"], "命中段落本身。")
        self.assertEqual(
            citation["expanded_unit_ids"],
            [
                "notice-1_p1_paragraph_1",
                "notice-1_p1_paragraph_2",
                "notice-1_p1_paragraph_3",
            ],
        )

    def test_finance_kb_structured_payload_uses_planner_observation_and_citations(self) -> None:
        observation = json.dumps(
            {
                "tool_name": "finance_kb_search",
                "planner_observation": "比亚迪业绩预告重点包括利润增长、销量创新高和海外增长。[资料1]",
                "latency_breakdown": {
                    "tool_total_latency": 12.34,
                    "tool_retrieval_latency": 0.56,
                    "tool_model_latency": 11.11,
                },
                "evidence_payload": {
                    "key_facts": [
                        "比亚迪业绩预告重点包括利润增长、销量创新高和海外增长。[资料1]"
                    ],
                    "citations": [
                        {
                            "unit_id": "u1",
                            "company_name": "比亚迪",
                            "announcement_title": "比亚迪:2025年第一季度业绩预告",
                            "announcement_date": "2025-04-08",
                            "page_number": 1,
                            "content_preview": "利润增长、销量创新高和海外增长。",
                            "expanded_preview": "利润增长、销量创新高和海外增长。",
                            "anchor_content_preview": "利润增长、销量创新高和海外增长。",
                            "expanded_unit_ids": ["u1", "u2"],
                        }
                    ],
                },
            },
            ensure_ascii=False,
        )

        evidence = parse_observation_evidence("finance_kb_search", "测试问题", observation)

        self.assertEqual(evidence["observation_text"], "比亚迪业绩预告重点包括利润增长、销量创新高和海外增长。[资料1]")
        self.assertEqual(evidence["latency_breakdown"]["tool_model_latency"], 11.11)
        self.assertEqual(evidence["citations"][0]["document_title"], "比亚迪:2025年第一季度业绩预告")
        self.assertEqual(evidence["citations"][0]["expanded_unit_ids"], ["u1", "u2"])

    def test_markdown_annotation_places_table_markers_after_table_block(self) -> None:
        answer = "## 主题一：年报重点\n\n| 指标 | 数值 |\n| --- | --- |\n| 营收 | 10 |"
        groups = [
            {
                "group_index": 0,
                "citation_markers": ["[资料1]", "[资料2]"],
            }
        ]

        annotated = annotate_answer_with_groups(answer, groups)

        self.assertIn("## 主题一：年报重点 [资料1][资料2]", annotated)
        self.assertIn("| 营收 | 10 |\n\n[资料1][资料2]", annotated)

    def test_structured_payload_prefers_render_payload_for_event_cards(self) -> None:
        observation = json.dumps(
            {
                "tool_name": "event_lookup",
                "planner_observation": "命中 1 条关联交易公告，以下展示最近 1 条。",
                "evidence_payload": {
                    "fact_type": "event_fact",
                    "key_facts": ["2026-04-08：公司与关联方签署采购框架协议。"],
                    "citations": [
                        {
                            "company_name": "宁德时代",
                            "announcement_title": "宁德时代关于关联交易的公告",
                            "announcement_date": "2026-04-08",
                            "page_number": 5,
                            "unit_id": "notice-1_p5_paragraph_2",
                            "content_preview": "公司与关联方签署采购框架协议。",
                        }
                    ],
                },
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
                                {"field_key": "counterparty", "label": "交易方", "value": "瑞华投资", "is_missing": False},
                                {"field_key": "amount", "label": "金额", "value": "1亿元", "is_missing": False},
                            ],
                        }
                    ],
                },
                "chart_payload": {
                    "card_type": "financial_trend",
                    "title": "should not win",
                    "metrics": [],
                },
            },
            ensure_ascii=False,
        )

        evidence = parse_observation_evidence("event_lookup", "测试问题", observation)

        self.assertEqual(evidence["fact_type"], "event_fact")
        self.assertEqual(evidence["render_payload"]["card_type"], "event_card_list")
        self.assertEqual(evidence["render_payload"]["company_name"], "宁德时代")
        self.assertFalse(evidence["display_only"])

    def test_metric_trend_chart_payload_still_falls_back_to_render_payload(self) -> None:
        observation = json.dumps(
            {
                "tool_name": "metric_trend_lookup",
                "planner_observation": "比亚迪趋势图已整理完成。",
                "evidence_payload": {
                    "display_only": True,
                    "key_facts": ["收入从 100 增长到 150。"],
                    "citations": [],
                },
                "chart_payload": {
                    "card_type": "financial_trend",
                    "title": "比亚迪 财务趋势",
                    "metrics": [],
                },
            },
            ensure_ascii=False,
        )

        evidence = parse_observation_evidence("metric_trend_lookup", "测试问题", observation)

        self.assertEqual(evidence["render_payload"]["card_type"], "financial_trend")
        self.assertTrue(evidence["display_only"])

    def test_market_state_structured_payload_preserves_summary_render_payload(self) -> None:
        observation = json.dumps(
            {
                "tool_name": "market_state_research",
                "planner_observation": "比亚迪当前市场状况整体偏强；基本面中性、公告/事件偏强、技术面中性。",
                "evidence_payload": {
                    "fact_type": "market_state_research",
                    "key_facts": ["比亚迪当前市场状况整体偏强。"],
                    "citations": [],
                },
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
                        {"dimension": "技术面", "status": "中性", "summary": "技术面判断为中性。", "data_gap": ""},
                    ],
                    "consistency_note": "公告/事件更强，其余两维中性。",
                    "key_risks": ["需继续跟踪后续公告。"],
                    "missing_data": ["暂无额外信息缺口。"],
                    "mcp_enhanced": True,
                    "enhancement_source": "a-share-mcp / Baostock",
                    "latest_trading_date": "2026-04-13",
                    "analysis_timeframe": "2026-03-01 至 2026-04-13",
                    "mcp_analysis_summary": "比亚迪近阶段基本面与技术面均偏稳。",
                },
            },
            ensure_ascii=False,
        )

        evidence = parse_observation_evidence("market_state_research", "测试问题", observation)

        self.assertEqual(evidence["fact_type"], "market_state_research")
        self.assertEqual(evidence["render_payload"]["card_type"], "market_state_summary")
        self.assertEqual(evidence["render_payload"]["company_name"], "比亚迪")
        self.assertTrue(evidence["render_payload"]["mcp_enhanced"])
        self.assertFalse(evidence["display_only"])

if __name__ == "__main__":
    unittest.main()
