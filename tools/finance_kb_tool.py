"""面向 Agent 的金融问答工具适配器。"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict


QUERY_PREFIX_PATTERNS = [
    re.compile(r"^(请问|请帮我|帮我|麻烦你|麻烦帮我)\s*"),
    re.compile(r"^(看下|看一下|看看|查下|查一下|整理一下|总结一下|概括一下)\s*"),
    re.compile(r"^把\s*"),
]
QUERY_FILLER_REPLACEMENTS = [
    ("年度报告", "年报"),
    ("年度财报", "年报"),
    ("主营业务", "主要业务"),
]
QUERY_FILLER_PATTERNS = [
    re.compile(r"当前知识库[里中的]*"),
    re.compile(r"完整的"),
    re.compile(r"最新的?"),
    re.compile(r"帮我把"),
    re.compile(r"帮我"),
    re.compile(r"请把"),
]
QUERY_SUFFIX_PATTERNS = [
    re.compile(r"[？?。！!；;]+\s*$"),
    re.compile(r"(是什么|是哪些|有哪些|分别是什么)\s*$"),
]


def normalize_finance_kb_query(query: str) -> str:
    """把 finance_kb_search 的输入压缩成检索友好的短查询。"""
    text = re.sub(r"\s+", " ", str(query or "")).strip()
    for source, target in QUERY_FILLER_REPLACEMENTS:
        text = text.replace(source, target)

    changed = True
    while changed and text:
        changed = False
        for pattern in QUERY_PREFIX_PATTERNS:
            updated = pattern.sub("", text).strip()
            if updated != text:
                text = updated
                changed = True

    for pattern in QUERY_FILLER_PATTERNS:
        text = pattern.sub(" ", text)

    for pattern in QUERY_SUFFIX_PATTERNS:
        text = pattern.sub("", text).strip()

    text = re.sub(r"\s*([，。！？；,;])\s*", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip(" ，。！？；,;")
    return re.sub(r"\s+", " ", text).strip()


def finance_kb_search(query: str) -> str:
    """对 Agent 暴露统一的金融知识库问答工具接口。"""
    from finance.finance_rag import run_finance_rag

    return _finance_kb_search_with_runner(query, run_finance_rag)


def _finance_kb_search_with_runner(
    query: str,
    runner: Callable[[str], Dict[str, Any]],
) -> str:
    if not isinstance(query, str):
        return "金融知识库查询失败，原因：查询内容必须是字符串。"

    cleaned_query = normalize_finance_kb_query(query)
    if not cleaned_query:
        return "金融知识库查询失败，原因：查询内容不能为空。"

    try:
        result = runner(cleaned_query)
    except Exception as exc:
        return "金融知识库查询失败，原因：{}。".format(exc)

    if not isinstance(result, dict):
        return "金融知识库查询失败，原因：返回结果格式无效。"

    answer = result.get("answer")
    success = bool(result.get("success"))
    planner_observation = str(
        result.get("planner_observation")
        or result.get("raw_answer")
        or answer
    ).strip()
    if not planner_observation and not isinstance(answer, str):
        return "金融知识库查询失败，原因：执行未成功。"
    if success and (not isinstance(answer, str) or not answer.strip()):
        return "金融知识库查询失败，原因：未返回有效答案。"
    evidence_payload = result.get("evidence_payload") or {
        "tool_name": "finance_kb_search",
        "planner_observation": planner_observation,
        "answer_text": str(result.get("raw_answer") or answer or "").strip(),
        "key_facts": [],
        "citations": result.get("retrieved_citations", []),
        "citation_expansions": result.get("citation_expansions", []),
        "expanded_context_units": result.get("expanded_context_units", []),
    }
    tool_payload = {
        "tool_name": "finance_kb_search",
        "success": success,
        "tool_status": str(result.get("tool_status", "ok") or "ok"),
        "planner_observation": planner_observation,
        "evidence_payload": evidence_payload,
        "latency_breakdown": result.get("latency_breakdown") or {},
        "question_type": result.get("question_type"),
        "normalized_query": str(result.get("normalized_query", cleaned_query) or cleaned_query),
        "normalized_question_type": str(result.get("normalized_question_type", result.get("question_type", "")) or ""),
        "retry_hint": str(result.get("retry_hint", "") or ""),
        "usage": result.get("usage"),
        "error_kind": str(result.get("error_kind", "") or ""),
        "error_text": str(result.get("error_text", "") or ""),
        "retry_count": int(result.get("retry_count", 0) or 0),
        "provider": str(result.get("provider", "") or ""),
        "stage": str(result.get("stage", "") or ""),
        "model": str(result.get("model", "") or ""),
        "timeout_seconds": float(result.get("timeout_seconds", 0.0) or 0.0),
        "latency_seconds": float(result.get("latency_seconds", result.get("latency", 0.0)) or 0.0),
    }
    return json.dumps(tool_payload, ensure_ascii=False)


def fake_finance_success_runner(_: str) -> Dict[str, Any]:
    return {
        "success": True,
        "answer": "宁德时代 2025 年年报重点包括动力电池业务进展、海外布局和研发投入。",
        "raw_answer": "宁德时代 2025 年年报重点包括动力电池业务进展、海外布局和研发投入。",
        "planner_observation": "宁德时代 2025 年年报重点包括动力电池业务进展、海外布局和研发投入。[资料1]",
        "evidence_payload": {
            "tool_name": "finance_kb_search",
            "planner_observation": "宁德时代 2025 年年报重点包括动力电池业务进展、海外布局和研发投入。[资料1]",
            "answer_text": "宁德时代 2025 年年报重点包括动力电池业务进展、海外布局和研发投入。",
            "key_facts": ["宁德时代 2025 年年报重点包括动力电池业务进展、海外布局和研发投入。[资料1]"],
            "citations": [
                {
                    "unit_id": "u1",
                    "company_name": "宁德时代",
                    "announcement_title": "宁德时代:2025年年度报告",
                    "announcement_date": "2026-01-09",
                    "page_number": 12,
                    "content_preview": "动力电池业务进展、海外布局和研发投入。",
                    "expanded_preview": "动力电池业务进展、海外布局和研发投入。",
                    "anchor_content_preview": "动力电池业务进展、海外布局和研发投入。",
                    "expanded_unit_ids": ["u1"],
                }
            ],
        },
        "latency_breakdown": {
            "tool_total_latency": 1.23,
            "tool_retrieval_latency": 0.12,
            "tool_model_latency": 1.01,
        },
        "tool_status": "ok",
        "normalized_query": "宁德时代 2025 年年报重点",
        "normalized_question_type": "annual_report_highlights",
        "retry_hint": "",
    }


def run_finance_kb_tool_smoke_test() -> Dict[str, str]:
    return {
        "success_case": _finance_kb_search_with_runner(
            "宁德时代 2025 年年报重点是什么？",
            fake_finance_success_runner,
        ),
        "empty_query_case": finance_kb_search("   "),
    }


def assert_finance_kb_tool_smoke_test_passed(result: Dict[str, str]) -> None:
    parsed = json.loads(result["success_case"])
    assert parsed["tool_name"] == "finance_kb_search", "finance_kb_search 成功路径未返回结构化 payload"
    assert "宁德时代 2025 年年报重点" in parsed["planner_observation"], "finance_kb_search 规划摘要异常"
    assert "不能为空" in result["empty_query_case"], "finance_kb_search 空查询兜底异常"
