"""把 FAISS 检索结果映射回原始 chunk，并组装成上下文。"""

from __future__ import annotations

from typing import Any, Dict, List

from rag.knowledge_base_store import load_knowledge_base_snapshot
from rag.query_search import (
    DEFAULT_REAL_QUERY,
    DEFAULT_SMOKE_QUERY,
    DEFAULT_TOP_K,
    search_knowledge_base,
)


DEFAULT_CONTEXT_SEPARATOR = "\n---\n"
DEFAULT_CONTEXT_STRATEGY = "baseline"
DEFAULT_NEIGHBOR_WINDOW = 1
DEFAULT_EXPAND_ANCHOR_COUNT = 1


def build_chunk_item(
    chunk_id: int,
    distance: float,
    chunk_text: str,
    rank: int,
    source: str = "retrieved",
) -> Dict[str, Any]:
    """构造统一的 chunk 结构，便于后续上下文策略复用。"""
    return {
        "rank": rank,
        "chunk_id": chunk_id,
        "distance": distance,
        "chunk_text": chunk_text,
        "source": source,
    }


def build_base_retrieved_chunks(search_result: Dict[str, Any], chunks_mapping: List[str]) -> List[Dict[str, Any]]:
    """先把原始检索结果映射成基础 chunk 列表。"""
    retrieved_ids = [int(item) for item in search_result["indices"][0]]
    retrieved_distances = [float(item) for item in search_result["distances"][0]]

    base_chunks: List[Dict[str, Any]] = []
    for rank, (chunk_id, distance) in enumerate(zip(retrieved_ids, retrieved_distances), start=1):
        if not (0 <= chunk_id < len(chunks_mapping)):
            raise ValueError("检索结果中存在非法 chunk_id: {}".format(chunk_id))

        base_chunks.append(
            build_chunk_item(
                chunk_id=chunk_id,
                distance=distance,
                chunk_text=chunks_mapping[chunk_id],
                rank=rank,
            )
        )

    return base_chunks


def expand_top_anchors_with_neighbors(
    base_chunks: List[Dict[str, Any]],
    chunks_mapping: List[str],
    neighbor_window: int = DEFAULT_NEIGHBOR_WINDOW,
    anchor_count: int = DEFAULT_EXPAND_ANCHOR_COUNT,
) -> List[Dict[str, Any]]:
    """围绕前几个命中 chunk 做轻量相邻扩展，提升局部章节完整性。"""
    if not base_chunks:
        return []

    expanded_chunks: List[Dict[str, Any]] = []
    seen_ids = set()
    anchors = base_chunks[: max(1, anchor_count)]

    for anchor in anchors:
        anchor_id = anchor["chunk_id"]
        start_id = max(0, anchor_id - neighbor_window)
        end_id = min(len(chunks_mapping) - 1, anchor_id + neighbor_window)

        for chunk_id in range(start_id, end_id + 1):
            if chunk_id in seen_ids:
                continue

            source = "retrieved" if chunk_id == anchor_id else "expanded_neighbor"
            expanded_chunks.append(
                build_chunk_item(
                    chunk_id=chunk_id,
                    distance=float(anchor["distance"]),
                    chunk_text=chunks_mapping[chunk_id],
                    rank=int(anchor["rank"]),
                    source=source,
                )
            )
            seen_ids.add(chunk_id)

    for chunk in base_chunks:
        chunk_id = chunk["chunk_id"]
        if chunk_id in seen_ids:
            continue
        expanded_chunks.append(chunk)
        seen_ids.add(chunk_id)

    return expanded_chunks


def apply_context_strategy(
    base_chunks: List[Dict[str, Any]],
    chunks_mapping: List[str],
    context_strategy: str = DEFAULT_CONTEXT_STRATEGY,
    neighbor_window: int = DEFAULT_NEIGHBOR_WINDOW,
    anchor_count: int = DEFAULT_EXPAND_ANCHOR_COUNT,
) -> List[Dict[str, Any]]:
    """根据配置选择上下文组织策略。"""
    if context_strategy == "baseline":
        return list(base_chunks)

    if context_strategy == "top_anchor_neighbor_expand":
        return expand_top_anchors_with_neighbors(
            base_chunks=base_chunks,
            chunks_mapping=chunks_mapping,
            neighbor_window=neighbor_window,
            anchor_count=anchor_count,
        )

    raise ValueError("未知的 context_strategy: {}".format(context_strategy))


