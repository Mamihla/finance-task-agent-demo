"""知识库快照的保存、重载与验证。"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import faiss

from rag.faiss_indexer import build_full_index_workflow
from rag.retriever import get_current_embedding_baseline


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_ROOT = PROJECT_ROOT / "rag" / "knowledge_base_snapshots"
INDEX_FILENAME = "vector_store.faiss"
CHUNKS_FILENAME = "chunks_mapping.json"
META_FILENAME = "meta.json"
INDEX_TYPE = "IndexFlatL2"


def sanitize_name(value: str) -> str:
    """把模型名转换成适合目录命名的字符串。"""
    return value.replace("/", "__").replace(":", "_").replace(" ", "_")


def get_snapshot_dir_name() -> str:
    """根据当前正式 baseline 生成快照目录名。"""
    baseline = get_current_embedding_baseline()
    return "{}_chunk{}_overlap{}".format(
        sanitize_name(baseline["embedding_model"]),
        baseline["chunk_size"],
        baseline["overlap"],
    )


def get_snapshot_dir() -> Path:
    """返回当前 baseline 对应的知识库快照目录。"""
    return SNAPSHOT_ROOT / get_snapshot_dir_name()


def build_meta(chunk_count: int, index_dimension: int) -> Dict[str, Any]:
    """构造与当前知识库快照绑定的最小元数据。"""
    baseline = get_current_embedding_baseline()
    return {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "embedding_model": baseline["embedding_model"],
        "embedding_dimension": index_dimension,
        "max_seq_length": baseline["max_seq_length"],
        "chunk_size": baseline["chunk_size"],
        "overlap": baseline["overlap"],
        "index_type": INDEX_TYPE,
        "chunk_count": chunk_count,
    }


def save_knowledge_base_snapshot(result: Dict[str, Any], snapshot_dir: Path | None = None) -> Dict[str, str]:
    """保存索引、文本映射和元数据。"""
    output_dir = snapshot_dir or get_snapshot_dir()
    output_dir.mkdir(parents=True, exist_ok=True)

    index_path = output_dir / INDEX_FILENAME
    chunks_path = output_dir / CHUNKS_FILENAME
    meta_path = output_dir / META_FILENAME

    faiss.write_index(result["index"], str(index_path))
    chunks_path.write_text(
        json.dumps(result["chunks"], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    meta = build_meta(chunk_count=result["chunk_count"], index_dimension=result["dimension"])
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "snapshot_dir": str(output_dir),
        "index_path": str(index_path),
        "chunks_path": str(chunks_path),
        "meta_path": str(meta_path),
    }


def load_knowledge_base_snapshot(snapshot_dir: Path | None = None) -> Dict[str, Any]:
    """重载知识库快照文件。"""
    target_dir = snapshot_dir or get_snapshot_dir()
    index_path = target_dir / INDEX_FILENAME
    chunks_path = target_dir / CHUNKS_FILENAME
    meta_path = target_dir / META_FILENAME

    index = faiss.read_index(str(index_path))
    chunks_mapping = json.loads(chunks_path.read_text(encoding="utf-8"))
    meta = json.loads(meta_path.read_text(encoding="utf-8"))

    return {
        "snapshot_dir": str(target_dir),
        "index": index,
        "chunks_mapping": chunks_mapping,
        "meta": meta,
    }


def validate_loaded_snapshot(loaded: Dict[str, Any]) -> Dict[str, Any]:
    """验证重载后的索引、文本映射和元数据是否一致。"""
    index = loaded["index"]
    chunks_mapping = loaded["chunks_mapping"]
    meta = loaded["meta"]

    validation = {
        "index_ntotal": int(index.ntotal),
        "chunks_count": len(chunks_mapping),
        "meta_chunk_count": int(meta["chunk_count"]),
        "index_dimension": int(index.d),
        "meta_dimension": int(meta["embedding_dimension"]),
    }

    validation["ntotal_matches_chunks"] = validation["index_ntotal"] == validation["chunks_count"]
    validation["ntotal_matches_meta"] = validation["index_ntotal"] == validation["meta_chunk_count"]
    validation["dimension_matches_meta"] = validation["index_dimension"] == validation["meta_dimension"]

    return validation


def run_reloaded_min_search(loaded: Dict[str, Any], k: int = 1) -> Dict[str, Any]:
    """重载后做一次最小 search，并用返回 ID 取回对应 chunk。"""
    index = loaded["index"]
    chunks_mapping = loaded["chunks_mapping"]

    reconstructed_vector = index.reconstruct(0).reshape(1, -1)
    distances, indices = index.search(reconstructed_vector, k)
    top_id = int(indices[0][0])

    return {
        "query_shape": tuple(reconstructed_vector.shape),
        "indices": indices.tolist(),
        "distances": distances.tolist(),
        "retrieved_chunk_preview": chunks_mapping[top_id][:120],
        "retrieved_chunk_id": top_id,
    }


def build_and_persist_knowledge_base() -> Dict[str, Any]:
    """执行完整流程：建索引 -> 落盘 -> 重载 -> 验证。"""
    index_result = build_full_index_workflow()
    saved_paths = save_knowledge_base_snapshot(index_result)
    loaded = load_knowledge_base_snapshot()
    validation = validate_loaded_snapshot(loaded)
    reload_search = run_reloaded_min_search(loaded, k=1)

    return {
        "saved_paths": saved_paths,
        "meta": loaded["meta"],
        "validation": validation,
        "reload_search": reload_search,
    }


def print_knowledge_base_persistence_result(result: Dict[str, Any]) -> None:
    """打印知识库双重持久化的关键观测项。"""
    validation = result["validation"]
    reload_search = result["reload_search"]
    meta = result["meta"]
    saved_paths = result["saved_paths"]

    print("===== 知识库快照已保存 =====")
    print("snapshot_dir:", saved_paths["snapshot_dir"])
    print("index_path:", saved_paths["index_path"])
    print("chunks_path:", saved_paths["chunks_path"])
    print("meta_path:", saved_paths["meta_path"])
    print()
    print("===== 重载验证 =====")
    print("index.ntotal:", validation["index_ntotal"])
    print("len(chunks_mapping):", validation["chunks_count"])
    print("meta.chunk_count:", validation["meta_chunk_count"])
    print("index_dimension:", validation["index_dimension"])
    print("meta.embedding_dimension:", validation["meta_dimension"])
    print("index.ntotal == len(chunks_mapping):", validation["ntotal_matches_chunks"])
    print("index.ntotal == meta.chunk_count:", validation["ntotal_matches_meta"])
    print("index_dimension == meta.embedding_dimension:", validation["dimension_matches_meta"])
    print()
    print("===== 当前 Baseline 元数据 =====")
    print("embedding_model:", meta["embedding_model"])
    print("embedding_dimension:", meta["embedding_dimension"])
    print("chunk_size:", meta["chunk_size"])
    print("overlap:", meta["overlap"])
    print("index_type:", meta["index_type"])
    print()
    print("===== 重载后最小搜索闭环 =====")
    print("query shape:", reload_search["query_shape"])
    print("indices:", reload_search["indices"])
    print("distances:", reload_search["distances"])
    print("retrieved_chunk_id:", reload_search["retrieved_chunk_id"])
    print("retrieved_chunk_preview:", reload_search["retrieved_chunk_preview"])


if __name__ == "__main__":
    persistence_result = build_and_persist_knowledge_base()
    print_knowledge_base_persistence_result(persistence_result)
