"""Unified runtime overlay readers shared by finance tools and finance_rag."""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Dict, Iterable, List

from finance.online_annual_report_service import (
    load_online_glossary_records,
    load_online_metric_records,
    load_online_normalized_metric_records,
    load_runtime_units as load_online_annual_runtime_units,
)
from finance.online_event_notice_service import (
    load_online_event_records,
    load_online_event_units,
)

try:
    from finance.online_notice_search_service import load_online_notice_units
except Exception:  # pragma: no cover - optional during partial installs
    def load_online_notice_units() -> List[Dict[str, Any]]:
        return []


def _dedupe_records(
    records: Iterable[Dict[str, Any]],
    *,
    key_fields: List[str],
) -> List[Dict[str, Any]]:
    deduped: Dict[tuple[str, ...], Dict[str, Any]] = {}
    for record in records:
        key = tuple(str(record.get(field, "") or "").strip() for field in key_fields)
        deduped[key] = record
    return list(deduped.values())


def _matches_runtime_filters(record: Dict[str, Any], company_name: str, report_year: str) -> bool:
    if company_name and str(record.get("company_name", "")).strip() != company_name:
        return False
    if report_year:
        announcement_title = str(record.get("announcement_title", "")).strip()
        announcement_date = str(record.get("announcement_date", "")).strip()
        if report_year not in announcement_title and not announcement_date.startswith(report_year):
            return False
    return True


@lru_cache(maxsize=1)
def load_runtime_overlay_metric_records() -> List[Dict[str, Any]]:
    return _dedupe_records(
        load_online_metric_records(),
        key_fields=["announcement_id", "metric_name", "evidence_unit_id"],
    )


@lru_cache(maxsize=1)
def load_runtime_overlay_normalized_metric_records() -> List[Dict[str, Any]]:
    return _dedupe_records(
        load_online_normalized_metric_records(),
        key_fields=["normalized_metric_id", "evidence_unit_id"],
    )


@lru_cache(maxsize=1)
def load_runtime_overlay_glossary_records() -> List[Dict[str, Any]]:
    return _dedupe_records(
        load_online_glossary_records(),
        key_fields=["announcement_id", "term", "definition", "evidence_page"],
    )


@lru_cache(maxsize=1)
def load_runtime_overlay_event_records() -> List[Dict[str, Any]]:
    return _dedupe_records(
        load_online_event_records(),
        key_fields=["event_id"],
    )


@lru_cache(maxsize=128)
def load_runtime_units(company_name: str = "", report_year: str = "") -> List[Dict[str, Any]]:
    cleaned_company_name = str(company_name or "").strip()
    cleaned_report_year = str(report_year or "").strip()
    records = _dedupe_records(
        (
            list(load_online_annual_runtime_units(company_name=cleaned_company_name, report_year=cleaned_report_year))
            + list(load_online_event_units())
            + list(load_online_notice_units())
        ),
        key_fields=["unit_id"],
    )
    return [
        record
        for record in records
        if _matches_runtime_filters(record, cleaned_company_name, cleaned_report_year)
    ]


def invalidate_runtime_overlay_caches() -> None:
    load_runtime_overlay_metric_records.cache_clear()
    load_runtime_overlay_normalized_metric_records.cache_clear()
    load_runtime_overlay_glossary_records.cache_clear()
    load_runtime_overlay_event_records.cache_clear()
    load_runtime_units.cache_clear()


__all__ = [
    "invalidate_runtime_overlay_caches",
    "load_runtime_overlay_event_records",
    "load_runtime_overlay_glossary_records",
    "load_runtime_overlay_metric_records",
    "load_runtime_overlay_normalized_metric_records",
    "load_runtime_units",
]