def map_search_result_to_chunks(
    search_result: Dict[str, Any],
    keep_duplicates: bool = True,
    context_strategy: str = DEFAULT_CONTEXT_STRATEGY,
    neighbor_window: int = DEFAULT_NEIGHBOR_WINDOW,
    anchor_count: int = DEFAULT_EXPAND_ANCHOR_COUNT,
) -> Dict[str, Any]:
    """把 FAISS 返回的 ID 映射回原始 chunk，并保留结构化结果。"""
    loaded = load_knowledge_base_snapshot()
    chunks_mapping = loaded["chunks_mapping"]
    base_chunks = build_base_retrieved_chunks(search_result, chunks_mapping)
    retrieved_chunks = apply_context_strategy(
        base_chunks=base_chunks,
        chunks_mapping=chunks_mapping,
        context_strategy=context_strategy,
        neighbor_window=neighbor_window,
        anchor_count=anchor_count,
    )

    if not keep_duplicates:
        deduplicated_chunks: List[Dict[str, Any]] = []
        seen_ids = set()
        for chunk in retrieved_chunks:
            if chunk["chunk_id"] in seen_ids:
                continue
            seen_ids.add(chunk["chunk_id"])
            deduplicated_chunks.append(chunk)
        retrieved_chunks = deduplicated_chunks

    context = DEFAULT_CONTEXT_SEPARATOR.join(item["chunk_text"] for item in retrieved_chunks)

    return {
        "retrieved_ids": [item["chunk_id"] for item in retrieved_chunks],
        "retrieved_distances": [item["distance"] for item in retrieved_chunks],
        "retrieved_chunks": retrieved_chunks,
        "retrieved_count": len(retrieved_chunks),
        "context": context,
        "context_length": len(context),
        "separator": DEFAULT_CONTEXT_SEPARATOR,
        "context_strategy": context_strategy,
        "neighbor_window": neighbor_window,
        "anchor_count": anchor_count,
    }


def run_context_assembly(
    query: str,
    top_k: int = DEFAULT_TOP_K,
    use_instruction: bool = False,
    keep_duplicates: bool = True,
    context_strategy: str = DEFAULT_CONTEXT_STRATEGY,
    neighbor_window: int = DEFAULT_NEIGHBOR_WINDOW,
    anchor_count: int = DEFAULT_EXPAND_ANCHOR_COUNT,
) -> Dict[str, Any]:
    """执行完整链路：query search -> index mapping -> context assembly。"""
    search_result = search_knowledge_base(
        query=query,
        top_k=top_k,
        use_instruction=use_instruction,
    )
    mapped_result = map_search_result_to_chunks(
        search_result,
        keep_duplicates=keep_duplicates,
        context_strategy=context_strategy,
        neighbor_window=neighbor_window,
        anchor_count=anchor_count,
    )

    return {
        "query": search_result["original_query"],
        "search_result": search_result,
        "mapped_result": mapped_result,
    }


def print_context_assembly_result(title: str, result: Dict[str, Any]) -> None:
    """打印上下文组装结果，便于人工验收。"""
    search_result = result["search_result"]
    mapped_result = result["mapped_result"]

    print()
    print("===== {} =====".format(title))
    print("query:", result["query"])
    print("retrieved_ids:", mapped_result["retrieved_ids"])
    print("retrieved_distances:", mapped_result["retrieved_distances"])
    print("retrieved_count:", mapped_result["retrieved_count"])
    print("context_length:", mapped_result["context_length"])
    print("indices 原始结果:", search_result["indices"])
    print("distances 原始结果:", search_result["distances"])
    print()
    print("===== Context =====")
    print(mapped_result["context"])


if __name__ == "__main__":
    smoke_result = run_context_assembly(DEFAULT_SMOKE_QUERY, top_k=DEFAULT_TOP_K, use_instruction=False)
    print_context_assembly_result("最小功能测试", smoke_result)

    real_result = run_context_assembly(DEFAULT_REAL_QUERY, top_k=DEFAULT_TOP_K, use_instruction=False)
    print_context_assembly_result("真实论文问题测试", real_result)
