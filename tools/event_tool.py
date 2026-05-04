"""Structured related-party event lookup tool."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from finance.structured_extractor import EVENT_TYPE_RELATED_PARTY
from tools.finance_tool_common import (
    build_followup_tool_payload,
    company_scope_error,
    extract_year,
    find_company_mentions,
    load_all_event_records,
)


DISPLAY_CARD_COUNT = 3
CARD_TYPE_EVENT_CARD_LIST = "event_card_list"
MISSING_VALUE_TEXT = "未披露"
BASE_RISK_TIPS = [
    "关注交易定价公允性。",
    "关注关联方及关联董事是否依法回避表决。",
    "关注持续关联交易规模及其对独立性的影响。",
]


def build_ineligible_payload(
    query: str,
    company_name: str,
    reason: str,
    message: str,
) -> str:
    payload = {
        "tool_name": "event_lookup",
        "tool_status": reason,
        "planner_observation": message,
        "evidence_payload": {
            "tool_name": "event_lookup",
            "fact_type": "event_fact",
            "key_facts": [message],
            "citations": [],
        },
        "render_payload": None,
        "query": query,
        "company_name": company_name,
        "event_type": EVENT_TYPE_RELATED_PARTY,
        "total_hits": 0,
    }
    return json.dumps(payload, ensure_ascii=False)


def build_source_ref(record: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "announcement_title": str(record.get("announcement_title", "")).strip(),
        "announcement_date": str(record.get("announcement_date", "")).strip(),
        "page_number": int(record.get("evidence_page") or 0),
        "unit_id": str(record.get("evidence_unit_id", "")).strip(),
        "content_preview": str(record.get("evidence_text") or record.get("event_summary") or "").strip(),
    }


def build_source_citation(record: Dict[str, Any]) -> Dict[str, Any]:
    source_ref = build_source_ref(record)
    return {
        "company_name": str(record.get("company_name", "")).strip(),
        "announcement_title": source_ref["announcement_title"],
        "announcement_date": source_ref["announcement_date"],
        "page_number": source_ref["page_number"],
        "unit_id": source_ref["unit_id"],
        "content_preview": source_ref["content_preview"],
        "expanded_preview": source_ref["content_preview"],
        "anchor_content_preview": source_ref["content_preview"],
        "expanded_unit_ids": [source_ref["unit_id"]] if source_ref["unit_id"] else [],
    }


def build_detail_item(field_key: str, label: str, value: Optional[str]) -> Dict[str, Any]:
    cleaned_value = str(value or "").strip()
    return {
        "field_key": field_key,
        "label": label,
        "value": cleaned_value or MISSING_VALUE_TEXT,
        "is_missing": not bool(cleaned_value),
    }


def build_risk_tips(record: Dict[str, Any]) -> List[str]:
    risk_tips = list(BASE_RISK_TIPS)
    if not str(record.get("amount", "")).strip():
        risk_tips.append("金额未披露，需回看公告原文。")
    if not str(record.get("net_asset_ratio") or record.get("net_assets_ratio") or "").strip():
        risk_tips.append("净资产占比未披露，暂无法据此判断重大性。")
    return risk_tips


def build_event_card(record: Dict[str, Any]) -> Dict[str, Any]:
    net_asset_ratio = str(record.get("net_asset_ratio") or record.get("net_assets_ratio") or "").strip()
    return {
        "event_id": str(record.get("event_id", "")).strip(),
        "event_type": EVENT_TYPE_RELATED_PARTY,
        "announcement_title": str(record.get("announcement_title", "")).strip(),
        "announcement_date": str(record.get("announcement_date", "")).strip(),
        "summary": str(record.get("event_summary") or record.get("announcement_title") or "").strip(),
        "risk_tips": build_risk_tips(record),
        "source_ref": build_source_ref(record),
        "detail_items": [
            build_detail_item("counterparty", "交易方", str(record.get("counterparty", "")).strip()),
            build_detail_item("amount", "金额", str(record.get("amount", "")).strip()),
            build_detail_item("net_asset_ratio", "占净资产比例", net_asset_ratio),
            build_detail_item("announcement_date", "公告日期", str(record.get("announcement_date", "")).strip()),
        ],
    }


def filter_related_party_records(query: str, company_name: str) -> List[Dict[str, Any]]:
    query_year = extract_year(query)
    candidates = [
        record
        for record in load_all_event_records()
        if str(record.get("company_name", "")).strip() == company_name
        and str(record.get("event_type", "")).strip() == EVENT_TYPE_RELATED_PARTY
    ]
    if query_year:
        candidates = [
            record
            for record in candidates
            if query_year in str(record.get("announcement_title", ""))
            or str(record.get("announcement_date", "")).startswith(query_year)
        ]
    candidates.sort(
        key=lambda record: (
            str(record.get("announcement_date", "")),
            str(record.get("announcement_id", "")),
        ),
        reverse=True,
    )
    return candidates


def build_planner_observation(company_name: str, total_hits: int, display_count: int) -> str:
    if total_hits <= 0:
        return "{} 未找到关联交易事件记录。".format(company_name)
    return "命中 {} 条关联交易公告，以下展示最近 {} 条。".format(total_hits, display_count)


def build_render_payload(query: str, company_name: str, cards: List[Dict[str, Any]], total_hits: int) -> Dict[str, Any]:
    display_count = len(cards)
    return {
        "card_type": CARD_TYPE_EVENT_CARD_LIST,
        "title": "{} 关联交易公告".format(company_name),
        "subtitle": "默认展示最近 {} 条关联交易公告".format(display_count),
        "company_name": company_name,
        "event_type": EVENT_TYPE_RELATED_PARTY,
        "query": query,
        "total_hits": total_hits,
        "display_count": display_count,
        "cards": cards,
    }


def event_lookup(query: str) -> str:
    if not isinstance(query, str):
        return build_ineligible_payload("", "", "invalid_query", "事件查询失败，原因：查询内容必须是字符串。")

    cleaned_query = query.strip()
    if not cleaned_query:
        return build_ineligible_payload("", "", "empty_query", "事件查询失败，原因：查询内容不能为空。")

    mentions = find_company_mentions(cleaned_query)
    if len(mentions) > 1:
        return build_ineligible_payload(
            cleaned_query,
            "",
            "company_scope_invalid",
            "结构化事件查询当前仅支持单一股票池内公司，请在问题中明确一个公司。",
        )

    scope_error = company_scope_error(cleaned_query)
    if scope_error:
        return build_ineligible_payload(cleaned_query, "", "company_scope_invalid", scope_error)

    company_name = mentions[0]
    if "诉讼" in cleaned_query or "仲裁" in cleaned_query:
        return build_ineligible_payload(
            cleaned_query,
            company_name,
            "unsupported_event_type",
            "当前结构化事件查询仅稳定支持关联交易，暂不提供诉讼或仲裁卡片。",
        )

    if "担保" in cleaned_query:
        return build_ineligible_payload(
            cleaned_query,
            company_name,
            "unsupported_event_type",
            "当前结构化事件查询仅稳定支持关联交易，暂不提供担保卡片。",
        )

    if "关联交易" not in cleaned_query:
        return build_ineligible_payload(
            cleaned_query,
            company_name,
            "query_not_eligible",
            "当前结构化事件查询仅稳定支持关联交易，请明确公司名称和事件类型。",
        )

    candidates = filter_related_party_records(cleaned_query, company_name)
    total_hits = len(candidates)
    if not candidates:
        return build_followup_tool_payload(
            tool_name="event_lookup",
            planner_observation="{} 当前未找到关联交易事件记录。如需联网补抓公告，请先调用 online_event_notice_search。".format(company_name),
            retry_hint="请先调用 online_event_notice_search 联网获取对应公司的关联交易公告，再重试当前事件查询。",
            next_tool_hint="online_event_notice_search",
            next_tool_query=cleaned_query,
            retry_with_same_tool=True,
            retry_query=cleaned_query,
            blocking_reason="local_data_missing",
            followup_triggered_by="event_lookup",
        )

    selected_records = candidates[:DISPLAY_CARD_COUNT]
    selected_cards = [build_event_card(record) for record in selected_records]
    planner_observation = build_planner_observation(company_name, total_hits, len(selected_cards))
    payload = {
        "tool_name": "event_lookup",
        "tool_status": "ok",
        "planner_observation": planner_observation,
        "evidence_payload": {
            "tool_name": "event_lookup",
            "fact_type": "event_fact",
            "key_facts": [
                "{}：{}".format(
                    str(record.get("announcement_date", "")).strip(),
                    str(record.get("event_summary") or record.get("announcement_title") or "").strip(),
                )
                for record in selected_records
            ],
            "citations": [build_source_citation(record) for record in selected_records],
        },
        "render_payload": build_render_payload(cleaned_query, company_name, selected_cards, total_hits),
        "query": cleaned_query,
        "company_name": company_name,
        "event_type": EVENT_TYPE_RELATED_PARTY,
        "total_hits": total_hits,
    }
    return json.dumps(payload, ensure_ascii=False)


def run_event_tool_smoke_test() -> Dict[str, str]:
    return {
        "supported_case": event_lookup("宁德时代最近有没有关联交易公告？"),
        "unsupported_case": event_lookup("宁德时代最近有没有诉讼公告？"),
        "out_of_scope_case": event_lookup("特斯拉最近有没有关联交易公告？"),
    }


def assert_event_tool_smoke_test_passed(result: Dict[str, str]) -> None:
    assert "\"tool_name\": \"event_lookup\"" in result["supported_case"], "supported_case 未返回结构化 payload"
    assert "仅稳定支持关联交易" in result["unsupported_case"], "unsupported_case 边界异常"
    assert "股票池内公司" in result["out_of_scope_case"], "out_of_scope_case 边界异常"
