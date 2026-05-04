"""任务 8 / Stage 10：Hybrid Recall 与 Cross-encoder Reranker。"""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import faiss
import numpy as np
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder

from finance.finance_rag import (
    QUESTION_TYPE_FORECAST_REASON,
    QUESTION_TYPE_METRIC,
    QUESTION_TYPE_RELATED_PARTY,
    QUESTION_TYPE_SUMMARY,
    announcement_matches_query_year,
    extract_year,
    is_informative_unit,
    metadata_first_retrieve,
    normalize_text,
    select_announcement_type,
)
from finance.knowledge_base_builder import (
    KB_ROOT,
    MASTER_UNITS_NAME,
    build_citation,
    build_context,
    ensure_kb_dirs,
    load_finance_kb,
)
from rag.retriever import DEFAULT_EMBEDDING_MODEL_NAME, load_embedding_model


PROJECT_ROOT = Path(__file__).resolve().parent.parent
NORMALIZED_ROOT = PROJECT_ROOT / "data" / "finance_reports" / "normalized"
PARSED_TABLES_ROOT = PROJECT_ROOT / "data" / "finance_reports" / "parsed_tables"
GLOSSARY_NAME = "glossary_terms.jsonl"
METRICS_NORMALIZED_NAME = "metrics_normalized.jsonl"
EVENTS_NORMALIZED_NAME = "events_normalized.jsonl"
RRF_K = 60
DEFAULT_DENSE_BASE_TOP_N = 50
DEFAULT_DENSE_ENHANCED_TOP_N = 20
DEFAULT_RERANK_CANDIDATES = 20
DEFAULT_RERANK_MODEL_NAME = "BAAI/bge-reranker-v2-m3"
DEFAULT_HYBRID_RERANK_RELEVANCE_THRESHOLD = 0.2


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def tokenize_for_bm25(text: str) -> List[str]:
    compact = re.sub(r"\s+", " ", text.strip())
    if not compact:
        return []

    tokens: List[str] = []
    ascii_tokens = re.findall(r"[A-Za-z0-9_.%-]+", compact.lower())
    tokens.extend(ascii_tokens)

    chinese_only = "".join(ch for ch in compact if "\u4e00" <= ch <= "\u9fff")
    for size in (2, 3):
        if len(chinese_only) >= size:
            for idx in range(len(chinese_only) - size + 1):
                tokens.append(chinese_only[idx : idx + size])

    if len(chinese_only) <= 3 and chinese_only:
        tokens.append(chinese_only)
    return tokens or [compact.lower()]


def cosine_normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


@lru_cache(maxsize=1)
def load_base_units() -> List[Dict[str, Any]]:
    units_path = KB_ROOT / MASTER_UNITS_NAME
    return read_jsonl(units_path)


def build_glossary_doc(item: Dict[str, Any]) -> Dict[str, Any]:
    content = "术语：{term}\n释义：{definition}".format(
        term=item["term"],
        definition=item["definition"],
    )
    return {
        "unit_id": "{}::glossary::{}".format(item["announcement_id"], normalize_text(item["term"])),
        "announcement_id": item["announcement_id"],
        "stock_code": item["stock_code"],
        "company_name": item["company_name"],
        "announcement_title": item["announcement_title"],
        "announcement_date": item["announcement_date"],
        "announcement_type": "年报",
        "page_number": item["evidence_page"],
        "unit_type": "glossary_term",
        "section_title": "释义表",
        "content": content,
        "content_preview": content[:180],
        "source_layer": "stage9_glossary",
        "retrieval_text": "\n".join(
            [
                "公司：{}".format(item["company_name"]),
                "公告标题：{}".format(item["announcement_title"]),
                "公告类型：年报",
                "章节：释义表",
                "术语：{}".format(item["term"]),
                "释义：{}".format(item["definition"]),
            ]
        ),
    }


def build_metric_doc(item: Dict[str, Any]) -> Dict[str, Any]:
    content = "{company_name}{period_year}年{metric_name}：{metric_value}".format(
        company_name=item["company_name"],
        period_year=item["period_year"],
        metric_name=item["standard_metric_name"],
        metric_value=item["metric_value_raw"],
    )
    return {
        "unit_id": item["normalized_metric_id"],
        "announcement_id": item["announcement_id"],
        "stock_code": item["stock_code"],
        "company_name": item["company_name"],
        "announcement_title": item["announcement_title"],
        "announcement_date": item["announcement_date"],
        "announcement_type": "年报",
        "page_number": item["evidence_page"],
        "unit_type": "normalized_metric",
        "section_title": "标准化指标",
        "content": content,
        "content_preview": content[:180],
        "source_layer": "stage9_metric_normalized",
        "standard_metric_name": item["standard_metric_name"],
        "period_year": item["period_year"],
        "retrieval_text": "\n".join(
            [
                "公司：{}".format(item["company_name"]),
                "公告标题：{}".format(item["announcement_title"]),
                "公告类型：年报",
                "标准指标：{}".format(item["standard_metric_name"]),
                "期间：{}年".format(item["period_year"]),
                "数值：{}".format(item["metric_value_raw"]),
                "证据：{}".format(item["evidence_text"]),
            ]
        ),
    }


