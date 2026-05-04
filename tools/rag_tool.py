"""面向 Agent 的 RAG 工具适配器。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable, Dict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

NO_RELEVANT_CONTEXT_MESSAGE = "知识库中未找到相关内容。"
INSUFFICIENT_CONTEXT_MESSAGE = "根据当前资料，无法回答该问题；资料未提供所需细节。"


def ask_knowledge_base(query: str) -> str:
    """对 Agent 暴露统一的知识库问答工具接口。"""
    from rag.e2e_rag import run_rag_e2e

    return _ask_knowledge_base_with_runner(query, run_rag_e2e)


def _ask_knowledge_base_with_runner(
    query: str,
    runner: Callable[[str], Dict[str, Any]],
) -> str:
    """注入 runner 便于本地确定性测试。"""
    if not isinstance(query, str):
        return "知识库查询失败，原因：查询内容必须是字符串。请提供清晰的问题。"

    cleaned_query = query.strip()
    if not cleaned_query:
        return "知识库查询失败，原因：查询内容不能为空。请提供清晰的问题。"

    try:
        result = runner(cleaned_query)
    except Exception as exc:
        return "知识库查询失败，原因：{}。请尝试调整你的查询词。".format(exc)

    if not isinstance(result, dict):
        return "知识库查询失败，原因：RAG 返回结果格式无效。请尝试调整你的查询词。"

    if not result.get("success"):
        return "知识库查询失败，原因：RAG 执行未成功。请尝试调整你的查询词。"

    if result.get("no_relevant_context") or result.get("retrieval_confidence_low"):
        return NO_RELEVANT_CONTEXT_MESSAGE

    if result.get("insufficient_context"):
        return INSUFFICIENT_CONTEXT_MESSAGE

    answer = result.get("answer")
    if not isinstance(answer, str):
        return "知识库查询失败，原因：RAG 返回的答案格式无效。请尝试调整你的查询词。"

    cleaned_answer = answer.strip()
    if not cleaned_answer:
        return "知识库查询失败，原因：知识库未返回有效答案。请尝试调整你的查询词。"

    return cleaned_answer


def fake_success_runner(_: str) -> Dict[str, Any]:
    """用于本地测试的成功 runner。"""
    return {
        "success": True,
        "answer": "DUET 模型融合了 W-MSA、C-GSA、DIM 和 SGFN。",
    }


def fake_failure_runner(_: str) -> Dict[str, Any]:
    """用于本地测试的失败 runner。"""
    return {
        "success": False,
        "answer": "",
    }


def fake_no_relevant_context_runner(_: str) -> Dict[str, Any]:
    """用于本地测试的未命中 runner。"""
    return {
        "success": True,
        "answer": NO_RELEVANT_CONTEXT_MESSAGE,
        "no_relevant_context": True,
        "retrieval_confidence_low": True,
    }


def fake_insufficient_context_runner(_: str) -> Dict[str, Any]:
    """用于本地测试的证据不足 runner。"""
    return {
        "success": True,
        "answer": INSUFFICIENT_CONTEXT_MESSAGE,
        "insufficient_context": True,
    }


def fake_exception_runner(_: str) -> Dict[str, Any]:
    """用于本地测试的异常 runner。"""
    raise RuntimeError("fake_rag_failure")


def run_rag_tool_smoke_test() -> Dict[str, str]:
    """执行最小工具边界测试。"""
    return {
        "success_case": _ask_knowledge_base_with_runner(
            "DUET 模型融合了哪些关键机制？",
            fake_success_runner,
        ),
        "empty_query_case": ask_knowledge_base("   "),
        "failure_case": _ask_knowledge_base_with_runner(
            "测试失败",
            fake_failure_runner,
        ),
        "no_hit_case": _ask_knowledge_base_with_runner(
            "测试未命中",
            fake_no_relevant_context_runner,
        ),
        "insufficient_case": _ask_knowledge_base_with_runner(
            "测试证据不足",
            fake_insufficient_context_runner,
        ),
        "exception_case": _ask_knowledge_base_with_runner(
            "测试异常",
            fake_exception_runner,
        ),
    }


def assert_rag_tool_smoke_test_passed(result: Dict[str, str]) -> None:
    """验证适配器边界稳定。"""
    assert result["success_case"] == "DUET 模型融合了 W-MSA、C-GSA、DIM 和 SGFN。", "成功路径返回异常"
    assert "不能为空" in result["empty_query_case"], "空 query 未返回正确错误提示"
    assert "RAG 执行未成功" in result["failure_case"], "失败路径未返回正确错误提示"
    assert result["no_hit_case"] == NO_RELEVANT_CONTEXT_MESSAGE, "未命中路径未返回固定兜底文本"
    assert result["insufficient_case"] == INSUFFICIENT_CONTEXT_MESSAGE, "证据不足路径未返回固定兜底文本"
    assert "fake_rag_failure" in result["exception_case"], "异常路径未返回可读错误提示"


def print_rag_tool_smoke_test_result(result: Dict[str, str]) -> None:
    """打印适配器测试结果。"""
    print("===== RAG Tool 适配器测试 =====")
    print("success_case:", result["success_case"])
    print("empty_query_case:", result["empty_query_case"])
    print("failure_case:", result["failure_case"])
    print("no_hit_case:", result["no_hit_case"])
    print("insufficient_case:", result["insufficient_case"])
    print("exception_case:", result["exception_case"])


if __name__ == "__main__":
    smoke_result = run_rag_tool_smoke_test()
    assert_rag_tool_smoke_test_passed(smoke_result)
    print_rag_tool_smoke_test_result(smoke_result)
