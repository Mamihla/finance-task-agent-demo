"""任务 8 / Stage 4：金融知识库构建与引用机制升级。"""

from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import faiss
from finance.stage2_config import A_SHARE_20_ANNUAL_STOCK_POOL


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = PROJECT_ROOT / "data" / "finance_reports"
PARSED_ROOT = DATA_ROOT / "parsed"
KB_ROOT = DATA_ROOT / "knowledge_base"
MANIFESTS_ROOT = DATA_ROOT / "manifests"
MASTER_UNITS_NAME = "units_master.jsonl"
KB_META_NAME = "kb_meta.json"
INDEX_NAME = "vector_store.faiss"
MAPPING_NAME = "units_mapping.json"
BUILD_REPORT_NAME = "build_report.json"
VALIDATION_NAME = "retrieval_validation.json"
INDEX_TYPE = "IndexFlatL2"
DEFAULT_TOP_K = 3
DEFAULT_EMBEDDING_MODEL_NAME = "BAAI/bge-small-zh-v1.5"
ANNUAL_20X3_DATASET = "annual_20x3"
DEFAULT_ANNUAL_20X3_REPORT_YEARS = [2023, 2024, 2025]

DEFAULT_VALIDATION_QUERIES = [
    "宁德时代年报里提到的“全域增量”是什么意思？",
    "通威股份2025年度业绩亏损的原因是什么？",
    "宁德时代关于参股公司增资暨关联交易的公告说了什么？",
    "释义表里“本公司、公司、宁德时代”指什么？",
]


def load_retriever_module() -> Any:
    from rag import retriever

    return retriever


@dataclass(frozen=True)
class KbBuildConfig:
    dataset: str = "legacy"
    report_years: List[int] | None = None
    stock_codes: List[str] | None = None


def parse_csv_ints(text: str) -> List[int]:
    if not text.strip():
        return []
    return [int(item.strip()) for item in text.split(",") if item.strip()]


def parse_csv_strings(text: str) -> List[str]:
    if not text.strip():
        return []
    return [item.strip() for item in text.split(",") if item.strip()]


def build_build_config(
    *,
    dataset: str = "legacy",
    report_years_text: str = "",
    stock_codes_text: str = "",
) -> KbBuildConfig:
    report_years = parse_csv_ints(report_years_text)
    if dataset == ANNUAL_20X3_DATASET and not report_years:
        report_years = list(DEFAULT_ANNUAL_20X3_REPORT_YEARS)
    return KbBuildConfig(
        dataset=dataset,
        report_years=report_years,
        stock_codes=parse_csv_strings(stock_codes_text),
    )