def build_event_doc(item: Dict[str, Any]) -> Dict[str, Any]:
    content = item["event_summary"]
    if item.get("counterparty_name"):
        content += "\n交易对方：{}".format(item["counterparty_name"])
    if item.get("amount_text"):
        content += "\n金额：{}".format(item["amount_text"])
    return {
        "unit_id": item["normalized_event_id"],
        "announcement_id": item["announcement_id"],
        "stock_code": item["stock_code"],
        "company_name": item["company_name"],
        "announcement_title": item["announcement_title"],
        "announcement_date": item["announcement_date"],
        "announcement_type": "关联交易公告",
        "page_number": item["evidence_page"],
        "unit_type": "normalized_event",
        "section_title": "标准化事件",
        "content": content,
        "content_preview": content[:180],
        "source_layer": "stage9_event_normalized",
        "standard_event_type": item["standard_event_type"],
        "retrieval_text": "\n".join(
            [
                "公司：{}".format(item["company_name"]),
                "公告标题：{}".format(item["announcement_title"]),
                "公告类型：关联交易公告",
                "标准事件：{}".format(item["standard_event_type"]),
                "摘要：{}".format(item["event_summary"]),
                "交易对方：{}".format(item.get("counterparty_name") or "未知"),
                "金额：{}".format(item.get("amount_text") or "未知"),
            ]
        ),
    }


@lru_cache(maxsize=1)
def load_enhanced_docs() -> List[Dict[str, Any]]:
    glossary_docs: List[Dict[str, Any]] = []
    for glossary_path in sorted(PARSED_TABLES_ROOT.glob("*/*/{}".format(GLOSSARY_NAME))):
        glossary_docs.extend(build_glossary_doc(item) for item in read_jsonl(glossary_path))

    metric_docs = [
        build_metric_doc(item)
        for item in read_jsonl(NORMALIZED_ROOT / METRICS_NORMALIZED_NAME)
    ]
    event_docs = [
        build_event_doc(item)
        for item in read_jsonl(NORMALIZED_ROOT / EVENTS_NORMALIZED_NAME)
    ]
    return glossary_docs + metric_docs + event_docs


def announcement_matches_year(
    doc: Dict[str, Any],
    year: str | None,
    *,
    target_announcement_type: str | None = None,
) -> bool:
    return announcement_matches_query_year(
        doc,
        year,
        target_announcement_type=target_announcement_type,
    )


def scope_document(
    doc: Dict[str, Any],
    question_type: str,
    company_name: str,
    year: str | None,
) -> bool:
    if doc.get("company_name") != company_name:
        return False

    target_announcement_type = select_announcement_type(question_type)
    if target_announcement_type and doc.get("announcement_type") != target_announcement_type:
        if not (
            question_type == QUESTION_TYPE_METRIC and doc.get("unit_type") == "normalized_metric"
        ):
            return False

    if not announcement_matches_year(
        doc,
        year,
        target_announcement_type=target_announcement_type,
    ):
        return False

    if doc.get("unit_type") in {"normalized_metric", "normalized_event", "glossary_term"}:
        return True

    return is_informative_unit(doc)


def build_scope_docs(question_type: str, company_name: str, year: str | None) -> List[Dict[str, Any]]:
    docs: List[Dict[str, Any]] = []
    for item in load_base_units():
        if scope_document(item, question_type, company_name, year):
            docs.append(item)
    for item in load_enhanced_docs():
        if scope_document(item, question_type, company_name, year):
            docs.append(item)
    return docs


def build_enhanced_dense_index() -> Tuple[List[Dict[str, Any]], faiss.IndexFlatIP]:
    docs = load_enhanced_docs()
    if not docs:
        return [], faiss.IndexFlatIP(1)

    model = load_embedding_model(DEFAULT_EMBEDDING_MODEL_NAME)
    texts = [item["retrieval_text"] for item in docs]
    matrix = np.asarray(model.encode(texts, convert_to_numpy=True), dtype=np.float32)
    matrix = cosine_normalize(matrix)
    index = faiss.IndexFlatIP(matrix.shape[1])
    index.add(matrix)
    return docs, index


@lru_cache(maxsize=1)
def get_enhanced_dense_index() -> Tuple[List[Dict[str, Any]], faiss.IndexFlatIP]:
    return build_enhanced_dense_index()


