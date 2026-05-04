from __future__ import annotations

import json
import time
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient
except ModuleNotFoundError:  # pragma: no cover - local environment guard
    TestClient = None

try:
    from webapp import create_app
except ModuleNotFoundError:  # pragma: no cover - local environment guard
    create_app = None


class FakeMemory:
    def __init__(self) -> None:
        self.messages = []

    def add_message(self, role: str, content: str) -> None:
        self.messages.append({"role": role, "content": content})

    def get_messages(self):
        return list(self.messages)


class MultiStepFakeAgent:
    def __init__(self) -> None:
        self.memory = FakeMemory()
        self.last_run_trace = []
        self.last_run_citations = []
        self.last_run_evidence_groups = []
        self.last_run_parse_error_count = 0
        self.last_run_final_answer = None

    def run(self, user_query: str, max_steps=None, event_callback=None):
        del max_steps

        tool_trace_1 = {
            "step": 1,
            "type": "tool_call",
            "tool_name": "finance_kb_search",
            "tool_input": "比亚迪 2025 年第一季度业绩预告 重点",
            "tool_input_raw": "比亚迪 2025 年第一季度业绩预告的核心原因是什么？",
            "tool_input_normalized": "比亚迪 2025 年第一季度业绩预告 重点",
            "observation": "公告提到新能源汽车行业继续增长、销量创新高、海外销量提升以及规模效应带动盈利增长。",
            "evidence": {
                "citation_markers": ["[资料1]"],
                "citations": [
                    {
                        "source_text": "比亚迪 | 比亚迪2025年第一季度业绩预告 | 2026-03-24 | 第 2 页",
                        "snippet": "新能源汽车行业继续增长、销量创新高、海外销量提升。",
                    }
                ],
                "key_facts": ["新能源汽车行业继续增长", "销量创新高", "海外销量提升"],
            },
        }
        tool_trace_2 = {
            "step": 2,
            "type": "tool_call",
            "tool_name": "finance_kb_search",
            "tool_input": "比亚迪 2025 年年报重点",
            "tool_input_raw": "比亚迪 2025 年年报重点是什么？",
            "tool_input_normalized": "比亚迪 2025 年年报重点",
            "observation": "公告提到经营活动现金流变化、投资活动与筹资活动变化，以及投资收益对利润的影响。",
            "evidence": {
                "citation_markers": ["[资料2]"],
                "citations": [
                    {
                        "source_text": "比亚迪 | 比亚迪2025年年度报告 | 2026-03-28 | 第 11 页",
                        "snippet": "经营活动现金流变化、投资活动与筹资活动变化，以及投资收益影响。",
                    }
                ],
                "key_facts": ["经营活动现金流变化", "投资收益影响利润"],
            },
        }

        if event_callback is not None:
            event_callback({"type": "status", "trace": []})

        time.sleep(0.05)
        self.last_run_trace = [tool_trace_1]
        if event_callback is not None:
            event_callback({"type": "status", "trace": list(self.last_run_trace)})

        time.sleep(0.05)
        self.last_run_trace = [tool_trace_1, tool_trace_2]
        if event_callback is not None:
            event_callback({"type": "status", "trace": list(self.last_run_trace)})

        final_answer = (
            "主题一：业绩预告。比亚迪业绩预告重点是新能源汽车行业增长、销量创新高、海外销量提升，以及规模效应带动盈利增长。[资料1]\n\n"
            "主题二：年报重点。比亚迪年报重点包括经营活动现金流变化、投资活动与筹资活动变化，以及投资收益对利润的影响。[资料2]\n\n"
            "参考资料：\n"
            "[资料1] 比亚迪 | 比亚迪2025年第一季度业绩预告 | 2026-03-24 | 第 2 页\n"
            "[资料2] 比亚迪 | 比亚迪2025年年度报告 | 2026-03-28 | 第 11 页"
        )
        self.last_run_citations = [
            {
                "marker": "[资料1]",
                "source_text": "比亚迪 | 比亚迪2025年第一季度业绩预告 | 2026-03-24 | 第 2 页",
                "snippet": "新能源汽车行业继续增长、销量创新高、海外销量提升。",
            },
            {
                "marker": "[资料2]",
                "source_text": "比亚迪 | 比亚迪2025年年度报告 | 2026-03-28 | 第 11 页",
                "snippet": "经营活动现金流变化、投资活动与筹资活动变化，以及投资收益影响。",
            },
        ]
        self.last_run_evidence_groups = [
            {
                "group_index": 0,
                "tool_name": "finance_kb_search",
                "steps": [1],
                "key_facts": ["新能源汽车行业继续增长", "销量创新高", "海外销量提升"],
                "citations": [self.last_run_citations[0]],
                "citation_markers": ["[资料1]"],
            },
            {
                "group_index": 1,
                "tool_name": "finance_kb_search",
                "steps": [2],
                "key_facts": ["经营活动现金流变化", "投资收益影响利润"],
                "citations": [self.last_run_citations[1]],
                "citation_markers": ["[资料2]"],
            },
        ]
        self.last_run_trace = [
            tool_trace_1,
            tool_trace_2,
            {
                "step": 3,
                "type": "final_answer",
                "final_answer": final_answer,
                "citations": list(self.last_run_citations),
            },
        ]
        self.last_run_final_answer = final_answer
        self.memory.add_message("user", user_query)
        self.memory.add_message("assistant", final_answer)
        return final_answer


