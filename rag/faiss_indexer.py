"""FAISS 索引构建与最小搜索闭环。"""

from typing import Any, Dict, List

import faiss
import numpy as np

from rag.ingestor import DEFAULT_PDF_PATH, chunk_text, clean_text, extract_text_from_pdf
from rag.retriever import DEFAULT_BATCH_SIZE, DEFAULT_CHUNK_SIZE, DEFAULT_OVERLAP, get_embeddings


def build_real_chunks(
    file_path: str = str(DEFAULT_PDF_PATH),
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> List[str]:
    """生成当前正式 baseline 下的全部真实 chunks。"""
    raw_text = extract_text_from_pdf(file_path)
    cleaned_text = clean_text(raw_text)
    return chunk_text(cleaned_text, chunk_size=chunk_size, overlap=overlap)


def validate_embedding_matrix_for_faiss(matrix: np.ndarray) -> np.ndarray:
    """校验并整理将要写入 FAISS 的向量矩阵。"""
    if not isinstance(matrix, np.ndarray):
        raise TypeError("embedding_matrix 必须是 numpy.ndarray")
    if matrix.ndim != 2:
        raise ValueError("embedding_matrix 必须是二维矩阵")
    if matrix.shape[0] <= 0:
        raise ValueError("embedding_matrix 不能为空矩阵")
    if matrix.shape[1] <= 0:
        raise ValueError("embedding_matrix 的列数必须大于 0")

    matrix = np.asarray(matrix, dtype=np.float32)
    matrix = np.ascontiguousarray(matrix)

    if np.isnan(matrix).any():
        raise ValueError("embedding_matrix 中存在 NaN")
    if np.isinf(matrix).any():
        raise ValueError("embedding_matrix 中存在 Inf")

    return matrix


def create_faiss_index(dimension: int) -> faiss.IndexFlatL2:
    """创建最基础的精确 L2 索引。"""
    return faiss.IndexFlatL2(dimension)


def add_embeddings_to_index(index: faiss.IndexFlatL2, embedding_matrix: np.ndarray) -> None:
    """把向量矩阵写入索引。"""
    index.add(embedding_matrix)


def run_min_search(index: faiss.IndexFlatL2, embedding_matrix: np.ndarray, k: int = 1) -> Dict[str, Any]:
    """用库内第一条向量做一次最小搜索闭环。"""
    query_vector = embedding_matrix[0:1]
    distances, indices = index.search(query_vector, k)
    return {
        "query_shape": tuple(query_vector.shape),
        "distances": distances.tolist(),
        "indices": indices.tolist(),
    }


def build_faiss_index_from_embeddings(embedding_matrix: np.ndarray) -> Dict[str, Any]:
    """从 embedding 矩阵构建 FAISS 索引并返回验收信息。"""
    matrix = validate_embedding_matrix_for_faiss(embedding_matrix)
    dimension = matrix.shape[1]

    index = create_faiss_index(dimension)
    initial_state = {
        "is_trained": bool(index.is_trained),
        "ntotal": int(index.ntotal),
        "dimension": dimension,
    }

    add_embeddings_to_index(index, matrix)
    search_result = run_min_search(index, matrix, k=1)

    return {
        "index": index,
        "initial_state": initial_state,
        "final_ntotal": int(index.ntotal),
        "dimension": dimension,
        "input_count": int(matrix.shape[0]),
        "search_result": search_result,
    }


def build_full_index_workflow(
    file_path: str = str(DEFAULT_PDF_PATH),
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> Dict[str, Any]:
    """执行完整流程：真实 chunks -> embeddings -> FAISS index。"""
    chunks = build_real_chunks(file_path=file_path, chunk_size=chunk_size, overlap=overlap)
    embedding_matrix = get_embeddings(
        chunks,
        batch_size=batch_size,
        show_progress_bar=True,
    )
    index_result = build_faiss_index_from_embeddings(embedding_matrix)
    index_result["chunks"] = chunks
    index_result["chunk_count"] = len(chunks)
    index_result["chunk_size"] = chunk_size
    index_result["overlap"] = overlap
    return index_result


def print_faiss_index_result(result: Dict[str, Any]) -> None:
    """打印 FAISS 建索引与最小搜索闭环的关键观测项。"""
    initial_state = result["initial_state"]
    search_result = result["search_result"]

    print("===== FAISS 建索引结果 =====")
    print("chunk_count:", result["chunk_count"])
    print("chunk_size:", result["chunk_size"])
    print("overlap:", result["overlap"])
    print("输入向量数量:", result["input_count"])
    print("索引维度:", result["dimension"])
    print("初始 is_trained:", initial_state["is_trained"])
    print("初始 ntotal:", initial_state["ntotal"])
    print("添加后 ntotal:", result["final_ntotal"])
    print()
    print("===== 最小搜索闭环 =====")
    print("query shape:", search_result["query_shape"])
    print("indices:", search_result["indices"])
    print("distances:", search_result["distances"])


if __name__ == "__main__":
    faiss_result = build_full_index_workflow()
    print_faiss_index_result(faiss_result)
