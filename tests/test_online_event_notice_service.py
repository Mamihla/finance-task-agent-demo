from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import requests

from finance.online_event_notice_service import (
    OnlineEventNoticeConfig,
    build_cache_artifacts,
    ensure_online_related_party_events_for_query,
    load_online_event_records,
    resolve_query_window,
    upsert_cached_notice_record,
)


def build_event_cache_artifacts_side_effect(record, query, session, *, config):
    del session
    notice_dir = config.cache_root / record["stock_code"] / "{}_{}_{}".format(
        record["announcement_date"],
        "关联交易公告",
        record["announcement_id"],
    )
    notice_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = notice_dir / "source.pdf"
    metadata_path = notice_dir / "metadata.json"
    pages_path = notice_dir / "pages.jsonl"
    units_path = notice_dir / "units.jsonl"
    events_path = notice_dir / "events.jsonl"

    pdf_path.write_bytes(b"%PDF-1.4\n%mock\n")
    metadata_path.write_text(
        json.dumps({"announcement_id": record["announcement_id"], "query": query}, ensure_ascii=False),
        encoding="utf-8",
    )
    pages_path.write_text(
        json.dumps({"announcement_id": record["announcement_id"], "page_number": 5}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    units_path.write_text(
        json.dumps({"unit_id": "online-unit-1", "announcement_id": record["announcement_id"], "content": "关联交易段落"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    events = [
        {
            "event_id": "{}_related_party".format(record["announcement_id"]),
            "event_type": "关联交易",
            "company_name": record["company_name"],
            "announcement_id": record["announcement_id"],
            "announcement_title": record["announcement_title"],
            "announcement_date": record["announcement_date"],
            "counterparty": "香港瑞华投资有限公司",
            "amount": "1亿元",
            "event_summary": "公司与关联方签署采购框架协议。",
            "evidence_page": 5,
            "evidence_unit_id": "online-unit-1",
            "evidence_text": "公司与关联方签署采购框架协议。",
            "source_layer": "online_event_cache",
        }
    ]
    events_path.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in events),
        encoding="utf-8",
    )
    cache_record = {
        "stock_code": record["stock_code"],
        "company_name": record["company_name"],
        "announcement_id": record["announcement_id"],
        "announcement_title": record["announcement_title"],
        "announcement_date": record["announcement_date"],
        "announcement_type": record["announcement_type"],
        "local_dir": str(notice_dir),
        "source_pdf_path": str(pdf_path),
        "metadata_path": str(metadata_path),
        "pages_path": str(pages_path),
        "units_path": str(units_path),
        "events_path": str(events_path),
    }
    upsert_cached_notice_record(cache_record, config)
    return {
        **cache_record,
        "events": events,
        "metadata": {"announcement_id": record["announcement_id"], "query": query},
    }


class OnlineEventNoticeServiceTests(unittest.TestCase):
    def test_resolve_query_window_handles_explicit_year(self) -> None:
        config = OnlineEventNoticeConfig(current_date=date(2026, 4, 12))
        self.assertEqual(resolve_query_window("2026", config), ("2026-01-01", "2026-12-31"))

    def test_resolve_query_window_defaults_to_rolling_window(self) -> None:
        config = OnlineEventNoticeConfig(current_date=date(2026, 4, 12), rolling_window_days=400)
        start_date, end_date = resolve_query_window(None, config)

        self.assertEqual(end_date, "2026-04-12")
        self.assertEqual(start_date, (date(2026, 4, 12) - timedelta(days=400)).isoformat())

    def test_build_cache_artifacts_persists_single_notice_parse(self) -> None:
        record = {
            "stock_code": "300750",
            "company_name": "宁德时代",
            "announcement_id": "notice-1",
            "announcement_title": "宁德时代关于关联交易的公告",
            "announcement_date": "2026-04-08",
            "announcement_type": "关联交易公告",
            "detail_url": "https://example.com/notice-1",
        }
        extracted_payload = {
            "pages": [{"announcement_id": "notice-1", "page_number": 5}],
            "units": [{"unit_id": "notice-1_p5_paragraph_2", "announcement_id": "notice-1", "content": "关联交易段落"}],
            "events": [
                {
                    "event_id": "notice-1_related_party",
                    "event_type": "关联交易",
                    "company_name": "宁德时代",
                    "announcement_id": "notice-1",
                    "announcement_title": "宁德时代关于关联交易的公告",
                    "announcement_date": "2026-04-08",
                    "counterparty": "香港瑞华投资有限公司",
                    "amount": "1亿元",
                    "event_summary": "公司与关联方签署采购框架协议。",
                    "evidence_page": 5,
                    "evidence_unit_id": "notice-1_p5_paragraph_2",
                    "evidence_text": "公司与关联方签署采购框架协议。",
                    "source_layer": "online_event_cache",
                }
            ],
            "failures": [],
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            config = OnlineEventNoticeConfig(cache_root=Path(temp_dir))
            with patch(
                "finance.online_event_notice_service.fetch_notice_detail",
                return_value={"attach_url_web": "https://example.com/source.pdf"},
            ), patch(
                "finance.online_event_notice_service.fetch_download_payload",
                return_value={
                    "classification": {"download_status": "success"},
                    "content": b"%PDF-1.4\n%mock\n",
                },
            ), patch(
                "finance.online_event_notice_service.extract_events_from_pdf",
                return_value=extracted_payload,
            ):
                artifact = build_cache_artifacts(record, "宁德时代最近有没有关联交易公告？", requests.Session(), config=config)

            self.assertTrue(Path(artifact["metadata_path"]).exists())
            self.assertTrue(Path(artifact["events_path"]).exists())
            self.assertEqual(len(load_online_event_records(config)), 1)

    def test_ensure_online_event_cache_reuses_cached_notice(self) -> None:
        record = {
            "stock_code": "300750",
            "company_name": "宁德时代",
            "announcement_id": "notice-1",
            "announcement_title": "宁德时代关于关联交易的公告",
            "announcement_date": "2026-04-08",
            "announcement_type": "关联交易公告",
            "detail_url": "https://example.com/notice-1",
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            config = OnlineEventNoticeConfig(cache_root=Path(temp_dir), current_date=date(2026, 4, 12))
            with patch(
                "finance.online_event_notice_service.collect_candidate_announcements",
                return_value=[record],
            ) as candidate_mock, patch(
                "finance.online_event_notice_service.build_cache_artifacts",
                side_effect=build_event_cache_artifacts_side_effect,
            ) as artifact_mock:
                first_result = ensure_online_related_party_events_for_query("宁德时代最近有没有关联交易公告？", config=config)

            self.assertTrue(first_result["success"])
            self.assertFalse(first_result["cache_hit"])
            self.assertEqual(candidate_mock.call_count, 1)
            self.assertEqual(artifact_mock.call_count, 1)
            self.assertEqual(len(load_online_event_records(config)), 1)

            with patch("finance.online_event_notice_service.collect_candidate_announcements") as candidate_mock, patch(
                "finance.online_event_notice_service.build_cache_artifacts"
            ) as artifact_mock:
                second_result = ensure_online_related_party_events_for_query("宁德时代最近有没有关联交易公告？", config=config)

            self.assertTrue(second_result["success"])
            self.assertTrue(second_result["cache_hit"])
            candidate_mock.assert_not_called()
            artifact_mock.assert_not_called()

    def test_ensure_online_event_reports_empty_extraction(self) -> None:
        record = {
            "stock_code": "300750",
            "company_name": "宁德时代",
            "announcement_id": "notice-1",
            "announcement_title": "宁德时代关于关联交易的公告",
            "announcement_date": "2026-04-08",
            "announcement_type": "关联交易公告",
            "detail_url": "https://example.com/notice-1",
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            config = OnlineEventNoticeConfig(cache_root=Path(temp_dir), current_date=date(2026, 4, 12))
            with patch(
                "finance.online_event_notice_service.collect_candidate_announcements",
                return_value=[record],
            ), patch(
                "finance.online_event_notice_service.build_cache_artifacts",
                return_value={
                    "announcement_id": "notice-1",
                    "events": [],
                },
            ):
                result = ensure_online_related_party_events_for_query("宁德时代最近有没有关联交易公告？", config=config)

        self.assertFalse(result["success"])
        self.assertEqual(result["reason"], "event_not_extracted")


if __name__ == "__main__":
    unittest.main()
