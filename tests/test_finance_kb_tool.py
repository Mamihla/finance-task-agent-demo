from __future__ import annotations

import json
import unittest

from tools.finance_kb_tool import _finance_kb_search_with_runner, normalize_finance_kb_query


class FinanceKbToolTests(unittest.TestCase):
    def test_normalize_query_canonicalizes_annual_report_alias_and_filler(self) -> None:
        normalized = normalize_finance_kb_query("帮我把比亚迪当前知识库里的 2025 年年度报告重点整理一下")
        self.assertEqual(normalized, "比亚迪 2025 年年报重点整理一下")

    def test_success_runner_returns_structured_payload(self) -> None:
        payload = _finance_kb_search_with_runner(
            "比亚迪 2025 年第一季度业绩预告 重点",
            lambda _: {
                "success": True,
                "answer": "比亚迪业绩预告重点包括利润增长、销量创新高和海外增长。",
                "raw_answer": "比亚迪业绩预告重点包括利润增长、销量创新高和海外增长。",
                "planner_observation": "比亚迪业绩预告重点包括利润增长、销量创新高和海外增长。[资料1]",
                "evidence_payload": {
                    "tool_name": "finance_kb_search",
                    "planner_observation": "比亚迪业绩预告重点包括利润增长、销量创新高和海外增长。[资料1]",
                    "answer_text": "比亚迪业绩预告重点包括利润增长、销量创新高和海外增长。",
                    "key_facts": ["比亚迪业绩预告重点包括利润增长、销量创新高和海外增长。[资料1]"],
                    "citations": [
                        {
                            "unit_id": "u1",
                            "company_name": "比亚迪",
                            "announcement_title": "比亚迪:2025年第一季度业绩预告",
                            "announcement_date": "2025-04-08",
                            "page_number": 1,
                        }
                    ],
                },
                "latency_breakdown": {
                    "tool_total_latency": 12.34,
                    "tool_retrieval_latency": 0.56,
                    "tool_model_latency": 11.11,
                },
                "tool_status": "ok",
                "normalized_query": "比亚迪 2025 年第一季度业绩预告 重点",
                "normalized_question_type": "earnings_forecast_highlights",
                "retry_hint": "",
            },
        )

        parsed = json.loads(payload)
        self.assertEqual(parsed["tool_name"], "finance_kb_search")
        self.assertEqual(
            parsed["planner_observation"],
            "比亚迪业绩预告重点包括利润增长、销量创新高和海外增长。[资料1]",
        )
        self.assertEqual(parsed["latency_breakdown"]["tool_model_latency"], 11.11)
        self.assertEqual(parsed["tool_status"], "ok")
        self.assertEqual(parsed["normalized_question_type"], "earnings_forecast_highlights")
        self.assertEqual(len(parsed["evidence_payload"]["citations"]), 1)


if __name__ == "__main__":
    unittest.main()