class TrendChartFakeAgent:
    def __init__(self) -> None:
        self.memory = FakeMemory()
        self.last_run_trace = []
        self.last_run_citations = []
        self.last_run_evidence_groups = []
        self.last_run_parse_error_count = 0
        self.last_run_final_answer = None

    def run(self, user_query: str, max_steps=None, event_callback=None):
        del max_steps

        chart_payload = {
            "card_type": "financial_trend",
            "title": "比亚迪 核心财务指标趋势",
            "subtitle": "根据已入库年报自动整理的多年份核心指标序列",
            "company_name": "比亚迪",
            "query": user_query,
            "start_year": 2023,
            "end_year": 2025,
            "default_metric": "营业收入",
            "metrics": [
                {
                    "metric_name": "营业收入",
                    "label": "营业收入",
                    "unit": "元",
                    "default_enabled": True,
                    "points": [
                        {"year": "2023", "value": 1000000.0, "value_display": "1000000", "unit": "元", "source_ref_id": "revenue::2023"},
                        {"year": "2024", "value": 1200000.0, "value_display": "1200000", "unit": "元", "source_ref_id": "revenue::2024"},
                        {"year": "2025", "value": 1500000.0, "value_display": "1500000", "unit": "元", "source_ref_id": "revenue::2025"},
                    ],
                    "source_refs": [
                        {
                            "source_ref_id": "revenue::2023",
                            "company_name": "比亚迪",
                            "metric_name": "营业收入",
                            "year": "2023",
                            "value_display": "1000000",
                            "announcement_id": "annual-2023",
                            "announcement_title": "比亚迪 2023 年年度报告",
                            "announcement_date": "2024-03-28",
                            "page_number": 11,
                            "source_text": "比亚迪 | 比亚迪 2023 年年度报告 | 2024-03-28 | 第 11 页",
                            "content_preview": "营业收入 1000000",
                            "evidence_unit_id": "u1",
                        },
                        {
                            "source_ref_id": "revenue::2024",
                            "company_name": "比亚迪",
                            "metric_name": "营业收入",
                            "year": "2024",
                            "value_display": "1200000",
                            "announcement_id": "annual-2024",
                            "announcement_title": "比亚迪 2024 年年度报告",
                            "announcement_date": "2025-03-28",
                            "page_number": 11,
                            "source_text": "比亚迪 | 比亚迪 2024 年年度报告 | 2025-03-28 | 第 11 页",
                            "content_preview": "营业收入 1200000",
                            "evidence_unit_id": "u2",
                        },
                        {
                            "source_ref_id": "revenue::2025",
                            "company_name": "比亚迪",
                            "metric_name": "营业收入",
                            "year": "2025",
                            "value_display": "1500000",
                            "announcement_id": "annual-2025",
                            "announcement_title": "比亚迪 2025 年年度报告",
                            "announcement_date": "2026-03-28",
                            "page_number": 11,
                            "source_text": "比亚迪 | 比亚迪 2025 年年度报告 | 2026-03-28 | 第 11 页",
                            "content_preview": "营业收入 1500000",
                            "evidence_unit_id": "u3",
                        },
                    ],
                }
            ],
            "source_refs": [
                {
                    "source_ref_id": "revenue::2023",
                    "company_name": "比亚迪",
                    "metric_name": "营业收入",
                    "year": "2023",
                    "value_display": "1000000",
                    "announcement_id": "annual-2023",
                    "announcement_title": "比亚迪 2023 年年度报告",
                    "announcement_date": "2024-03-28",
                    "page_number": 11,
                    "source_text": "比亚迪 | 比亚迪 2023 年年度报告 | 2024-03-28 | 第 11 页",
                    "content_preview": "营业收入 1000000",
                    "evidence_unit_id": "u1",
                }
            ],
        }
        citations = [
            {
                "marker": "[璧勬枡1]",
                "source_text": "比亚迪 | 比亚迪 2025 年年度报告 | 2026-03-28 | 第 11 页",
                "snippet": "营业收入 2025 年：1500000",
                "expanded_preview": "营业收入 2025 年：1500000",
            }
        ]
        tool_trace = {
            "step": 1,
            "type": "tool_call",
            "tool_name": "metric_trend_lookup",
            "tool_input": user_query,
            "tool_input_raw": user_query,
            "tool_input_normalized": user_query,
            "observation": "比亚迪 趋势图已整理完成。",
            "evidence": {
                "citation_markers": ["[璧勬枡1]"],
                "citations": citations,
                "key_facts": ["营业收入由 1000000 增至 1500000"],
                "render_payload": chart_payload,
                "display_only": True,
            },
        }

        if event_callback is not None:
            event_callback({"type": "status", "trace": []})
        time.sleep(0.02)

        final_answer = "比亚迪近三年核心财务指标整体呈增长态势。"
        self.last_run_citations = citations
        self.last_run_evidence_groups = [
            {
                "group_index": 0,
                "tool_name": "metric_trend_lookup",
                "steps": [1],
                "key_facts": ["营业收入由 1000000 增至 1500000"],
                "citations": citations,
                "citation_markers": ["[璧勬枡1]"],
                "render_payload": chart_payload,
                "display_only": True,
            }
        ]
        self.last_run_trace = [
            tool_trace,
            {
                "step": 2,
                "type": "final_answer",
                "final_answer": final_answer,
                "citations": list(citations),
            },
        ]
        self.last_run_final_answer = final_answer
        self.memory.add_message("user", user_query)
        self.memory.add_message("assistant", final_answer)
        return final_answer


