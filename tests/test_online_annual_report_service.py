from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from finance.online_annual_report_service import (
    OnlineAnnualReportConfig,
    classify_annual_report_title,
    ensure_online_annual_report_for_query,
    load_online_glossary_records,
    load_online_normalized_metric_records,
    load_online_table_rows,
    load_runtime_units,
    select_best_annual_report,
)


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(path: Path, items: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file_obj:
        for item in items:
            file_obj.write(json.dumps(item, ensure_ascii=False) + "\n")


def build_cache_fixture(cache_root: Path) -> OnlineAnnualReportConfig:
    local_dir = cache_root / "002594" / "2026-03-28_2025年年度报告_1225045351"
    metadata_path = local_dir / "metadata.json"
    pages_path = local_dir / "pages.jsonl"
    units_path = local_dir / "units.jsonl"
    source_pdf_path = local_dir / "source.pdf"
    metrics_path = local_dir / "metrics.jsonl"
    metrics_normalized_path = local_dir / "metrics_normalized.jsonl"
    glossary_terms_path = local_dir / "glossary_terms.jsonl"
    table_rows_path = local_dir / "table_rows.jsonl"

    record = {
        "stock_code": "002594",
        "company_name": "比亚迪",
        "report_year": "2025",
        "announcement_id": "1225045351",
        "announcement_title": "2025年年度报告",
        "announcement_date": "2026-03-28",
        "selected_pages": [4, 10],
        "local_dir": str(local_dir),
        "metadata_path": str(metadata_path),
        "pages_path": str(pages_path),
        "units_path": str(units_path),
        "source_pdf_path": str(source_pdf_path),
        "metrics_path": str(metrics_path),
        "metrics_normalized_path": str(metrics_normalized_path),
        "glossary_terms_path": str(glossary_terms_path),
        "table_rows_path": str(table_rows_path),
    }
    write_jsonl(cache_root / "annual_reports_index.jsonl", [record])

    write_json(
        metadata_path,
        {
            "stock_code": "002594",
            "company_name": "比亚迪",
            "report_year": "2025",
            "announcement_id": "1225045351",
            "announcement_title": "2025年年度报告",
            "announcement_date": "2026-03-28",
            "page_count": 12,
            "selected_pages": [4, 10],
        },
    )
    write_jsonl(
        pages_path,
        [
            {"page_number": 4, "text_length": 60},
            {"page_number": 10, "text_length": 120},
        ],
    )
    write_jsonl(
        units_path,
        [
            {
                "unit_id": "1225045351_p4_table_1",
                "announcement_id": "1225045351",
                "stock_code": "002594",
                "company_name": "比亚迪",
                "announcement_title": "2025年年度报告",
                "announcement_date": "2026-03-28",
                "announcement_type": "年报",
                "page_number": 4,
                "section_title": "释义",
                "unit_type": "table",
                "sequence": 1,
                "content": "释义项 | 指 | 释义内容\n本公司 | 指 | 比亚迪股份有限公司",
            },
            {
                "unit_id": "1225045351_p4_paragraph_1",
                "announcement_id": "1225045351",
                "stock_code": "002594",
                "company_name": "比亚迪",
                "announcement_title": "2025年年度报告",
                "announcement_date": "2026-03-28",
                "announcement_type": "年报",
                "page_number": 4,
                "section_title": "释义",
                "unit_type": "paragraph",
                "sequence": 2,
                "content": "报告期\n指\n2025年1月1日至2025年12月31日",
            },
            {
                "unit_id": "1225045351_p10_paragraph_1",
                "announcement_id": "1225045351",
                "stock_code": "002594",
                "company_name": "比亚迪",
                "announcement_title": "2025年年度报告",
                "announcement_date": "2026-03-28",
                "announcement_type": "年报",
                "page_number": 10,
                "section_title": "主要会计数据和财务指标",
                "unit_type": "paragraph",
                "sequence": 1,
                "content": "营业收入（元）\n803,964,958,000.00",
            },
        ],
    )
    source_pdf_path.parent.mkdir(parents=True, exist_ok=True)
    source_pdf_path.write_bytes(b"%PDF-1.4\n%%EOF\n")
    metrics_path.write_text("", encoding="utf-8")
    metrics_normalized_path.write_text("", encoding="utf-8")
    glossary_terms_path.write_text("", encoding="utf-8")
    table_rows_path.write_text("", encoding="utf-8")

    return OnlineAnnualReportConfig(cache_root=cache_root)


def build_listing_record(
    title: str,
    *,
    stock_code: str = "600438",
    company_name: str = "通威股份",
    announcement_id: str = "1225000001",
    announcement_date: str = "2024-04-29",
) -> dict:
    return {
        "stock_code": stock_code,
        "company_name": company_name,
        "announcement_id": announcement_id,
        "announcement_title": title,
        "announcement_date": announcement_date,
        "report_year": "2023",
        "org_id": "gssz0000001",
        "adjunct_url": "/finalpage/2024-04-29/test.pdf",
        "pdf_url": "https://static.cninfo.com.cn/finalpage/2024-04-29/test.pdf",
        "detail_url": "https://www.cninfo.com.cn/new/disclosure/detail?stockCode=600438&announcementId={}".format(
            announcement_id
        ),
    }


class OnlineAnnualReportServiceTests(unittest.TestCase):
    def test_title_classifier_accepts_company_prefixed_official_report(self) -> None:
        classified = classify_annual_report_title("通威股份有限公司2023年年度报告", "2023")

        self.assertEqual(classified["accepted"], "true")
        self.assertEqual(classified["variant"], "standard_cn")

    def test_select_best_annual_report_prefers_updated_after_over_updated_before(self) -> None:
        selected, diagnostics = select_best_annual_report(
            [
                build_listing_record("2023年年度报告（更新前）", announcement_id="1225000001", announcement_date="2024-04-28"),
                build_listing_record("2023年年度报告（更新后）", announcement_id="1225000002", announcement_date="2024-04-29"),
                build_listing_record("2023年年度报告摘要", announcement_id="1225000003", announcement_date="2024-04-29"),
            ],
            "2023",
        )

        self.assertIsNotNone(selected)
        self.assertEqual(selected["announcement_title"], "2023年年度报告（更新后）")
        self.assertEqual(diagnostics["selected_variant"], "revised_cn")
        self.assertEqual(diagnostics["excluded_reason_counts"]["outdated_version"], 1)
        self.assertEqual(diagnostics["excluded_reason_counts"]["summary"], 1)

    def test_select_best_annual_report_excludes_derived_notice_and_falls_back_to_english(self) -> None:
        selected, diagnostics = select_best_annual_report(
            [
                build_listing_record(
                    "关于2023年年度报告（英文简版）的自愿性披露公告",
                    announcement_id="1225000001",
                    announcement_date="2024-04-28",
                ),
                build_listing_record("2023年年度报告（英文版）", announcement_id="1225000002", announcement_date="2024-04-29"),
            ],
            "2023",
        )

        self.assertIsNotNone(selected)
        self.assertEqual(selected["announcement_title"], "2023年年度报告（英文版）")
        self.assertEqual(diagnostics["selected_variant"], "english")
        self.assertEqual(diagnostics["excluded_reason_counts"]["derived_notice"], 1)

    def test_cached_report_is_reused_and_derived_artifacts_are_rebuilt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = build_cache_fixture(Path(temp_dir) / "online_annual_cache")

            result = ensure_online_annual_report_for_query("比亚迪 2025 年年报重点是什么？", config=config)

            self.assertTrue(result["success"])
            self.assertTrue(result["cache_hit"])

            normalized_metrics = load_online_normalized_metric_records(config=config)
            glossary_records = load_online_glossary_records(config=config)
            table_rows = load_online_table_rows(config=config)
            runtime_units = load_runtime_units(company_name="比亚迪", report_year="2025", config=config)

            self.assertTrue(runtime_units)
            self.assertTrue(table_rows)
            self.assertTrue(glossary_records)
            self.assertTrue(normalized_metrics)
            self.assertEqual(normalized_metrics[0]["standard_metric_name"], "营业收入")
            self.assertEqual(glossary_records[0]["company_name"], "比亚迪")

    def test_out_of_scope_query_is_rejected_before_cache_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = build_cache_fixture(Path(temp_dir) / "online_annual_cache")

            result = ensure_online_annual_report_for_query("比亚迪 2025 年第一季度业绩预告重点是什么？", config=config)

            self.assertFalse(result["success"])
            self.assertEqual(result["reason"], "query_not_eligible")

    def test_ensure_online_annual_report_succeeds_for_company_prefixed_listing_title(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_root = Path(temp_dir) / "online_annual_cache"
            config = OnlineAnnualReportConfig(cache_root=cache_root)
            listing_record = build_listing_record("通威股份有限公司2023年年度报告")
            built_record = {
                "stock_code": "600438",
                "company_name": "通威股份",
                "report_year": "2023",
                "announcement_id": "1225000001",
                "announcement_title": "通威股份有限公司2023年年度报告",
                "announcement_date": "2024-04-29",
                "selected_pages": [8, 9, 10],
            }

            with patch(
                "finance.online_annual_report_service.fetch_annual_report_candidates",
                return_value=[listing_record],
            ), patch(
                "finance.online_annual_report_service.build_session",
                return_value=object(),
            ), patch(
                "finance.online_annual_report_service.fetch_bulletin_detail",
                side_effect=lambda report, session, config: report,
            ), patch(
                "finance.online_annual_report_service.download_pdf_bytes",
                return_value=b"%PDF-1.4\n%%EOF\n",
            ), patch(
                "finance.online_annual_report_service.build_cache_artifacts",
                return_value=built_record,
            ):
                result = ensure_online_annual_report_for_query("通威股份 2023 年年报", config=config)

            self.assertTrue(result["success"])
            self.assertFalse(result["cache_hit"])
            self.assertEqual(result["announcement_title"], "通威股份有限公司2023年年度报告")
            self.assertEqual(result["diagnostics"]["selected_title"], "通威股份有限公司2023年年度报告")
            self.assertEqual(result["diagnostics"]["selected_variant"], "standard_cn")


if __name__ == "__main__":
    unittest.main()
