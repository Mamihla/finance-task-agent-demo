from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from tools.event_tool import event_lookup


def build_event_record(
    *,
    event_id: str,
    company_name: str = "宁德时代",
    announcement_id: str = "notice-1",
    announcement_title: str = "宁德时代关于关联交易的公告",
    announcement_date: str = "2026-04-08",
    counterparty: str = "香港瑞华投资有限公司",
    amount: str = "1亿元",
    event_summary: str = "公司与关联方签署采购框架协议。",
    evidence_page: int = 5,
    evidence_unit_id: str = "notice-1_p5_paragraph_2",
    evidence_text: str = "公司与关联方签署采购框架协议。",
) -> dict[str, object]:
    return {
        "event_id": event_id,
        "event_type": "关联交易",
        "company_name": company_name,
        "announcement_id": announcement_id,
        "announcement_title": announcement_title,
        "announcement_date": announcement_date,
        "counterparty": counterparty,
        "amount": amount,
        "event_summary": event_summary,
        "evidence_page": evidence_page,
        "evidence_unit_id": evidence_unit_id,
        "evidence_text": evidence_text,
    }


class EventToolTests(unittest.TestCase):
    def test_event_lookup_returns_structured_event_cards(self) -> None:
        records = [
            build_event_record(event_id="notice-3_related_party", announcement_id="notice-3", announcement_date="2026-04-10"),
            build_event_record(event_id="notice-2_related_party", announcement_id="notice-2", announcement_date="2026-04-09", amount=""),
            build_event_record(event_id="notice-1_related_party", announcement_id="notice-1", announcement_date="2026-04-08"),
            build_event_record(event_id="notice-0_related_party", announcement_id="notice-0", announcement_date="2026-04-07"),
        ]

        with patch("tools.event_tool.load_all_event_records", return_value=records):
            payload = json.loads(event_lookup("宁德时代最近有没有关联交易公告？"))

        self.assertEqual(payload["tool_name"], "event_lookup")
        self.assertEqual(payload["tool_status"], "ok")
        self.assertEqual(payload["total_hits"], 4)
        self.assertEqual(payload["render_payload"]["card_type"], "event_card_list")
        self.assertEqual(payload["render_payload"]["display_count"], 3)
        self.assertEqual(len(payload["render_payload"]["cards"]), 3)
        self.assertEqual(payload["render_payload"]["cards"][0]["announcement_date"], "2026-04-10")
        self.assertEqual(payload["render_payload"]["cards"][1]["detail_items"][1]["value"], "未披露")
        self.assertIn("金额未披露，需回看公告原文。", payload["render_payload"]["cards"][1]["risk_tips"])
        self.assertIn("净资产占比未披露，暂无法据此判断重大性。", payload["render_payload"]["cards"][0]["risk_tips"])

    def test_event_lookup_returns_followup_payload_when_local_data_is_missing(self) -> None:
        with patch("tools.event_tool.load_all_event_records", return_value=[]):
            payload = json.loads(event_lookup("宁德时代 2026 年关联交易公告有哪些"))

        self.assertEqual(payload["tool_status"], "local_data_missing")
        self.assertEqual(payload["next_tool_hint"], "online_event_notice_search")
        self.assertEqual(payload["next_tool_query"], "宁德时代 2026 年关联交易公告有哪些")
        self.assertTrue(payload["requires_followup"])

    def test_event_lookup_rejects_unsupported_event_types(self) -> None:
        litigation_payload = json.loads(event_lookup("宁德时代最近有没有诉讼公告？"))
        guarantee_payload = json.loads(event_lookup("宁德时代最近有没有担保公告？"))

        self.assertEqual(litigation_payload["tool_status"], "unsupported_event_type")
        self.assertEqual(guarantee_payload["tool_status"], "unsupported_event_type")
        self.assertIsNone(litigation_payload["render_payload"])
        self.assertIsNone(guarantee_payload["render_payload"])

    def test_event_lookup_rejects_out_of_scope_company(self) -> None:
        payload = json.loads(event_lookup("特斯拉最近有没有关联交易公告？"))

        self.assertEqual(payload["tool_status"], "company_scope_invalid")
        self.assertIsNone(payload["render_payload"])


if __name__ == "__main__":
    unittest.main()
