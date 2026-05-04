"""Embedding 与检索相关的基础能力。

当前默认 baseline：
- embedding model: BAAI/bge-small-zh-v1.5
- chunk config: 500 / 50
"""

import os
from functools import lru_cache
from typing import Any, Dict, List, Tuple

import numpy as np
from sentence_transformers import SentenceTransformer


DEFAULT_EMBEDDING_MODEL_NAME = "BAAI/bge-small-zh-v1.5"
DEFAULT_TEST_SENTENCE = "我是一个测试句子"
DEFAULT_BATCH_SIZE = 32
DEFAULT_CHUNK_SIZE = 500
DEFAULT_OVERLAP = 50
DEFAULT_REAL_CHUNK_SAMPLE_SIZE = 10
ENABLE_BGE_QUERY_INSTRUCTION = False
BGE_QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："
DEFAULT_HANDWRITTEN_SENTENCES = [
    "我是一个测试句子",
    "图像超分辨率任务通常需要恢复高频纹理信息。",
    "DUET 模型融合了局部窗口注意力和全局空间建模能力。",
]
_LOADED_EMBEDDING_MODELS: set[str] = set()
_EMBEDDING_MODEL_CACHE: dict[str, SentenceTransformer] = {}


def should_use_local_embedding_files_only() -> bool:
    raw_value = os.getenv("EMBEDDING_LOCAL_FILES_ONLY", "").strip().lower()
    if not raw_value:
        return True
    return raw_value not in {"0", "false", "no", "off"}


def is_embedding_model_loaded(model_name: str) -> bool:
    return (model_name or DEFAULT_EMBEDDING_MODEL_NAME) in _LOADED_EMBEDDING_MODELS


@lru_cache(maxsize=1)
def _load_ingestor_dependencies() -> Tuple[Any, Any, Any, Any]:
    """只在论文实验链路中按需加载 PDF 处理函数，避免正式运行时强依赖旧实验模块。"""
    from rag.ingestor import DEFAULT_PDF_PATH, chunk_text, clean_text, extract_text_from_pdf

    return DEFAULT_PDF_PATH, chunk_text, clean_text, extract_text_from_pdf


def _load_embedding_model_uncached(model_name: str, local_files_only: bool) -> SentenceTransformer:
    """真正执行模型加载，并由缓存层复用同名模型实例。"""
    model = SentenceTransformer(model_name, local_files_only=local_files_only)
    _LOADED_EMBEDDING_MODELS.add(model_name)
    _EMBEDDING_MODEL_CACHE[model_name] = model
    return model


def load_embedding_model(
    model_name: str = DEFAULT_EMBEDDING_MODEL_NAME,
    *,
    local_files_only: bool | None = None,
) -> SentenceTransformer:
    """加载 embedding 模型。

    默认运行时只走本地缓存，避免在请求路径触发 Hugging Face 在线探测。
    显式 warmup / build 流程可以传 `local_files_only=False` 允许下载。
    """
    normalized_model_name = model_name or DEFAULT_EMBEDDING_MODEL_NAME
    cached_model = _EMBEDDING_MODEL_CACHE.get(normalized_model_name)
    if cached_model is not None:
        return cached_model
    effective_local_files_only = (
        should_use_local_embedding_files_only() if local_files_only is None else bool(local_files_only)
    )
    try:
        return _load_embedding_model_uncached(normalized_model_name, effective_local_files_only)
    except Exception as exc:
        if effective_local_files_only:
            raise RuntimeError(
                "本地未找到 embedding 模型缓存，请先执行 warmup 或知识库构建，再启动在线请求链路。"
            ) from exc
        raise


def inspect_embedding_model(model: SentenceTransformer) -> Dict[str, Any]:
    """提取后续分块设计会关心的模型基础信息。"""
    return {
        "model_name": getattr(model, "_model_card_vars", {}).get("model_id")
        or (model.model_card_data.base_model if model.model_card_data else DEFAULT_EMBEDDING_MODEL_NAME),
        "embedding_dimension": model.get_sentence_embedding_dimension(),
        "max_seq_length": model.max_seq_length,
    }


def get_current_embedding_baseline() -> Dict[str, Any]:
    """返回当前默认 embedding baseline 的关键信息。"""
    model = load_embedding_model()
    model_info = inspect_embedding_model(model)
    return {
        "embedding_model": model_info["model_name"],
        "embedding_dimension": model_info["embedding_dimension"],
        "max_seq_length": model_info["max_seq_length"],
        "chunk_size": DEFAULT_CHUNK_SIZE,
        "overlap": DEFAULT_OVERLAP,
    }


def format_query_for_retrieval(query: str, use_instruction: bool = ENABLE_BGE_QUERY_INSTRUCTION) -> str:
    """为后续 query 检索阶段预留 BGE 指令适配点。"""
    if use_instruction:
        return "{}{}".format(BGE_QUERY_INSTRUCTION, query)
    return query


