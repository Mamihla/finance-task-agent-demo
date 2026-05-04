from __future__ import annotations

import importlib
import sys
import types
import unittest
from importlib.machinery import ModuleSpec
from unittest.mock import patch

import numpy as np

_MISSING = object()


def build_fake_dependency_modules() -> dict[str, types.ModuleType]:
    fake_faiss = types.ModuleType("faiss")
    fake_faiss.__spec__ = ModuleSpec("faiss", loader=None)
    fake_faiss.IndexFlatL2 = object
    fake_faiss.IndexFlatIP = object

    fake_sentence_transformers = types.ModuleType("sentence_transformers")
    fake_sentence_transformers.__spec__ = ModuleSpec("sentence_transformers", loader=None)
    fake_sentence_transformers.SentenceTransformer = object
    fake_sentence_transformers.CrossEncoder = object

    fake_retriever = types.ModuleType("rag.retriever")
    fake_retriever.__spec__ = ModuleSpec("rag.retriever", loader=None)
    fake_retriever.DEFAULT_EMBEDDING_MODEL_NAME = "fake-embedding"
    fake_retriever.format_query_for_retrieval = lambda query, use_instruction=False: query
    fake_retriever.get_embeddings = lambda *args, **kwargs: []
    fake_retriever.is_embedding_model_loaded = lambda model_name: True
    fake_retriever.inspect_embedding_model = lambda model: {"model_name": "fake", "embedding_dimension": 2, "max_seq_length": 128}
    fake_retriever.load_embedding_model = lambda *args, **kwargs: object()

    return {
        "faiss": fake_faiss,
        "sentence_transformers": fake_sentence_transformers,
        "rag.retriever": fake_retriever,
    }


def import_with_fake_deps(module_names: list[str]) -> dict[str, types.ModuleType]:
    saved_modules = {name: sys.modules.get(name, _MISSING) for name in module_names}
    try:
        with patch.dict(sys.modules, build_fake_dependency_modules()):
            for name in module_names:
                sys.modules.pop(name, None)
            return {name: importlib.import_module(name) for name in module_names}
    finally:
        for name, original in saved_modules.items():
            if original is _MISSING:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original


finance_modules = import_with_fake_deps(
    [
        "finance.knowledge_base_builder",
        "finance.finance_rag",
        "finance.hybrid_retrieval",
        "finance.stage2_config",
    ]
)
knowledge_base_builder_module = finance_modules["finance.knowledge_base_builder"]
finance_rag_module = finance_modules["finance.finance_rag"]
hybrid_retrieval_module = finance_modules["finance.hybrid_retrieval"]
A_SHARE_20_ANNUAL_STOCK_POOL = finance_modules["finance.stage2_config"].A_SHARE_20_ANNUAL_STOCK_POOL


def finance_module_cache_patch():
    return patch.dict(
        sys.modules,
        {
            "finance.knowledge_base_builder": knowledge_base_builder_module,
            "finance.finance_rag": finance_rag_module,
            "finance.hybrid_retrieval": hybrid_retrieval_module,
        },
    )

DEFAULT_HYBRID_RERANK_RELEVANCE_THRESHOLD = finance_rag_module.DEFAULT_HYBRID_RERANK_RELEVANCE_THRESHOLD
NO_RELEVANT_CONTEXT_ANSWER = finance_rag_module.NO_RELEVANT_CONTEXT_ANSWER
QUESTION_TYPE_ANNUAL_HIGHLIGHT = finance_rag_module.QUESTION_TYPE_ANNUAL_HIGHLIGHT
build_citation = knowledge_base_builder_module.build_citation
build_context = knowledge_base_builder_module.build_context
detect_company_mentions = finance_rag_module.detect_company_mentions
announcement_matches_year = hybrid_retrieval_module.announcement_matches_year
dense_base_recall = hybrid_retrieval_module.dense_base_recall
filter_search_result_to_scope = finance_rag_module.filter_search_result_to_scope
retrieve_finance_context = finance_rag_module.retrieve_finance_context


def make_unit(
    unit_id: str,
    company_name: str,
    stock_code: str,
    report_year: str,
    content: str = "公司年度报告披露主要业务与核心竞争力，内容足够用于检索测试。",
) -> dict:
    return {
        "unit_id": unit_id,
        "announcement_id": "ann-{}".format(unit_id),
        "stock_code": stock_code,
        "company_name": company_name,
        "announcement_title": "{}年年度报告".format(report_year),
        "announcement_date": "{}-03-30".format(int(report_year) + 1),
        "announcement_type": "年报",
        "page_number": 10,
        "sequence": 1,
        "unit_type": "paragraph",
        "section_title": "主要业务",
        "content": content,
    }