class EventCardFakeAgent:
    def __init__(self) -> None:
        self.memory = FakeMemory()
        self.last_run_trace = []
        self.last_run_citations = []
        self.last_run_evidence_groups = []
        self.last_run_parse_error_count = 0
        self.last_run_final_answer = None

    def run(self, user_query: str, max_steps=None, event_callback=None):
        del max_steps

        render_payload = {
            "card_type": "event_card_list",
            "title": "宁德时代 关联交易公告",
            "subtitle": "默认展示最近 1 条关联交易公告",
            "company_name": "宁德时代",
            "event_type": "关联交易",
            "query": user_query,
            "total_hits": 1,
            "display_count": 1,
            "cards": [
                {
                    "event_id": "notice-1_related_party",
                    "event_type": "关联交易",
                    "announcement_title": "宁德时代关于关联交易的公告",
                    "announcement_date": "2026-04-08",
                    "summary": "公司与关联方签署采购框架协议。",
                    "risk_tips": [
                        "关注交易定价公允性。",
                        "关注关联方及关联董事是否依法回避表决。",
                    ],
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
        }
        citations = [
            {
                "marker": "[资料1]",
                "source_text": "宁德时代 | 宁德时代关于关联交易的公告 | 2026-04-08 | 第 5 页",
                "snippet": "公司与关联方签署采购框架协议。",
                "expanded_preview": "公司与关联方签署采购框架协议。",
            }
        ]
        tool_trace = {
            "step": 1,
            "type": "tool_call",
            "tool_name": "event_lookup",
            "tool_input": user_query,
            "tool_input_raw": user_query,
            "tool_input_normalized": user_query,
            "observation": "命中 1 条关联交易公告，以下展示最近 1 条。",
            "evidence": {
                "citation_markers": ["[资料1]"],
                "citations": citations,
                "key_facts": ["2026-04-08：公司与关联方签署采购框架协议。"],
                "render_payload": render_payload,
                "display_only": False,
            },
        }

        if event_callback is not None:
            event_callback({"type": "status", "trace": []})
        time.sleep(0.02)

        final_answer = "宁德时代最近披露了 1 条关联交易公告。"
        self.last_run_citations = citations
        self.last_run_evidence_groups = [
            {
                "group_index": 0,
                "tool_name": "event_lookup",
                "steps": [1],
                "key_facts": ["2026-04-08：公司与关联方签署采购框架协议。"],
                "citations": citations,
                "citation_markers": ["[资料1]"],
                "render_payload": render_payload,
                "display_only": False,
            }
        ]
        self.last_run_trace = [
            tool_trace,
            {
                "step": 2,
                "type": "final_answer",
                "final_answer": final_answer,
                "citations": list(citations),
            },
        ]
        self.last_run_final_answer = final_answer
        self.memory.add_message("user", user_query)
        self.memory.add_message("assistant", final_answer)
        return final_answer


@unittest.skipIf(TestClient is None or create_app is None, "webapp dependencies are not installed")
class WebAppTests(unittest.TestCase):
    def setUp(self) -> None:
        app = create_app(
            agent_factory=MultiStepFakeAgent,
            static_dir=Path(__file__).resolve().parent / "missing-dist",
            enable_finance_warmup=False,
        )
        self.client = TestClient(app)

    def test_meta_reports_default_warmup_state(self) -> None:
        meta = self.client.get("/api/meta").json()
        self.assertIn("finance_warmup", meta)
        self.assertEqual(meta["finance_warmup"]["enabled"], False)
        self.assertEqual(meta["finance_warmup"]["status"], "disabled")
        self.assertTrue(meta["embedding_runtime_local_only"])

    def test_session_lifecycle_and_job_polling(self) -> None:
        session = self.client.post("/api/sessions").json()
        session_id = session["session_id"]

        submit = self.client.post(
            f"/api/sessions/{session_id}/messages",
            json={"content": "帮我把比亚迪当前知识库里的业绩预告和年报重点分开整理，并分别概括重点。"},
        )
        self.assertEqual(submit.status_code, 202)
        job_id = submit.json()["job_id"]

        tool_call_status = None
        for _ in range(30):
            time.sleep(0.02)
            candidate = self.client.get(f"/api/sessions/{session_id}/jobs/{job_id}").json()
            if candidate["stream_phase"] == "tool_call":
                tool_call_status = candidate
                break
            if int((candidate.get("trace_summary") or {}).get("tool_count", 0) or 0) >= 1:
                tool_call_status = candidate
                break

        self.assertIsNotNone(tool_call_status)
        self.assertIn(tool_call_status["status"], {"running", "completed"})
        self.assertGreaterEqual(tool_call_status["trace_summary"]["tool_count"], 1)
        if tool_call_status["stream_phase"] == "tool_call":
            self.assertEqual(tool_call_status["partial_answer_text"], "")
        else:
            self.assertIn(tool_call_status["stream_phase"], {"answering", "completed"})

        running_status = None
        for _ in range(40):
            time.sleep(0.02)
            candidate = self.client.get(f"/api/sessions/{session_id}/jobs/{job_id}").json()
            if candidate["stream_phase"] == "answering" and candidate["partial_answer_text"]:
                running_status = candidate
                break

        self.assertIsNotNone(running_status)
        self.assertEqual(running_status["status"], "running")
        self.assertEqual(running_status["stream_phase"], "answering")
        self.assertTrue(running_status["partial_answer_text"])
        self.assertTrue(running_status["preview_blocks"])
        self.assertTrue(running_status["streaming"])
        self.assertIsNone(running_status["assistant_message"])
        self.assertEqual(running_status["trace_summary"]["tool_count"], 2)

        final_status = running_status
        for _ in range(60):
            time.sleep(0.02)
            final_status = self.client.get(f"/api/sessions/{session_id}/jobs/{job_id}").json()
            if final_status["status"] == "succeeded":
                break

        self.assertEqual(final_status["status"], "succeeded")
        self.assertEqual(final_status["stream_phase"], "succeeded")
        self.assertIn("assistant_message", final_status)
        self.assertTrue(final_status["assistant_message"]["answer_blocks"])
        self.assertEqual(final_status["assistant_message"]["metadata"]["tool_count"], 2)
        self.assertIn("reveal_latency", final_status["assistant_message"]["metadata"])
        self.assertEqual(len(final_status["assistant_message"]["metadata"]["citations"]), 2)
        self.assertEqual(len(final_status["assistant_message"]["reference_items"]), 2)
        self.assertEqual(
            final_status["assistant_message"]["metadata"]["trace"][0]["tool_input_raw"],
            "比亚迪 2025 年第一季度业绩预告的核心原因是什么？",
        )
        self.assertEqual(
            final_status["assistant_message"]["metadata"]["trace"][0]["tool_input_normalized"],
            "比亚迪 2025 年第一季度业绩预告 重点",
        )

        restored_session = self.client.get(f"/api/sessions/{session_id}").json()
        self.assertEqual(len(restored_session["messages"]), 2)

    def test_sse_events_include_tool_phase_then_reveal(self) -> None:
        session_id = self.client.post("/api/sessions").json()["session_id"]
        submit = self.client.post(
            f"/api/sessions/{session_id}/messages",
            json={"content": "帮我把比亚迪当前知识库里的业绩预告和年报重点分开整理，并分别概括重点。"},
        ).json()
        job_id = submit["job_id"]

        with self.client.stream("GET", f"/api/sessions/{session_id}/jobs/{job_id}/events") as response:
            body = "".join(response.iter_text())

        self.assertEqual(response.status_code, 200)
        self.assertIn("event: job_status", body)
        self.assertIn("event: answer_start", body)
        self.assertIn("event: answer_delta", body)
        self.assertIn("event: answer_complete", body)
        self.assertIn("主题一：业绩预告", body)
        self.assertIn("\"preview_blocks\"", body)

        event_names = [
            line.removeprefix("event: ").strip()
            for line in body.splitlines()
            if line.startswith("event: ")
        ]
        self.assertLess(event_names.index("job_status"), event_names.index("answer_start"))
        self.assertLess(event_names.index("answer_start"), event_names.index("answer_complete"))

        payload_lines = [line.removeprefix("data: ") for line in body.splitlines() if line.startswith("data: ")]
        payloads = [json.loads(line) for line in payload_lines]
        job_status_payloads = [payload for payload in payloads if "preview_blocks" in payload]
        answer_delta_payloads = [payload for payload in payloads if payload.get("delta")]
        answer_complete_payload = next(payload for payload in payloads if payload.get("assistant_message"))

        self.assertTrue(any(payload["stream_phase"] == "tool_call" for payload in job_status_payloads))
        self.assertTrue(any(payload["stream_phase"] == "answering" and payload["preview_blocks"] for payload in job_status_payloads))
        self.assertTrue(answer_delta_payloads)
        self.assertEqual(
            answer_delta_payloads[-1]["full_text"],
            answer_complete_payload["assistant_message"]["content"],
        )
        self.assertEqual(answer_complete_payload["assistant_message"]["metadata"]["tool_count"], 2)
        self.assertEqual(len(answer_complete_payload["assistant_message"]["metadata"]["evidence_groups"]), 2)

    def test_same_session_rejects_parallel_messages(self) -> None:
        session_id = self.client.post("/api/sessions").json()["session_id"]

        first_submit = self.client.post(
            f"/api/sessions/{session_id}/messages",
            json={"content": "第一条问题"},
        )
        self.assertEqual(first_submit.status_code, 202)

        second_submit = self.client.post(
            f"/api/sessions/{session_id}/messages",
            json={"content": "第二条问题"},
        )
        self.assertEqual(second_submit.status_code, 409)

    def test_final_assistant_message_can_prepend_chart_block(self) -> None:
        app = create_app(
            agent_factory=TrendChartFakeAgent,
            static_dir=Path(__file__).resolve().parent / "missing-dist",
            enable_finance_warmup=False,
        )
        client = TestClient(app)
        session_id = client.post("/api/sessions").json()["session_id"]

        submit = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"content": "比亚迪 2025 年年报趋势怎么看？"},
        )
        self.assertEqual(submit.status_code, 202)
        job_id = submit.json()["job_id"]

        final_status = None
        for _ in range(50):
            time.sleep(0.02)
            candidate = client.get(f"/api/sessions/{session_id}/jobs/{job_id}").json()
            if candidate["status"] == "succeeded":
                final_status = candidate
                break

        self.assertIsNotNone(final_status)
        self.assertEqual(final_status["assistant_message"]["answer_blocks"][0]["block_type"], "chart")
        self.assertEqual(
            final_status["assistant_message"]["answer_blocks"][0]["chart_payload"]["company_name"],
            "比亚迪",
        )

    def test_final_assistant_message_can_prepend_event_cards_block(self) -> None:
        app = create_app(
            agent_factory=EventCardFakeAgent,
            static_dir=Path(__file__).resolve().parent / "missing-dist",
            enable_finance_warmup=False,
        )
        client = TestClient(app)
        session_id = client.post("/api/sessions").json()["session_id"]

        submit = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"content": "宁德时代最近有没有关联交易公告？"},
        )
        self.assertEqual(submit.status_code, 202)
        job_id = submit.json()["job_id"]

        final_status = None
        for _ in range(50):
            time.sleep(0.02)
            candidate = client.get(f"/api/sessions/{session_id}/jobs/{job_id}").json()
            if candidate["status"] == "succeeded":
                final_status = candidate
                break

        self.assertIsNotNone(final_status)
        self.assertEqual(final_status["assistant_message"]["answer_blocks"][0]["block_type"], "event_cards")
        self.assertEqual(
            final_status["assistant_message"]["answer_blocks"][0]["event_cards_payload"]["company_name"],
            "宁德时代",
        )

if __name__ == "__main__":
    unittest.main()
