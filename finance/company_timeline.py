"""Company announcement timeline aggregation for the React sidebar."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_ROOT = PROJECT_ROOT / "data" / "finance_reports"
ANNOUNCEMENTS_MANIFEST_RELATIVE = Path("manifests") / "announcements_master.jsonl"
EVENTS_NORMALIZED_RELATIVE = Path("normalized") / "events_normalized.jsonl"
PARSED_ROOT_RELATIVE = Path("parsed")

SHORT_SUMMARY_MAX_CHARS = 92
PAGE_TEXT_EXCLUDE_TOKENS = (
    "证券代码",
    "证券简称",
    "公告编号",
    "本公司及董事会",
    "保证信息披露",
    "年度报告全文",
    "半年度报告全文",
    "季度报告全文",
    "目录",
)


def resolve_data_root(data_root: Optional[Path | str] = None) -> Path:
    return Path(data_root).resolve() if data_root is not None else DEFAULT_DATA_ROOT.resolve()


def clear_company_timeline_caches() -> None:
    load_announcements.cache_clear()
    load_events_by_announcement.cache_clear()
    load_units_by_announcement.cache_clear()


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _normalize_space(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _clean_announcement_title(title: str, company_name: str) -> str:
    cleaned_title = _normalize_space(title)
    cleaned_company = _normalize_space(company_name)
    if not cleaned_company:
        return cleaned_title

    if cleaned_title.startswith(cleaned_company):
        remainder = cleaned_title[len(cleaned_company) :].lstrip("：: -")
        if remainder:
            return remainder
    return cleaned_title


def _build_summary(text: str) -> str:
    cleaned = _normalize_space(text)
    if len(cleaned) <= SHORT_SUMMARY_MAX_CHARS:
        return cleaned
    return cleaned[: SHORT_SUMMARY_MAX_CHARS - 3].rstrip() + "..."


def _parse_page_number(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        match = re.search(r"\d+", str(value))
        return int(match.group()) if match else None


def _build_evidence(unit_id: Any, page_number: Any, quote_text: Any) -> Optional[Dict[str, Any]]:
    normalized_unit_id = _normalize_space(unit_id)
    normalized_quote_text = _normalize_space(quote_text)
    normalized_page_number = _parse_page_number(page_number)
    if not normalized_unit_id or not normalized_quote_text or normalized_page_number is None:
        return None
    return {
        "unit_id": normalized_unit_id,
        "page_number": normalized_page_number,
        "quote_text": normalized_quote_text,
    }


def _has_runtime_data(data_root: Path) -> bool:
    manifest_path = data_root / ANNOUNCEMENTS_MANIFEST_RELATIVE
    events_path = data_root / EVENTS_NORMALIZED_RELATIVE
    parsed_root = data_root / PARSED_ROOT_RELATIVE
    return manifest_path.exists() or events_path.exists() or parsed_root.exists()


def _cache_key(data_root: Path) -> str:
    return str(data_root.resolve())


@lru_cache(maxsize=1)
def load_announcements(data_root_key: str) -> List[Dict[str, Any]]:
    data_root = Path(data_root_key)
    return _read_jsonl(data_root / ANNOUNCEMENTS_MANIFEST_RELATIVE)


@lru_cache(maxsize=1)
def load_events_by_announcement(data_root_key: str) -> Dict[str, List[Dict[str, Any]]]:
    data_root = Path(data_root_key)
    events_by_announcement: Dict[str, List[Dict[str, Any]]] = {}
    for event in _read_jsonl(data_root / EVENTS_NORMALIZED_RELATIVE):
        announcement_id = _normalize_space(event.get("announcement_id"))
        if not announcement_id:
            continue
        events_by_announcement.setdefault(announcement_id, []).append(event)
    return events_by_announcement


@lru_cache(maxsize=1)
def load_units_by_announcement(data_root_key: str) -> Dict[str, List[Dict[str, Any]]]:
    data_root = Path(data_root_key)
    units_by_announcement: Dict[str, List[Dict[str, Any]]] = {}
    parsed_root = data_root / PARSED_ROOT_RELATIVE
    if not parsed_root.exists():
        return units_by_announcement

    for units_path in sorted(parsed_root.glob("*/*/units.jsonl")):
        for unit in _read_jsonl(units_path):
            announcement_id = _normalize_space(unit.get("announcement_id"))
            if not announcement_id:
                continue
            units_by_announcement.setdefault(announcement_id, []).append(unit)
    return units_by_announcement


def _pick_primary_event(events: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not events:
        return None

    def sort_key(event: Dict[str, Any]) -> tuple[float, int, int]:
        confidence = float(event.get("confidence") or 0.0)
        evidence_page = _parse_page_number(event.get("evidence_page")) or 10_000
        quote_bonus = 0 if _normalize_space(event.get("evidence_text")) else 1
        return (-confidence, quote_bonus, evidence_page)

    return sorted(events, key=sort_key)[0]


def _build_event_detail(event: Dict[str, Any]) -> str:
    parts = [_normalize_space(event.get("event_summary"))]
    counterparty_name = _normalize_space(
        event.get("counterparty_name") or event.get("counterparty") or event.get("counterparty_name")
    )
    amount_text = _normalize_space(event.get("amount_text") or event.get("amount"))
    if counterparty_name:
        parts.append("交易对方：{}".format(counterparty_name))
    if amount_text:
        parts.append("金额：{}".format(amount_text))
    return _normalize_space(" ".join(part for part in parts if part))


def _is_candidate_detail_unit(unit: Dict[str, Any], announcement_title: str, company_name: str) -> bool:
    if str(unit.get("unit_type", "")).strip().lower() == "table":
        return False

    content = _normalize_space(unit.get("content"))
    if len(content) < 20:
        return False
    if any(token in content for token in PAGE_TEXT_EXCLUDE_TOKENS):
        return False
    if content == _normalize_space(announcement_title):
        return False
    if content == _clean_announcement_title(announcement_title, company_name):
        return False
    if re.fullmatch(r"[\dA-Za-z\-_/|（）()：:，。、“”‘’；;,.% ]+", content):
        return False
    return True


def _pick_detail_unit(units: List[Dict[str, Any]], announcement_title: str, company_name: str) -> Optional[Dict[str, Any]]:
    candidates = [
        unit
        for unit in units
        if _is_candidate_detail_unit(unit, announcement_title=announcement_title, company_name=company_name)
    ]
    if not candidates:
        return None

    def sort_key(unit: Dict[str, Any]) -> tuple[int, int, int, int]:
        page_number = _parse_page_number(unit.get("page_number")) or 10_000
        section_missing = 0 if _normalize_space(unit.get("section_title")) else 1
        content = _normalize_space(unit.get("content"))
        return (0 if page_number <= 3 else 1, section_missing, page_number, -len(content))

    return sorted(candidates, key=sort_key)[0]


def _build_item_from_event(announcement: Dict[str, Any], event: Dict[str, Any]) -> Dict[str, Any]:
    company_name = _normalize_space(announcement.get("company_name"))
    announcement_title = _normalize_space(announcement.get("announcement_title"))
    announcement_type = _normalize_space(announcement.get("announcement_type"))
    event_type = _normalize_space(event.get("standard_event_type") or event.get("event_type"))
    detail_text = _build_event_detail(event)
    if not detail_text:
        detail_text = _clean_announcement_title(announcement_title, company_name)

    return {
        "announcement_id": _normalize_space(announcement.get("announcement_id")),
        "announcement_title": announcement_title,
        "announcement_date": _normalize_space(announcement.get("announcement_date")),
        "announcement_type": announcement_type,
        "event_type": event_type or None,
        "type_label": event_type or announcement_type,
        "summary": _build_summary(detail_text),
        "detail_text": detail_text,
        "evidence": _build_evidence(
            event.get("evidence_unit_id"),
            event.get("evidence_page"),
            event.get("evidence_text"),
        ),
    }


def _build_item_from_units(announcement: Dict[str, Any], units: List[Dict[str, Any]]) -> Dict[str, Any]:
    company_name = _normalize_space(announcement.get("company_name"))
    announcement_title = _normalize_space(announcement.get("announcement_title"))
    announcement_type = _normalize_space(announcement.get("announcement_type"))
    detail_unit = _pick_detail_unit(units, announcement_title=announcement_title, company_name=company_name)

    if detail_unit is None:
        fallback_text = _clean_announcement_title(announcement_title, company_name)
        return {
            "announcement_id": _normalize_space(announcement.get("announcement_id")),
            "announcement_title": announcement_title,
            "announcement_date": _normalize_space(announcement.get("announcement_date")),
            "announcement_type": announcement_type,
            "event_type": None,
            "type_label": announcement_type,
            "summary": _build_summary(fallback_text),
            "detail_text": fallback_text,
            "evidence": None,
        }

    detail_text = _normalize_space(detail_unit.get("content"))
    return {
        "announcement_id": _normalize_space(announcement.get("announcement_id")),
        "announcement_title": announcement_title,
        "announcement_date": _normalize_space(announcement.get("announcement_date")),
        "announcement_type": announcement_type,
        "event_type": None,
        "type_label": announcement_type,
        "summary": _build_summary(detail_text),
        "detail_text": detail_text,
        "evidence": _build_evidence(
            detail_unit.get("unit_id"),
            detail_unit.get("page_number"),
            detail_unit.get("content"),
        ),
    }


def build_company_timeline_payload(company_name: str, data_root: Optional[Path | str] = None) -> Dict[str, Any]:
    resolved_root = resolve_data_root(data_root)
    runtime_available = _has_runtime_data(resolved_root)
    if not runtime_available:
        return {
            "company_name": company_name,
            "data_available": False,
            "empty_reason": "no_runtime_data",
            "items": [],
        }

    data_root_key = _cache_key(resolved_root)
    announcements = [
        item
        for item in load_announcements(data_root_key)
        if _normalize_space(item.get("company_name")) == _normalize_space(company_name)
    ]

    if not announcements:
        return {
            "company_name": company_name,
            "data_available": True,
            "empty_reason": "no_company_announcements",
            "items": [],
        }

    events_by_announcement = load_events_by_announcement(data_root_key)
    units_by_announcement = load_units_by_announcement(data_root_key)

    timeline_items: List[Dict[str, Any]] = []
    for announcement in sorted(
        announcements,
        key=lambda item: (
            _normalize_space(item.get("announcement_date")),
            _normalize_space(item.get("announcement_id")),
        ),
        reverse=True,
    ):
        announcement_id = _normalize_space(announcement.get("announcement_id"))
        primary_event = _pick_primary_event(events_by_announcement.get(announcement_id, []))
        if primary_event is not None:
            timeline_items.append(_build_item_from_event(announcement, primary_event))
            continue
        timeline_items.append(
            _build_item_from_units(
                announcement,
                units_by_announcement.get(announcement_id, []),
            )
        )

    return {
        "company_name": company_name,
        "data_available": True,
        "empty_reason": None,
        "items": timeline_items,
    }