def dense_base_recall(
    query: str,
    question_type: str,
    company_name: str,
    year: str | None,
    top_n: int,
) -> List[Dict[str, Any]]:
    paths = ensure_kb_dirs()
    loaded = load_finance_kb(paths)
    scoped_positions = [
        (idx, doc)
        for idx, doc in enumerate(loaded["units"])
        if scope_document(doc, question_type, company_name, year)
    ]
    if not scoped_positions:
        return []

    model = load_embedding_model(loaded["meta"]["embedding_model"])
    query_vector = np.asarray(model.encode(query, convert_to_numpy=True), dtype=np.float32).reshape(1, -1)
    scoped_vectors = np.asarray(
        [loaded["index"].reconstruct(int(position)) for position, _doc in scoped_positions],
        dtype=np.float32,
    )
    distances = np.sum((scoped_vectors - query_vector) ** 2, axis=1)
    ranked_positions = np.argsort(distances)

    matches: List[Dict[str, Any]] = []
    for scoped_idx in ranked_positions[:top_n]:
        doc = scoped_positions[int(scoped_idx)][1]
        candidate = dict(doc)
        candidate["_channel_score"] = float(distances[int(scoped_idx)])
        matches.append(candidate)
        if len(matches) >= top_n:
            break
    return matches


def dense_enhanced_recall(
    query: str,
    question_type: str,
    company_name: str,
    year: str | None,
    top_n: int,
) -> List[Dict[str, Any]]:
    docs, index = get_enhanced_dense_index()
    if not docs:
        return []

    model = load_embedding_model(DEFAULT_EMBEDDING_MODEL_NAME)
    query_vector = np.asarray(model.encode(query, convert_to_numpy=True), dtype=np.float32).reshape(1, -1)
    query_vector = cosine_normalize(query_vector)
    search_top_n = min(max(top_n * 4, 20), len(docs))
    scores, indices = index.search(query_vector, search_top_n)

    matches: List[Dict[str, Any]] = []
    for score, idx in zip(scores[0], indices[0]):
        if idx < 0:
            continue
        doc = docs[int(idx)]
        if scope_document(doc, question_type, company_name, year):
            candidate = dict(doc)
            candidate["_channel_score"] = float(score)
            matches.append(candidate)
        if len(matches) >= top_n:
            break
    return matches


def lexical_recall(
    query: str,
    question_type: str,
    company_name: str,
    year: str | None,
    top_n: int,
) -> List[Dict[str, Any]]:
    scoped_docs = build_scope_docs(question_type, company_name, year)
    if not scoped_docs:
        return []

    tokenized_corpus = [
        tokenize_for_bm25(item.get("retrieval_text") or item.get("content", ""))
        for item in scoped_docs
    ]
    bm25 = BM25Okapi(tokenized_corpus)
    scores = bm25.get_scores(tokenize_for_bm25(query))
    ranked_indices = np.argsort(scores)[::-1]

    matches: List[Dict[str, Any]] = []
    for idx in ranked_indices[:top_n]:
        candidate = dict(scoped_docs[int(idx)])
        candidate["_channel_score"] = float(scores[int(idx)])
        matches.append(candidate)
    return matches


def rrf_fuse(channel_docs: Dict[str, Sequence[Dict[str, Any]]], top_k: int) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    aggregate: Dict[str, Dict[str, Any]] = {}

    for channel_name, docs in channel_docs.items():
        for rank, doc in enumerate(docs, start=1):
            doc_id = doc["unit_id"]
            if doc_id not in aggregate:
                aggregate[doc_id] = {
                    "doc": dict(doc),
                    "rrf_score": 0.0,
                    "channels": [],
                    "best_rank": rank,
                }
            aggregate[doc_id]["rrf_score"] += 1.0 / (RRF_K + rank)
            aggregate[doc_id]["channels"].append(channel_name)
            aggregate[doc_id]["best_rank"] = min(aggregate[doc_id]["best_rank"], rank)

    fused = sorted(
        aggregate.values(),
        key=lambda item: (-item["rrf_score"], item["best_rank"], item["doc"]["page_number"]),
    )
    selected: List[Dict[str, Any]] = []
    for item in fused[:top_k]:
        doc = dict(item["doc"])
        doc["_rrf_score"] = round(item["rrf_score"], 6)
        doc["_channels"] = item["channels"]
        selected.append(doc)

    diagnostics = {
        "channel_sizes": {name: len(items) for name, items in channel_docs.items()},
        "fused_candidate_count": len(fused),
    }
    return selected, diagnostics


@lru_cache(maxsize=1)
def load_reranker(model_name: str = DEFAULT_RERANK_MODEL_NAME) -> CrossEncoder:
    return CrossEncoder(model_name)


