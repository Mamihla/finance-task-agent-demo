"""对话历史滑动窗口、近似 token 容量控制与摘要压缩。

当前这个版本只解决一个问题：
- 只保留最近 N 轮完整 user / assistant 问答

作用域刻意收窄为：
- 只支持 user / assistant
- 不处理 system / tool / observation
- 不处理摘要压缩
- 不引入精确 tokenizer

因此，这里的裁剪逻辑依赖一个前提：
- history 始终保持严格的 user -> assistant 成对结构

后续如果要接入 tool / observation / summary，需要在这个基础上继续扩展，
不能直接复用“超过上限就删前 2 条”的规则。
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional


ALLOWED_ROLES = {"user", "assistant"}
DEFAULT_MAX_TURNS = 5
DEFAULT_MAX_TOKENS = 2000
MESSAGE_TOKEN_OVERHEAD = 4
DEFAULT_SUMMARY_FALLBACK = ""
HISTORY_SUMMARY_HEADER = "【历史记忆摘要】"


def count_tokens(text: str) -> int:
    """用近似规则估算 token 数。

    当前使用工程折中：
    - 中文 / 混合文本统一按 len(text) * 1.5 估算

    这不是精确 tokenizer 计数，只用于当前 MVP 的容量控制。
    """
    if not isinstance(text, str):
        raise TypeError("text 必须是字符串")

    return int(len(text) * 1.5)


def count_message_tokens(message: Dict[str, str]) -> int:
    """估算单条消息的 token 成本。"""
    if not isinstance(message, dict):
        raise TypeError("message 必须是字典")
    if "content" not in message:
        raise KeyError("message 缺少 content 字段")

    return count_tokens(message["content"]) + MESSAGE_TOKEN_OVERHEAD


def format_messages_for_summary(messages: List[Dict[str, str]]) -> str:
    """把消息列表转成适合摘要的文本。"""
    lines = []
    for message in messages:
        role = message["role"]
        content = message["content"]
        lines.append("{}: {}".format(role, content))
    return "\n".join(lines)


def build_summary_prompt(existing_summary: str, old_messages: List[Dict[str, str]]) -> str:
    """构造摘要压缩 Prompt。"""
    summary_block = existing_summary.strip() if existing_summary.strip() else "无"
    expired_block = format_messages_for_summary(old_messages)

    return """你是一个对话记忆压缩器。请把【已有摘要】和【即将过期的旧对话】合并成一段更短的新摘要。

要求：
1. 保留用户偏好、关键事实、未完成任务、后续理解需要的上下文。
2. 删除寒暄、重复表达和无关细节。
3. 输出尽量简短，控制在 100 字左右。
4. 只输出摘要文本，不要加标题，不要解释。

【已有摘要】
{summary_block}

