"""RAG 全链路闭环：query -> retrieval -> context -> prompt -> answer。"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from agent import MODEL_NAME, get_client
from rag.prompt_builder import build_prompt_from_retrieval


DEFAULT_ANSWERABLE_QUERY = "DUET 模型融合了哪些关键机制？"
DEFAULT_UNANSWERABLE_QUERY = "中国的首都是哪里？"
DEFAULT_RAG_TEMPERATURE = 0
NO_RELEVANT_CONTEXT_ANSWER = "知识库中未找到相关内容。"
INSUFFICIENT_CONTEXT_ANSWER = "根据当前资料，无法回答该问题；资料未提供所需细节。"
DETAIL_GROUNDING_KEYWORDS = [
    "优化器",
    "权重衰减",
    "学习率",
    "beta1",
    "beta2",
    "dropout",
    "Dropout",
    "batch size",
    "mini-batch",
    "损失函数",
    "迭代次数",
    "warmup",
    "weight decay",
]
REFUSAL_HINTS = [
    "根据提供的资料，我无法回答该问题",
    "根据提供的资料无法回答",
    "资料不足",
    "无法回答该问题",
    NO_RELEVANT_CONTEXT_ANSWER,
    INSUFFICIENT_CONTEXT_ANSWER,
]


def build_rag_messages(prompt: str) -> List[Dict[str, str]]:
    """构造发送给 LLM 的最小 messages。

    这里不复用 agent.py 里的 ReAct system prompt，因为它用于工具调用 agent，
    不适合当前的 RAG 问答闭环。
    """
    return [
        {"role": "user", "content": prompt},
    ]


def call_rag_llm(prompt: str) -> Dict[str, Any]:
    """发送完整 RAG Prompt 给 LLM，并返回响应与耗时。"""
    client = get_client()
    messages = build_rag_messages(prompt)

    started_at = time.perf_counter()
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=messages,
        temperature=DEFAULT_RAG_TEMPERATURE,
    )
    latency = time.perf_counter() - started_at

    content = response.choices[0].message.content or ""
    usage = getattr(response, "usage", None)

    return {
        "answer": content.strip(),
        "success": bool(content and content.strip()),
        "latency": round(latency, 2),
        "usage": {
            "prompt_tokens": getattr(usage, "prompt_tokens", None),
            "completion_tokens": getattr(usage, "completion_tokens", None),
            "total_tokens": getattr(usage, "total_tokens", None),
        }
        if usage
        else None,
    }


def detect_refusal(answer: str) -> bool:
    """用简单规则判断模型是否执行了拒答。"""
    return any(hint in answer for hint in REFUSAL_HINTS)


def assess_context_sufficiency(query: str, context: str) -> Dict[str, Any]:
    """用透明规则判断命中上下文是否覆盖了问题要求的关键细节。"""
    matched_keywords = [keyword for keyword in DETAIL_GROUNDING_KEYWORDS if keyword.lower() in query.lower()]
    if not matched_keywords:
        return {
            "insufficient_context": False,
            "missing_grounding_keywords": [],
        }

    missing_keywords = [keyword for keyword in matched_keywords if keyword.lower() not in context.lower()]
    return {
        "insufficient_context": bool(missing_keywords),
        "missing_grounding_keywords": missing_keywords,
    }


def run_rag_e2e(
    query: str,
    top_k: int = 3,
    use_instruction: bool = False,
    prompt_variant: str = "baseline",
    context_strategy: str = "baseline",
) -> Dict[str, Any]:
    """执行一次完整 RAG 闭环。"""
    prompt_result = build_prompt_from_retrieval(
        query=query,
        prompt_variant=prompt_variant,
        context_strategy=context_strategy,
        top_k=top_k,
        use_instruction=use_instruction,
    )
    sufficiency = assess_context_sufficiency(query, prompt_result["context"])

    if prompt_result["no_relevant_context"]:
        return {
            "query": prompt_result["query"],
            "retrieved_ids": prompt_result["retrieved_ids"],
            "retrieved_count": prompt_result["retrieved_count"],
            "contexts": prompt_result["contexts"],
            "context_length": prompt_result["context_length"],
            "prompt_length": prompt_result["prompt_length"],
            "prompt": prompt_result["prompt"],
            "top_k": prompt_result["top_k"],
            "use_instruction": prompt_result["use_instruction"],
            "prompt_variant": prompt_result["prompt_variant"],
            "context_strategy": prompt_result["context_strategy"],
            "answer": NO_RELEVANT_CONTEXT_ANSWER,
            "success": True,
            "latency": 0.0,
            "usage": None,
            "refusal_detected": True,
            "top1_distance": prompt_result["top1_distance"],
            "retrieval_distance_threshold": prompt_result["retrieval_distance_threshold"],
            "retrieval_confidence_low": prompt_result["retrieval_confidence_low"],
            "no_relevant_context": prompt_result["no_relevant_context"],
            "insufficient_context": sufficiency["insufficient_context"],
            "missing_grounding_keywords": sufficiency["missing_grounding_keywords"],
            "skipped_llm": True,
        }

    if sufficiency["insufficient_context"]:
        return {
            "query": prompt_result["query"],
            "retrieved_ids": prompt_result["retrieved_ids"],
            "retrieved_count": prompt_result["retrieved_count"],
            "contexts": prompt_result["contexts"],
            "context_length": prompt_result["context_length"],
            "prompt_length": prompt_result["prompt_length"],
            "prompt": prompt_result["prompt"],
            "top_k": prompt_result["top_k"],
            "use_instruction": prompt_result["use_instruction"],
            "prompt_variant": prompt_result["prompt_variant"],
            "context_strategy": prompt_result["context_strategy"],
            "answer": INSUFFICIENT_CONTEXT_ANSWER,
            "success": True,
            "latency": 0.0,
            "usage": None,
            "refusal_detected": True,
            "top1_distance": prompt_result["top1_distance"],
            "retrieval_distance_threshold": prompt_result["retrieval_distance_threshold"],
            "retrieval_confidence_low": prompt_result["retrieval_confidence_low"],
            "no_relevant_context": prompt_result["no_relevant_context"],
            "insufficient_context": sufficiency["insufficient_context"],
            "missing_grounding_keywords": sufficiency["missing_grounding_keywords"],
            "skipped_llm": True,
        }

    llm_result = call_rag_llm(prompt_result["prompt"])

    return {
        "query": prompt_result["query"],
        "retrieved_ids": prompt_result["retrieved_ids"],
        "retrieved_count": prompt_result["retrieved_count"],
        "contexts": prompt_result["contexts"],
        "context_length": prompt_result["context_length"],
        "prompt_length": prompt_result["prompt_length"],
        "prompt": prompt_result["prompt"],
        "top_k": prompt_result["top_k"],
        "use_instruction": prompt_result["use_instruction"],
        "prompt_variant": prompt_result["prompt_variant"],
        "context_strategy": prompt_result["context_strategy"],
        "answer": llm_result["answer"],
        "success": llm_result["success"],
        "latency": llm_result["latency"],
        "usage": llm_result["usage"],
        "refusal_detected": detect_refusal(llm_result["answer"]),
        "top1_distance": prompt_result["top1_distance"],
        "retrieval_distance_threshold": prompt_result["retrieval_distance_threshold"],
        "retrieval_confidence_low": prompt_result["retrieval_confidence_low"],
        "no_relevant_context": prompt_result["no_relevant_context"],
        "insufficient_context": sufficiency["insufficient_context"],
        "missing_grounding_keywords": sufficiency["missing_grounding_keywords"],
        "skipped_llm": False,
    }


def print_rag_e2e_result(title: str, result: Dict[str, Any]) -> None:
    """打印端到端结果，便于人工验收。"""
    print()
    print("===== {} =====".format(title))
    print("query:", result["query"])
    print("retrieved_ids:", result["retrieved_ids"])
    print("retrieved_count:", result["retrieved_count"])
    print("context_length:", result["context_length"])
    print("prompt_length:", result["prompt_length"])
    print("success:", result["success"])
    print("latency:", result["latency"])
    print("refusal_detected:", result["refusal_detected"])
    print("top1_distance:", result.get("top1_distance"))
    print("retrieval_distance_threshold:", result.get("retrieval_distance_threshold"))
    print("retrieval_confidence_low:", result.get("retrieval_confidence_low"))
    print("no_relevant_context:", result.get("no_relevant_context"))
    print("insufficient_context:", result.get("insufficient_context"))
    print("missing_grounding_keywords:", result.get("missing_grounding_keywords"))
    print("skipped_llm:", result.get("skipped_llm"))
    print("usage:", result["usage"])
    print()
    print("===== Answer =====")
    print(result["answer"])


if __name__ == "__main__":
    answerable_result = run_rag_e2e(DEFAULT_ANSWERABLE_QUERY)
    print_rag_e2e_result("正向测试", answerable_result)

    unanswerable_result = run_rag_e2e(DEFAULT_UNANSWERABLE_QUERY)
    print_rag_e2e_result("逆向测试", unanswerable_result)