class FinanceRagScopeRerankTests(unittest.TestCase):
    def test_detect_company_mentions_uses_a_share_20_pool(self) -> None:
        mentioned = detect_company_mentions("东方财富和金山办公2025年年报重点是什么？")

        self.assertIn("东方财富", mentioned)
        self.assertIn("金山办公", mentioned)
        self.assertGreaterEqual(len(A_SHARE_20_ANNUAL_STOCK_POOL), 20)

    def test_baseline_metadata_miss_uses_scoped_hybrid_rerank_not_global_search(self) -> None:
        unit = make_unit("u1", "东方财富", "300059", "2025")
        calls = []

        def fake_retrieve_for_query(**kwargs):
            calls.append(kwargs)
            return {
                "query": kwargs["query"],
                "retrieved_units": [dict(unit, _rerank_score=0.42)],
                "retrieved_citations": [build_citation(unit)],
                "context": build_context([unit]),
                "indices": [[]],
                "distances": [[]],
                "retrieval_mode": "hybrid_rrf_rerank",
                "diagnostics": {"top_rerank_score": 0.42},
            }

        with finance_module_cache_patch(), patch.object(finance_rag_module, "metadata_first_retrieve", return_value={"retrieved_units": [], "retrieved_citations": [], "context": "", "top1_distance": None}), patch.object(
            finance_rag_module,
            "load_master_units",
            return_value=[],
        ), patch.object(finance_rag_module, "load_runtime_units", return_value=[]), patch.object(
            finance_rag_module,
            "search_finance_kb",
            side_effect=AssertionError("global search_finance_kb must not be used"),
        ), patch.object(hybrid_retrieval_module, "retrieve_for_query", side_effect=fake_retrieve_for_query):
            payload = retrieve_finance_context("东方财富 2025 年年报重点是什么？", retrieval_strategy="baseline")

        self.assertIsNone(payload["refusal_result"])
        self.assertEqual(calls[0]["retrieval_strategy"], "hybrid_rerank")
        self.assertEqual(payload["search_result"]["retrieval_mode"], "hybrid_rrf_rerank")
        self.assertEqual(payload["search_result"]["diagnostics"]["top_rerank_score"], 0.42)

    def test_baseline_metadata_miss_accepts_real_hybrid_payload_without_distances_or_indices(self) -> None:
        unit = make_unit("u1", "东方财富", "300059", "2025")

        def fake_retrieve_for_query(**kwargs):
            del kwargs
            return {
                "query": "q",
                "retrieved_units": [dict(unit, _rerank_score=0.8)],
                "retrieved_citations": [build_citation(unit)],
                "context": build_context([unit]),
                "top1_distance": None,
                "retrieval_mode": "hybrid_rrf_rerank",
                "diagnostics": {"top_rerank_score": 0.8},
            }

        with finance_module_cache_patch(), patch.object(finance_rag_module, "metadata_first_retrieve", return_value={"retrieved_units": [], "retrieved_citations": [], "context": "", "top1_distance": None}), patch.object(
            finance_rag_module,
            "load_master_units",
            return_value=[unit],
        ), patch.object(finance_rag_module, "load_runtime_units", return_value=[]), patch.object(
            hybrid_retrieval_module,
            "retrieve_for_query",
            side_effect=fake_retrieve_for_query,
        ):
            payload = retrieve_finance_context("东方财富 2025 年年报重点是什么？", retrieval_strategy="baseline")

        self.assertIsNone(payload["refusal_result"])
        self.assertEqual(payload["search_result"]["retrieval_mode"], "hybrid_rrf_rerank")

    def test_low_positive_rerank_score_refuses_after_baseline_metadata_miss(self) -> None:
        unit = make_unit("u1", "东方财富", "300059", "2025")

        def fake_retrieve_for_query(**kwargs):
            del kwargs
            return {
                "query": "q",
                "retrieved_units": [dict(unit, _rerank_score=0.1)],
                "retrieved_citations": [build_citation(unit)],
                "context": build_context([unit]),
                "indices": [[]],
                "distances": [[]],
                "retrieval_mode": "hybrid_rrf_rerank",
                "diagnostics": {"top_rerank_score": 0.1},
            }

        with finance_module_cache_patch(), patch.object(finance_rag_module, "metadata_first_retrieve", return_value={"retrieved_units": [], "retrieved_citations": [], "context": "", "top1_distance": None}), patch.object(
            finance_rag_module,
            "load_master_units",
            return_value=[],
        ), patch.object(finance_rag_module, "load_runtime_units", return_value=[]), patch.object(
            hybrid_retrieval_module,
            "retrieve_for_query",
            side_effect=fake_retrieve_for_query,
        ):
            payload = retrieve_finance_context("东方财富 2025 年年报重点是什么？", retrieval_strategy="baseline")

        self.assertIsNone(payload["search_result"])
        self.assertEqual(payload["refusal_result"]["answer"], NO_RELEVANT_CONTEXT_ANSWER)
        self.assertEqual(payload["refusal_result"]["refusal_reason"], "no_relevant_context")

    def test_direct_hybrid_rerank_low_score_refuses(self) -> None:
        unit = make_unit("u1", "东方财富", "300059", "2025")

        def fake_retrieve_for_query(**kwargs):
            del kwargs
            return {
                "query": "q",
                "retrieved_units": [dict(unit, _rerank_score=0.1)],
                "retrieved_citations": [build_citation(unit)],
                "context": build_context([unit]),
                "indices": [[]],
                "distances": [[]],
                "retrieval_mode": "hybrid_rrf_rerank",
                "diagnostics": {"top_rerank_score": 0.1},
            }

        with finance_module_cache_patch(), patch.object(finance_rag_module, "load_master_units", return_value=[]), patch.object(
            finance_rag_module,
            "load_runtime_units",
            return_value=[],
        ), patch.object(hybrid_retrieval_module, "retrieve_for_query", side_effect=fake_retrieve_for_query):
            payload = retrieve_finance_context(
                "东方财富 2025 年年报重点是什么？",
                retrieval_strategy="hybrid_rerank",
            )

        self.assertIsNone(payload["search_result"])
        self.assertEqual(payload["refusal_result"]["answer"], NO_RELEVANT_CONTEXT_ANSWER)

    def test_direct_hybrid_rerank_low_score_uses_structured_units_when_available(self) -> None:
        unit = make_unit("u1", "东方财富", "300059", "2025")
        structured_unit = dict(
            unit,
            unit_id="structured::300059::2025::营业收入",
            unit_type="structured_metric",
            content="东方财富2025年营业收入：100亿元",
        )

        def fake_retrieve_for_query(**kwargs):
            del kwargs
            return {
                "query": "q",
                "retrieved_units": [dict(unit, _rerank_score=0.1)],
                "retrieved_citations": [build_citation(unit)],
                "context": build_context([unit]),
                "indices": [[]],
                "distances": [[]],
                "retrieval_mode": "hybrid_rrf_rerank",
                "diagnostics": {"top_rerank_score": 0.1},
            }

        with finance_module_cache_patch(), patch.object(finance_rag_module, "load_master_units", return_value=[unit]), patch.object(
            finance_rag_module,
            "load_runtime_units",
            return_value=[],
        ), patch.object(hybrid_retrieval_module, "retrieve_for_query", side_effect=fake_retrieve_for_query), patch.object(
            finance_rag_module,
            "build_annual_highlight_metric_units",
            return_value=[structured_unit],
        ):
            payload = retrieve_finance_context(
                "东方财富 2025 年年报重点是什么？",
                retrieval_strategy="hybrid_rerank",
            )

        self.assertIsNone(payload["refusal_result"])
        self.assertEqual(payload["search_result"]["retrieved_units"][0]["unit_id"], "structured::300059::2025::营业收入")

    def test_direct_hybrid_rerank_high_score_passes(self) -> None:
        unit = make_unit("u1", "东方财富", "300059", "2025")

        def fake_retrieve_for_query(**kwargs):
            del kwargs
            return {
                "query": "q",
                "retrieved_units": [dict(unit, _rerank_score=0.8)],
                "retrieved_citations": [build_citation(unit)],
                "context": build_context([unit]),
                "indices": [[]],
                "distances": [[]],
                "retrieval_mode": "hybrid_rrf_rerank",
                "diagnostics": {"top_rerank_score": 0.8},
            }

        with finance_module_cache_patch(), patch.object(finance_rag_module, "load_master_units", return_value=[unit]), patch.object(
            finance_rag_module,
            "load_runtime_units",
            return_value=[],
        ), patch.object(hybrid_retrieval_module, "retrieve_for_query", side_effect=fake_retrieve_for_query):
            payload = retrieve_finance_context(
                "东方财富 2025 年年报重点是什么？",
                retrieval_strategy="hybrid_rerank",
            )

        self.assertIsNone(payload["refusal_result"])
        self.assertEqual(payload["search_result"]["diagnostics"]["top_rerank_score"], 0.8)
        self.assertEqual(
            payload["search_result"]["diagnostics"]["rerank_score_threshold"],
            DEFAULT_HYBRID_RERANK_RELEVANCE_THRESHOLD,
        )

    def test_filter_search_result_to_scope_recomputes_top_rerank_score(self) -> None:
        wrong = make_unit("wrong", "比亚迪", "002594", "2025")
        right = make_unit("right", "东方财富", "300059", "2025")
        result = {
            "retrieved_units": [dict(wrong, _rerank_score=0.91), dict(right, _rerank_score=0.37)],
            "retrieved_citations": [build_citation(wrong), build_citation(right)],
            "context": build_context([wrong, right]),
            "indices": [[1, 2]],
            "distances": [[0.1, 0.2]],
            "diagnostics": {"top_rerank_score": 0.91},
        }

        filtered = filter_search_result_to_scope(
            result,
            question_type=QUESTION_TYPE_ANNUAL_HIGHLIGHT,
            company="东方财富",
            year="2025",
        )

        self.assertEqual([unit["unit_id"] for unit in filtered["retrieved_units"]], ["right"])
        self.assertEqual(filtered["diagnostics"]["top_rerank_score"], 0.37)
        self.assertEqual(filtered["diagnostics"]["scope_filtered_out_count"], 1)

    def test_annual_scope_uses_report_year_not_disclosure_year(self) -> None:
        prior_year = make_unit("prior", "东方财富", "300059", "2024")
        current_year = make_unit("current", "东方财富", "300059", "2025")
        result = {
            "retrieved_units": [dict(prior_year, _rerank_score=0.91), dict(current_year, _rerank_score=0.37)],
            "retrieved_citations": [build_citation(prior_year), build_citation(current_year)],
            "context": build_context([prior_year, current_year]),
            "indices": [[1, 2]],
            "distances": [[0.1, 0.2]],
            "diagnostics": {"top_rerank_score": 0.91},
        }

        filtered = filter_search_result_to_scope(
            result,
            question_type=QUESTION_TYPE_ANNUAL_HIGHLIGHT,
            company="东方财富",
            year="2025",
        )

        self.assertFalse(announcement_matches_year(prior_year, "2025"))
        self.assertEqual([unit["unit_id"] for unit in filtered["retrieved_units"]], ["current"])
        self.assertEqual(filtered["diagnostics"]["scope_filtered_out_count"], 1)

    def test_filter_search_result_to_scope_clears_top_rerank_score_when_retained_units_have_no_score(self) -> None:
        wrong = make_unit("wrong", "比亚迪", "002594", "2025")
        right = make_unit("right", "东方财富", "300059", "2025")
        result = {
            "retrieved_units": [dict(wrong, _rerank_score=0.91), right],
            "retrieved_citations": [build_citation(wrong), build_citation(right)],
            "context": build_context([wrong, right]),
            "indices": [[1, 2]],
            "distances": [[0.1, 0.2]],
            "diagnostics": {"top_rerank_score": 0.91},
        }

        filtered = filter_search_result_to_scope(
            result,
            question_type=QUESTION_TYPE_ANNUAL_HIGHLIGHT,
            company="东方财富",
            year="2025",
        )

        self.assertEqual([unit["unit_id"] for unit in filtered["retrieved_units"]], ["right"])
        self.assertIsNone(filtered["diagnostics"]["top_rerank_score"])

    def test_dense_base_recall_reconstructs_only_scoped_candidates(self) -> None:
        scoped = make_unit("scoped", "东方财富", "300059", "2025")
        other_company = make_unit("other", "比亚迪", "002594", "2025")

        class FakeIndex:
            ntotal = 2

            def __init__(self) -> None:
                self.reconstructed = []

            def reconstruct(self, idx: int) -> np.ndarray:
                self.reconstructed.append(idx)
                vectors = {
                    0: np.array([1.0, 0.0], dtype=np.float32),
                    1: np.array([0.0, 1.0], dtype=np.float32),
                }
                return vectors[idx]

        class FakeModel:
            def encode(self, query, convert_to_numpy=True):
                del query, convert_to_numpy
                return np.array([1.0, 0.0], dtype=np.float32)

        fake_index = FakeIndex()
        with patch.object(
            hybrid_retrieval_module,
            "load_finance_kb",
            return_value={"units": [scoped, other_company], "index": fake_index, "meta": {"embedding_model": "fake"}},
        ), patch.object(hybrid_retrieval_module, "ensure_kb_dirs", return_value={}), patch.object(
            hybrid_retrieval_module,
            "load_embedding_model",
            return_value=FakeModel(),
        ):
            docs = dense_base_recall(
                query="东方财富 2025 年年报重点",
                question_type=QUESTION_TYPE_ANNUAL_HIGHLIGHT,
                company_name="东方财富",
                year="2025",
                top_n=5,
            )

        self.assertEqual([unit["unit_id"] for unit in docs], ["scoped"])
        self.assertEqual(fake_index.reconstructed, [0])


if __name__ == "__main__":
    unittest.main()
