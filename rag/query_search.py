"""用户问题向量化与 FAISS 检索。"""

from __future__ import annotations

from typing import Any, Dict, List

import numpy as np

from rag.knowledge_base_store import load_knowledge_base_snapshot, validate_loaded_snapshot
from rag.retriever import (
    format_query_for_retrieval,
    inspect_embedding_model,
    load_embedding_model,
)


DEFAULT_TOP_K = 3
DEFAULT_RETRIEVAL_DISTANCE_THRESHOLD = 1.0
DEFAULT_SMOKE_QUERY = "这篇论文提出的模型叫什么名字？"
DEFAULT_REAL_QUERY = "DUET 模型融合了哪些关键机制？"


def validate_query_text(query: str) -> str:
    """校验并清洗用户 query。"""
    if not isinstance(query, str):
        raise TypeError("query 必须是字符串")

    cleaned_query = query.strip()
    if not cleaned_query:
        raise ValueError("query 不能为空字符串")

    return cleaned_query


def load_query_model_from_meta(meta: Dict[str, Any]):
    """必须使用与知识库快照一致的 embedding 模型。"""
    model_name = meta["embedding_model"]
    return load_embedding_model(model_name)


def encode_query(query: str, meta: Dict[str, Any], use_instruction: bool = False) -> Dict[str, Any]:
    """把用户 query 编码成可用于检索的二维向量。"""
    original_query = validate_query_text(query)
    query_for_encoding = format_query_for_retrieval(original_query, use_instruction=use_instruction)

    model = load_query_model_from_meta(meta)
    model_info = inspect_embedding_model(model)
    query_vector = model.encode(query_for_encoding, convert_to_numpy=True)
    query_vector = np.asarray(query_vector, dtype=np.float32)

    if query_vector.ndim == 1:
        query_vector = query_vector.reshape(1, -1)

    if query_vector.ndim != 2:
        raise ValueError("query 向量必须是二维矩阵")
    if np.isnan(query_vector).any():
        raise ValueError("query 向量中存在 NaN")
    if np.isinf(query_vector).any():
        raise ValueError("query 向量中存在 Inf")

    return {
        "original_query": original_query,
        "query_for_encoding": query_for_encoding,
        "use_instruction": use_instruction,
        "query_vector": query_vector,
        "model_info": model_info,
    }


def assess_retrieval_confidence(
    distances: List[List[float]],
    threshold: float = DEFAULT_RETRIEVAL_DISTANCE_THRESHOLD,
) -> Dict[str, Any]:
    """用透明的 MVP 规则判断检索是否明显未命中。"""
    if not distances or not distances[0]:
        return {
            "top1_distance": None,
            "retrieval_distance_threshold": threshold,
            "retrieval_confidence_low": True,
            "no_relevant_context": True,
        }

    top1_distance = float(distances[0][0])
    retrieval_confidence_low = top1_distance >= threshold

    return {
        "top1_distance": top1_distance,
        "retrieval_distance_threshold": threshold,
        "retrieval_confidence_low": retrieval_confidence_low,
        "no_relevant_context": retrieval_confidence_low,
    }


def search_knowledge_base(query: str, top_k: int = DEFAULT_TOP_K, use_instruction: bool = False) -> Dict[str, Any]:
    """执行一次真实的 query -> vector -> search 闭环。"""
    loaded = load_knowledge_base_snapshot()
    snapshot_validation = validate_loaded_snapshot(loaded)

    if not snapshot_validation["ntotal_matches_chunks"]:
        raise ValueError("快照不一致：index.ntotal 与 chunks_mapping 数量不一致")
    if not snapshot_validation["ntotal_matches_meta"]:
        raise ValueError("快照不一致：index.ntotal 与 meta.chunk_count 不一致")
    if not snapshot_validation["dimension_matches_meta"]:
        raise ValueError("快照不一致：索引维度与元数据维度不一致")

    meta = loaded["meta"]
    index = loaded["index"]
    chunks_mapping = loaded["chunks_mapping"]

    encoded = encode_query(query, meta, use_instruction=use_instruction)
    query_vector = encoded["query_vector"]

    if query_vector.shape[1] != index.d:
        raise ValueError("query 向量维度与索引维度不一致")

    effective_k = max(1, min(top_k, index.ntotal))
    distances, indices = index.search(query_vector, effective_k)
    distances_list = distances.tolist()
    confidence = assess_retrieval_confidence(distances_list)

    id_validity = []
    for found_id in indices[0]:
        is_valid = 0 <= int(found_id) < len(chunks_mapping)
        id_validity.append({"id": int(found_id), "is_valid": is_valid})

    return {
        "snapshot_validation": snapshot_validation,
        "meta": meta,
        "original_query": encoded["original_query"],
        "query_for_encoding": encoded["query_for_encoding"],
        "use_instruction": encoded["use_instruction"],
        "query_vector_shape": tuple(query_vector.shape),
        "query_vector_dtype": str(query_vector.dtype),
        "index_ntotal": int(index.ntotal),
        "effective_k": effective_k,
        "indices": indices.tolist(),
        "distances": distances_list,
        "id_validity": id_validity,
        "top1_distance": confidence["top1_distance"],
        "retrieval_distance_threshold": confidence["retrieval_distance_threshold"],
        "retrieval_confidence_low": confidence["retrieval_confidence_low"],
        "no_relevant_context": confidence["no_relevant_context"],
    }


def print_query_search_result(title: str, result: Dict[str, Any]) -> None:
    """打印 query 检索结果，便于人工验收。"""
    print()
    print("===== {} =====".format(title))
    print("embedding_model:", result["meta"]["embedding_model"])
    print("embedding_dimension:", result["meta"]["embedding_dimension"])
    print("原始 query:", result["original_query"])
    print("实际编码 query:", result["query_for_encoding"])
    print("是否启用 BGE instruction:", result["use_instruction"])
    print("query_vector.shape:", result["query_vector_shape"])
    print("query_vector.dtype:", result["query_vector_dtype"])
    print("index.ntotal:", result["index_ntotal"])
    print("k:", result["effective_k"])
    print("indices:", result["indices"])
    print("distances:", result["distances"])
    print("返回 ID 合法性:", result["id_validity"])


if __name__ == "__main__":
    smoke_result = search_knowledge_base(DEFAULT_SMOKE_QUERY, top_k=DEFAULT_TOP_K, use_instruction=False)
    print_query_search_result("最小功能测试", smoke_result)

    real_result = search_knowledge_base(DEFAULT_REAL_QUERY, top_k=DEFAULT_TOP_K, use_instruction=False)
    print_query_search_result("真实论文问题测试", real_result)
