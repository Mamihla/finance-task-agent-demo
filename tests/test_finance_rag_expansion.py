from __future__ import annotations

import unittest

from finance.finance_rag import (
    QUESTION_TYPE_SUMMARY,
    apply_context_expansion,
    build_finance_prompt,
)
from finance.knowledge_base_builder import build_citation, build_context


def make_unit(unit_id: str, page_number: int, sequence: int, content: str) -> dict:
    return {
        "unit_id": unit_id,
        "announcement_id": "notice-1",
        "stock_code": "002594",
        "company_name": "比亚迪",
        "announcement_title": "比亚迪:2025年第一季度业绩预告",
        "announcement_date": "2025-04-08",
        "announcement_type": "业绩预告",
        "page_number": page_number,
        "sequence": sequence,
        "unit_type": "paragraph",
        "section_title": "经营情况",
        "content": content,
    }


class FinanceRagExpansionTests(unittest.TestCase):
    def test_context_expansion_keeps_anchor_and_adds_neighbors(self) -> None:
        units = [
            make_unit("u1", 1, 1, "前文：公司销量继续增长，海外市场渗透率提升。"),
            make_unit("u2", 1, 2, "命中：新能源汽车销量创新高，盈利能力显著增强。"),
            make_unit("u3", 1, 3, "后文：规模效应和垂直整合带动盈利持续改善。"),
        ]
        search_result = {
            "retrieved_units": [units[1]],
            "retrieved_citations": [build_citation(units[1])],
            "context": build_context([units[1]]),
            "top1_distance": 0.0,
        }

        expanded = apply_context_expansion(search_result, target_chars=45, all_units=units)

        self.assertEqual([unit["unit_id"] for unit in expanded["anchor_units"]], ["u2"])
        self.assertEqual([unit["unit_id"] for unit in expanded["retrieved_units"]], ["u2"])
        self.assertGreaterEqual(len(expanded["expanded_context_units"]), 2)
        self.assertIn("前文", expanded["retrieved_citations"][0]["expanded_preview"])
        self.assertIn("后文", expanded["retrieved_citations"][0]["expanded_preview"])
        self.assertEqual(expanded["retrieved_citations"][0]["expanded_unit_ids"], ["u1", "u2", "u3"])

    def test_context_expansion_dedupes_prompt_units_across_adjacent_anchors(self) -> None:
        units = [
            make_unit("u1", 1, 1, "前文：公司销量继续增长，海外市场渗透率提升。"),
            make_unit("u2", 1, 2, "命中一：新能源汽车销量创新高，盈利能力显著增强。"),
            make_unit("u3", 1, 3, "命中二：经营活动现金流改善，海外业务继续扩张。"),
            make_unit("u4", 1, 4, "后文：规模效应和垂直整合带动盈利持续改善。"),
        ]
        search_result = {
            "retrieved_units": [units[1], units[2]],
            "retrieved_citations": [build_citation(units[1]), build_citation(units[2])],
            "context": build_context([units[1], units[2]]),
            "top1_distance": 0.0,
        }

        expanded = apply_context_expansion(search_result, target_chars=60, all_units=units)
        expanded_context_ids = [unit["unit_id"] for unit in expanded["expanded_context_units"]]

        self.assertEqual(expanded_context_ids, ["u1", "u2", "u3", "u4"])
        self.assertEqual(len(expanded_context_ids), len(set(expanded_context_ids)))

    def test_build_finance_prompt_uses_expanded_prompt_preview(self) -> None:
        units = [
            make_unit("u1", 1, 1, "前文：公司销量继续增长，海外市场渗透率提升。"),
            make_unit("u2", 1, 2, "命中：新能源汽车销量创新高，盈利能力显著增强。"),
            make_unit("u3", 1, 3, "后文：规模效应和垂直整合带动盈利持续改善。"),
        ]
        search_result = {
            "retrieved_units": [units[1]],
            "retrieved_citations": [build_citation(units[1])],
            "context": build_context([units[1]]),
            "top1_distance": 0.0,
        }

        expanded = apply_context_expansion(search_result, target_chars=45, all_units=units)
        prompt = build_finance_prompt(
            query="比亚迪业绩预告重点是什么？",
            question_type=QUESTION_TYPE_SUMMARY,
            citations=expanded["retrieved_citations"],
            units=expanded["retrieved_units"],
        )

        self.assertIn("前文：公司销量继续增长", prompt)
        self.assertIn("后文：规模效应和垂直整合带动盈利持续改善", prompt)


if __name__ == "__main__":
    unittest.main()
