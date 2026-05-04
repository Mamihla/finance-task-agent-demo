from __future__ import annotations

import unittest
from unittest.mock import patch

from llm_config import (
    DEEPSEEK_MODEL_NAME,
    KIMI_MODEL_NAME,
    build_deepseek_chat_completion_kwargs,
    build_kimi_chat_completion_kwargs,
    build_kimi_extra_body,
    classify_provider_error,
    compute_retry_delay_seconds,
    get_deepseek_api_key,
    get_deepseek_request_timeout_seconds,
    get_deepseek_retry_count,
    get_kimi_api_key,
    get_kimi_request_timeout_seconds,
    get_kimi_retry_count,
    should_retry_provider_error,
)


class LlmConfigTests(unittest.TestCase):
    def test_get_kimi_api_key_prefers_official_env_name(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "KIMI_API_KEY": "kimi-key",
                "MOONSHOT_API_KEY": " moonshot-key ",
            },
            clear=False,
        ):
            self.assertEqual(get_kimi_api_key(), "moonshot-key")

    def test_get_kimi_api_key_falls_back_to_compat_env_name(self) -> None:
        with patch.dict("os.environ", {"KIMI_API_KEY": "kimi-key", "MOONSHOT_API_KEY": ""}, clear=False):
            self.assertEqual(get_kimi_api_key(), "kimi-key")

    def test_build_kimi_extra_body_enables_thinking_by_default(self) -> None:
        self.assertEqual(build_kimi_extra_body(), {"thinking": {"type": "enabled"}})
        self.assertEqual(build_kimi_extra_body(thinking_enabled=False), {"thinking": {"type": "disabled"}})

    def test_build_kimi_chat_completion_kwargs_supports_tools(self) -> None:
        messages = [{"role": "user", "content": "你好"}]
        tools = [
            {
                "type": "function",
                "function": {
                    "name": "calc",
                    "description": "calc",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ]

        kwargs = build_kimi_chat_completion_kwargs(
            messages,
            stream=True,
            tools=tools,
            tool_choice="auto",
            max_completion_tokens=1200,
        )

        self.assertEqual(kwargs["model"], KIMI_MODEL_NAME)
        self.assertEqual(kwargs["messages"], messages)
        self.assertEqual(kwargs["tools"], tools)
        self.assertEqual(kwargs["tool_choice"], "auto")
        self.assertTrue(kwargs["stream"])
        self.assertEqual(kwargs["extra_body"], build_kimi_extra_body())
        self.assertEqual(kwargs["max_completion_tokens"], 1200)
        self.assertNotIn("temperature", kwargs)

    def test_get_deepseek_api_key_reads_env_name(self) -> None:
        with patch.dict("os.environ", {"DEEPSEEK_API_KEY": " deepseek-key "}, clear=False):
            self.assertEqual(get_deepseek_api_key(), "deepseek-key")

    def test_build_deepseek_chat_completion_kwargs(self) -> None:
        messages = [{"role": "user", "content": "你好"}]

        kwargs = build_deepseek_chat_completion_kwargs(
            messages,
            stream=True,
            temperature=0.2,
        )

        self.assertEqual(kwargs["model"], DEEPSEEK_MODEL_NAME)
        self.assertEqual(kwargs["messages"], messages)
        self.assertTrue(kwargs["stream"])
        self.assertEqual(kwargs["temperature"], 0.2)

    def test_deepseek_default_model_is_v4_flash(self) -> None:
        self.assertEqual(DEEPSEEK_MODEL_NAME, "deepseek-v4-flash")

    def test_timeout_and_retry_env_helpers(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "KIMI_TIMEOUT_SECONDS": "55",
                "DEEPSEEK_TIMEOUT_SECONDS": "42",
                "KIMI_RETRY_COUNT": "3",
                "DEEPSEEK_RETRY_COUNT": "4",
            },
            clear=False,
        ):
            self.assertEqual(get_kimi_request_timeout_seconds(), 55.0)
            self.assertEqual(get_deepseek_request_timeout_seconds(), 42.0)
            self.assertEqual(get_kimi_retry_count(), 3)
            self.assertEqual(get_deepseek_retry_count(), 4)

    def test_provider_error_classification_and_retry_policy(self) -> None:
        self.assertEqual(classify_provider_error(RuntimeError("429 rate limit exceeded")), "rate_limit")
        self.assertEqual(classify_provider_error(RuntimeError("read timeout")), "timeout")
        self.assertEqual(classify_provider_error(RuntimeError("500 internal server error")), "transient_api_error")
        self.assertEqual(
            classify_provider_error(
                RuntimeError("Error code: 400 - {'error': {'message': 'thinking is enabled but reasoning_content is missing', 'type': 'invalid_request_error'}}")
            ),
            "invalid_request",
        )
        self.assertTrue(should_retry_provider_error("timeout"))
        self.assertTrue(should_retry_provider_error("rate_limit"))
        self.assertFalse(should_retry_provider_error("auth_error"))
        self.assertFalse(should_retry_provider_error("invalid_request"))
        self.assertGreater(compute_retry_delay_seconds(0), 0.0)


if __name__ == "__main__":
    unittest.main()
