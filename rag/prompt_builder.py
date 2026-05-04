"""构建 RAG 专属 Prompt。"""

from __future__ import annotations

from typing import Any, Dict

from rag.context_assembler import (
    DEFAULT_CONTEXT_SEPARATOR,
    DEFAULT_REAL_QUERY,
    DEFAULT_SMOKE_QUERY,
    run_context_assembly,
)


DEFAULT_PROMPT_VARIANT = "baseline"

RAG_PROMPT_TEMPLATE = """你是一个严谨的知识库问答助手。请严格基于以下【参考资料】回答用户【问题】。

【回答规则】
1. 只能依据【参考资料】作答，不要使用资料之外的常识或外部知识补充。
2. 如果【参考资料】不足以回答问题，请直接回答：“根据提供的资料，我无法回答该问题。”
3. 如果答案分散在多段资料中，请基于资料做简洁归纳，但不要添加资料中没有出现的新事实。
4. 如果资料之间存在不一致或信息不足，请明确说明不确定性。
5. 如果问题要求具体数字、训练配置、定义、原文、名单、步骤或结论，而资料没有明确给出，必须承认资料不足，不能根据常见默认值或经验补全。
6. 回答应简明、直接，优先给出结论。

【参考资料】
{context}

【问题】
{query}
"""

ENHANCED_RAG_PROMPT_TEMPLATE = """你是一个严谨的知识库问答助手。请严格基于以下【参考资料】回答用户【问题】。

【回答规则】
1. 只能依据【参考资料】作答，不要使用资料之外的常识或外部知识补充。
2. 如果【参考资料】不足以回答问题，请直接回答：“根据提供的资料，我无法回答该问题。”
3. 如果【资料】可以回答，请先用 1 句话给出【结论】。
4. 然后用 2 到 5 个简洁分点补充依据，尽量覆盖资料中的主要机制、模块、步骤、数据集、结论或限定条件，不要只答 1 到 2 个点就结束。
5. 如果问题属于术语解释，优先覆盖“它是什么”与“它起什么作用/为什么这样设计”。
6. 如果问题属于总结或多点整合，优先把分散在多段资料中的信息整理成结构化分点回答，而不是只摘抄单段内容。
7. 如果资料之间存在不一致，请明确指出冲突或不确定性。
8. 如果问题要求具体数字、训练配置、定义、原文、名单、步骤或结论，而资料没有明确给出，必须承认资料不足，不能根据常见默认值或经验补全。
9. 回答应简明、直接，但要尽量完整；不要编造资料中没有的新事实。

【参考资料】
{context}

【问题】
{query}
"""


def validate_prompt_inputs(query: str, context: str) -> Dict[str, str]:
    """校验 query 和 context 的输入契约。"""
    if not isinstance(query, str):
        raise TypeError("query 必须是字符串")
    if not isinstance(context, str):
        raise TypeError("context 必须是字符串")

    cleaned_query = query.strip()
    cleaned_context = context.strip()

    if not cleaned_query:
        raise ValueError("query 不能为空字符串")
    if not cleaned_context:
        raise ValueError("context 不能为空字符串")

    return {
        "query": cleaned_query,
        "context": cleaned_context,
    }


def get_prompt_template(prompt_variant: str = DEFAULT_PROMPT_VARIANT) -> str:
    """根据配置选择 Prompt 模板。"""
    if prompt_variant == "baseline":
        return RAG_PROMPT_TEMPLATE

    if prompt_variant == "enhanced_structured":
        return ENHANCED_RAG_PROMPT_TEMPLATE

    raise ValueError("未知的 prompt_variant: {}".format(prompt_variant))


def build_rag_prompt(
    query: str,
    context: str,
    prompt_variant: str = DEFAULT_PROMPT_VARIANT,
) -> Dict[str, Any]:
    """把 query 和 context 注入 RAG Prompt 模板。"""
    validated = validate_prompt_inputs(query, context)
    prompt_template = get_prompt_template(prompt_variant)
    prompt = prompt_template.format(
        query=validated["query"],
        context=validated["context"],
    )

    return {
        "query": validated["query"],
        "context_length": len(validated["context"]),
        "prompt_length": len(prompt),
        "prompt": prompt,
        "prompt_variant": prompt_variant,
    }


def build_prompt_from_retrieval(
    query: str,
    prompt_variant: str = DEFAULT_PROMPT_VARIANT,
    context_strategy: str = "baseline",
    top_k: int = 3,
    use_instruction: bool = False,
) -> Dict[str, Any]:
    """执行完整链路：query -> retrieval context -> prompt。"""
    assembly_result = run_context_assembly(
        query,
        top_k=top_k,
        use_instruction=use_instruction,
        context_strategy=context_strategy,
    )
    mapped_result = assembly_result["mapped_result"]
    prompt_result = build_rag_prompt(
        query=assembly_result["query"],
        context=mapped_result["context"],
        prompt_variant=prompt_variant,
    )

    return {
        "query": assembly_result["query"],
        "retrieved_ids": mapped_result["retrieved_ids"],
        "retrieved_count": mapped_result["retrieved_count"],
        "context": mapped_result["context"],
        "contexts": [item["chunk_text"] for item in mapped_result["retrieved_chunks"]],
        "context_length": prompt_result["context_length"],
        "prompt_length": prompt_result["prompt_length"],
        "prompt": prompt_result["prompt"],
        "prompt_variant": prompt_result["prompt_variant"],
        "context_strategy": mapped_result["context_strategy"],
        "top_k": assembly_result["search_result"]["effective_k"],
        "use_instruction": assembly_result["search_result"]["use_instruction"],
        "top1_distance": assembly_result["search_result"]["top1_distance"],
        "retrieval_distance_threshold": assembly_result["search_result"]["retrieval_distance_threshold"],
        "retrieval_confidence_low": assembly_result["search_result"]["retrieval_confidence_low"],
        "no_relevant_context": assembly_result["search_result"]["no_relevant_context"],
    }


def print_prompt_result(title: str, result: Dict[str, Any]) -> None:
    """打印 Prompt 组装结果，便于人工验收。"""
    print()
    print("===== {} =====".format(title))
    print("query:", result["query"])
    print("retrieved_ids:", result.get("retrieved_ids"))
    print("retrieved_count:", result.get("retrieved_count"))
    print("context_length:", result["context_length"])
    print("prompt_length:", result["prompt_length"])
    print()
    print("===== Prompt =====")
    print(result["prompt"])


if __name__ == "__main__":
    minimal_prompt = build_rag_prompt(
        query="论文提出的模型叫什么？",
        context="本文提出了一种对偶统一增强 Transformer（DUET）模型。"
        + DEFAULT_CONTEXT_SEPARATOR
        + "该模型融合了局部窗口注意力和全局空间建模能力。",
    )
    print_prompt_result("最小功能测试", minimal_prompt)

    real_prompt = build_prompt_from_retrieval(DEFAULT_REAL_QUERY)
    print_prompt_result("真实 RAG 输入测试", real_prompt)