def ensure_kb_dirs() -> Dict[str, Path]:
    KB_ROOT.mkdir(parents=True, exist_ok=True)
    MANIFESTS_ROOT.mkdir(parents=True, exist_ok=True)
    return {
        "kb_root": KB_ROOT,
        "master_units_path": KB_ROOT / MASTER_UNITS_NAME,
        "kb_meta_path": KB_ROOT / KB_META_NAME,
        "index_path": KB_ROOT / INDEX_NAME,
        "mapping_path": KB_ROOT / MAPPING_NAME,
        "build_report_path": KB_ROOT / BUILD_REPORT_NAME,
        "validation_path": KB_ROOT / VALIDATION_NAME,
    }


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(path: Path, items: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file_obj:
        for item in items:
            file_obj.write(json.dumps(item, ensure_ascii=False) + "\n")


def load_stage3_units(parsed_root: Optional[Path] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    parsed_root = parsed_root or PARSED_ROOT
    all_units: List[Dict[str, Any]] = []
    document_count = 0
    unit_type_counter: Counter[str] = Counter()
    announcement_type_counter: Counter[str] = Counter()

    for units_path in sorted(parsed_root.glob("*/*/units.jsonl")):
        document_count += 1
        units = [
            json.loads(line)
            for line in units_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        all_units.extend(units)
        for item in units:
            unit_type_counter[item["unit_type"]] += 1
            announcement_type_counter[item["announcement_type"]] += 1

    stats = {
        "document_count": document_count,
        "raw_unit_count": len(all_units),
        "raw_unit_type_distribution": dict(unit_type_counter),
        "raw_announcement_type_distribution": dict(announcement_type_counter),
    }
    return all_units, stats


def normalize_for_frequency(text: str) -> str:
    compact = re.sub(r"\s+", "", text)
    return compact[:120]


def build_global_frequency(units: List[Dict[str, Any]]) -> Counter[str]:
    counter: Counter[str] = Counter()
    for item in units:
        content = str(item.get("content", "")).strip()
        if not content:
            continue
        if len(content) <= 60:
            counter[normalize_for_frequency(content)] += 1
    return counter


def classify_filter_reason(unit: Dict[str, Any], short_text_frequency: Counter[str]) -> str | None:
    content = str(unit.get("content", "")).strip()
    unit_type = unit.get("unit_type", "")
    normalized = normalize_for_frequency(content)

    if not content:
        return "empty_content"

    if unit_type != "table" and len(content) < 6:
        return "too_short_non_table"

    if re.fullmatch(r"[\d\s,.:;()\-+/%]+", content) and len(content) < 20:
        return "numeric_or_punctuation_fragment"

    if "年度报告全文" in content and len(content) <= 40:
        return "report_header"

    if "半年度报告全文" in content and len(content) <= 40:
        return "report_header"

    if "第" in content and "页" in content and len(content) <= 12:
        return "page_marker"

    if short_text_frequency.get(normalized, 0) >= 8 and len(content) <= 40 and any(
        token in content for token in ("年度报告全文", "半年度报告全文", "季度报告全文")
    ):
        return "repeated_header"

    if "目录" == content:
        return "toc_fragment"

    return None


def filter_units(units: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    short_text_frequency = build_global_frequency(units)
    kept: List[Dict[str, Any]] = []
    filtered_out: List[Dict[str, Any]] = []
    reason_counter: Counter[str] = Counter()

    for item in units:
        reason = classify_filter_reason(item, short_text_frequency)
        if reason is None:
            kept.append(item)
            continue
        reason_counter[reason] += 1
        filtered_out.append(
            {
                "unit_id": item["unit_id"],
                "announcement_id": item["announcement_id"],
                "announcement_title": item["announcement_title"],
                "page_number": item["page_number"],
                "unit_type": item["unit_type"],
                "content_preview": item["content"][:120],
                "filter_reason": reason,
            }
        )

    kept_type_counter: Counter[str] = Counter(item["unit_type"] for item in kept)
    return kept, {
        "filtered_unit_count": len(filtered_out),
        "kept_unit_count": len(kept),
        "filter_reason_distribution": dict(reason_counter),
        "kept_unit_type_distribution": dict(kept_type_counter),
        "filtered_samples": filtered_out[:10],
    }


def build_index_text(unit: Dict[str, Any]) -> str:
    parts = [
        "公司：{}".format(unit["company_name"]),
        "公告标题：{}".format(unit["announcement_title"]),
        "公告类型：{}".format(unit["announcement_type"]),
        "公告日期：{}".format(unit["announcement_date"]),
        "页码：第 {} 页".format(unit["page_number"]),
    ]
    if unit.get("section_title"):
        parts.append("章节：{}".format(unit["section_title"]))
    parts.append("单元类型：{}".format(unit["unit_type"]))
    parts.append("正文：{}".format(unit["content"]))
    return "\n".join(parts)


def build_citation(unit: Dict[str, Any]) -> Dict[str, Any]:
    report_year = infer_report_year(unit)
    return {
        "unit_id": unit["unit_id"],
        "stock_code": unit["stock_code"],
        "company_name": unit["company_name"],
        "announcement_title": unit["announcement_title"],
        "announcement_date": unit["announcement_date"],
        "announcement_type": unit["announcement_type"],
        "report_year": report_year,
        "page_number": unit["page_number"],
        "unit_type": unit["unit_type"],
        "content_preview": unit["content"][:180],
    }


def build_mapping(units: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    mapping: List[Dict[str, Any]] = []
    for idx, unit in enumerate(units):
        report_year = infer_report_year(unit)
        mapping.append(
            {
                "vector_id": idx,
                "unit_id": unit["unit_id"],
                "announcement_id": unit["announcement_id"],
                "stock_code": unit["stock_code"],
                "company_name": unit["company_name"],
                "announcement_title": unit["announcement_title"],
                "announcement_date": unit["announcement_date"],
                "announcement_type": unit["announcement_type"],
                "report_year": report_year,
                "page_number": unit["page_number"],
                "unit_type": unit["unit_type"],
                "content_preview": unit["content"][:180],
            }
        )
    return mapping


def infer_report_year(unit: Dict[str, Any]) -> Optional[int]:
    for key in ("report_year", "period_year"):
        value = str(unit.get(key, "")).strip()
        if re.fullmatch(r"20\d{2}", value):
            return int(value)

    title = str(unit.get("announcement_title", ""))
    match = re.search(r"(20\d{2})\s*年?\s*年度报告", title)
    if match:
        return int(match.group(1))
    return None


def build_annual_coverage(
    units: Sequence[Dict[str, Any]],
    *,
    dataset: str,
    report_years: Sequence[int] | None,
    stock_codes: Sequence[str] | None = None,
) -> Dict[str, Any]:
    normalized_report_years = list(report_years or [])
    if dataset != ANNUAL_20X3_DATASET:
        return {
            "dataset": dataset,
            "target_report_years": normalized_report_years,
            "target_stock_codes": list(stock_codes or []),
            "expected_pair_count": 0,
            "covered_pair_count": 0,
            "missing_pair_count": 0,
            "covered_pairs": [],
            "missing_pairs": [],
            "coverage_complete": True,
            "kb_build_status": "complete",
        }
    if not normalized_report_years:
        normalized_report_years = list(DEFAULT_ANNUAL_20X3_REPORT_YEARS)

    target_stock_codes = list(stock_codes or A_SHARE_20_ANNUAL_STOCK_POOL.keys())
    target_years = [int(year) for year in normalized_report_years]
    expected_pairs = [
        {
            "stock_code": stock_code,
            "company_name": A_SHARE_20_ANNUAL_STOCK_POOL[stock_code],
            "report_year": report_year,
        }
        for stock_code in target_stock_codes
        if stock_code in A_SHARE_20_ANNUAL_STOCK_POOL
        for report_year in target_years
    ]
    expected_keys = {(item["stock_code"], item["report_year"]) for item in expected_pairs}

    covered_keys: set[tuple[str, int]] = set()
    for unit in units:
        if unit.get("announcement_type") != "年报":
            continue
        stock_code = str(unit.get("stock_code", "")).strip()
        report_year = infer_report_year(unit)
        if report_year is None:
            continue
        key = (stock_code, report_year)
        if key in expected_keys:
            covered_keys.add(key)

    covered_pairs = [item for item in expected_pairs if (item["stock_code"], item["report_year"]) in covered_keys]
    missing_pairs = [item for item in expected_pairs if (item["stock_code"], item["report_year"]) not in covered_keys]
    coverage_complete = not missing_pairs
    return {
        "dataset": dataset,
        "target_report_years": target_years,
        "target_stock_codes": target_stock_codes,
        "expected_pair_count": len(expected_pairs),
        "covered_pair_count": len(covered_pairs),
        "missing_pair_count": len(missing_pairs),
        "covered_pairs": covered_pairs,
        "missing_pairs": missing_pairs,
        "coverage_complete": coverage_complete,
        "kb_build_status": "complete" if coverage_complete else "incomplete",
    }


def build_context(units: List[Dict[str, Any]]) -> str:
    chunks = []
    for item in units:
        chunks.append(item["content"])
    return "\n---\n".join(chunks)


def build_embedding_matrix(texts: List[str], model_name: str = DEFAULT_EMBEDDING_MODEL_NAME) -> Tuple[np.ndarray, Dict[str, Any]]:
    retriever = load_retriever_module()
    model = retriever.load_embedding_model(model_name, local_files_only=False)
    model_info = retriever.inspect_embedding_model(model)
    matrix = retriever.get_embeddings(texts, model=model, batch_size=32, show_progress_bar=True)
    matrix = np.asarray(matrix, dtype=np.float32)

    if matrix.ndim != 2:
        raise ValueError("embedding 输出必须是二维矩阵")
    if np.isnan(matrix).any():
        raise ValueError("embedding 矩阵存在 NaN")
    if np.isinf(matrix).any():
        raise ValueError("embedding 矩阵存在 Inf")
    if matrix.shape[1] != model_info["embedding_dimension"]:
        raise ValueError("embedding 维度与模型声明不一致")

    return matrix, model_info


def build_faiss_index(matrix: np.ndarray) -> faiss.IndexFlatL2:
    index = faiss.IndexFlatL2(matrix.shape[1])
    index.add(matrix)
    return index


def save_knowledge_base(
    paths: Dict[str, Path],
    kept_units: List[Dict[str, Any]],
    mapping: List[Dict[str, Any]],
    index: faiss.IndexFlatL2,
    kb_meta: Dict[str, Any],
) -> None:
    write_jsonl(paths["master_units_path"], kept_units)
    faiss.write_index(index, str(paths["index_path"]))
    paths["mapping_path"].write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    write_json(paths["kb_meta_path"], kb_meta)


@lru_cache(maxsize=1)
def _load_finance_kb_cached(
    master_units_path: str,
    index_path: str,
    mapping_path: str,
    kb_meta_path: str,
) -> Dict[str, Any]:
    units = [
        json.loads(line)
        for line in Path(master_units_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    index = faiss.read_index(index_path)
    mapping = json.loads(Path(mapping_path).read_text(encoding="utf-8"))
    meta = json.loads(Path(kb_meta_path).read_text(encoding="utf-8"))
    return {
        "units": units,
        "index": index,
        "mapping": mapping,
        "meta": meta,
    }


def load_finance_kb(paths: Dict[str, Path]) -> Dict[str, Any]:
    return _load_finance_kb_cached(
        str(paths["master_units_path"]),
        str(paths["index_path"]),
        str(paths["mapping_path"]),
        str(paths["kb_meta_path"]),
    )


def warmup_finance_kb(paths: Dict[str, Path]) -> Dict[str, Any]:
    loaded = load_finance_kb(paths)
    embedding_model_name = str(loaded.get("meta", {}).get("embedding_model") or DEFAULT_EMBEDDING_MODEL_NAME)
    retriever = load_retriever_module()
    model = retriever.load_embedding_model(embedding_model_name, local_files_only=False)
    model_info = retriever.inspect_embedding_model(model)
    return {
        "unit_count": len(loaded.get("units", [])),
        "index_size": int(getattr(loaded.get("index"), "ntotal", 0)),
        "embedding_model": model_info["model_name"],
        "embedding_dimension": model_info["embedding_dimension"],
        "embedding_runtime_local_only": True,
    }


def search_finance_kb(query: str, paths: Dict[str, Path], top_k: int = DEFAULT_TOP_K) -> Dict[str, Any]:
    loaded = load_finance_kb(paths)
    cleaned_query = query.strip()
    if not cleaned_query:
        raise ValueError("query 不能为空")

    retriever = load_retriever_module()
    query_text = retriever.format_query_for_retrieval(cleaned_query, use_instruction=False)
    embedding_model_name = str(loaded["meta"]["embedding_model"])
    embedding_cold_start = not retriever.is_embedding_model_loaded(embedding_model_name)
    model = retriever.load_embedding_model(embedding_model_name, local_files_only=True)
    vector = model.encode(query_text, convert_to_numpy=True)
    vector = np.asarray(vector, dtype=np.float32).reshape(1, -1)
    distances, indices = loaded["index"].search(vector, min(top_k, loaded["index"].ntotal))

    retrieved_units: List[Dict[str, Any]] = []
    citations: List[Dict[str, Any]] = []
    for idx in indices[0]:
        unit = loaded["units"][int(idx)]
        retrieved_units.append(unit)
        citations.append(build_citation(unit))

    return {
        "query": cleaned_query,
        "query_for_encoding": query_text,
        "indices": indices.tolist(),
        "distances": distances.tolist(),
        "retrieved_units": retrieved_units,
        "retrieved_citations": citations,
        "context": build_context(retrieved_units),
        "embedding_cold_start": embedding_cold_start,
    }


def run_validation_queries(paths: Dict[str, Path], queries: List[str]) -> Dict[str, Any]:
    results: List[Dict[str, Any]] = []
    for query in queries:
        result = search_finance_kb(query, paths, top_k=DEFAULT_TOP_K)
        results.append(
            {
                "query": query,
                "indices": result["indices"],
                "distances": result["distances"],
                "top_citations": result["retrieved_citations"],
            }
        )
    return {
        "query_count": len(queries),
        "results": results,
    }


def build_kb_meta(
    kept_units: List[Dict[str, Any]],
    raw_stats: Dict[str, Any],
    filter_stats: Dict[str, Any],
    model_info: Dict[str, Any],
    index: faiss.IndexFlatL2,
    annual_coverage: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    meta = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "document_count": raw_stats["document_count"],
        "raw_unit_count": raw_stats["raw_unit_count"],
        "filtered_unit_count": filter_stats["kept_unit_count"],
        "paragraph_unit_count": len([item for item in kept_units if item["unit_type"] == "paragraph"]),
        "table_unit_count": len([item for item in kept_units if item["unit_type"] == "table"]),
        "embedding_model": model_info["model_name"],
        "embedding_dimension": model_info["embedding_dimension"],
        "max_seq_length": model_info["max_seq_length"],
        "index_type": INDEX_TYPE,
        "vector_count": int(index.ntotal),
    }
    if annual_coverage is not None:
        meta["annual_coverage"] = annual_coverage
        meta["coverage_complete"] = bool(annual_coverage["coverage_complete"])
        meta["kb_build_status"] = annual_coverage["kb_build_status"]
    return meta


def build_report_payload(
    raw_stats: Dict[str, Any],
    filter_stats: Dict[str, Any],
    kb_meta: Dict[str, Any],
    validation: Dict[str, Any],
    elapsed_seconds: float,
) -> Dict[str, Any]:
    return {
        "document_count": raw_stats["document_count"],
        "raw_unit_count": raw_stats["raw_unit_count"],
        "filtered_unit_count": kb_meta["filtered_unit_count"],
        "filtered_out_count": filter_stats["filtered_unit_count"],
        "raw_unit_type_distribution": raw_stats["raw_unit_type_distribution"],
        "raw_announcement_type_distribution": raw_stats["raw_announcement_type_distribution"],
        "kept_unit_type_distribution": filter_stats["kept_unit_type_distribution"],
        "filter_reason_distribution": filter_stats["filter_reason_distribution"],
        "filtered_samples": filter_stats["filtered_samples"],
        "embedding_model": kb_meta["embedding_model"],
        "embedding_dimension": kb_meta["embedding_dimension"],
        "vector_count": kb_meta["vector_count"],
        "index_type": kb_meta["index_type"],
        "validation_query_count": validation["query_count"],
        "elapsed_seconds": round(elapsed_seconds, 2),
        "built_at": datetime.now().isoformat(timespec="seconds"),
        "annual_coverage": kb_meta.get("annual_coverage"),
        "coverage_complete": kb_meta.get("coverage_complete", True),
        "kb_build_status": kb_meta.get("kb_build_status", "complete"),
    }


def run_stage4_build(config: KbBuildConfig | None = None) -> Dict[str, Any]:
    build_config = config or KbBuildConfig()
    started_at = time.perf_counter()
    paths = ensure_kb_dirs()

    raw_units, raw_stats = load_stage3_units()
    kept_units, filter_stats = filter_units(raw_units)
    index_texts = [build_index_text(unit) for unit in kept_units]
    matrix, model_info = build_embedding_matrix(index_texts)
    index = build_faiss_index(matrix)
    mapping = build_mapping(kept_units)
    annual_coverage = build_annual_coverage(
        kept_units,
        dataset=build_config.dataset,
        report_years=build_config.report_years,
        stock_codes=build_config.stock_codes,
    )
    kb_meta = build_kb_meta(kept_units, raw_stats, filter_stats, model_info, index, annual_coverage=annual_coverage)
    save_knowledge_base(paths, kept_units, mapping, index, kb_meta)

    validation = run_validation_queries(paths, DEFAULT_VALIDATION_QUERIES)
    write_json(paths["validation_path"], validation)

    build_report = build_report_payload(
        raw_stats=raw_stats,
        filter_stats=filter_stats,
        kb_meta=kb_meta,
        validation=validation,
        elapsed_seconds=time.perf_counter() - started_at,
    )
    write_json(paths["build_report_path"], build_report)

    return {
        "paths": {key: str(value) for key, value in paths.items()},
        "kb_meta": kb_meta,
        "build_report": build_report,
        "validation": validation,
    }


def print_stage4_result(result: Dict[str, Any]) -> None:
    meta = result["kb_meta"]
    report = result["build_report"]

    print("===== Stage 4 构建结果 =====")
    print("document_count:", meta["document_count"])
    print("raw_unit_count:", meta["raw_unit_count"])
    print("filtered_unit_count:", meta["filtered_unit_count"])
    print("paragraph_unit_count:", meta["paragraph_unit_count"])
    print("table_unit_count:", meta["table_unit_count"])
    print("embedding_model:", meta["embedding_model"])
    print("embedding_dimension:", meta["embedding_dimension"])
    print("vector_count:", meta["vector_count"])
    print("index_type:", meta["index_type"])
    print("filter_reason_distribution:", report["filter_reason_distribution"])
    print("knowledge_base_dir:", result["paths"]["kb_root"])
    print("build_report_path:", result["paths"]["build_report_path"])
    print("validation_path:", result["paths"]["validation_path"])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="任务 8 / Stage 4：金融知识库构建与引用机制升级")
    parser.add_argument("--mode", choices=["build"], default="build")
    parser.add_argument("--dataset", choices=["legacy", ANNUAL_20X3_DATASET], default="legacy")
    parser.add_argument("--report-years", default="")
    parser.add_argument("--stock-codes", default="")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config = build_build_config(
        dataset=args.dataset,
        report_years_text=args.report_years,
        stock_codes_text=args.stock_codes,
    )
    result = run_stage4_build(config)
    print_stage4_result(result)


if __name__ == "__main__":
    main()
