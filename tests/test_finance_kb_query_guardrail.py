from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from agent import Agent, normalize_finance_kb_action_input, scripted_llm_caller_factory
from finance.finance_rag import (
    QUESTION_TYPE_ANNUAL_HIGHLIGHT,
    QUESTION_TYPE_FORECAST_HIGHLIGHT,
    QUESTION_TYPE_FORECAST_REASON,
    classify_question_type,
)
from tools.finance_kb_tool import normalize_finance_kb_query


def build_finance_tool_call(query: str, *, call_id: str) -> dict[str, object]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "finance_kb_search",
            "arguments": json.dumps({"query": query}, ensure_ascii=False),
        },
    }


class FinanceKbQueryGuardrailTests(unittest.TestCase):
    def test_theme_digest_rewrites_reason_like_query_to_forecast_highlight(self) -> None:
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "先查业绩预告。",
                        "tool_calls": [
                            build_finance_tool_call("比亚迪 2025 年第一季度业绩预告的核心原因是什么？", call_id="call-1"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "再查年报重点。",
                        "tool_calls": [
                            build_finance_tool_call("比亚迪 2025 年年报重点是什么？", call_id="call-2"),
                        ],
                    },
                    {"role": "assistant", "content": "已完成分主题整理。"},
                ]
            ),
        )

        with patch("agent.execute_tool", side_effect=lambda tool_name, tool_input: "{}:{}".format(tool_name, tool_input)):
            agent.run("帮我把比亚迪当前知识库里的业绩预告和年报重点分开整理，并分别概括重点。")

        first_call = agent.last_run_trace[0]
        second_call = agent.last_run_trace[1]
        self.assertEqual(first_call["tool_input_raw"], "比亚迪 2025 年第一季度业绩预告的核心原因是什么？")
        self.assertEqual(first_call["tool_input_normalized"], "比亚迪 2025 年第一季度业绩预告 重点")
        self.assertEqual(classify_question_type(first_call["tool_input"]), QUESTION_TYPE_FORECAST_HIGHLIGHT)
        self.assertEqual(second_call["tool_input_normalized"], "比亚迪 2025 年年报重点")
        self.assertEqual(classify_question_type(second_call["tool_input"]), QUESTION_TYPE_ANNUAL_HIGHLIGHT)

    def test_explicit_theme_digest_reason_request_is_preserved(self) -> None:
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "先查业绩预告原因。",
                        "tool_calls": [
                            build_finance_tool_call("比亚迪 2025 年第一季度业绩预告的核心原因是什么？", call_id="call-1"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "再查年报重点。",
                        "tool_calls": [
                            build_finance_tool_call("比亚迪 2025 年年报重点是什么？", call_id="call-2"),
                        ],
                    },
                    {"role": "assistant", "content": "已完成分主题整理。"},
                ]
            ),
        )

        with patch("agent.execute_tool", side_effect=lambda tool_name, tool_input: "{}:{}".format(tool_name, tool_input)):
            agent.run("帮我把比亚迪当前知识库里的业绩预告原因和年报重点分开整理，并分别概括重点。")

        first_call = agent.last_run_trace[0]
        second_call = agent.last_run_trace[1]
        self.assertEqual(first_call["tool_input_normalized"], "比亚迪 2025 年第一季度业绩预告 原因")
        self.assertEqual(classify_question_type(first_call["tool_input"]), QUESTION_TYPE_FORECAST_REASON)
        self.assertEqual(classify_question_type(second_call["tool_input"]), QUESTION_TYPE_ANNUAL_HIGHLIGHT)

    def test_single_forecast_reason_query_stays_reason(self) -> None:
        normalized = normalize_finance_kb_action_input(
            "通威股份 2025 年年度业绩预告的核心原因是什么？",
            "通威股份 2025 年年度业绩预告的核心原因是什么？",
            [],
        )

        self.assertEqual(normalized, "通威股份 2025 年年度业绩预告 原因")
        self.assertEqual(classify_question_type(normalized), QUESTION_TYPE_FORECAST_REASON)

    def test_finance_kb_query_normalizes_main_business_alias(self) -> None:
        normalized = normalize_finance_kb_query("请帮我看下比亚迪年报里主营业务是什么？")
        self.assertEqual(normalized, "比亚迪年报里主要业务")


if __name__ == "__main__":
    unittest.main()
