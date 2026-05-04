"""Presentation helpers for React API answer blocks."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from markdown_blocks import build_markdown_blocks, strip_reference_block


EMPTY_ANSWER_FALLBACK = "Agent 未返回有效答案，请稍后重试。"
ERROR_ANSWER_FALLBACK = "Agent 调用失败，请稍后重试。"

TOOL_DISPLAY_NAMES = {
    "metric_trend_lookup": "整理财务趋势",
    "market_state_research": "研判市场状况",
    "finance_kb_search": "检索公告资料",
    "online_annual_report_search": "联网获取年报",
    "online_periodic_report_search": "联网获取定期报告",
    "online_forecast_notice_search": "联网获取业绩预告",
    "online_event_notice_search": "联网获取事件公告",
    "metric_lookup": "查询结构化指标",
    "multi_metric_lookup": "批量查询指标",
    "event_lookup": "查询结构化事件",
    "glossary_lookup": "查询术语释义",
    "table_metric_lookup": "提取表格指标",
    "calc": "执行数值计算",
}

TOOL_PHASE_LABELS = {
    "metric_trend_lookup": "正在整理财务趋势",
    "market_state_research": "正在研判市场状况",
    "finance_kb_search": "正在检索资料",
    "online_annual_report_search": "正在联网获取年报",
    "online_periodic_report_search": "正在联网获取定期报告",
    "online_forecast_notice_search": "正在联网获取业绩预告",
    "online_event_notice_search": "正在联网获取事件公告",
    "metric_lookup": "正在查询指标",
    "multi_metric_lookup": "正在批量查询指标",
    "event_lookup": "正在查询事件",
    "glossary_lookup": "正在查询术语释义",
    "table_metric_lookup": "正在整理表格指标",
    "calc": "正在执行计算",
}

BLOCK_LINE_HINT_PATTERN = re.compile(r"^(主题[一二三四五六七八九十0-9]+[:：]?|[一二三四五六七八九十]+、|[0-9]+[\.、]|[-*]\s+)")
CITATION_MARKER_PATTERN = re.compile(r"(\[资料\d+\])")


def split_answer_and_reference_block(answer_text: str) -> str:
    if not isinstance(answer_text, str):
        return ""

    stripped_text = strip_reference_block(answer_text).strip()
    split_match = re.split(r"\n+\s*(参考资料：|参考来源：)\s*\n", stripped_text, maxsplit=1)
    if split_match:
        return split_match[0].strip()
    return stripped_text


def truncate_text(text: str, max_chars: int = 120) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 3] + "..."


def parse_source_text(source_text: str) -> Dict[str, str]:
    parts = [item.strip() for item in str(source_text or "").split("|") if item.strip()]

    if len(parts) >= 4:
        return {
            "company_name": parts[0],
            "document_title": parts[1],
            "announcement_date": parts[2],
            "page_text": parts[3],
        }

    if len(parts) == 3:
        return {
            "company_name": "",
            "document_title": parts[0],
            "announcement_date": parts[1],
            "page_text": parts[2],
        }

    return {
        "company_name": "",
        "document_title": str(source_text or "").strip(),
        "announcement_date": "",
        "page_text": "",
    }


def marker_to_label(marker: str) -> str:
    stripped = str(marker or "").strip()
    return stripped[1:-1] if stripped.startswith("[") and stripped.endswith("]") else stripped


def marker_to_dom_id(marker: str) -> str:
    marker_text = str(marker or "").strip()
    digits = "".join(re.findall(r"\d+", marker_text))
    if digits:
        return "reference-card-{}".format(digits)

    sanitized = re.sub(r"[^a-zA-Z0-9_-]+", "-", marker_text).strip("-")
    return "reference-card-{}".format(sanitized or "unknown")


def dedupe_markers(markers: List[str]) -> List[str]:
    unique_markers: List[str] = []
    for marker in markers:
        marker_text = str(marker).strip()
        if marker_text and marker_text not in unique_markers:
            unique_markers.append(marker_text)
    return unique_markers


def extract_markers(text: str) -> List[str]:
    return dedupe_markers(CITATION_MARKER_PATTERN.findall(str(text or "")))


def strip_inline_markers(text: str) -> str:
    cleaned = CITATION_MARKER_PATTERN.sub("", str(text or ""))
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()


def build_reference_preview_map(trace: List[Dict[str, Any]]) -> Dict[str, str]:
    preview_map: Dict[str, str] = {}

    for item in trace:
        if item.get("type") != "tool_call":
            continue

        evidence = item.get("evidence") or {}
        citation_markers = evidence.get("citation_markers") or []
        evidence_citations = evidence.get("citations") or []
        key_facts = evidence.get("key_facts") or []
        fallback_preview = " ".join(str(part).strip() for part in key_facts if str(part).strip())
        if not fallback_preview:
            fallback_preview = split_answer_and_reference_block(str(item.get("observation", "")))
        fallback_preview = truncate_text(fallback_preview)

        for index, marker in enumerate(citation_markers):
            if not marker or marker in preview_map:
                continue

            citation = evidence_citations[index] if index < len(evidence_citations) else {}
            citation_preview = truncate_text(citation.get("expanded_preview", "") or citation.get("snippet", ""), max_chars=320)
            preview_text = citation_preview or fallback_preview
            if preview_text:
                preview_map[marker] = preview_text

    return preview_map


def build_reference_items(metadata: Dict[str, Any]) -> List[Dict[str, Any]]:
    citations = metadata.get("citations") or []
    if not isinstance(citations, list):
        return []

    preview_map = build_reference_preview_map(metadata.get("trace") or [])
    items: List[Dict[str, Any]] = []
    dedupe_map: Dict[tuple, Dict[str, Any]] = {}

    for citation in citations:
        marker = str(citation.get("marker", "")).strip()
        source_text = str(citation.get("source_text", "")).strip()
        parsed = parse_source_text(source_text)
        company_name = str(citation.get("company_name", "")).strip() or parsed["company_name"]
        document_title = str(citation.get("document_title", "")).strip() or parsed["document_title"]
        announcement_date = str(citation.get("announcement_date", "")).strip() or parsed["announcement_date"]
        page_text = str(citation.get("page_text", "")).strip()
        if not page_text:
            page_number = str(citation.get("page_number", "")).strip()
            page_text = "第 {} 页".format(page_number) if page_number else parsed["page_text"]

        snippet = truncate_text(citation.get("expanded_preview", "") or citation.get("snippet", ""), max_chars=320)
        preview_text = snippet or preview_map.get(marker, "")
        dedupe_key = (
            company_name,
            document_title,
            announcement_date,
            page_text,
            preview_text,
        )
        item = {
            "marker": marker,
            "markers": [marker] if marker else [],
            "dom_id": marker_to_dom_id(marker) if marker else "",
            "company_name": company_name,
            "document_title": document_title,
            "announcement_date": announcement_date,
            "page_text": page_text,
            "preview_text": preview_text,
            "unit_id": str(citation.get("unit_id", "")).strip(),
            "anchor_content_preview": truncate_text(citation.get("anchor_content_preview", ""), max_chars=180),
            "expanded_preview": preview_text,
            "expanded_unit_ids": [str(item).strip() for item in citation.get("expanded_unit_ids") or [] if str(item).strip()],
            "snippet_source": str(citation.get("snippet_source", "")).strip(),
            "snippet_is_fallback": bool(citation.get("snippet_is_fallback")) if snippet else bool(preview_text),
        }
        if dedupe_key in dedupe_map:
            existing = dedupe_map[dedupe_key]
            if marker and marker not in existing["markers"]:
                existing["markers"].append(marker)
            existing["marker"] = " ".join(existing["markers"])
            continue

        dedupe_map[dedupe_key] = item
        items.append(item)

    return items


def build_reference_groups(metadata: Dict[str, Any]) -> List[Dict[str, Any]]:
    reference_items = build_reference_items(metadata)
    marker_to_item: Dict[str, Dict[str, Any]] = {}
    for item in reference_items:
        for marker in item.get("markers", []):
            marker_to_item[str(marker).strip()] = item

    evidence_groups = metadata.get("evidence_groups") or []
    groups: List[Dict[str, Any]] = []

    if not isinstance(evidence_groups, list) or not evidence_groups:
        markers = [
            str(item.get("marker", "")).strip()
            for item in metadata.get("citations") or []
            if str(item.get("marker", "")).strip()
        ]
        unique_markers = dedupe_markers(markers)
        return [
            {
                "group_index": 0,
                "tool_name": "",
                "steps": [],
                "key_facts": [],
                "markers": unique_markers,
                "reference_items": [marker_to_item[marker] for marker in unique_markers if marker in marker_to_item],
                "render_payload": None,
                "display_only": False,
            }
        ] if unique_markers else []

    for group in evidence_groups:
        markers = dedupe_markers(group.get("citation_markers", []))
        groups.append(
            {
                "group_index": int(group.get("group_index", len(groups))),
                "tool_name": str(group.get("tool_name", "")).strip(),
                "steps": list(group.get("steps", [])),
                "key_facts": [str(item).strip() for item in group.get("key_facts", []) if str(item).strip()],
                "markers": markers,
                "reference_items": [marker_to_item[marker] for marker in markers if marker in marker_to_item],
                "render_payload": dict(group.get("render_payload") or {}) if isinstance(group.get("render_payload"), dict) else None,
                "display_only": bool(group.get("display_only")),
            }
        )

    return groups


def is_block_like_line(text: str) -> bool:
    cleaned = str(text or "").strip()
    if not cleaned:
        return False
    return bool(BLOCK_LINE_HINT_PATTERN.match(cleaned))


def build_marker_group_maps(groups: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    marker_to_groups: Dict[str, List[Dict[str, Any]]] = {}
    for group in groups:
        for marker in group.get("markers", []):
            marker_text = str(marker).strip()
            if not marker_text:
                continue
            marker_to_groups.setdefault(marker_text, []).append(group)
    return marker_to_groups


def build_marker_reference_map(reference_items: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    marker_to_item: Dict[str, Dict[str, Any]] = {}
    for item in reference_items:
        for marker in item.get("markers", []):
            marker_text = str(marker).strip()
            if marker_text:
                marker_to_item[marker_text] = item
    return marker_to_item


def build_answer_display_blocks(answer_text: str) -> List[Dict[str, Any]]:
    blocks: List[Dict[str, Any]] = []
    for block_index, block in enumerate(build_markdown_blocks(answer_text)):
        blocks.append(
            {
                "block_index": block_index,
                "markdown": str(block.get("markdown", "")).strip(),
                "text": str(block.get("text", "")).strip(),
                "markers": list(block.get("markers", [])),
                "block_type": str(block.get("block_type", "paragraph")).strip() or "paragraph",
                "is_heading": bool(block.get("is_heading")),
            }
        )
    return blocks


def build_preview_blocks(answer_text: str) -> List[Dict[str, Any]]:
    preview_blocks: List[Dict[str, Any]] = []
    for index, block in enumerate(build_answer_display_blocks(answer_text)):
        block_text = str(block.get("text", "")).strip()
        if not block_text:
            continue
        preview_blocks.append(
            {
                "block_index": index,
                "text": block_text,
                "markdown": str(block.get("markdown", "")).strip(),
                "block_type": str(block.get("block_type", "paragraph")).strip() or "paragraph",
                "is_heading": bool(block.get("is_heading")) or is_block_like_line(block_text),
            }
        )

    return preview_blocks


def normalize_financial_trend_chart_payload(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return None
    if str(payload.get("card_type", "")).strip() != "financial_trend":
        return None

    metrics = payload.get("metrics")
    source_refs = payload.get("source_refs")
    default_metric = str(payload.get("default_metric", "")).strip()
    if not isinstance(metrics, list) or not metrics or not default_metric:
        return None
    if not isinstance(source_refs, list):
        return None

    normalized_metrics: List[Dict[str, Any]] = []
    for metric in metrics:
        if not isinstance(metric, dict):
            return None
        metric_name = str(metric.get("metric_name", "")).strip()
        label = str(metric.get("label", "")).strip() or metric_name
        unit = str(metric.get("unit", "")).strip()
        points = metric.get("points")
        metric_source_refs = metric.get("source_refs")
        if not metric_name or not label or not unit:
            return None
        if not isinstance(points, list) or len(points) < 3:
            return None
        if not isinstance(metric_source_refs, list):
            return None

        normalized_points: List[Dict[str, Any]] = []
        for point in points:
            if not isinstance(point, dict):
                return None
            year = str(point.get("year", "")).strip()
            value_display = str(point.get("value_display", "")).strip()
            unit_text = str(point.get("unit", "")).strip()
            source_ref_id = str(point.get("source_ref_id", "")).strip()
            value = point.get("value")
            if not year or not value_display or not unit_text or not source_ref_id:
                return None
            try:
                int(year)
                float(value)
            except (TypeError, ValueError):
                return None
            normalized_points.append(
                {
                    "year": year,
                    "value": float(value),
                    "value_display": value_display,
                    "unit": unit_text,
                    "source_ref_id": source_ref_id,
                }
            )

        normalized_metrics.append(
            {
                "metric_name": metric_name,
                "label": label,
                "unit": unit,
                "default_enabled": bool(metric.get("default_enabled")),
                "points": normalized_points,
                "source_refs": [dict(item) for item in metric_source_refs if isinstance(item, dict)],
            }
        )

    if default_metric not in {metric["metric_name"] for metric in normalized_metrics}:
        default_metric = normalized_metrics[0]["metric_name"]

    return {
        "card_type": "financial_trend",
        "title": str(payload.get("title", "")).strip(),
        "subtitle": str(payload.get("subtitle", "")).strip(),
        "company_name": str(payload.get("company_name", "")).strip(),
        "query": str(payload.get("query", "")).strip(),
        "start_year": int(payload.get("start_year", normalized_metrics[0]["points"][0]["year"])),
        "end_year": int(payload.get("end_year", normalized_metrics[0]["points"][-1]["year"])),
        "default_metric": default_metric,
        "metrics": normalized_metrics,
        "source_refs": [dict(item) for item in source_refs if isinstance(item, dict)],
    }


def normalize_event_card_list_payload(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return None
    if str(payload.get("card_type", "")).strip() != "event_card_list":
        return None

    cards = payload.get("cards")
    if not isinstance(cards, list) or not cards:
        return None

    normalized_cards: List[Dict[str, Any]] = []
    for card in cards:
        if not isinstance(card, dict):
            return None
        detail_items = card.get("detail_items")
        risk_tips = card.get("risk_tips")
        source_ref = card.get("source_ref")
        if not isinstance(detail_items, list) or not isinstance(risk_tips, list) or not isinstance(source_ref, dict):
            return None

        normalized_detail_items: List[Dict[str, Any]] = []
        for detail_item in detail_items:
            if not isinstance(detail_item, dict):
                return None
            field_key = str(detail_item.get("field_key", "")).strip()
            label = str(detail_item.get("label", "")).strip()
            value = str(detail_item.get("value", "")).strip()
            if not field_key or not label or value == "":
                return None
            normalized_detail_items.append(
                {
                    "field_key": field_key,
                    "label": label,
                    "value": value,
                    "is_missing": bool(detail_item.get("is_missing")),
                }
            )

        normalized_source_ref = {
            "announcement_title": str(source_ref.get("announcement_title", "")).strip(),
            "announcement_date": str(source_ref.get("announcement_date", "")).strip(),
            "page_number": int(source_ref.get("page_number", 0) or 0),
            "unit_id": str(source_ref.get("unit_id", "")).strip(),
            "content_preview": str(source_ref.get("content_preview", "")).strip(),
        }
        if not normalized_source_ref["announcement_title"] or not normalized_source_ref["announcement_date"]:
            return None

        normalized_cards.append(
            {
                "event_id": str(card.get("event_id", "")).strip(),
                "event_type": str(card.get("event_type", "")).strip(),
                "announcement_title": str(card.get("announcement_title", "")).strip(),
                "announcement_date": str(card.get("announcement_date", "")).strip(),
                "summary": str(card.get("summary", "")).strip(),
                "risk_tips": [str(item).strip() for item in risk_tips if str(item).strip()],
                "source_ref": normalized_source_ref,
                "detail_items": normalized_detail_items,
            }
        )

    return {
        "card_type": "event_card_list",
        "title": str(payload.get("title", "")).strip(),
        "subtitle": str(payload.get("subtitle", "")).strip(),
        "company_name": str(payload.get("company_name", "")).strip(),
        "event_type": str(payload.get("event_type", "")).strip(),
        "query": str(payload.get("query", "")).strip(),
        "total_hits": int(payload.get("total_hits", len(normalized_cards)) or len(normalized_cards)),
        "display_count": int(payload.get("display_count", len(normalized_cards)) or len(normalized_cards)),
        "cards": normalized_cards,
    }


def normalize_string_list_field(value: Any) -> Optional[List[str]]:
    if not isinstance(value, list):
        return None
    normalized_items: List[str] = []
    for item in value:
        if not isinstance(item, str):
            return None
        cleaned_item = item.strip()
        if cleaned_item:
            normalized_items.append(cleaned_item)
    return normalized_items


def normalize_professional_research_evidence_items(value: Any) -> Optional[List[Dict[str, Any]]]:
    if not isinstance(value, list):
        return None
    normalized_items: List[Dict[str, Any]] = []
    for index, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            return None
        text = str(item.get("text", "")).strip()
        if not text:
            return None
        normalized_item: Dict[str, Any] = {
            "evidence_id": str(item.get("evidence_id", "")).strip() or "evidence-{}".format(index),
            "text": text,
            "source": str(item.get("source", "")).strip(),
        }
        analyst_role = str(item.get("analyst_role", "")).strip()
        conflict_id = str(item.get("conflict_id", "")).strip()
        if analyst_role:
            normalized_item["analyst_role"] = analyst_role
        if conflict_id:
            normalized_item["conflict_id"] = conflict_id
        normalized_items.append(normalized_item)
    return normalized_items


def normalize_professional_research_conflict_parties(value: Any) -> Optional[List[Dict[str, Any]]]:
    if not isinstance(value, list):
        return None
    normalized_items: List[Dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            return None
        role = str(item.get("role", "")).strip()
        dimension = str(item.get("dimension", "")).strip()
        signal = str(item.get("signal", "")).strip()
        evidence_items = normalize_string_list_field(item.get("evidence_items"))
        if not role and not dimension:
            return None
        if evidence_items is None:
            return None
        normalized_items.append(
            {
                "role": role,
                "dimension": dimension,
                "signal": signal,
                "evidence_items": evidence_items,
            }
        )
    return normalized_items


def normalize_professional_research_conflict_resolution(value: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(value, dict):
        return None
    evidence_basis = normalize_string_list_field(value.get("evidence_basis"))
    if evidence_basis is None:
        return None
    normalized_payload = {
        "decision_type": str(value.get("decision_type", "")).strip(),
        "decision": str(value.get("decision", "")).strip(),
        "evidence_basis": evidence_basis,
        "judgment": str(value.get("judgment", "")).strip(),
        "conclusion": str(value.get("conclusion", "")).strip(),
        "confidence_boundary": str(value.get("confidence_boundary", "")).strip(),
    }
    report_structure = value.get("report_structure")
    if isinstance(report_structure, dict):
        normalized_payload["report_structure"] = {
            key: str(report_structure.get(key, "")).strip()
            for key in ("winner_content", "loser_content", "level")
            if str(report_structure.get(key, "")).strip()
        }
    return normalized_payload


def normalize_professional_research_impacted_sections(value: Any) -> Optional[List[Dict[str, str]]]:
    if not isinstance(value, list):
        return None
    normalized_items: List[Dict[str, str]] = []
    for item in value:
        if not isinstance(item, dict):
            return None
        section_key = str(item.get("section_key", "")).strip()
        title = str(item.get("title", "")).strip()
        if not section_key or not title:
            return None
        normalized_items.append({"section_key": section_key, "title": title})
    return normalized_items


def normalize_professional_research_chief_report_card_payload(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return None
    card_type = str(payload.get("type", "")).strip() or str(payload.get("card_type", "")).strip()
    if card_type != "chief_report_card":
        return None

    title = str(payload.get("title", "")).strip()
    summary = str(payload.get("summary", "")).strip()
    if not summary:
        return None

    normalized_payload = {
        "card_type": "professional_research_chief_card",
        "title": title or summary,
        "summary": summary,
    }
    report_title = str(payload.get("report_title", "")).strip()
    executive_bullets = normalize_string_list_field(payload.get("executive_bullets"))
    core_debate = str(payload.get("core_debate", "")).strip()
    if report_title:
        normalized_payload["report_title"] = report_title
    if executive_bullets is not None:
        normalized_payload["executive_bullets"] = executive_bullets
    if core_debate:
        normalized_payload["core_debate"] = core_debate
    company_name = str(payload.get("company_name", "")).strip()
    stock_code = str(payload.get("stock_code", "")).strip()
    signal_direction = str(payload.get("signal_direction", "")).strip()
    signal_label = str(payload.get("signal_label", "")).strip()
    key_numbers_strip = payload.get("key_numbers_strip")
    if company_name:
        normalized_payload["company_name"] = company_name
    if stock_code:
        normalized_payload["stock_code"] = stock_code
    if signal_direction:
        normalized_payload["signal_direction"] = signal_direction
    if signal_label:
        normalized_payload["signal_label"] = signal_label
    if isinstance(key_numbers_strip, list):
        normalized_payload["key_numbers_strip"] = list(key_numbers_strip)
    return normalized_payload


def normalize_professional_research_analyst_card_payload(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return None
    card_type = str(payload.get("type", "")).strip() or str(payload.get("card_type", "")).strip()
    if card_type != "analyst_card":
        return None

    analyst_role = str(payload.get("analyst_role", "")).strip()
    headline = str(payload.get("headline", "")).strip()
    thesis = str(payload.get("thesis", "")).strip()
    body_paragraphs = normalize_string_list_field(payload.get("body_paragraphs"))
    evidence_items = normalize_string_list_field(payload.get("evidence_items"))
    risk_notes = normalize_string_list_field(payload.get("risk_notes"))
    chief_analyst_memo = str(payload.get("chief_analyst_memo", "")).strip()
    if not analyst_role or not headline:
        return None
    if body_paragraphs is None or evidence_items is None or risk_notes is None:
        return None

    normalized_payload = {
        "card_type": "professional_research_analyst_card",
        "analyst_role": analyst_role,
        "headline": headline,
        "title": headline,
        "thesis": thesis,
        "body_paragraphs": body_paragraphs,
        "evidence_items": evidence_items,
        "risk_notes": risk_notes,
        "chief_analyst_memo": chief_analyst_memo,
    }
    core_profile_sentence = str(payload.get("core_profile_sentence", "")).strip()
    if core_profile_sentence:
        normalized_payload["core_profile_sentence"] = core_profile_sentence
    analyst_key = str(payload.get("analyst_key", "")).strip()
    display_order = payload.get("display_order")
    if analyst_key:
        normalized_payload["analyst_key"] = analyst_key
    if isinstance(display_order, int):
        normalized_payload["display_order"] = display_order
    return normalized_payload


def normalize_professional_research_conflict_summary_payload(payload: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, list) or not payload:
        return None

    normalized_items: List[Dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            return None
        conflict_id = str(item.get("conflict_id", "")).strip()
        severity = str(item.get("severity", "")).strip()
        adjudication_status = str(item.get("adjudication_status", "")).strip()
        decision = str(item.get("decision", "")).strip()
        impacted_analyst_roles = normalize_string_list_field(item.get("impacted_analyst_roles"))
        impacted_section_keys = normalize_string_list_field(item.get("impacted_section_keys"))
        parties = normalize_professional_research_conflict_parties(item.get("parties"))
        resolution = normalize_professional_research_conflict_resolution(item.get("resolution"))
        impacted_sections = normalize_professional_research_impacted_sections(item.get("impacted_sections"))
        if not conflict_id or not severity or not adjudication_status or not decision:
            return None
        if impacted_analyst_roles is None or impacted_section_keys is None:
            return None
        normalized_item = {
            "conflict_id": conflict_id,
            "severity": severity,
            "adjudication_status": adjudication_status,
            "decision": decision,
            "impacted_analyst_roles": impacted_analyst_roles,
            "impacted_section_keys": impacted_section_keys,
        }
        if parties is not None:
            normalized_item["parties"] = parties
        if resolution is not None:
            normalized_item["resolution"] = resolution
        if impacted_sections is not None:
            normalized_item["impacted_sections"] = impacted_sections
        normalized_items.append(normalized_item)

    return {
        "card_type": "professional_research_conflict_summary",
        "title": "冲突裁决",
        "items": normalized_items,
    }


def normalize_professional_research_chief_report_block_payload(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return None
    block_type = str(payload.get("type", "")).strip() or str(payload.get("card_type", "")).strip()
    if block_type != "chief_report":
        return None

    report_title = str(payload.get("report_title", "")).strip()
    title = str(payload.get("title", "")).strip() or report_title
    sections = payload.get("sections")
    report_text = str(payload.get("report_text", "")).strip()
    report_markdown = str(payload.get("report_markdown", "")).strip()
    raw_source_report_markdown = payload.get("source_report_markdown", "")
    source_report_markdown = (
        raw_source_report_markdown
        if isinstance(raw_source_report_markdown, str)
        else str(raw_source_report_markdown or "")
    )
    has_source_report_markdown = bool(source_report_markdown.strip())
    if not title:
        return None
    if not isinstance(sections, list):
        sections = []
    if not sections and not report_text and not report_markdown and not has_source_report_markdown:
        return None

    normalized_sections: List[Dict[str, Any]] = []
    for index, section in enumerate(sections, start=1):
        if not isinstance(section, dict):
            continue
        section_title = str(section.get("title", "")).strip()
        body = str(section.get("body", "")).strip()
        if not section_title or not body:
            continue
        normalized_section: Dict[str, Any] = {
            "title": section_title,
            "body": body,
        }
        section_key = str(section.get("section_key", "")).strip()
        display_order = section.get("display_order")
        source_analyst_roles = normalize_string_list_field(section.get("source_analyst_roles"))
        related_conflict_ids = normalize_string_list_field(section.get("related_conflict_ids"))
        evidence_items = normalize_professional_research_evidence_items(section.get("evidence_items"))
        if section_key:
            normalized_section["section_key"] = section_key
        if isinstance(display_order, int):
            normalized_section["display_order"] = display_order
        elif section_key:
            normalized_section["display_order"] = index
        if source_analyst_roles is not None:
            normalized_section["source_analyst_roles"] = source_analyst_roles
        if related_conflict_ids is not None:
            normalized_section["related_conflict_ids"] = related_conflict_ids
        if evidence_items is not None:
            normalized_section["evidence_items"] = evidence_items
        normalized_sections.append(normalized_section)

    normalized_payload = {
        "card_type": "professional_research_chief_report",
        "title": title,
        "sections": normalized_sections,
    }
    executive_bullets = normalize_string_list_field(payload.get("executive_bullets"))
    core_debate = str(payload.get("core_debate", "")).strip()
    if report_title:
        normalized_payload["report_title"] = report_title
    if executive_bullets is not None:
        normalized_payload["executive_bullets"] = executive_bullets
    if core_debate:
        normalized_payload["core_debate"] = core_debate
    if report_text:
        normalized_payload["report_text"] = report_text
    if report_markdown:
        normalized_payload["report_markdown"] = report_markdown
    if has_source_report_markdown:
        normalized_payload["source_report_markdown"] = source_report_markdown
    return normalized_payload


def append_deduped_normalized_card(
    entries: List[Dict[str, Any]],
    seen_signatures: set,
    *,
    block_type: str,
    normalized_payload: Dict[str, Any],
    sort_key: int,
    signature: tuple,
) -> None:
    if signature in seen_signatures:
        return
    seen_signatures.add(signature)
    entry = {
        "block_type": block_type,
        "normalized_payload": normalized_payload,
        "sort_key": sort_key,
        "original_index": len(entries),
        "chart_payload": None,
        "event_cards_payload": None,
        "market_state_payload": None,
        "technical_chart_payload": None,
        "professional_research_chief_card_payload": None,
        "professional_research_chief_report_payload": None,
        "professional_research_analyst_card_payload": None,
        "professional_research_conflict_summary_payload": None,
    }
    if block_type == "professional_research_chief_card":
        entry["professional_research_chief_card_payload"] = normalized_payload
    elif block_type == "professional_research_chief_report":
        entry["professional_research_chief_report_payload"] = normalized_payload
    elif block_type == "professional_research_analyst_card":
        entry["professional_research_analyst_card_payload"] = normalized_payload
    elif block_type == "professional_research_conflict_summary":
        entry["professional_research_conflict_summary_payload"] = normalized_payload
    elif block_type == "chart":
        entry["chart_payload"] = normalized_payload
    elif block_type == "event_cards":
        entry["event_cards_payload"] = normalized_payload
    elif block_type == "market_state":
        entry["market_state_payload"] = normalized_payload
    elif block_type == "technical_chart":
        entry["technical_chart_payload"] = normalized_payload
    entries.append(entry)


def collect_professional_research_blocks(
    raw_items: Any,
    *,
    block_type: str,
    sort_key: int,
    list_only: bool,
    normalizer,
    signature_builder,
    entries: List[Dict[str, Any]],
    seen_signatures: set,
) -> None:
    if isinstance(raw_items, list):
        iterable = raw_items
    elif raw_items is None:
        iterable = []
    elif list_only:
        return
    else:
        iterable = [raw_items]

    for raw_item in iterable:
        normalized_payload = normalizer(raw_item or {})
        if normalized_payload is None:
            continue
        append_deduped_normalized_card(
            entries,
            seen_signatures,
            block_type=block_type,
            normalized_payload=normalized_payload,
            sort_key=sort_key,
            signature=signature_builder(normalized_payload),
        )


def normalize_professional_research_render_payload(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return []

    candidate_entries: List[Dict[str, Any]] = []
    seen_signatures = set()
    chief_report_signature = lambda item: (
        "chief_report_block",
        item.get("title", ""),
        item.get("report_title", ""),
        item.get("source_report_markdown", ""),
        item.get("report_markdown", ""),
        item.get("report_text", ""),
        tuple(item.get("executive_bullets", []) or []),
        item.get("core_debate", ""),
        tuple((section.get("title", ""), section.get("body", "")) for section in item.get("sections", [])),
    )

    collect_professional_research_blocks(
        payload.get("chief_report_card"),
        block_type="professional_research_chief_card",
        sort_key=0,
        list_only=False,
        normalizer=normalize_professional_research_chief_report_card_payload,
        signature_builder=lambda item: (
            "chief_report_card",
            item.get("title", ""),
            item.get("summary", ""),
        ),
        entries=candidate_entries,
        seen_signatures=seen_signatures,
    )
    collect_professional_research_blocks(
        payload.get("chief_report_block"),
        block_type="professional_research_chief_report",
        sort_key=1,
        list_only=False,
        normalizer=normalize_professional_research_chief_report_block_payload,
        signature_builder=chief_report_signature,
        entries=candidate_entries,
        seen_signatures=seen_signatures,
    )
    collect_professional_research_blocks(
        payload.get("display_blocks"),
        block_type="professional_research_chief_report",
        sort_key=1,
        list_only=True,
        normalizer=normalize_professional_research_chief_report_block_payload,
        signature_builder=chief_report_signature,
        entries=candidate_entries,
        seen_signatures=seen_signatures,
    )
    collect_professional_research_blocks(
        payload.get("analyst_cards"),
        block_type="professional_research_analyst_card",
        sort_key=2,
        list_only=True,
        normalizer=normalize_professional_research_analyst_card_payload,
        signature_builder=lambda item: (
            "analyst_card",
            item.get("analyst_role", ""),
            item.get("headline", ""),
        ),
        entries=candidate_entries,
        seen_signatures=seen_signatures,
    )
    collect_professional_research_blocks(
        payload.get("cards"),
        block_type="professional_research_chief_card",
        sort_key=0,
        list_only=True,
        normalizer=normalize_professional_research_chief_report_card_payload,
        signature_builder=lambda item: (
            "chief_report_card",
            item.get("title", ""),
            item.get("summary", ""),
        ),
        entries=candidate_entries,
        seen_signatures=seen_signatures,
    )
    collect_professional_research_blocks(
        payload.get("cards"),
        block_type="professional_research_chief_report",
        sort_key=1,
        list_only=True,
        normalizer=normalize_professional_research_chief_report_block_payload,
        signature_builder=chief_report_signature,
        entries=candidate_entries,
        seen_signatures=seen_signatures,
    )
    collect_professional_research_blocks(
        payload.get("cards"),
        block_type="professional_research_analyst_card",
        sort_key=2,
        list_only=True,
        normalizer=normalize_professional_research_analyst_card_payload,
        signature_builder=lambda item: (
            "analyst_card",
            item.get("analyst_role", ""),
            item.get("headline", ""),
        ),
        entries=candidate_entries,
        seen_signatures=seen_signatures,
    )
    normalized_conflict_summary = normalize_professional_research_conflict_summary_payload(
        payload.get("conflict_adjudication_summary")
    )
    if normalized_conflict_summary is not None:
        append_deduped_normalized_card(
            candidate_entries,
            seen_signatures,
            block_type="professional_research_conflict_summary",
            normalized_payload=normalized_conflict_summary,
            sort_key=3,
            signature=(
                "conflict_adjudication_summary",
                tuple(
                    (
                        conflict.get("conflict_id", ""),
                        conflict.get("severity", ""),
                        conflict.get("adjudication_status", ""),
                        conflict.get("decision", ""),
                    )
                    for conflict in normalized_conflict_summary.get("items", [])
                ),
            ),
        )

    candidate_entries.sort(key=lambda item: (item["sort_key"], item["original_index"]))
    return candidate_entries


def normalize_market_state_summary_payload(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return None
    if str(payload.get("card_type", "")).strip() != "market_state_summary":
        return None

    company_name = str(payload.get("company_name", "")).strip()
    analysis_date = str(payload.get("analysis_date", "")).strip()
    overall_state = str(payload.get("overall_state", "")).strip()
    planner_observation = str(payload.get("planner_observation", "")).strip()
    consistency_note = str(payload.get("consistency_note", "")).strip()
    dimensions = payload.get("dimensions")
    if not company_name or not analysis_date or not overall_state or not planner_observation or not consistency_note:
        return None
    if not isinstance(dimensions, list) or len(dimensions) != 3:
        return None

    normalized_dimensions: List[Dict[str, str]] = []
    for item in dimensions:
        if not isinstance(item, dict):
            return None
        dimension = str(item.get("dimension", "")).strip()
        status = str(item.get("status", "")).strip()
        summary = str(item.get("summary", "")).strip()
        if not dimension or not status or not summary:
            return None
        normalized_dimensions.append(
            {
                "dimension": dimension,
                "status": status,
                "summary": summary,
                "data_gap": str(item.get("data_gap", "")).strip(),
            }
        )

    return {
        "card_type": "market_state_summary",
        "title": str(payload.get("title", "")).strip() or "{} 市场状况综合研判".format(company_name),
        "subtitle": str(payload.get("subtitle", "")).strip(),
        "company_name": company_name,
        "analysis_date": analysis_date,
        "overall_state": overall_state,
        "planner_observation": planner_observation,
        "dimensions": normalized_dimensions,
        "consistency_note": consistency_note,
        "key_risks": [str(item).strip() for item in payload.get("key_risks", []) if str(item).strip()],
        "missing_data": [str(item).strip() for item in payload.get("missing_data", []) if str(item).strip()],
        "mcp_enhanced": bool(payload.get("mcp_enhanced")),
        "enhancement_source": str(payload.get("enhancement_source", "")).strip(),
        "latest_trading_date": str(payload.get("latest_trading_date", "")).strip(),
        "analysis_timeframe": str(payload.get("analysis_timeframe", "")).strip(),
        "mcp_analysis_summary": str(payload.get("mcp_analysis_summary", "")).strip(),
    }


def normalize_optional_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return float(value)


def sort_series_by_date(series: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(series, key=lambda item: str(item.get("date", "")).strip())


def normalize_technical_chart_payload(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return None
    if str(payload.get("card_type", "")).strip() != "technical_market_chart":
        return None

    title = str(payload.get("title", "")).strip()
    subtitle = str(payload.get("subtitle", "")).strip()
    company_name = str(payload.get("company_name", "")).strip()
    window_start = str(payload.get("window_start", "")).strip()
    window_end = str(payload.get("window_end", "")).strip()
    candles = payload.get("candles")
    moving_averages = payload.get("moving_averages")
    volume_series = payload.get("volume_series")
    indicator_series = payload.get("indicator_series")
    latest_snapshot = payload.get("latest_snapshot")

    if not title or not company_name or not window_start or not window_end:
        return None
    if not isinstance(candles, list) or not candles:
        return None
    if not isinstance(moving_averages, list) or not moving_averages:
        return None
    if not isinstance(volume_series, list) or not volume_series:
        return None
    if not isinstance(indicator_series, list) or not indicator_series:
        return None
    if not isinstance(latest_snapshot, dict):
        return None

    normalized_candles: List[Dict[str, Any]] = []
    for item in candles:
        if not isinstance(item, dict):
            return None
        date = str(item.get("date", "")).strip()
        try:
            open_price = float(item.get("open"))
            high_price = float(item.get("high"))
            low_price = float(item.get("low"))
            close_price = float(item.get("close"))
        except (TypeError, ValueError):
            return None
        if not date:
            return None
        normalized_candles.append(
            {
                "date": date,
                "open": open_price,
                "high": high_price,
                "low": low_price,
                "close": close_price,
            }
        )
    normalized_candles = sort_series_by_date(normalized_candles)

    normalized_moving_averages: List[Dict[str, Any]] = []
    for item in moving_averages:
        if not isinstance(item, dict):
            return None
        date = str(item.get("date", "")).strip()
        try:
            ma20 = float(item.get("ma20"))
            ma60 = float(item.get("ma60"))
        except (TypeError, ValueError):
            return None
        if not date:
            return None
        normalized_moving_averages.append({"date": date, "ma20": ma20, "ma60": ma60})
    normalized_moving_averages = sort_series_by_date(normalized_moving_averages)

    normalized_volume_series: List[Dict[str, Any]] = []
    for item in volume_series:
        if not isinstance(item, dict):
            return None
        date = str(item.get("date", "")).strip()
        try:
            volume = float(item.get("volume"))
            turnover = float(item.get("turnover"))
        except (TypeError, ValueError):
            return None
        if not date:
            return None
        normalized_volume_series.append({"date": date, "volume": volume, "turnover": turnover})
    normalized_volume_series = sort_series_by_date(normalized_volume_series)

    normalized_indicator_series: List[Dict[str, Any]] = []
    for item in indicator_series:
        if not isinstance(item, dict):
            return None
        date = str(item.get("date", "")).strip()
        try:
            macd_dif = float(item.get("macd_dif"))
            macd_dea = float(item.get("macd_dea"))
            macd_hist = float(item.get("macd_hist"))
            rsi14 = float(item.get("rsi14"))
        except (TypeError, ValueError):
            return None
        if not date:
            return None
        normalized_indicator_series.append(
            {
                "date": date,
                "macd_dif": macd_dif,
                "macd_dea": macd_dea,
                "macd_hist": macd_hist,
                "rsi14": rsi14,
            }
        )
    normalized_indicator_series = sort_series_by_date(normalized_indicator_series)

    try:
        normalized_latest_snapshot = {
            "close": normalize_optional_float(latest_snapshot.get("close")),
            "change_pct": normalize_optional_float(latest_snapshot.get("change_pct")),
            "ma20": normalize_optional_float(latest_snapshot.get("ma20")),
            "ma60": normalize_optional_float(latest_snapshot.get("ma60")),
            "volume": normalize_optional_float(latest_snapshot.get("volume")),
            "turnover": normalize_optional_float(latest_snapshot.get("turnover")),
            "macd_hist": normalize_optional_float(latest_snapshot.get("macd_hist")),
            "rsi14": normalize_optional_float(latest_snapshot.get("rsi14")),
        }
    except (TypeError, ValueError):
        return None

    return {
        "card_type": "technical_market_chart",
        "title": title,
        "subtitle": subtitle,
        "company_name": company_name,
        "window_start": window_start,
        "window_end": window_end,
        "candles": normalized_candles,
        "moving_averages": normalized_moving_averages,
        "volume_series": normalized_volume_series,
        "indicator_series": normalized_indicator_series,
        "latest_snapshot": normalized_latest_snapshot,
    }


def normalize_render_payload_cards(raw_render_payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not isinstance(raw_render_payload, dict):
        return []

    normalized_cards: List[Dict[str, Any]] = []
    professional_research_cards = normalize_professional_research_render_payload(raw_render_payload)
    normalized_cards.extend(professional_research_cards)
    card_type = str(raw_render_payload.get("card_type", "")).strip()
    raw_cards: List[Dict[str, Any]] = []
    if card_type in {"financial_trend", "event_card_list", "market_state_summary", "technical_market_chart"}:
        raw_cards.append(raw_render_payload)
    if isinstance(raw_render_payload.get("cards"), list):
        raw_cards.extend(raw_render_payload.get("cards") or [])
    elif not raw_cards:
        raw_cards = [raw_render_payload]
    raw_card_index_offset = len(normalized_cards)
    for original_index, raw_card in enumerate(raw_cards, start=raw_card_index_offset):
        if not isinstance(raw_card, dict):
            continue

        chart_payload = normalize_financial_trend_chart_payload(raw_card)
        event_cards_payload = normalize_event_card_list_payload(raw_card)
        market_state_payload = normalize_market_state_summary_payload(raw_card)
        technical_chart_payload = normalize_technical_chart_payload(raw_card)
        if (
            chart_payload is None
            and event_cards_payload is None
            and market_state_payload is None
            and technical_chart_payload is None
        ):
            continue

        if market_state_payload is not None:
            block_type = "market_state"
            normalized_payload = market_state_payload
        elif technical_chart_payload is not None:
            block_type = "technical_chart"
            normalized_payload = technical_chart_payload
        elif chart_payload is not None:
            block_type = "chart"
            normalized_payload = chart_payload
        else:
            block_type = "event_cards"
            normalized_payload = event_cards_payload or {}

        normalized_cards.append(
            {
                "block_type": block_type,
                "normalized_payload": normalized_payload,
                "chart_payload": chart_payload,
                "event_cards_payload": event_cards_payload,
                "market_state_payload": market_state_payload,
                "technical_chart_payload": technical_chart_payload,
                "professional_research_chief_card_payload": None,
                "professional_research_chief_report_payload": None,
                "professional_research_analyst_card_payload": None,
                "professional_research_conflict_summary_payload": None,
                "sort_key": (
                    0
                    if block_type == "market_state"
                    else 1
                    if block_type == "technical_chart"
                    else 2
                ),
                "original_index": original_index,
            }
        )

    normalized_cards.sort(key=lambda item: (item["sort_key"], item["original_index"]))
    return normalized_cards


def build_render_answer_blocks(groups: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    render_blocks: List[Dict[str, Any]] = []
    for group in groups:
        markers = dedupe_markers(group.get("markers", []))
        reference_items = list(group.get("reference_items", []))
        tool_names = [str(group.get("tool_name", "")).strip()] if str(group.get("tool_name", "")).strip() else []
        for normalized_card in normalize_render_payload_cards(group.get("render_payload") or {}):
            normalized_payload = normalized_card["normalized_payload"]
            block_type = str(normalized_card.get("block_type", "")).strip()
            chart_payload = normalized_card.get("chart_payload")
            event_cards_payload = normalized_card.get("event_cards_payload")
            market_state_payload = normalized_card.get("market_state_payload")
            technical_chart_payload = normalized_card.get("technical_chart_payload")
            professional_research_chief_card_payload = normalized_card.get("professional_research_chief_card_payload")
            professional_research_chief_report_payload = normalized_card.get("professional_research_chief_report_payload")
            professional_research_analyst_card_payload = normalized_card.get("professional_research_analyst_card_payload")
            professional_research_conflict_summary_payload = normalized_card.get("professional_research_conflict_summary_payload")
            render_blocks.append(
                {
                    "block_index": len(render_blocks),
                    "text": str(normalized_payload.get("title", "")).strip() or str(normalized_payload.get("company_name", "")).strip(),
                    "markdown": str(normalized_payload.get("title", "")).strip(),
                    "block_type": block_type,
                    "group_index": group.get("group_index"),
                    "markers": markers,
                    "button_label": build_group_button_label(markers),
                    "reference_count": len(reference_items),
                    "reference_items": reference_items,
                    "tool_names": tool_names,
                    "key_facts": list(group.get("key_facts", [])),
                    "is_heading": False,
                    "chart_payload": chart_payload,
                    "event_cards_payload": event_cards_payload,
                    "market_state_payload": market_state_payload,
                    "technical_chart_payload": technical_chart_payload,
                    "professional_research_chief_card_payload": professional_research_chief_card_payload,
                    "professional_research_chief_report_payload": professional_research_chief_report_payload,
                    "professional_research_analyst_card_payload": professional_research_analyst_card_payload,
                    "professional_research_conflict_summary_payload": professional_research_conflict_summary_payload,
                }
            )
    return render_blocks


def build_group_button_label(markers: List[str]) -> str:
    unique_markers = dedupe_markers(markers)
    if not unique_markers:
        return ""

    if len(unique_markers) <= 1:
        return "1"
    return "+{}".format(len(unique_markers))


def build_answer_reference_blocks(answer_text: str, metadata: Dict[str, Any]) -> List[Dict[str, Any]]:
    blocks = build_answer_display_blocks(answer_text)
    groups = build_reference_groups(metadata)
    reference_items = build_reference_items(metadata)
    marker_to_groups = build_marker_group_maps(groups)
    marker_to_item = build_marker_reference_map(reference_items)

    rendered_blocks: List[Dict[str, Any]] = build_render_answer_blocks(groups)
    block_index_offset = len(rendered_blocks)
    for index, block in enumerate(blocks):
        block_text = str(block.get("text", "")).strip()
        markers = dedupe_markers(block.get("markers", []))
        matched_groups: List[Dict[str, Any]] = []
        for marker in markers:
            for group in marker_to_groups.get(marker, []):
                if group not in matched_groups:
                    matched_groups.append(group)

        reference_group_items: List[Dict[str, Any]] = []
        for marker in markers:
            item = marker_to_item.get(marker)
            if item and item not in reference_group_items:
                reference_group_items.append(item)

        key_facts: List[str] = []
        tool_names: List[str] = []
        for group in matched_groups:
            tool_name = str(group.get("tool_name", "")).strip()
            if tool_name and tool_name not in tool_names:
                tool_names.append(tool_name)
            for fact in group.get("key_facts", []):
                fact_text = str(fact).strip()
                if fact_text and fact_text not in key_facts:
                    key_facts.append(fact_text)

        rendered_blocks.append(
            {
                "block_index": block_index_offset + index,
                "text": block_text,
                "markdown": str(block.get("markdown", "")).strip(),
                "block_type": str(block.get("block_type", "paragraph")).strip() or "paragraph",
                "group_index": matched_groups[0].get("group_index") if matched_groups else None,
                "markers": markers,
                "button_label": build_group_button_label(markers),
                "reference_count": len(reference_group_items),
                "reference_items": reference_group_items,
                "tool_names": tool_names,
                "key_facts": key_facts,
                "is_heading": bool(block.get("is_heading")) or is_block_like_line(block_text),
                "chart_payload": None,
                "event_cards_payload": None,
                "market_state_payload": None,
                "technical_chart_payload": None,
            }
        )
    return rendered_blocks


def humanize_tool_name(tool_name: str) -> str:
    return TOOL_DISPLAY_NAMES.get(tool_name, tool_name or "未知工具")


def describe_trace_step(item: Dict[str, Any]) -> str:
    step_type = item.get("type", "")
    network_policy_action = str(item.get("network_policy_action", "")).strip()

    if step_type == "tool_call":
        evidence = item.get("evidence") or {}
        structured_payload = evidence.get("structured_payload") or {}
        tool_label = humanize_tool_name(str(item.get("tool_name", "")))
        if str(structured_payload.get("tool_status", "")).strip() == "temporary_failure":
            return "{}（临时失败）".format(tool_label)
        if network_policy_action == "force_online_tool":
            return "{}（策略纠偏）".format(tool_label)
        if network_policy_action == "retry_local_tool":
            return "{}（联网后重试）".format(tool_label)
        return tool_label

    if step_type == "parse_error":
        return "自动纠正输出格式"

    if step_type == "final_answer":
        if network_policy_action in {"skip_online_low_yield", "stop_after_online_failure"}:
            return "生成最终答案（已跳过低收益联网）"
        if item.get("degraded_answer"):
            return "生成最终答案（降级）"
        return "生成最终答案"

    return step_type or "未知步骤"


def derive_current_phase(trace: List[Dict[str, Any]], is_completed: bool = False, has_error: bool = False) -> str:
    if has_error:
        return "当前阶段失败"

    if is_completed:
        return "处理完成"

    if not trace:
        return "正在分析问题"

    last_item = trace[-1]
    step_type = last_item.get("type")

    if step_type == "tool_call":
        tool_name = str(last_item.get("tool_name", ""))
        return TOOL_PHASE_LABELS.get(tool_name, "正在提取关键信息")

    if step_type == "parse_error":
        return "正在调整输出格式"

    if step_type == "final_answer":
        if str(last_item.get("network_policy_action", "")).strip() in {"skip_online_low_yield", "stop_after_online_failure"}:
            return "正在整理限制说明"
        return "正在生成答案"

    return "正在处理"


def build_trace_summary_rows(trace: List[Dict[str, Any]], is_running: bool) -> List[str]:
    rows: List[str] = []

    for item in trace:
        step = item.get("step", "?")
        status_text = "已完成"
        if item.get("type") == "tool_call":
            evidence = item.get("evidence") or {}
            structured_payload = evidence.get("structured_payload") or {}
            if str(structured_payload.get("tool_status", "")).strip() == "temporary_failure":
                status_text = "已失败"
        rows.append("Step {} · {} · {}".format(step, status_text, describe_trace_step(item)))

    if is_running:
        if not trace:
            rows.append("Step 0 · 进行中 · 正在分析问题")
        else:
            current_step = len(trace) + 1
            rows.append("Step {} · 进行中 · {}".format(current_step, derive_current_phase(trace)))

    return rows


def build_trace_summary_text(metadata: Dict[str, Any]) -> str:
    trace = metadata.get("trace") or []
    if not isinstance(trace, list) or not trace:
        return "本轮未记录到可展示的执行过程。"

    tool_steps = [item for item in trace if item.get("type") == "tool_call"]
    tool_labels = [describe_trace_step(item) for item in tool_steps]
    simplified_labels: List[str] = []
    for label in tool_labels:
        if label not in simplified_labels:
            simplified_labels.append(label)

    summary_text = "共执行 {} 步".format(len(trace))
    if metadata.get("partial_success"):
        return summary_text + "，部分步骤失败后已降级返回"
    if metadata.get("degraded_answer"):
        return summary_text + "，已基于现有证据降级返回"
    if simplified_labels:
        if len(simplified_labels) == 1:
            summary_text += "，已完成 {} 与答案生成".format(simplified_labels[0])
        else:
            summary_text += "，已完成 {} 等步骤".format("、".join(simplified_labels[:2]))
    else:
        summary_text += "，已完成答案生成"
    return summary_text


def build_trace_panel_payload(metadata: Dict[str, Any], *, is_running: bool = False) -> Dict[str, Any]:
    trace = metadata.get("trace") or []
    normalized_trace = trace if isinstance(trace, list) else []
    return {
        "summary_text": build_trace_summary_text(metadata),
        "rows": build_trace_summary_rows(normalized_trace, is_running=is_running),
        "tool_count": int(metadata.get("tool_count", 0) or 0),
        "failure_details": extract_failure_details_from_trace(normalized_trace),
    }


def normalize_failure_details(details: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    normalized = {
        "provider": str((details or {}).get("provider", "") or "").strip(),
        "stage": str((details or {}).get("stage", "") or "").strip(),
        "model": str((details or {}).get("model", "") or "").strip(),
        "timeout_seconds": float((details or {}).get("timeout_seconds", 0.0) or 0.0),
        "error_kind": str((details or {}).get("error_kind", "") or "").strip(),
        "error_text": str((details or {}).get("error_text", "") or "").strip(),
        "retry_count": int((details or {}).get("retry_count", 0) or 0),
        "latency_seconds": float((details or {}).get("latency_seconds", 0.0) or 0.0),
    }
    if not any(normalized.values()):
        return None
    return normalized


def extract_trace_failure_details(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    evidence = item.get("evidence") or {}
    structured_payload = evidence.get("structured_payload") or {}
    evidence_payload = structured_payload.get("evidence_payload") or {}
    latency_breakdown = item.get("latency_breakdown") or structured_payload.get("latency_breakdown") or {}
    return normalize_failure_details(
        {
            "provider": (
                item.get("provider")
                or structured_payload.get("provider")
                or evidence_payload.get("provider")
                or ""
            ),
            "stage": (
                item.get("stage")
                or structured_payload.get("stage")
                or evidence_payload.get("stage")
                or ""
            ),
            "model": (
                item.get("model")
                or structured_payload.get("model")
                or evidence_payload.get("model")
                or ""
            ),
            "timeout_seconds": (
                item.get("timeout_seconds")
                or structured_payload.get("timeout_seconds")
                or evidence_payload.get("timeout_seconds")
                or 0.0
            ),
            "error_kind": (
                item.get("error_kind")
                or structured_payload.get("error_kind")
                or evidence_payload.get("error_kind")
                or ""
            ),
            "error_text": (
                item.get("error_text")
                or structured_payload.get("error_text")
                or evidence_payload.get("error_text")
                or ""
            ),
            "retry_count": (
                item.get("retry_count")
                or structured_payload.get("retry_count")
                or evidence_payload.get("retry_count")
                or 0
            ),
            "latency_seconds": (
                item.get("latency_seconds")
                or structured_payload.get("latency_seconds")
                or evidence_payload.get("latency_seconds")
                or latency_breakdown.get("tool_model_latency")
                or item.get("tool_total_latency")
                or 0.0
            ),
        }
    )


def extract_failure_details_from_trace(trace: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    final_trace = next((item for item in reversed(trace) if item.get("type") == "final_answer"), {})
    normalized_final_details = normalize_failure_details(final_trace.get("failure_details") or {})
    if normalized_final_details:
        return normalized_final_details

    for item in reversed(trace):
        normalized_item_details = extract_trace_failure_details(item)
        if normalized_item_details and (
            normalized_item_details.get("error_kind") or normalized_item_details.get("error_text")
        ):
            return normalized_item_details

    return None


def build_agent_metadata(session_agent: Any) -> Dict[str, Any]:
    trace = list(getattr(session_agent, "last_run_trace", []))
    final_trace = next((item for item in reversed(trace) if item.get("type") == "final_answer"), {})
    return {
        "trace": trace,
        "citations": list(getattr(session_agent, "last_run_citations", [])),
        "evidence_groups": list(getattr(session_agent, "last_run_evidence_groups", [])),
        "parse_error_count": int(getattr(session_agent, "last_run_parse_error_count", 0) or 0),
        "memory_message_count": len(getattr(getattr(session_agent, "memory", None), "get_messages", lambda: [])()),
        "tool_count": sum(1 for item in trace if item.get("type") == "tool_call"),
        "final_answer": getattr(session_agent, "last_run_final_answer", None),
        "degraded_answer": bool(final_trace.get("degraded_answer")),
        "partial_success": bool(final_trace.get("partial_success")),
        "failed_tool_count": int(final_trace.get("failed_tool_count", 0) or 0),
        "error_kind": str(final_trace.get("error_kind", "") or ""),
        "retry_count": int(final_trace.get("retry_count", 0) or 0),
        "failure_details": extract_failure_details_from_trace(trace),
    }


def build_assistant_message_payload(
    session_agent: Any,
    *,
    message_id: int,
    answer: Any = None,
    error_text: Optional[str] = None,
) -> Dict[str, Any]:
    metadata = build_agent_metadata(session_agent)

    if error_text is not None:
        answer_body = ERROR_ANSWER_FALLBACK
    elif not isinstance(answer, str):
        answer_body = EMPTY_ANSWER_FALLBACK
    else:
        answer_body = split_answer_and_reference_block(answer)
        if not answer_body:
            answer_body = EMPTY_ANSWER_FALLBACK

    metadata["answer_body"] = answer_body
    reference_items = build_reference_items(metadata)
    answer_blocks = build_answer_reference_blocks(answer_body, metadata)
    trace_summary = build_trace_panel_payload(metadata)

    return {
        "message_id": int(message_id),
        "role": "assistant",
        "content": answer_body,
        "metadata": metadata,
        "answer_blocks": answer_blocks,
        "reference_items": reference_items,
        "trace_summary": trace_summary,
        "error_text": error_text,
    }


def build_user_message_payload(*, message_id: int, content: str) -> Dict[str, Any]:
    return {
        "message_id": int(message_id),
        "role": "user",
        "content": str(content or "").strip(),
    }
