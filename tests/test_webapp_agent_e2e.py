from __future__ import annotations

import json
import time
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient
except ModuleNotFoundError:  # pragma: no cover - local environment guard
    TestClient = None

from agent import Agent, scripted_llm_caller_factory
from tools.dispatcher import ToolSpec, tool_registry
from webapp import create_app


@unittest.skipIf(TestClient is None, "webapp dependencies are not installed")
class WebAppAgentE2ETests(unittest.TestCase):
    def test_message_job_polling_uses_real_agent_native_tool_call_and_dispatcher(self) -> None:
        created_agents: list[Agent] = []

        def build_agent() -> Agent:
            agent = Agent(
                client="fake-client",
                llm_caller=scripted_llm_caller_factory(
                    [
                        {
                            "role": "assistant",
                            "content": "",
                            "reasoning_content": "Use the calculator tool for the requested arithmetic.",
                            "tool_calls": [
                                {
                                    "id": "call-calc-1",
                                    "type": "function",
                                    "function": {
                                        "name": "calc",
                                        "arguments": json.dumps({"expression": "40 + 2"}),
                                    },
                                }
                            ],
                        },
                        {
                            "role": "assistant",
                            "content": "The result is 42.",
                            "reasoning_content": "The dispatcher returned the calculated value.",
                        },
                    ]
                ),
            )
            created_agents.append(agent)
            return agent

        app = create_app(
            agent_factory=build_agent,
            static_dir=Path(__file__).resolve().parent / "missing-dist",
            enable_finance_warmup=False,
        )
        client = TestClient(app)

        session_response = client.post("/api/sessions")
        self.assertEqual(session_response.status_code, 201)
        session_id = session_response.json()["session_id"]

        submit_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"content": "Calculate 40 + 2."},
        )
        self.assertEqual(submit_response.status_code, 202)
        job_id = submit_response.json()["job_id"]

        final_status = None
        for _ in range(80):
            time.sleep(0.02)
            candidate = client.get(f"/api/sessions/{session_id}/jobs/{job_id}")
            self.assertEqual(candidate.status_code, 200)
            payload = candidate.json()
            if payload["status"] == "succeeded":
                final_status = payload
                break

        self.assertIsNotNone(final_status)
        assert final_status is not None
        self.assertEqual(final_status["status"], "succeeded")
        self.assertEqual(final_status["trace_summary"]["tool_count"], 1)
        self.assertEqual(final_status["assistant_message"]["metadata"]["tool_count"], 1)

        metadata = final_status["assistant_message"]["metadata"]
        run_trace = metadata["trace"]
        tool_trace = [item for item in run_trace if item.get("type") == "tool_call"]
        self.assertEqual(len(tool_trace), 1)
        self.assertEqual(tool_trace[0]["tool_name"], "calc")
        self.assertEqual(tool_trace[0]["tool_input"], "40 + 2")
        self.assertEqual(tool_trace[0]["tool_call_id"], "call-calc-1")
        self.assertEqual(str(tool_trace[0]["observation"]), "42")
        self.assertEqual(run_trace[-1]["type"], "final_answer")
        self.assertEqual(metadata["final_answer"], "The result is 42.")

        self.assertEqual(len(created_agents), 1)
        self.assertEqual(created_agents[0].last_run_trace[0]["tool_name"], run_trace[0]["tool_name"])
        self.assertEqual(created_agents[0].last_run_trace[0]["tool_call_id"], run_trace[0]["tool_call_id"])
        self.assertEqual(created_agents[0].last_run_trace[0]["observation"], run_trace[0]["observation"])
        self.assertTrue(
            any(
                message.get("role") == "assistant"
                and message.get("tool_calls")
                and message["tool_calls"][0]["function"]["name"] == "calc"
                for message in created_agents[0].last_run_messages
            )
        )

    def test_message_job_polling_exposes_finance_kb_search_trace(self) -> None:
        original_spec = tool_registry["finance_kb_search"]

        def fake_finance_runner(query: str) -> str:
            return json.dumps(
                {
                    "tool_name": "finance_kb_search",
                    "success": True,
                    "tool_status": "ok",
                    "planner_observation": "东方财富 2025 年年报显示经营重点包括财富管理与AI能力建设。[资料1]",
                    "evidence_payload": {
                        "tool_name": "finance_kb_search",
                        "answer_text": "东方财富 2025 年年报显示经营重点包括财富管理与AI能力建设。[资料1]",
                        "citations": [
                            {
                                "unit_id": "u-eastmoney-2025",
                                "stock_code": "300059",
                                "company_name": "东方财富",
                                "announcement_title": "东方财富:2025年年度报告",
                                "announcement_type": "年报",
                                "report_year": "2025",
                                "page_number": 12,
                                "unit_type": "paragraph",
                                "content_preview": "经营重点包括财富管理与AI能力建设。",
                            }
                        ],
                    },
                },
                ensure_ascii=False,
            )

        tool_registry["finance_kb_search"] = ToolSpec(
            name=original_spec.name,
            description=original_spec.description,
            argument_name=original_spec.argument_name,
            argument_description=original_spec.argument_description,
            runner=fake_finance_runner,
        )
        try:
            created_agents: list[Agent] = []

            def build_agent() -> Agent:
                agent = Agent(
                    client="fake-client",
                    llm_caller=scripted_llm_caller_factory(
                        [
                            {
                                "role": "assistant",
                                "content": "",
                                "reasoning_content": "Use finance_kb_search through the dispatcher.",
                                "tool_calls": [
                                    {
                                        "id": "call-finance-kb-1",
                                        "type": "function",
                                        "function": {
                                            "name": "finance_kb_search",
                                            "arguments": json.dumps(
                                                {"query": "东方财富 2025 年年报经营重点"},
                                                ensure_ascii=False,
                                            ),
                                        },
                                    }
                                ],
                            },
                            {
                                "role": "assistant",
                                "content": "东方财富 2025 年年报显示经营重点包括财富管理与AI能力建设。",
                                "reasoning_content": "Use the finance KB observation only.",
                            },
                        ]
                    ),
                )
                created_agents.append(agent)
                return agent

            app = create_app(
                agent_factory=build_agent,
                static_dir=Path(__file__).resolve().parent / "missing-dist",
                enable_finance_warmup=False,
            )
            client = TestClient(app)
            session_id = client.post("/api/sessions").json()["session_id"]
            submit_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"content": "东方财富2025年年报经营重点是什么？"},
            )
            self.assertEqual(submit_response.status_code, 202)
            job_id = submit_response.json()["job_id"]

            final_status = None
            for _ in range(80):
                time.sleep(0.02)
                candidate = client.get(f"/api/sessions/{session_id}/jobs/{job_id}")
                self.assertEqual(candidate.status_code, 200)
                payload = candidate.json()
                if payload["status"] == "succeeded":
                    final_status = payload
                    break

            self.assertIsNotNone(final_status)
            assert final_status is not None
            trace = final_status["assistant_message"]["metadata"]["trace"]
            finance_trace = [item for item in trace if item.get("tool_name") == "finance_kb_search"]
            self.assertEqual(len(finance_trace), 1)
            self.assertEqual(finance_trace[0]["tool_call_id"], "call-finance-kb-1")
            self.assertEqual(finance_trace[0]["tool_input"], "东方财富 2025 年年报重点")
            self.assertIn("东方财富", finance_trace[0]["observation"])
            self.assertEqual(created_agents[0].last_run_trace[0]["tool_name"], "finance_kb_search")
        finally:
            tool_registry["finance_kb_search"] = original_spec


if __name__ == "__main__":
    unittest.main()
