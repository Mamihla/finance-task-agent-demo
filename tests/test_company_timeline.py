from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient
except ModuleNotFoundError:  # pragma: no cover - local environment guard
    TestClient = None

from finance.company_timeline import build_company_timeline_payload, clear_company_timeline_caches
from product_profile import SUPPORTED_COMPANIES

try:
    from webapp import create_app
except ModuleNotFoundError:  # pragma: no cover - local environment guard
    create_app = None


def write_jsonl(path: Path, items: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")


class CompanyTimelineTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_company_timeline_caches()
        self.company_name = SUPPORTED_COMPANIES[0]

    def tearDown(self) -> None:
        clear_company_timeline_caches()

    def make_data_root(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        temp_dir = tempfile.TemporaryDirectory()
        data_root = Path(temp_dir.name) / "data" / "finance_reports"
        return temp_dir, data_root

    def test_no_runtime_data_returns_empty_state(self) -> None:
        temp_dir, data_root = self.make_data_root()
        self.addCleanup(temp_dir.cleanup)

        payload = build_company_timeline_payload(self.company_name, data_root=data_root)

        self.assertFalse(payload["data_available"])
        self.assertEqual(payload["empty_reason"], "no_runtime_data")
        self.assertEqual(payload["items"], [])

    def test_structured_event_is_preferred_over_units(self) -> None:
        temp_dir, data_root = self.make_data_root()
        self.addCleanup(temp_dir.cleanup)

        announcement = {
            "announcement_id": "AN001",
            "company_name": self.company_name,
            "announcement_title": f"{self.company_name}: 关于参股公司增资暨关联交易的公告",
            "announcement_date": "2026-04-08",
            "announcement_type": "关联交易公告",
        }
        write_jsonl(data_root / "manifests" / "announcements_master.jsonl", [announcement])
        write_jsonl(
            data_root / "normalized" / "events_normalized.jsonl",
            [
                {
                    "announcement_id": "AN001",
                    "standard_event_type": "关联交易",
                    "event_summary": "公司披露关联方参与增资，并说明不会改变现有主营业务安排。",
                    "counterparty_name": "AutoFlight",
                    "amount_text": "1亿元",
                    "evidence_unit_id": "u-event",
                    "evidence_page": 3,
                    "evidence_text": "关联方参与增资，金额为1亿元。",
                    "confidence": 0.98,
                }
            ],
        )
        write_jsonl(
            data_root / "parsed" / "300750" / "2026-04-08_AN001" / "units.jsonl",
            [
                {
                    "announcement_id": "AN001",
                    "page_number": 1,
                    "unit_id": "u-short",
                    "unit_type": "paragraph",
                    "content": "封面",
                    "section_title": "",
                },
                {
                    "announcement_id": "AN001",
                    "page_number": 2,
                    "unit_id": "u-detail",
                    "unit_type": "paragraph",
                    "content": "这段正文不应该覆盖结构化事件摘要。",
                    "section_title": "正文",
                },
            ],
        )

        payload = build_company_timeline_payload(self.company_name, data_root=data_root)

        self.assertTrue(payload["data_available"])
        self.assertIsNone(payload["empty_reason"])
        self.assertEqual(len(payload["items"]), 1)
        item = payload["items"][0]
        self.assertEqual(item["event_type"], "关联交易")
        self.assertEqual(item["type_label"], "关联交易")
        self.assertIn("关联方参与增资", item["summary"])
        self.assertIn("AutoFlight", item["detail_text"])
        self.assertEqual(item["evidence"]["unit_id"], "u-event")
        self.assertEqual(item["evidence"]["page_number"], 3)

    def test_units_fallback_uses_informative_paragraph(self) -> None:
        temp_dir, data_root = self.make_data_root()
        self.addCleanup(temp_dir.cleanup)

        announcement = {
            "announcement_id": "AN002",
            "company_name": self.company_name,
            "announcement_title": f"{self.company_name}: 2025年年度报告",
            "announcement_date": "2026-03-28",
            "announcement_type": "年报",
        }
        write_jsonl(data_root / "manifests" / "announcements_master.jsonl", [announcement])
        write_jsonl(
            data_root / "parsed" / "300750" / "2026-03-28_AN002" / "units.jsonl",
            [
                {
                    "announcement_id": "AN002",
                    "page_number": 1,
                    "unit_id": "u-cover",
                    "unit_type": "paragraph",
                    "content": "证券代码：300750 公告编号：2026-001",
                    "section_title": "",
                },
                {
                    "announcement_id": "AN002",
                    "page_number": 2,
                    "unit_id": "u-disclaimer",
                    "unit_type": "paragraph",
                    "content": "本公司及董事会全体成员保证信息披露的内容真实、准确、完整。",
                    "section_title": "",
                },
                {
                    "announcement_id": "AN002",
                    "page_number": 3,
                    "unit_id": "u-body",
                    "unit_type": "paragraph",
                    "content": "报告期内公司动力电池业务保持增长，同时海外产能建设按计划推进，经营性现金流继续改善。",
                    "section_title": "经营情况讨论与分析",
                },
            ],
        )

        payload = build_company_timeline_payload(self.company_name, data_root=data_root)

        self.assertEqual(len(payload["items"]), 1)
        item = payload["items"][0]
        self.assertIsNone(item["event_type"])
        self.assertEqual(item["type_label"], "年报")
        self.assertIn("动力电池业务保持增长", item["detail_text"])
        self.assertEqual(item["evidence"]["unit_id"], "u-body")
        self.assertEqual(item["evidence"]["page_number"], 3)

    def test_title_fallback_used_when_no_informative_unit_exists(self) -> None:
        temp_dir, data_root = self.make_data_root()
        self.addCleanup(temp_dir.cleanup)

        announcement = {
            "announcement_id": "AN003",
            "company_name": self.company_name,
            "announcement_title": f"{self.company_name}: 关于董事会决议的公告",
            "announcement_date": "2026-02-01",
            "announcement_type": "董事会公告",
        }
        write_jsonl(data_root / "manifests" / "announcements_master.jsonl", [announcement])
        write_jsonl(
            data_root / "parsed" / "300750" / "2026-02-01_AN003" / "units.jsonl",
            [
                {
                    "announcement_id": "AN003",
                    "page_number": 1,
                    "unit_id": "u-title",
                    "unit_type": "paragraph",
                    "content": "关于董事会决议的公告",
                    "section_title": "",
                }
            ],
        )

        payload = build_company_timeline_payload(self.company_name, data_root=data_root)

        item = payload["items"][0]
        self.assertEqual(item["detail_text"], "关于董事会决议的公告")
        self.assertEqual(item["summary"], "关于董事会决议的公告")
        self.assertIsNone(item["evidence"])

    def test_no_company_announcements_returns_company_empty_state(self) -> None:
        temp_dir, data_root = self.make_data_root()
        self.addCleanup(temp_dir.cleanup)

        write_jsonl(
            data_root / "manifests" / "announcements_master.jsonl",
            [
                {
                    "announcement_id": "OTHER-1",
                    "company_name": SUPPORTED_COMPANIES[1],
                    "announcement_title": "其他公司公告",
                    "announcement_date": "2026-01-01",
                    "announcement_type": "年报",
                }
            ],
        )

        payload = build_company_timeline_payload(self.company_name, data_root=data_root)

        self.assertTrue(payload["data_available"])
        self.assertEqual(payload["empty_reason"], "no_company_announcements")
        self.assertEqual(payload["items"], [])

    @unittest.skipIf(TestClient is None or create_app is None, "fastapi test dependencies are not installed")
    def test_company_timeline_endpoint_returns_payload_from_temp_root(self) -> None:
        temp_dir, data_root = self.make_data_root()
        self.addCleanup(temp_dir.cleanup)

        write_jsonl(
            data_root / "manifests" / "announcements_master.jsonl",
            [
                {
                    "announcement_id": "AN004",
                    "company_name": self.company_name,
                    "announcement_title": f"{self.company_name}: 业绩预告",
                    "announcement_date": "2026-01-15",
                    "announcement_type": "业绩预告",
                }
            ],
        )

        app = create_app(enable_finance_warmup=False, timeline_data_root=data_root)
        client = TestClient(app)

        response = client.get("/api/company-timeline", params={"company_name": self.company_name})

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["company_name"], self.company_name)
        self.assertEqual(len(payload["items"]), 1)

    @unittest.skipIf(TestClient is None or create_app is None, "fastapi test dependencies are not installed")
    def test_company_timeline_endpoint_rejects_unsupported_company(self) -> None:
        temp_dir, data_root = self.make_data_root()
        self.addCleanup(temp_dir.cleanup)

        app = create_app(enable_finance_warmup=False, timeline_data_root=data_root)
        client = TestClient(app)

        response = client.get("/api/company-timeline", params={"company_name": "Unsupported Inc."})

        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