def encode_single_sentence(model: SentenceTransformer, sentence: str = DEFAULT_TEST_SENTENCE) -> np.ndarray:
    """把一句中文编码成单个向量。"""
    return model.encode(sentence, convert_to_numpy=True)


def validate_chunks(chunks: List[str]) -> None:
    """对批量输入做基础校验，避免把脏数据直接送进模型。"""
    if not chunks:
        raise ValueError("chunks 不能为空")
    if not all(isinstance(chunk, str) for chunk in chunks):
        raise TypeError("chunks 中的元素必须全部是字符串")
    if any(not chunk.strip() for chunk in chunks):
        raise ValueError("chunks 中不能包含空字符串或纯空白字符串")


def get_embeddings(
    chunks: List[str],
    model: SentenceTransformer | None = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    show_progress_bar: bool = True,
) -> np.ndarray:
    """把一批文本块编码成二维向量矩阵。"""
    validate_chunks(chunks)

    embedding_model = model or load_embedding_model()
    return embedding_model.encode(
        chunks,
        batch_size=batch_size,
        show_progress_bar=show_progress_bar,
        convert_to_numpy=True,
    )


def validate_embedding(vector: np.ndarray, expected_dimension: int) -> Dict[str, Any]:
    """检查 embedding 的类型、形状和值是否合法。"""
    return {
        "python_type": type(vector).__name__,
        "dtype": str(vector.dtype),
        "shape": tuple(vector.shape),
        "is_numpy_array": isinstance(vector, np.ndarray),
        "is_1d": vector.ndim == 1,
        "dimension_matches_model": vector.shape == (expected_dimension,),
        "has_nan": bool(np.isnan(vector).any()),
        "has_inf": bool(np.isinf(vector).any()),
        "first_5_values": vector[:5].tolist(),
    }


def validate_embedding_matrix(
    matrix: np.ndarray,
    expected_rows: int,
    expected_dimension: int,
) -> Dict[str, Any]:
    """检查批量 embedding 矩阵的类型、形状和值是否合法。"""
    return {
        "python_type": type(matrix).__name__,
        "dtype": str(matrix.dtype),
        "shape": tuple(matrix.shape),
        "is_numpy_array": isinstance(matrix, np.ndarray),
        "is_2d": matrix.ndim == 2,
        "row_count_matches_input": matrix.shape[0] == expected_rows if matrix.ndim == 2 else False,
        "column_count_matches_model": matrix.shape[1] == expected_dimension if matrix.ndim == 2 else False,
        "has_nan": bool(np.isnan(matrix).any()),
        "has_inf": bool(np.isinf(matrix).any()),
        "first_row_first_5_values": matrix[0][:5].tolist() if matrix.ndim == 2 and len(matrix) > 0 else [],
    }


def run_embedding_smoke_test(
    model_name: str = DEFAULT_EMBEDDING_MODEL_NAME,
    sentence: str = DEFAULT_TEST_SENTENCE,
) -> Dict[str, Any]:
    """执行一次最小 embedding 闭环，并返回完整观测结果。"""
    model = load_embedding_model(model_name)
    model_info = inspect_embedding_model(model)
    vector = encode_single_sentence(model, sentence)
    vector_info = validate_embedding(vector, expected_dimension=model_info["embedding_dimension"])

    return {
        "sentence": sentence,
        "model_info": model_info,
        "vector_info": vector_info,
    }


def build_real_chunk_sample(
    file_path: str | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
    sample_size: int = DEFAULT_REAL_CHUNK_SAMPLE_SIZE,
) -> List[str]:
    """从真实论文里构造一批 chunk 样本，用于批量向量化验收。"""
    default_pdf_path, chunk_text, clean_text, extract_text_from_pdf = _load_ingestor_dependencies()
    effective_file_path = file_path or str(default_pdf_path)
    raw_text = extract_text_from_pdf(effective_file_path)
    cleaned_text = clean_text(raw_text)
    chunks = chunk_text(cleaned_text, chunk_size=chunk_size, overlap=overlap)
    return chunks[:sample_size]


def run_batch_embedding_smoke_test(
    chunks: List[str],
    model_name: str = DEFAULT_EMBEDDING_MODEL_NAME,
    batch_size: int = DEFAULT_BATCH_SIZE,
    show_progress_bar: bool = True,
) -> Dict[str, Any]:
    """执行一次批量 embedding 闭环，并返回完整观测结果。"""
    model = load_embedding_model(model_name)
    model_info = inspect_embedding_model(model)
    matrix = get_embeddings(
        chunks,
        model=model,
        batch_size=batch_size,
        show_progress_bar=show_progress_bar,
    )
    matrix_info = validate_embedding_matrix(
        matrix,
        expected_rows=len(chunks),
        expected_dimension=model_info["embedding_dimension"],
    )

    return {
        "input_count": len(chunks),
        "batch_size": batch_size,
        "model_info": model_info,
        "matrix_info": matrix_info,
        "sample_inputs": chunks[:2],
    }


