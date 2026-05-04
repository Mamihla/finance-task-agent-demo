"""金融工具适配层的公共辅助函数。"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from finance.runtime_overlay import (
    invalidate_runtime_overlay_caches,
    load_runtime_overlay_event_records,
    load_runtime_overlay_glossary_records,
    load_runtime_overlay_metric_records,
    load_runtime_overlay_normalized_metric_records,
)
from finance.stage2_config import STAGE1_STOCK_POOL
from finance.structured_extractor import EVENTS_NAME, METRICS_NAME, STRUCTURED_ROOT


PROJECT_ROOT = Path(__file__).resolve().parent.parent
FINANCE_DATA_ROOT = PROJECT_ROOT / "data" / "finance_reports"
PARSED_TABLES_ROOT = FINANCE_DATA_ROOT / "parsed_tables"
NORMALIZED_ROOT = FINANCE_DATA_ROOT / "normalized"
SUPPORTED_COMPANIES = list(STAGE1_STOCK_POOL.values())
METRICS_PATH = STRUCTURED_ROOT / METRICS_NAME
EVENTS_PATH = STRUCTURED_ROOT / EVENTS_NAME
METRICS_NORMALIZED_PATH = NORMALIZED_ROOT / "metrics_normalized.jsonl"
GLOSSARY_MASTER_PATH = NORMALIZED_ROOT / "glossary_terms_master.jsonl"


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


@lru_cache(maxsize=1)
def load_metric_records() -> List[Dict[str, Any]]:
    return load_jsonl(METRICS_PATH)


@lru_cache(maxsize=1)
def load_event_records() -> List[Dict[str, Any]]:
    return load_jsonl(EVENTS_PATH)


@lru_cache(maxsize=1)
def load_normalized_metric_records() -> List[Dict[str, Any]]:
    return load_jsonl(METRICS_NORMALIZED_PATH)


@lru_cache(maxsize=1)
def load_glossary_records() -> List[Dict[str, Any]]:
    if GLOSSARY_MASTER_PATH.exists():
        return load_jsonl(GLOSSARY_MASTER_PATH)

    records: List[Dict[str, Any]] = []
    for path in PARSED_TABLES_ROOT.rglob("glossary_terms.jsonl"):
        records.extend(load_jsonl(path))
    return records


def _dedupe_records(
    records: List[Dict[str, Any]],
    *,
    key_fields: List[str],
) -> List[Dict[str, Any]]:
    deduped: Dict[tuple[str, ...], Dict[str, Any]] = {}
    for record in records:
        key = tuple(str(record.get(field, "") or "").strip() for field in key_fields)
        deduped[key] = record
    return list(deduped.values())


@lru_cache(maxsize=1)
def load_all_metric_records() -> List[Dict[str, Any]]:
    return _dedupe_records(
        load_metric_records() + load_runtime_overlay_metric_records(),
        key_fields=["announcement_id", "metric_name", "evidence_unit_id"],
    )


@lru_cache(maxsize=1)
def load_all_normalized_metric_records() -> List[Dict[str, Any]]:
    return _dedupe_records(
        load_normalized_metric_records() + load_runtime_overlay_normalized_metric_records(),
        key_fields=["normalized_metric_id", "evidence_unit_id"],
    )


@lru_cache(maxsize=1)
def load_all_glossary_records() -> List[Dict[str, Any]]:
    return _dedupe_records(
        load_glossary_records() + load_runtime_overlay_glossary_records(),
        key_fields=["announcement_id", "term", "definition", "evidence_page"],
    )


@lru_cache(maxsize=1)
def load_all_event_records() -> List[Dict[str, Any]]:
    return _dedupe_records(
        load_event_records() + load_runtime_overlay_event_records(),
        key_fields=["event_id"],
    )


def invalidate_finance_tool_caches() -> None:
    load_metric_records.cache_clear()
    load_event_records.cache_clear()
    load_normalized_metric_records.cache_clear()
    load_glossary_records.cache_clear()
    load_all_metric_records.cache_clear()
    load_all_normalized_metric_records.cache_clear()
    load_all_glossary_records.cache_clear()
    load_all_event_records.cache_clear()
    invalidate_runtime_overlay_caches()


def build_followup_tool_payload(
    *,
    tool_name: str,
    planner_observation: str,
    retry_hint: str,
    tool_status: str = "local_data_missing",
    next_tool_hint: str = "online_annual_report_search",
    next_tool_query: str = "",
    retry_with_same_tool: bool = True,
    retry_query: str = "",
    blocking_reason: str = "local_data_missing",
    followup_triggered_by: str = "",
    cache_hit: Optional[bool] = None,
    selected_document_title: str = "",
    available_start_year: Optional[int] = None,
    available_end_year: Optional[int] = None,
    online_fetch_reason: str = "",
) -> str:
    cleaned_observation = str(planner_observation or "").strip()
    cleaned_retry_hint = str(retry_hint or "").strip()
    cleaned_next_tool_hint = str(next_tool_hint or "").strip()
    cleaned_next_tool_query = str(next_tool_query or "").strip()
    cleaned_retry_query = str(retry_query or "").strip()
    cleaned_blocking_reason = str(blocking_reason or "").strip() or str(tool_status or "").strip() or "local_data_missing"
    cleaned_followup_triggered_by = str(followup_triggered_by or "").strip() or str(tool_name or "").strip()
    cleaned_selected_document_title = str(selected_document_title or "").strip()
    cleaned_online_fetch_reason = str(online_fetch_reason or "").strip()
    payload = {
        "tool_name": str(tool_name or "").strip(),
        "success": False,
        "tool_status": str(tool_status or "").strip() or "local_data_missing",
        "planner_observation": cleaned_observation,
        "evidence_payload": {
            "tool_name": str(tool_name or "").strip(),
            "answer_text": cleaned_observation,
            "key_facts": [cleaned_observation] if cleaned_observation else [],
            "citations": [],
            "tool_status": str(tool_status or "").strip() or "local_data_missing",
            "retry_hint": cleaned_retry_hint,
            "next_tool_hint": cleaned_next_tool_hint,
            "next_tool_query": cleaned_next_tool_query,
            "requires_followup": True,
            "retry_with_same_tool": bool(retry_with_same_tool),
            "retry_query": cleaned_retry_query,
            "blocking_reason": cleaned_blocking_reason,
            "followup_triggered_by": cleaned_followup_triggered_by,
        },
        "retry_hint": cleaned_retry_hint,
        "next_tool_hint": cleaned_next_tool_hint,
        "next_tool_query": cleaned_next_tool_query,
        "requires_followup": True,
        "retry_with_same_tool": bool(retry_with_same_tool),
        "retry_query": cleaned_retry_query,
        "blocking_reason": cleaned_blocking_reason,
        "followup_triggered_by": cleaned_followup_triggered_by,
        "cache_hit": cache_hit,
        "selected_document_title": cleaned_selected_document_title,
        "available_start_year": available_start_year,
        "available_end_year": available_end_year,
        "online_fetch_reason": cleaned_online_fetch_reason,
    }
    return json.dumps(payload, ensure_ascii=False)


def find_company_mentions(query: str) -> List[str]:
    return [company for company in SUPPORTED_COMPANIES if company in query]


def extract_year(query: str) -> Optional[str]:
    match = re.search(r"(20\d{2})", query)
    return match.group(1) if match else None


def normalize_numeric_string(value: str) -> str:
    return value.replace(",", "").strip()


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def split_term_aliases(term: str) -> List[str]:
    parts = re.split(r"[、，,/（）()]+", str(term or ""))
    aliases = [part.strip() for part in parts if part.strip()]
    return aliases or [str(term or "").strip()]


def format_source(record: Dict[str, Any]) -> str:
    return "{title} | {date} | 第 {page} 页".format(
        title=record["announcement_title"],
        date=record["announcement_date"],
        page=record["evidence_page"],
    )


def company_scope_error(query: str) -> Optional[str]:
    mentions = find_company_mentions(query)
    if mentions:
        return None

    supported_text = "、".join(SUPPORTED_COMPANIES)
    if "特斯拉" in query or "苹果" in query or "英伟达" in query:
        return "当前仅支持股票池内公司：{}。".format(supported_text)

    return "请在问题中明确股票池内公司名称。当前支持：{}。".format(supported_text)