def build_reranker_text(doc: Dict[str, Any]) -> str:
    return "\n".join(
        [
            "公司：{}".format(doc["company_name"]),
            "公告标题：{}".format(doc["announcement_title"]),
            "公告类型：{}".format(doc["announcement_type"]),
            "页码：第 {} 页".format(doc["page_number"]),
            "章节：{}".format(doc.get("section_title") or "无"),
            "单元类型：{}".format(doc["unit_type"]),
            "正文：{}".format(doc["content"]),
        ]
    )


def rerank_candidates(query: str, candidates: List[Dict[str, Any]], top_k: int) -> List[Dict[str, Any]]:
    if not candidates:
        return []

    reranker = load_reranker()
    pairs = [[query, build_reranker_text(item)] for item in candidates]
    scores = reranker.predict(pairs, show_progress_bar=False)
    ranked_indices = np.argsort(scores)[::-1]

    reranked: List[Dict[str, Any]] = []
    for idx in ranked_indices[:top_k]:
        candidate = dict(candidates[int(idx)])
        candidate["_rerank_score"] = float(scores[int(idx)])
        reranked.append(candidate)
    return reranked


def build_result_payload(
    query: str,
    docs: List[Dict[str, Any]],
    retrieval_mode: str,
    diagnostics: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    citations = [build_citation(item) for item in docs]
    return {
        "query": query,
        "retrieved_units": docs,
        "retrieved_citations": citations,
        "context": build_context(docs),
        "top1_distance": None,
        "indices": [[]],
        "distances": [[]],
        "retrieval_mode": retrieval_mode,
        "diagnostics": diagnostics or {},
    }


def hybrid_retrieve(
    query: str,
    question_type: str,
    company_name: str,
    year: str | None = None,
    top_k: int = 5,
    use_rerank: bool = False,
    rerank_top_n: int = DEFAULT_RERANK_CANDIDATES,
) -> Dict[str, Any]:
    metadata_docs = metadata_first_retrieve(
        query=query,
        question_type=question_type,
        company=company_name,
        year=year,
        top_k=max(top_k, 10),
    )["retrieved_units"]
    dense_base_docs = dense_base_recall(
        query=query,
        question_type=question_type,
        company_name=company_name,
        year=year,
        top_n=DEFAULT_DENSE_BASE_TOP_N,
    )
    dense_enhanced_docs = dense_enhanced_recall(
        query=query,
        question_type=question_type,
        company_name=company_name,
        year=year,
        top_n=DEFAULT_DENSE_ENHANCED_TOP_N,
    )
    lexical_docs = lexical_recall(
        query=query,
        question_type=question_type,
        company_name=company_name,
        year=year,
        top_n=max(top_k * 4, 20),
    )

    fused_docs, diagnostics = rrf_fuse(
        {
            "metadata_first": metadata_docs,
            "dense_base": dense_base_docs,
            "dense_enhanced": dense_enhanced_docs,
            "lexical_bm25": lexical_docs,
        },
        top_k=max(rerank_top_n, top_k),
    )

    selected_docs = fused_docs
    retrieval_mode = "hybrid_rrf"
    if use_rerank:
        selected_docs = rerank_candidates(query, fused_docs[:rerank_top_n], top_k=top_k)
        retrieval_mode = "hybrid_rrf_rerank"
    else:
        selected_docs = fused_docs[:top_k]

    diagnostics.update(
        {
            "question_type": question_type,
            "company_name": company_name,
            "year": year,
            "scoped_base_candidate_count": len(build_scope_docs(question_type, company_name, year)),
            "rerank_enabled": use_rerank,
            "rerank_top_n": rerank_top_n if use_rerank else 0,
            "rerank_score_threshold": DEFAULT_HYBRID_RERANK_RELEVANCE_THRESHOLD if use_rerank else None,
            "top_rerank_score": max(
                [float(item["_rerank_score"]) for item in selected_docs if item.get("_rerank_score") is not None],
                default=None,
            ),
        }
    )
    return build_result_payload(query, selected_docs, retrieval_mode, diagnostics)


def retrieve_for_query(
    query: str,
    company_name: str,
    question_type: str,
    retrieval_strategy: str,
    top_k: int,
) -> Dict[str, Any]:
    year = extract_year(query)
    if retrieval_strategy == "hybrid":
        return hybrid_retrieve(
            query=query,
            question_type=question_type,
            company_name=company_name,
            year=year,
            top_k=top_k,
            use_rerank=False,
        )
    if retrieval_strategy == "hybrid_rerank":
        return hybrid_retrieve(
            query=query,
            question_type=question_type,
            company_name=company_name,
            year=year,
            top_k=top_k,
            use_rerank=True,
        )
    raise ValueError("不支持的 retrieval_strategy: {}".format(retrieval_strategy))
