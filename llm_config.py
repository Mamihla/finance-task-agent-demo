from __future__ import annotations

import os
import random
from typing import Any, Dict, List, Optional

KIMI_MODEL_NAME = "kimi-k2.5"
KIMI_BASE_URL = "https://api.moonshot.cn/v1"
KIMI_API_KEY_ENV_NAMES = ("MOONSHOT_API_KEY", "KIMI_API_KEY")
DEEPSEEK_MODEL_NAME = "deepseek-v4-flash"
DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
DEEPSEEK_API_KEY_ENV_NAME = "DEEPSEEK_API_KEY"
DEFAULT_KIMI_TIMEOUT_SECONDS = 45.0
DEFAULT_DEEPSEEK_TIMEOUT_SECONDS = 35.0
DEFAULT_KIMI_RETRY_COUNT = 2
DEFAULT_DEEPSEEK_RETRY_COUNT = 2


def get_kimi_api_key() -> str:
    for env_name in KIMI_API_KEY_ENV_NAMES:
        api_key = os.getenv(env_name, "").strip()
        if api_key:
            return api_key

    raise EnvironmentError("缺少 KIMI_API_KEY 或 MOONSHOT_API_KEY，无法初始化 Kimi 客户端")


def get_deepseek_api_key() -> str:
    api_key = os.getenv(DEEPSEEK_API_KEY_ENV_NAME, "").strip()
    if api_key:
        return api_key
    raise EnvironmentError("缺少 DEEPSEEK_API_KEY，无法初始化 DeepSeek 客户端")


def get_deepseek_base_url() -> str:
    return os.getenv("DEEPSEEK_BASE_URL", "").strip() or DEEPSEEK_BASE_URL


def _read_positive_float_env(env_name: str, default: float) -> float:
    raw_value = os.getenv(env_name, "").strip()
    if not raw_value:
        return float(default)
    try:
        parsed = float(raw_value)
    except ValueError:
        return float(default)
    return parsed if parsed > 0 else float(default)


def _read_non_negative_int_env(env_name: str, default: int) -> int:
    raw_value = os.getenv(env_name, "").strip()
    if not raw_value:
        return int(default)
    try:
        parsed = int(raw_value)
    except ValueError:
        return int(default)
    return parsed if parsed >= 0 else int(default)


def get_kimi_request_timeout_seconds() -> float:
    return _read_positive_float_env("KIMI_TIMEOUT_SECONDS", DEFAULT_KIMI_TIMEOUT_SECONDS)


def get_deepseek_request_timeout_seconds() -> float:
    return _read_positive_float_env("DEEPSEEK_TIMEOUT_SECONDS", DEFAULT_DEEPSEEK_TIMEOUT_SECONDS)


def get_kimi_retry_count() -> int:
    return _read_non_negative_int_env("KIMI_RETRY_COUNT", DEFAULT_KIMI_RETRY_COUNT)


def get_deepseek_retry_count() -> int:
    return _read_non_negative_int_env("DEEPSEEK_RETRY_COUNT", DEFAULT_DEEPSEEK_RETRY_COUNT)


def classify_provider_error(exc: Exception) -> str:
    error_text = "{} {}".format(type(exc).__name__, str(exc)).lower()
    if any(token in error_text for token in ["engine_overloaded", "engine overloaded", "currently overloaded", "overloaded_error"]):
        return "engine_overloaded"
    if any(token in error_text for token in ["timed out", "timeout", "readtimeout", "connecttimeout"]):
        return "timeout"
    if any(token in error_text for token in ["429", "rate limit", "ratelimit"]):
        return "rate_limit"
    if any(
        token in error_text
        for token in [
            "invalid_request_error",
            "invalid request",
            "bad request",
            "error code: 400",
            "status code: 400",
            "reasoning_content is missing",
        ]
    ):
        return "invalid_request"
    if any(token in error_text for token in ["401", "403", "api key", "authentication", "unauthorized", "forbidden"]):
        return "auth_error"
    if any(token in error_text for token in ["500", "502", "503", "504", "server error", "apiconnectionerror", "connection error", "service unavailable", "bad gateway"]):
        return "transient_api_error"
    if any(token in error_text for token in ["json", "decode", "invalid response", "malformed"]):
        return "malformed_response"
    return "unknown_error"


def should_retry_provider_error(error_kind: str) -> bool:
    return str(error_kind or "").strip() in {"timeout", "rate_limit", "engine_overloaded", "transient_api_error", "malformed_response"}


def compute_retry_delay_seconds(attempt_index: int, *, base_delay: float = 0.8) -> float:
    attempt = max(0, int(attempt_index))
    jitter = random.uniform(0.0, 0.2)
    return min(4.0, float(base_delay) * (2 ** attempt) + jitter)


def build_kimi_extra_body(*, thinking_enabled: bool = True) -> Dict[str, Any]:
    thinking_type = "enabled" if thinking_enabled else "disabled"
    return {"thinking": {"type": thinking_type}}


def build_kimi_chat_completion_kwargs(
    messages: List[Dict[str, Any]],
    *,
    stream: bool = False,
    tools: Optional[List[Dict[str, Any]]] = None,
    tool_choice: Optional[str] = None,
    thinking_enabled: bool = True,
    max_completion_tokens: Optional[int] = None,
) -> Dict[str, Any]:
    kwargs: Dict[str, Any] = {
        "model": KIMI_MODEL_NAME,
        "messages": messages,
        "extra_body": build_kimi_extra_body(thinking_enabled=thinking_enabled),
    }
    if stream:
        kwargs["stream"] = True
    if tools:
        kwargs["tools"] = tools
    if tool_choice:
        kwargs["tool_choice"] = tool_choice
    if max_completion_tokens is not None:
        kwargs["max_completion_tokens"] = max_completion_tokens
    return kwargs


def build_deepseek_chat_completion_kwargs(
    messages: List[Dict[str, Any]],
    *,
    stream: bool = False,
    temperature: Optional[float] = None,
) -> Dict[str, Any]:
    kwargs: Dict[str, Any] = {
        "model": DEEPSEEK_MODEL_NAME,
        "messages": messages,
    }
    if stream:
        kwargs["stream"] = True
    if temperature is not None:
        kwargs["temperature"] = temperature
    return kwargs