def assert_smoke_test_passed(result: Dict[str, Any]) -> None:
    """用代码直接校验这次 embedding smoke test 是否达标。"""
    model_info = result["model_info"]
    vector_info = result["vector_info"]

    assert vector_info["is_numpy_array"], "encode 返回结果不是 numpy.ndarray"
    assert vector_info["is_1d"], "返回结果不是一维向量"
    assert vector_info["dimension_matches_model"], "向量维度与模型声明维度不一致"
    assert not vector_info["has_nan"], "向量中存在 NaN"
    assert not vector_info["has_inf"], "向量中存在 Inf"
    assert model_info["embedding_dimension"] > 0, "模型向量维度必须大于 0"


def assert_batch_smoke_test_passed(result: Dict[str, Any]) -> None:
    """用代码直接校验批量 embedding smoke test 是否达标。"""
    model_info = result["model_info"]
    matrix_info = result["matrix_info"]

    assert matrix_info["is_numpy_array"], "批量 encode 返回结果不是 numpy.ndarray"
    assert matrix_info["is_2d"], "批量 encode 返回结果不是二维矩阵"
    assert matrix_info["row_count_matches_input"], "输出矩阵行数与输入 chunks 数量不一致"
    assert matrix_info["column_count_matches_model"], "输出矩阵列数与模型维度不一致"
    assert not matrix_info["has_nan"], "矩阵中存在 NaN"
    assert not matrix_info["has_inf"], "矩阵中存在 Inf"
    assert model_info["embedding_dimension"] > 0, "模型向量维度必须大于 0"


def print_smoke_test_result(result: Dict[str, Any]) -> None:
    """把关键观测项打印出来，方便人工验收。"""
    model_info = result["model_info"]
    vector_info = result["vector_info"]

    print("===== Embedding 模型基础信息 =====")
    print("模型名:", model_info["model_name"])
    print("向量维度:", model_info["embedding_dimension"])
    print("最大输入长度:", model_info["max_seq_length"])
    print()
    print("===== 单句编码结果 =====")
    print("测试句子:", result["sentence"])
    print("返回值类型:", vector_info["python_type"])
    print("是否 numpy.ndarray:", vector_info["is_numpy_array"])
    print("dtype:", vector_info["dtype"])
    print("shape:", vector_info["shape"])
    print("是否一维向量:", vector_info["is_1d"])
    print("向量维度是否与模型一致:", vector_info["dimension_matches_model"])
    print("前 5 个浮点数:", vector_info["first_5_values"])
    print("是否包含 NaN:", vector_info["has_nan"])
    print("是否包含 Inf:", vector_info["has_inf"])


def print_batch_smoke_test_result(title: str, result: Dict[str, Any]) -> None:
    """把批量向量化的关键观测项打印出来，方便人工验收。"""
    model_info = result["model_info"]
    matrix_info = result["matrix_info"]

    print()
    print("===== {} =====".format(title))
    print("模型名:", model_info["model_name"])
    print("向量维度:", model_info["embedding_dimension"])
    print("最大输入长度:", model_info["max_seq_length"])
    print("batch_size:", result["batch_size"])
    print("输入 chunk 数量:", result["input_count"])
    print("返回值类型:", matrix_info["python_type"])
    print("是否 numpy.ndarray:", matrix_info["is_numpy_array"])
    print("dtype:", matrix_info["dtype"])
    print("shape:", matrix_info["shape"])
    print("是否二维矩阵:", matrix_info["is_2d"])
    print("输出行数是否等于输入数量:", matrix_info["row_count_matches_input"])
    print("输出列数是否等于模型维度:", matrix_info["column_count_matches_model"])
    print("第一行前 5 个浮点数:", matrix_info["first_row_first_5_values"])
    print("是否包含 NaN:", matrix_info["has_nan"])
    print("是否包含 Inf:", matrix_info["has_inf"])
    print("样本输入预览:", result["sample_inputs"])


if __name__ == "__main__":
    single_result = run_embedding_smoke_test()
    assert_smoke_test_passed(single_result)
    print_smoke_test_result(single_result)

    handwritten_batch_result = run_batch_embedding_smoke_test(
        DEFAULT_HANDWRITTEN_SENTENCES,
        batch_size=DEFAULT_BATCH_SIZE,
        show_progress_bar=False,
    )
    assert_batch_smoke_test_passed(handwritten_batch_result)
    print_batch_smoke_test_result("手写句子批量测试", handwritten_batch_result)

    real_chunk_sample = build_real_chunk_sample()
    real_chunk_batch_result = run_batch_embedding_smoke_test(
        real_chunk_sample,
        batch_size=DEFAULT_BATCH_SIZE,
        show_progress_bar=True,
    )
    assert_batch_smoke_test_passed(real_chunk_batch_result)
    print_batch_smoke_test_result("真实论文 Chunk 批量测试", real_chunk_batch_result)