【即将过期的旧对话】
{expired_block}
""".format(
        summary_block=summary_block,
        expired_block=expired_block,
    )


def llm_memory_summarizer(prompt: str) -> str:
    """使用当前项目的 LLM 配置执行一次摘要压缩。"""
    from agent import MODEL_NAME, get_client

    client = get_client()
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{"role": "user", "content": prompt}],
    )
    content = response.choices[0].message.content or ""
    return content.strip()


class MemoryManager:
    """最小版对话历史管理器。"""

    def __init__(
        self,
        max_turns: int = DEFAULT_MAX_TURNS,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        summarizer: Optional[Callable[[str], str]] = None,
    ) -> None:
        if not isinstance(max_turns, int):
            raise TypeError("max_turns 必须是整数")
        if max_turns <= 0:
            raise ValueError("max_turns 必须大于 0")
        if not isinstance(max_tokens, int):
            raise TypeError("max_tokens 必须是整数")
        if max_tokens <= 0:
            raise ValueError("max_tokens 必须大于 0")

        self.max_turns = max_turns
        self.max_tokens = max_tokens
        self.summarizer = summarizer
        self.history: List[Dict[str, str]] = []
        self.summary = DEFAULT_SUMMARY_FALLBACK
        self.last_compression_success = False
        self.last_compression_error: Optional[str] = None

    def add_message(self, role: str, content: str) -> None:
        """追加一条消息，并在需要时裁剪最老的一轮。"""
        validated_role = self._validate_role(role)
        validated_content = self._validate_content(content)

        self.history.append(
            {
                "role": validated_role,
                "content": validated_content,
            }
        )
        self._trim_history()

    def get_messages(self) -> List[Dict[str, str]]:
        """返回当前可安全发给 LLM 的有效消息窗口。

        这里不是简单返回全部 history，而是在“最近 N 轮”基础上，
        再按 max_tokens 做一次从后往前的容量裁剪。

        裁剪规则：
        - 最新消息优先保留
        - 如果最新一条消息本身超限，也至少保留这一条，不返回空列表
        """
        if not self.history:
            return []

        selected_reversed: List[Dict[str, str]] = []
        total_tokens = 0

        for message in reversed(self.history):
            message_tokens = count_message_tokens(message)

            if not selected_reversed:
                selected_reversed.append(message)
                total_tokens += message_tokens
                continue

            if total_tokens + message_tokens > self.max_tokens:
                break

            selected_reversed.append(message)
            total_tokens += message_tokens

        return list(reversed(selected_reversed))

    def get_summary(self) -> str:
        """返回当前累积摘要。"""
        return self.summary

    def get_context_for_llm(self, system_prompt: str) -> List[Dict[str, str]]:
        """返回可直接发送给 LLM 的标准 messages 列表。

        结构为：
        1. 一个合成后的 system message
        2. 当前经过轮次与 token 双重裁剪后的近期消息窗口
        """
        validated_system_prompt = self._validate_system_prompt(system_prompt)
        final_system_prompt = validated_system_prompt

        if self.summary.strip():
            final_system_prompt = "{}\n\n{}\n{}".format(
                validated_system_prompt,
                HISTORY_SUMMARY_HEADER,
                self.summary.strip(),
            )

        recent_messages = self.get_messages()

        return [{"role": "system", "content": final_system_prompt}] + recent_messages

    def _trim_history(self) -> None:
        """按完整轮次裁剪最老的一轮。

        当前实现依赖 history 始终保持严格的 user -> assistant 成对结构，
        所以当消息数超过 max_turns * 2 时，直接删除最前面的 2 条消息。
        """
        max_message_count = self.max_turns * 2

        while len(self.history) > max_message_count:
            expired_messages = list(self.history[:2])
            self._compress_memory(expired_messages)
            del self.history[:2]

    def _compress_memory(self, old_messages: List[Dict[str, str]]) -> None:
        """把即将过期的旧消息压缩进 summary。

        当前采用同步触发。
        如果摘要失败，不阻塞主流程，但会记录失败状态。
        """
        self.last_compression_success = False
        self.last_compression_error = None

        if not old_messages:
            return

        if self.summarizer is None:
            self.last_compression_error = "summarizer_not_configured"
            return

        prompt = build_summary_prompt(self.summary, old_messages)

        try:
            new_summary = self.summarizer(prompt)
            if not isinstance(new_summary, str):
                raise TypeError("summarizer 返回值必须是字符串")

            cleaned_summary = new_summary.strip()
            if not cleaned_summary:
                raise ValueError("summarizer 返回了空摘要")

            self.summary = cleaned_summary
            self.last_compression_success = True
            self.last_compression_error = None
        except Exception as exc:
            self.last_compression_success = False
            self.last_compression_error = str(exc)

    @staticmethod
    def _validate_system_prompt(system_prompt: str) -> str:
        if not isinstance(system_prompt, str):
            raise TypeError("system_prompt 必须是字符串")

        cleaned_system_prompt = system_prompt.strip()
        if not cleaned_system_prompt:
            raise ValueError("system_prompt 不能为空字符串")

        return cleaned_system_prompt

    @staticmethod
    def _validate_role(role: str) -> str:
        if not isinstance(role, str):
            raise TypeError("role 必须是字符串")

        cleaned_role = role.strip()
        if cleaned_role not in ALLOWED_ROLES:
            raise ValueError("role 只能是 'user' 或 'assistant'")

        return cleaned_role

    @staticmethod
    def _validate_content(content: str) -> str:
        if not isinstance(content, str):
            raise TypeError("content 必须是字符串")

        cleaned_content = content.strip()
        if not cleaned_content:
            raise ValueError("content 不能为空字符串")

        return cleaned_content


def run_memory_smoke_test(max_turns: int = DEFAULT_MAX_TURNS) -> Dict[str, object]:
    """构造 6 轮确定性对话，验证只保留最后 5 轮。"""
    manager = MemoryManager(max_turns=max_turns)

    for turn in range(1, 7):
        manager.add_message("user", "user-{}".format(turn))
        manager.add_message("assistant", "assistant-{}".format(turn))

    messages = manager.get_messages()

    return {
        "max_turns": max_turns,
        "message_count": len(messages),
        "messages": messages,
        "first_message": messages[0] if messages else None,
        "last_message": messages[-1] if messages else None,
    }


def fake_memory_summarizer(_: str) -> str:
    """用于本地确定性测试的伪摘要函数。"""
    return "测试摘要"


def failing_memory_summarizer(_: str) -> str:
    """用于验证失败降级的伪摘要函数。"""
    raise RuntimeError("fake_summary_failure")


def run_summary_fake_test(max_turns: int = DEFAULT_MAX_TURNS) -> Dict[str, object]:
    """使用伪摘要函数验证触发时机和状态更新。"""
    manager = MemoryManager(max_turns=max_turns, summarizer=fake_memory_summarizer)

    for turn in range(1, 7):
        manager.add_message("user", "user-{}".format(turn))
        manager.add_message("assistant", "assistant-{}".format(turn))

    messages = manager.get_messages()

    return {
        "summary": manager.get_summary(),
        "last_compression_success": manager.last_compression_success,
        "last_compression_error": manager.last_compression_error,
        "messages": messages,
        "message_count": len(messages),
        "first_message": messages[0] if messages else None,
    }


def run_summary_failure_test(max_turns: int = DEFAULT_MAX_TURNS) -> Dict[str, object]:
    """验证摘要失败时不会阻塞主流程。"""
    manager = MemoryManager(max_turns=max_turns, summarizer=failing_memory_summarizer)

    for turn in range(1, 7):
        manager.add_message("user", "user-{}".format(turn))
        manager.add_message("assistant", "assistant-{}".format(turn))

    messages = manager.get_messages()

    return {
        "summary": manager.get_summary(),
        "last_compression_success": manager.last_compression_success,
        "last_compression_error": manager.last_compression_error,
        "messages": messages,
        "message_count": len(messages),
        "first_message": messages[0] if messages else None,
    }


def run_summary_real_test(max_turns: int = 3) -> Dict[str, object]:
    """使用真实 LLM 做一次摘要压缩测试。"""
    manager = MemoryManager(max_turns=max_turns, summarizer=llm_memory_summarizer)

    seed_turns = [
        ("user", "我之后的所有问题都请尽量用简洁中文回答。"),
        ("assistant", "收到，后续我会尽量用简洁中文回答。"),
        ("user", "这个项目当前主要做论文问答 RAG，论文主题是 DUET 超分辨率模型。"),
        ("assistant", "我记住了，当前项目重点是论文问答 RAG，主题与 DUET 超分辨率模型相关。"),
        ("user", "后面如果提到评测，优先关注 generation failure 而不是 retrieval failure。"),
        ("assistant", "收到，后续讨论评测时我会优先关注 generation failure。"),
    ]

    for role, content in seed_turns:
        manager.add_message(role, content)

    # 再加入新一轮，确保最老一轮被压缩
    manager.add_message("user", "现在请继续记录新的上下文。")
    manager.add_message("assistant", "已记录新的上下文。")

    return {
        "summary": manager.get_summary(),
        "last_compression_success": manager.last_compression_success,
        "last_compression_error": manager.last_compression_error,
        "messages": manager.get_messages(),
        "message_count": len(manager.get_messages()),
    }


def run_context_without_summary_test() -> Dict[str, object]:
    """验证 summary 为空时的 LLM 上下文拼接。"""
    manager = MemoryManager(max_turns=5, max_tokens=2000)
    manager.add_message("user", "你好")
    manager.add_message("assistant", "你好，请问有什么可以帮你？")
    manager.add_message("user", "请继续")
    manager.add_message("assistant", "好的，我继续。")

    context = manager.get_context_for_llm("你是一个测试助手。")

    return {
        "context": context,
        "system_message": context[0] if context else None,
        "recent_messages": context[1:],
        "summary": manager.get_summary(),
    }


def run_context_with_summary_test() -> Dict[str, object]:
    """验证 summary 非空时会被正确注入 system message。"""
    manager = MemoryManager(max_turns=3, summarizer=fake_memory_summarizer)

    for turn in range(1, 5):
        manager.add_message("user", "user-{}".format(turn))
        manager.add_message("assistant", "assistant-{}".format(turn))

    context = manager.get_context_for_llm("你是一个测试助手。")

    return {
        "context": context,
        "system_message": context[0] if context else None,
        "recent_messages": context[1:],
        "summary": manager.get_summary(),
    }


def run_invalid_system_prompt_test() -> str:
    """验证空 system_prompt 会显式报错。"""
    manager = MemoryManager()

    try:
        manager.get_context_for_llm("   ")
    except Exception as exc:
        return str(exc)

    raise AssertionError("空 system_prompt 未触发异常")


def run_short_message_token_test(
    max_turns: int = DEFAULT_MAX_TURNS,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> Dict[str, object]:
    """短消息场景：验证 token 裁剪不会误删正常历史。"""
    manager = MemoryManager(max_turns=max_turns, max_tokens=max_tokens)

    for turn in range(1, 4):
        manager.add_message("user", "short-user-{}".format(turn))
        manager.add_message("assistant", "short-assistant-{}".format(turn))

    messages = manager.get_messages()
    estimated_tokens = sum(count_message_tokens(message) for message in messages)

    return {
        "max_turns": max_turns,
        "max_tokens": max_tokens,
        "message_count": len(messages),
        "estimated_tokens": estimated_tokens,
        "messages": messages,
    }


def run_long_message_token_test(
    max_turns: int = DEFAULT_MAX_TURNS,
    max_tokens: int = 400,
) -> Dict[str, object]:
    """超长消息场景：验证系统会裁掉更旧消息，但保留最新消息。"""
    manager = MemoryManager(max_turns=max_turns, max_tokens=max_tokens)

    for turn in range(1, 4):
        manager.add_message("user", "short-user-{}".format(turn))
        manager.add_message("assistant", "short-assistant-{}".format(turn))

    long_user_content = "超长用户消息" * 300
    manager.add_message("user", long_user_content)

    messages = manager.get_messages()
    estimated_tokens = sum(count_message_tokens(message) for message in messages)

    return {
        "max_turns": max_turns,
        "max_tokens": max_tokens,
        "message_count": len(messages),
        "estimated_tokens": estimated_tokens,
        "messages": messages,
        "first_message": messages[0] if messages else None,
        "last_message": messages[-1] if messages else None,
    }


def assert_memory_smoke_test_passed(result: Dict[str, object]) -> None:
    """对滑动窗口行为做确定性断言。"""
    messages = result["messages"]

    assert isinstance(messages, list), "messages 必须是列表"
    assert result["message_count"] == 10, "6 轮对话后应只保留最后 10 条消息"
    assert messages[0] == {"role": "user", "content": "user-2"}, "最老一轮没有被正确移除"
    assert messages[1] == {"role": "assistant", "content": "assistant-2"}, "最老 assistant 未被正确移除"
    assert messages[-2] == {"role": "user", "content": "user-6"}, "最新 user 未被保留"
    assert messages[-1] == {"role": "assistant", "content": "assistant-6"}, "最新 assistant 未被保留"


def assert_summary_fake_test_passed(result: Dict[str, object]) -> None:
    """伪摘要测试应成功更新 summary。"""
    assert result["summary"] == "测试摘要", "伪摘要测试未正确更新 summary"
    assert result["last_compression_success"] is True, "伪摘要测试应标记为成功"
    assert result["last_compression_error"] is None, "伪摘要成功时不应有错误信息"
    assert result["message_count"] == 10, "摘要压缩不应破坏滑动窗口消息数"
    assert result["first_message"] == {"role": "user", "content": "user-2"}, "历史裁剪结果异常"


def assert_summary_failure_test_passed(result: Dict[str, object]) -> None:
    """摘要失败时主流程仍应继续工作。"""
    assert result["summary"] == "", "摘要失败时 summary 不应被错误更新"
    assert result["last_compression_success"] is False, "摘要失败时成功标记应为 False"
    assert result["last_compression_error"] == "fake_summary_failure", "未记录正确的失败原因"
    assert result["message_count"] == 10, "摘要失败时仍应保留滑动窗口行为"
    assert result["first_message"] == {"role": "user", "content": "user-2"}, "摘要失败时历史裁剪结果异常"


def assert_short_message_token_test_passed(result: Dict[str, object]) -> None:
    """短消息场景下不应误删历史。"""
    messages = result["messages"]

    assert len(messages) == 6, "短消息场景下不应误删正常历史"
    assert messages[0] == {"role": "user", "content": "short-user-1"}, "短消息首条被错误删除"
    assert messages[-1] == {"role": "assistant", "content": "short-assistant-3"}, "短消息尾条不正确"


def assert_long_message_token_test_passed(result: Dict[str, object]) -> None:
    """超长消息场景下应优先保留最新消息，且结果不能为空。"""
    messages = result["messages"]

    assert messages, "超长消息场景下不应返回空列表"
    assert messages[-1]["role"] == "user", "最后一条消息角色不正确"
    assert messages[-1]["content"].startswith("超长用户消息"), "最新超长 user 未被保留"
    assert messages[0]["content"] != "short-user-1", "更旧的短消息应被裁掉"


def assert_context_without_summary_test_passed(result: Dict[str, object]) -> None:
    """无摘要场景下，system message 不应包含摘要区块。"""
    context = result["context"]
    system_message = result["system_message"]

    assert context, "context 不应为空"
    assert system_message["role"] == "system", "第一条消息必须是 system"
    assert system_message["content"] == "你是一个测试助手。", "无摘要场景下 system content 不正确"
    assert HISTORY_SUMMARY_HEADER not in system_message["content"], "无摘要时不应注入摘要区块"
    assert result["recent_messages"][0] == {"role": "user", "content": "你好"}, "近期消息顺序错误"


def assert_context_with_summary_test_passed(result: Dict[str, object]) -> None:
    """有摘要场景下，system message 应正确拼入摘要。"""
    context = result["context"]
    system_message = result["system_message"]

    assert context, "context 不应为空"
    assert system_message["role"] == "system", "第一条消息必须是 system"
    assert HISTORY_SUMMARY_HEADER in system_message["content"], "有摘要时应注入摘要区块"
    assert "测试摘要" in system_message["content"], "system content 中缺少摘要文本"
    assert result["recent_messages"][0] == {"role": "user", "content": "user-2"}, "近期消息窗口不正确"


def assert_invalid_system_prompt_test_passed(error_message: str) -> None:
    """空 system_prompt 应触发明确报错。"""
    assert error_message == "system_prompt 不能为空字符串", "system_prompt 空值报错信息不符合预期"


def print_memory_smoke_test_result(result: Dict[str, object]) -> None:
    """打印 Memory 滑动窗口测试结果。"""
    print("===== Memory 滑动窗口验收 =====")
    print("max_turns:", result["max_turns"])
    print("message_count:", result["message_count"])
    print("first_message:", result["first_message"])
    print("last_message:", result["last_message"])
    print("messages:", result["messages"])


def print_summary_test_result(title: str, result: Dict[str, object]) -> None:
    """打印摘要压缩测试结果。"""
    print()
    print("===== {} =====".format(title))
    print("summary:", result["summary"])
    print("last_compression_success:", result["last_compression_success"])
    print("last_compression_error:", result["last_compression_error"])
    print("message_count:", result["message_count"])
    print("messages:", result["messages"])


def print_context_test_result(title: str, result: Dict[str, object]) -> None:
    """打印 LLM 上下文拼接测试结果。"""
    print()
    print("===== {} =====".format(title))
    print("summary:", result["summary"])
    print("system_message:", result["system_message"])
    print("recent_messages:", result["recent_messages"])
    print("context:", result["context"])


def print_invalid_system_prompt_test_result(error_message: str) -> None:
    """打印空 system_prompt 校验结果。"""
    print()
    print("===== 空 system_prompt 校验测试 =====")
    print("error_message:", error_message)


def print_token_test_result(title: str, result: Dict[str, object]) -> None:
    """打印 token 监控测试结果。"""
    print()
    print("===== {} =====".format(title))
    print("max_turns:", result["max_turns"])
    print("max_tokens:", result["max_tokens"])
    print("message_count:", result["message_count"])
    print("estimated_tokens:", result["estimated_tokens"])
    print("messages:", result["messages"])


if __name__ == "__main__":
    smoke_result = run_memory_smoke_test()
    assert_memory_smoke_test_passed(smoke_result)
    print_memory_smoke_test_result(smoke_result)

    short_token_result = run_short_message_token_test()
    assert_short_message_token_test_passed(short_token_result)
    print_token_test_result("短消息 Token 测试", short_token_result)

    long_token_result = run_long_message_token_test()
    assert_long_message_token_test_passed(long_token_result)
    print_token_test_result("超长消息 Token 测试", long_token_result)

    summary_fake_result = run_summary_fake_test()
    assert_summary_fake_test_passed(summary_fake_result)
    print_summary_test_result("伪摘要函数测试", summary_fake_result)

    summary_failure_result = run_summary_failure_test()
    assert_summary_failure_test_passed(summary_failure_result)
    print_summary_test_result("摘要失败降级测试", summary_failure_result)

    context_without_summary_result = run_context_without_summary_test()
    assert_context_without_summary_test_passed(context_without_summary_result)
    print_context_test_result("无摘要上下文拼接测试", context_without_summary_result)

    context_with_summary_result = run_context_with_summary_test()
    assert_context_with_summary_test_passed(context_with_summary_result)
    print_context_test_result("有摘要上下文拼接测试", context_with_summary_result)

    invalid_system_prompt_error = run_invalid_system_prompt_test()
    assert_invalid_system_prompt_test_passed(invalid_system_prompt_error)
    print_invalid_system_prompt_test_result(invalid_system_prompt_error)
