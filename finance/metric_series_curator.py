"""Curate multi-year annual-report metric series for chart rendering."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from finance.online_annual_report_service import load_online_normalized_metric_records
from finance.structured_extractor import (
    METRIC_DEBT_RATIO,
    METRIC_DEDUCTED_NET_PROFIT,
    METRIC_OPERATING_CASHFLOW,
    METRIC_PARENT_NET_PROFIT,
    METRIC_REVENUE,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent
NORMALIZED_ROOT = PROJECT_ROOT / "data" / "finance_reports" / "normalized"
CURATED_SERIES_NAME = "metric_series_curated.jsonl"
CURATED_REPORT_NAME = "metric_series_curated_report.json"
CURATED_SERIES_PATH = NORMALIZED_ROOT / CURATED_SERIES_NAME
CURATED_REPORT_PATH = NORMALIZED_ROOT / CURATED_REPORT_NAME
METRICS_NORMALIZED_PATH = NORMALIZED_ROOT / "metrics_normalized.jsonl"

NUMBER_PATTERN = re.compile(r"-?\d[\d,]*(?:\.\d+)?%?")
YEAR_PATTERN = re.compile(r"20\d{2}")
MIN_AMOUNT_ABS_VALUE = 100000.0

DEFAULT_TREND_METRICS = [
    METRIC_REVENUE,
    METRIC_PARENT_NET_PROFIT,
    METRIC_DEDUCTED_NET_PROFIT,
    METRIC_OPERATING_CASHFLOW,
]
OPTIONAL_TREND_METRICS = [METRIC_DEBT_RATIO]
TREND_METRIC_ORDER = {
    metric_name: index
    for index, metric_name in enumerate(DEFAULT_TREND_METRICS + OPTIONAL_TREND_METRICS)
}
METRIC_ALIASES: Dict[str, List[str]] = {
    METRIC_REVENUE: ["营业收入"],
    METRIC_PARENT_NET_PROFIT: [
        "归母净利润",
        "归属于上市公司股东的净利润",
        "净利润",
    ],
    METRIC_DEDUCTED_NET_PROFIT: [
        "扣非净利润",
        "归属于上市公司股东的扣除非经常性损益的净利润",
        "扣除非经常性损益后的净利润",
    ],
    METRIC_OPERATING_CASHFLOW: [
        "经营活动现金流",
        "经营活动产生的现金流量净额",
        "现金流量净额",
    ],
    METRIC_DEBT_RATIO: ["资产负债率"],
}


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(path: Path, items: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file_obj:
        for item in items:
            file_obj.write(json.dumps(item, ensure_ascii=False) + "\n")


def is_percent_metric(metric_name: str) -> bool:
    return metric_name == METRIC_DEBT_RATIO


def is_amount_metric(metric_name: str) -> bool:
    return not is_percent_metric(metric_name)


def is_supported_trend_metric(metric_name: str) -> bool:
    return metric_name in TREND_METRIC_ORDER


def normalize_numeric_token(value: str) -> str:
    return str(value or "").replace(",", "").replace("%", "").strip()


def parse_numeric_token(value: str) -> Optional[float]:
    text = normalize_numeric_token(value)
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def is_year_like(value: str, *, year: Optional[int] = None) -> bool:
    text = normalize_numeric_token(value)
    if not YEAR_PATTERN.fullmatch(text):
        return False
    if year is None:
        return True
    return text == str(year)


def is_annual_report_record(record: Dict[str, Any]) -> bool:
    title = str(record.get("announcement_title", "")).strip()
    return ("年度报告" in title) or ("年报" in title)


def metric_alias_match(record: Dict[str, Any]) -> bool:
    metric_name = str(record.get("standard_metric_name") or record.get("metric_name") or "").strip()
    normalized_evidence = normalize_text(record.get("evidence_text", ""))
    return any(normalize_text(alias) in normalized_evidence for alias in METRIC_ALIASES.get(metric_name, []))


def is_unit_compatible(metric_name: str, unit_text: str) -> bool:
    unit = str(unit_text or "").strip()
    if is_percent_metric(metric_name):
        return unit == "%"
    return unit in {"元", "千元"}


def looks_like_growth_rate_token(token: str, metric_name: str) -> bool:
    if is_percent_metric(metric_name):
        return False
    if str(token or "").strip().endswith("%"):
        return True
    numeric_value = parse_numeric_token(token)
    if numeric_value is None:
        return False
    return abs(numeric_value) <= 1000.0


def is_valid_point_value(value_text: str, metric_name: str, *, year: int) -> bool:
    text = str(value_text or "").strip()
    if not text:
        return False
    if is_year_like(text, year=year):
        return False

    numeric_value = parse_numeric_token(text)
    if numeric_value is None:
        return False

    if is_percent_metric(metric_name):
        return text.endswith("%") and abs(numeric_value) <= 100.0

    if text.endswith("%"):
        return False
    return abs(numeric_value) >= MIN_AMOUNT_ABS_VALUE


def extract_numeric_tokens(evidence_text: str) -> List[str]:
    return NUMBER_PATTERN.findall(str(evidence_text or ""))


def extract_series_value_tokens(record: Dict[str, Any]) -> List[str]:
    metric_name = str(record.get("standard_metric_name") or record.get("metric_name") or "").strip()
    tokens = extract_numeric_tokens(record.get("evidence_text", ""))
    if not tokens:
        return []

    if is_percent_metric(metric_name):
        percent_tokens = [token for token in tokens if token.endswith("%")]
        if percent_tokens:
            return percent_tokens[:3]
        return []

    if len(tokens) >= 4 and looks_like_growth_rate_token(tokens[2], metric_name):
        candidate_tokens = [tokens[0], tokens[1], tokens[3]]
    else:
        candidate_tokens = list(tokens)

    filtered_tokens = [token for token in candidate_tokens if not token.endswith("%")]
    return filtered_tokens[:3]


def build_source_ref_id(record: Dict[str, Any], year: int) -> str:
    return "{announcement_id}::{metric_name}::{year}".format(
        announcement_id=record["announcement_id"],
        metric_name=record["standard_metric_name"],
        year=year,
    )


def build_source_text(record: Dict[str, Any]) -> str:
    return "{company_name} | {announcement_title} | {announcement_date} | 第 {page_number} 页".format(
        company_name=record["company_name"],
        announcement_title=record["announcement_title"],
        announcement_date=record["announcement_date"],
        page_number=record["evidence_page"],
    )


def score_candidate_record(record: Dict[str, Any], value_count: int) -> int:
    source_layer = str(record.get("source_layer", "")).strip()
    score = 0

    if source_layer == "table_row":
        score += 120
    elif source_layer == "paragraph_unit":
        score += 80
    else:
        score += 10

    if source_layer == "stage6_fallback":
        score -= 200

    if metric_alias_match(record):
        score += 20

    if value_count >= 3:
        score += 30
    elif value_count == 2:
        score += 10

    if is_unit_compatible(str(record.get("standard_metric_name", "")), str(record.get("unit_normalized", ""))):
        score += 10

    confidence = float(record.get("confidence", 0.0) or 0.0)
    score += int(round(confidence * 10))

    page_number = int(record.get("evidence_page", 0) or 0)
    if page_number > 0 and page_number <= 20:
        score += 5

    return score


def build_point_candidates(record: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    reasons: List[str] = []
    metric_name = str(record.get("standard_metric_name") or record.get("metric_name") or "").strip()
    if not is_supported_trend_metric(metric_name):
        return [], ["unsupported_metric"]
    if not is_annual_report_record(record):
        return [], ["not_annual_report"]
    if str(record.get("source_layer", "")).strip() == "stage6_fallback":
        return [], ["fallback_source_layer"]
    if not metric_alias_match(record):
        return [], ["metric_alias_missing"]
    if not is_unit_compatible(metric_name, str(record.get("unit_normalized", ""))):
        return [], ["unit_incompatible"]

    try:
        base_year = int(str(record.get("period_year", "")).strip())
    except ValueError:
        return [], ["period_year_invalid"]

    value_tokens = extract_series_value_tokens(record)
    if not value_tokens:
        return [], ["series_values_missing"]

    base_score = score_candidate_record(record, len(value_tokens))
    candidates: List[Dict[str, Any]] = []
    for offset, value_text in enumerate(value_tokens[:3]):
        point_year = base_year - offset
        if not is_valid_point_value(value_text, metric_name, year=point_year):
            reasons.append("invalid_point_value")
            continue

        numeric_value = parse_numeric_token(value_text)
        if numeric_value is None:
            reasons.append("point_parse_failed")
            continue

        source_ref_id = build_source_ref_id(record, point_year)
        candidates.append(
            {
                "point_id": "{stock_code}::{metric_name}::{year}".format(
                    stock_code=record["stock_code"],
                    metric_name=metric_name,
                    year=point_year,
                ),
                "series_key": "{stock_code}::{metric_name}".format(
                    stock_code=record["stock_code"],
                    metric_name=metric_name,
                ),
                "metric_name": metric_name,
                "metric_label": metric_name,
                "company_name": record["company_name"],
                "stock_code": record["stock_code"],
                "year": str(point_year),
                "year_int": point_year,
                "value_raw": str(value_text),
                "value_numeric": numeric_value,
                "value_display": str(value_text),
                "unit": str(record.get("unit_normalized", "")).strip(),
                "announcement_id": record["announcement_id"],
                "announcement_title": record["announcement_title"],
                "announcement_date": record["announcement_date"],
                "page_number": int(record["evidence_page"]),
                "evidence_unit_id": str(record.get("evidence_unit_id", "")).strip(),
                "evidence_text": str(record.get("evidence_text", "")).strip(),
                "source_layer": str(record.get("source_layer", "")).strip(),
                "source_ref_id": source_ref_id,
                "source_text": build_source_text(record),
                "content_preview": str(record.get("evidence_text", "")).strip()[:320],
                "selection_score": base_score - (offset * 2),
            }
        )

    if not candidates:
        return [], reasons or ["candidate_points_empty"]
    return candidates, reasons


def dedupe_best_points(records: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Counter]:
    rejection_counter: Counter = Counter()
    grouped_candidates: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)

    for record in records:
        candidates, reasons = build_point_candidates(record)
        if not candidates:
            rejection_counter.update(reasons or ["record_rejected"])
            continue
        grouped_candidates[(record["stock_code"], record["standard_metric_name"], record["period_year"])].extend(candidates)

    best_by_point_key: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for candidates in grouped_candidates.values():
        for candidate in candidates:
            point_key = (candidate["stock_code"], candidate["metric_name"], candidate["year"])
            current = best_by_point_key.get(point_key)
            candidate_date = datetime.strptime(candidate["announcement_date"], "%Y-%m-%d")
            if current is None:
                best_by_point_key[point_key] = candidate
                continue

            current_date = datetime.strptime(current["announcement_date"], "%Y-%m-%d")
            if (candidate["selection_score"], candidate_date) > (current["selection_score"], current_date):
                best_by_point_key[point_key] = candidate

    return sorted(
        best_by_point_key.values(),
        key=lambda item: (
            item["company_name"],
            TREND_METRIC_ORDER.get(item["metric_name"], 999),
            int(item["year"]),
        ),
    ), rejection_counter


def compute_longest_consecutive_years(years: List[int]) -> int:
    if not years:
        return 0
    unique_years = sorted(set(years))
    longest = 1
    current = 1
    for index in range(1, len(unique_years)):
        if unique_years[index] == unique_years[index - 1] + 1:
            current += 1
        else:
            current = 1
        longest = max(longest, current)
    return longest


def build_series_records(points: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped_points: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for point in points:
        grouped_points[(point["stock_code"], point["metric_name"])].append(point)

    series_records: List[Dict[str, Any]] = []
    for (stock_code, metric_name), metric_points in grouped_points.items():
        metric_points.sort(key=lambda item: int(item["year"]))
        years = [int(item["year"]) for item in metric_points]
        company_name = metric_points[0]["company_name"]
        unit = metric_points[0]["unit"]
        source_refs = [
            {
                "source_ref_id": point["source_ref_id"],
                "metric_name": metric_name,
                "year": point["year"],
                "announcement_id": point["announcement_id"],
                "announcement_title": point["announcement_title"],
                "announcement_date": point["announcement_date"],
                "page_number": point["page_number"],
                "source_text": point["source_text"],
                "content_preview": point["content_preview"],
                "evidence_unit_id": point["evidence_unit_id"],
            }
            for point in metric_points
        ]
        series_records.append(
            {
                "series_id": "{stock_code}::{metric_name}".format(
                    stock_code=stock_code,
                    metric_name=metric_name,
                ),
                "stock_code": stock_code,
                "company_name": company_name,
                "metric_name": metric_name,
                "metric_label": metric_name,
                "metric_order": TREND_METRIC_ORDER.get(metric_name, 999),
                "unit": unit,
                "default_enabled": metric_name in DEFAULT_TREND_METRICS,
                "point_count": len(metric_points),
                "start_year": min(years),
                "end_year": max(years),
                "longest_consecutive_years": compute_longest_consecutive_years(years),
                "points": [
                    {
                        "year": point["year"],
                        "value_raw": point["value_raw"],
                        "value_numeric": point["value_numeric"],
                        "value_display": point["value_display"],
                        "unit": point["unit"],
                        "source_ref_id": point["source_ref_id"],
                        "announcement_id": point["announcement_id"],
                        "announcement_title": point["announcement_title"],
                        "announcement_date": point["announcement_date"],
                        "page_number": point["page_number"],
                    }
                    for point in metric_points
                ],
                "source_refs": source_refs,
            }
        )

    series_records.sort(
        key=lambda item: (
            item["company_name"],
            item["metric_order"],
        )
    )
    return series_records


def build_quality_report(series_records: List[Dict[str, Any]], rejection_counter: Counter) -> Dict[str, Any]:
    company_coverage: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"metrics": [], "eligible_metric_count": 0, "eligible_for_chart": False}
    )
    for series in series_records:
        company_name = series["company_name"]
        eligible = series["default_enabled"] and int(series["longest_consecutive_years"]) >= 3
        company_coverage[company_name]["metrics"].append(
            {
                "metric_name": series["metric_name"],
                "point_count": series["point_count"],
                "start_year": series["start_year"],
                "end_year": series["end_year"],
                "longest_consecutive_years": series["longest_consecutive_years"],
                "default_enabled": bool(series["default_enabled"]),
                "eligible_for_chart": eligible,
            }
        )
        if eligible:
            company_coverage[company_name]["eligible_metric_count"] += 1

    eligible_company_count = 0
    for summary in company_coverage.values():
        summary["metrics"].sort(key=lambda item: TREND_METRIC_ORDER.get(item["metric_name"], 999))
        summary["eligible_for_chart"] = summary["eligible_metric_count"] >= 2
        if summary["eligible_for_chart"]:
            eligible_company_count += 1

    return {
        "series_record_count": len(series_records),
        "eligible_company_count": eligible_company_count,
        "rejection_reason_distribution": dict(rejection_counter),
        "default_metrics": list(DEFAULT_TREND_METRICS),
        "company_coverage": dict(sorted(company_coverage.items())),
    }


def build_metric_series_curated(records: Optional[List[Dict[str, Any]]] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    normalized_records = list(records) if records is not None else read_jsonl(METRICS_NORMALIZED_PATH)
    normalized_records = [
        record
        for record in normalized_records
        if is_supported_trend_metric(str(record.get("standard_metric_name", "")).strip())
    ]
    best_points, rejection_counter = dedupe_best_points(normalized_records)
    series_records = build_series_records(best_points)
    report = build_quality_report(series_records, rejection_counter)
    return series_records, report


def rebuild_metric_series_curated() -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    series_records, report = build_metric_series_curated()
    write_jsonl(CURATED_SERIES_PATH, series_records)
    write_json(CURATED_REPORT_PATH, report)
    load_metric_series_curated.cache_clear()
    load_metric_series_report.cache_clear()
    load_runtime_metric_series_curated.cache_clear()
    return series_records, report


@lru_cache(maxsize=1)
def load_metric_series_curated() -> List[Dict[str, Any]]:
    if CURATED_SERIES_PATH.exists():
        return read_jsonl(CURATED_SERIES_PATH)
    series_records, _ = rebuild_metric_series_curated()
    return series_records


@lru_cache(maxsize=1)
def load_metric_series_report() -> Dict[str, Any]:
    if CURATED_REPORT_PATH.exists():
        return json.loads(CURATED_REPORT_PATH.read_text(encoding="utf-8"))
    _, report = rebuild_metric_series_curated()
    return report


@lru_cache(maxsize=1)
def load_runtime_metric_series_curated() -> List[Dict[str, Any]]:
    online_records = load_online_normalized_metric_records()
    if not online_records:
        return load_metric_series_curated()

    merged_records = read_jsonl(METRICS_NORMALIZED_PATH) + list(online_records)
    series_records, _ = build_metric_series_curated(records=merged_records)
    return series_records


def invalidate_runtime_metric_series_curated_cache() -> None:
    load_runtime_metric_series_curated.cache_clear()


if __name__ == "__main__":
    rebuild_metric_series_curated()
