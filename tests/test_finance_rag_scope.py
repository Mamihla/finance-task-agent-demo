from __future__ import annotations

import sys
import types
import unittest
from unittest.mock import patch

sys.modules.setdefault("faiss", types.SimpleNamespace())
sys.modules.setdefault("sentence_transformers", types.SimpleNamespace(SentenceTransformer=object))

from finance.finance_rag import (
    DEEPSEEK_PROVIDER_NAME,
    FINANCE_RAG_STAGE,
    QUESTION_TYPE_ANNUAL_HIGHLIGHT,
    QUESTION_TYPE_FORECAST_HIGHLIGHT,
    assess_query_scope,
    call_finance_llm,
    classify_question_type,
    retrieve_finance_context,
)
from finance.knowledge_base_builder import build_citation, build_context
from llm_config import DEEPSEEK_MODEL_NAME


class FinanceRagScopeTests(unittest.TestCase):
    def test_annual_report_alias_matches_annual_highlight(self) -> None:
        self.assertEqual(
            classify_question_type("比亚迪 2025 年年度报告重点是什么"),
            QUESTION_TYPE_ANNUAL_HIGHLIGHT,
        )

    def test_mixed_theme_query_returns_structured_retry_scope(self) -> None:
        scope = assess_query_scope("比亚迪 当前知识库里的业绩预告和年报重点")

        self.assertFalse(scope["supported"])
        self.assertEqual(scope["refusal_reason"], "mixed_theme_query")
        self.assertIn("比亚迪", scope["normalized_query"])
        self.assertTrue(scope["retry_hint"])

    def test_plain_annual_query_defaults_to_annual_highlight(self) -> None:
        self.assertEqual(
            classify_question_type("比亚迪 2025 年年报"),
            QUESTION_TYPE_ANNUAL_HIGHLIGHT,
        )

    def test_plain_forecast_query_defaults_to_forecast_highlight(self) -> None:
        self.assertEqual(
            classify_question_type("比亚迪 2025 年第一季度业绩预告"),
            QUESTION_TYPE_FORECAST_HIGHLIGHT,
        )

    def test_retrieve_finance_context_supports_annual_report_alias(self) -> None:
        unit = {
            "unit_id": "annual-alias-u1",
            "announcement_id": "1225045351",
            "stock_code": "002594",
            "company_name": "比亚迪",
            "announcement_title": "2025年年度报告",
            "announcement_date": "2026-03-28",
            "announcement_type": "年报",
            "page_number": 10,
            "sequence": 1,
            "unit_type": "paragraph",
            "section_title": "主要业务",
            "content": "公司主要业务包括新能源汽车、动力电池和电子部件。",
        }

        with patch("finance.finance_rag.load_master_units", return_value=[unit]), patch(
            "finance.finance_rag.load_runtime_units",
            return_value=[],
        ):
            payload = retrieve_finance_context("比亚迪 2025 年年度报告重点是什么？")

        self.assertIsNone(payload["refusal_result"])
        self.assertEqual(payload["scope"]["question_type"], QUESTION_TYPE_ANNUAL_HIGHLIGHT)
        self.assertTrue(payload["search_result"]["retrieved_citations"])
        self.assertEqual(payload["search_result"]["diagnostics"]["target_company"], "比亚迪")
        self.assertEqual(payload["search_result"]["diagnostics"]["target_year"], "2025")
        self.assertTrue(payload["search_result"]["diagnostics"]["scope_first"])

    def test_retrieve_finance_context_uses_runtime_cache_after_local_miss(self) -> None:
        unit = {
            "unit_id": "online-u1",
            "announcement_id": "1225045351",
            "stock_code": "002594",
            "company_name": "比亚迪",
            "announcement_title": "2025年年度报告",
            "announcement_date": "2026-03-28",
            "announcement_type": "年报",
            "page_number": 10,
            "sequence": 1,
            "unit_type": "paragraph",
            "section_title": "主要业务",
            "content": "公司主要业务包括新能源汽车、动力电池和电子部件。",
        }

        def fake_metadata_first_retrieve(
            query,
            question_type,
            company,
            year,
            top_k,
            *,
            all_units=None,
            retrieval_mode="metadata_first",
        ):
            del query, question_type, company, year, top_k
            if all_units is None:
                return {"retrieved_units": [], "retrieved_citations": [], "context": "", "top1_distance": None}
            return {
                "retrieved_units": [unit],
                "retrieved_citations": [build_citation(unit)],
                "context": build_context([unit]),
                "top1_distance": 0.0,
                "retrieval_mode": retrieval_mode,
                "indices": [[]],
                "distances": [[]],
            }

        with patch("finance.finance_rag.metadata_first_retrieve", side_effect=fake_metadata_first_retrieve), patch(
            "finance.finance_rag.search_finance_kb",
            return_value={"retrieved_units": [], "retrieved_citations": [], "context": "", "distances": [[]], "indices": [[]]},
        ), patch(
            "finance.finance_rag.load_master_units",
            return_value=[],
        ), patch(
            "finance.finance_rag.load_runtime_units",
            return_value=[unit],
        ):
            payload = retrieve_finance_context("比亚迪 2025 年年报主要业务是什么？")

        self.assertIsNone(payload["refusal_result"])
        self.assertEqual(payload["search_result"]["retrieval_mode"], "metadata_first+runtime_cache")
        self.assertTrue(payload["search_result"]["retrieved_citations"])

    def test_retrieve_finance_context_filters_forecast_hits_before_runtime_cache(self) -> None:
        forecast_unit = {
            "unit_id": "forecast-u1",
            "announcement_id": "AN202601180000000001",
            "stock_code": "601012",
            "company_name": "隆基绿能",
            "announcement_title": "2025年年度业绩预告",
            "announcement_date": "2026-01-19",
            "announcement_type": "业绩预告",
            "page_number": 1,
            "sequence": 1,
            "unit_type": "paragraph",
            "section_title": "业绩变动的主要原因",
            "content": "公司预计 2025 年度净亏损。",
        }
        annual_unit = {
            "unit_id": "annual-u1",
            "announcement_id": "1225000001",
            "stock_code": "601012",
            "company_name": "隆基绿能",
            "announcement_title": "2025年年度报告",
            "announcement_date": "2026-03-31",
            "announcement_type": "年报",
            "page_number": 18,
            "sequence": 1,
            "unit_type": "paragraph",
            "section_title": "主要业务",
            "content": "公司重点推进 BC 技术产品和全球化业务布局。",
        }

        def fake_metadata_first_retrieve(
            query,
            question_type,
            company,
            year,
            top_k,
            *,
            all_units=None,
            retrieval_mode="metadata_first",
        ):
            del query, question_type, company, year, top_k
            if all_units is None:
                return {"retrieved_units": [], "retrieved_citations": [], "context": "", "top1_distance": None}
            return {
                "retrieved_units": [annual_unit],
                "retrieved_citations": [build_citation(annual_unit)],
                "context": build_context([annual_unit]),
                "top1_distance": 0.0,
                "retrieval_mode": retrieval_mode,
                "indices": [[]],
                "distances": [[]],
            }

        with patch(
            "finance.finance_rag.metadata_first_retrieve",
            side_effect=fake_metadata_first_retrieve,
        ), patch(
            "finance.finance_rag.search_finance_kb",
            return_value={
                "retrieved_units": [forecast_unit],
                "retrieved_citations": [build_citation(forecast_unit)],
                "context": build_context([forecast_unit]),
                "distances": [[0.3]],
                "indices": [[1]],
            },
        ), patch("finance.finance_rag.load_master_units", return_value=[]), patch(
            "finance.finance_rag.load_runtime_units",
            return_value=[annual_unit],
        ):
            payload = retrieve_finance_context("隆基绿能 2025 年年报重点是什么？")

        self.assertIsNone(payload["refusal_result"])
        self.assertEqual(payload["search_result"]["retrieval_mode"], "metadata_first+runtime_cache")
        self.assertEqual(payload["search_result"]["retrieved_units"][0]["announcement_type"], "年报")

    def test_call_finance_llm_returns_structured_failure_after_retries(self) -> None:
        class FakeCompletions:
            def create(self, **kwargs):
                del kwargs
                raise RuntimeError("read timeout from provider")

        class FakeChat:
            completions = FakeCompletions()

        class FakeClient:
            chat = FakeChat()

        with patch("finance.finance_rag.get_finance_llm_client", return_value=FakeClient()):
            result = call_finance_llm("test prompt")

        self.assertFalse(result["success"])
        self.assertEqual(result["error_kind"], "timeout")
        self.assertGreaterEqual(result["retry_count"], 1)
        self.assertEqual(result["error_text"], "read timeout from provider")
        self.assertEqual(result["provider"], DEEPSEEK_PROVIDER_NAME)
        self.assertEqual(result["stage"], FINANCE_RAG_STAGE)
        self.assertEqual(result["model"], DEEPSEEK_MODEL_NAME)
        self.assertGreater(result["timeout_seconds"], 0.0)
        self.assertGreater(result["latency_seconds"], 0.0)


if __name__ == "__main__":
    unittest.main()
