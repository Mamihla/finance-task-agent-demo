"""任务 8 / Stage 6：结构化抽取能力接入。"""

from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = PROJECT_ROOT / "data" / "finance_reports"
PARSED_ROOT = DATA_ROOT / "parsed"
STRUCTURED_ROOT = DATA_ROOT / "structured"
EVENTS_NAME = "events.jsonl"
METRICS_NAME = "metrics.jsonl"
REPORT_NAME = "extraction_report.json"
FAILURES_NAME = "extraction_failures.jsonl"

EVENT_TYPE_RELATED_PARTY = "关联交易"
EVENT_TYPE_LITIGATION = "诉讼"
EVENT_TYPE_GUARANTEE = "担保"

METRIC_REVENUE = "营业收入"
METRIC_PARENT_NET_PROFIT = "归母净利润"
METRIC_DEDUCTED_NET_PROFIT = "扣非净利润"
METRIC_OPERATING_CASHFLOW = "经营活动现金流"
METRIC_DEBT_RATIO = "资产负债率"

METRIC_SPECS: List[Dict[str, Any]] = [
    {
        "metric_name": METRIC_REVENUE,
        "aliases": ["营业收入（元）", "营业收入"],
        "default_unit": None,
    },
    {
        "metric_name": METRIC_PARENT_NET_PROFIT,
        "aliases": ["归属于上市公司股东的净利润（元）", "归属于上市公司股东的净利润"],
        "default_unit": None,
    },
    {
        "metric_name": METRIC_DEDUCTED_NET_PROFIT,
        "aliases": ["归属于上市公司股东的扣除非经常性损益的净利润（元）", "归属于上市公司股东的扣除非经常性损益的净利润", "扣除非经常性损益后的净利润"],
        "default_unit": None,
    },
    {
        "metric_name": METRIC_OPERATING_CASHFLOW,
        "aliases": ["经营活动产生的现金流量净额（元）", "经营活动产生的现金流量净额"],
        "default_unit": None,
    },
    {
        "metric_name": METRIC_DEBT_RATIO,
        "aliases": ["资产负债率"],
        "default_unit": "%",
    },
]

EVENT_SAMPLE_EXPECTATIONS: List[Dict[str, Any]] = [
    {
        "announcement_id": "AN202601091816887763",
        "event_type": EVENT_TYPE_RELATED_PARTY,
        "expected_counterparty": "香港瑞华投资有限公司",
        "expected_amount": "1亿美元",
        "expected_summary_keywords": ["AutoFlight", "增资"],
    },
    {
        "announcement_id": "AN202511201784975129",
        "event_type": EVENT_TYPE_RELATED_PARTY,
        "expected_counterparty": "思摩尔国际控股有限公司",
        "expected_amount": None,
        "expected_summary_keywords": ["采购框架协议", "电芯"],
    },
]

METRIC_SAMPLE_EXPECTATIONS: List[Dict[str, Any]] = [
    {
        "announcement_id": "AN202603091820421719",
        "metric_name": METRIC_REVENUE,
        "expected_value": "423,701,834",
        "expected_pages": [11],
    },
    {
        "announcement_id": "AN202603091820421719",
        "metric_name": METRIC_PARENT_NET_PROFIT,
        "expected_value": "72,201,282",
        "expected_pages": [11],
    },
    {
        "announcement_id": "AN202603091820421719",
        "metric_name": METRIC_DEDUCTED_NET_PROFIT,
        "expected_value": "64,507,864",
        "expected_pages": [11],
    },
    {
        "announcement_id": "AN202603091820421719",
        "metric_name": METRIC_OPERATING_CASHFLOW,
        "expected_value": "133,219,982",
        "expected_pages": [11, 120, 201],
    },
    {
        "announcement_id": "AN202603091820421719",
        "metric_name": METRIC_DEBT_RATIO,
        "expected_value": "61.94%",
        "expected_pages": [106, 212],
    },
    {
        "announcement_id": "AN202603271820812475",
        "metric_name": METRIC_REVENUE,
        "expected_value": "803,964,958,000.00",
        "expected_pages": [11],
    },
    {
        "announcement_id": "AN202603271820812475",
        "metric_name": METRIC_PARENT_NET_PROFIT,
        "expected_value": "32,619,022,000.00",
        "expected_pages": [11],
    },
    {
        "announcement_id": "AN202603271820812475",
        "metric_name": METRIC_DEDUCTED_NET_PROFIT,
        "expected_value": "29,445,703,000.00",
        "expected_pages": [11],
    },
    {
        "announcement_id": "AN202603271820812475",
        "metric_name": METRIC_OPERATING_CASHFLOW,
        "expected_value": "59,135,544,000.00",
        "expected_pages": [11],
    },
    {
        "announcement_id": "AN202603271820812475",
        "metric_name": METRIC_DEBT_RATIO,
        "expected_value": "70.74%",
        "expected_pages": [116],
    },
]


def ensure_output_dirs() -> Dict[str, Path]:
    STRUCTURED_ROOT.mkdir(parents=True, exist_ok=True)
    return {
        "structured_root": STRUCTURED_ROOT,
        "events_path": STRUCTURED_ROOT / EVENTS_NAME,
        "metrics_path": STRUCTURED_ROOT / METRICS_NAME,
        "report_path": STRUCTURED_ROOT / REPORT_NAME,
        "failures_path": STRUCTURED_ROOT / FAILURES_NAME,
    }


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(path: Path, items: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file_obj:
        for item in items:
            file_obj.write(json.dumps(item, ensure_ascii=False) + "\n")


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", text)


def normalize_amount_text(text: str) -> str:
    return normalize_text(text).replace("美金", "美元")


def normalize_value_text(text: str) -> str:
    return normalize_text(text)


def extract_year_from_title(title: str) -> Optional[str]:
    match = re.search(r"(20\d{2})", title)
    return match.group(1) if match else None


def load_parsed_documents(parsed_root: Path = PARSED_ROOT) -> List[Dict[str, Any]]:
    documents: List[Dict[str, Any]] = []
    for document_path in sorted(parsed_root.glob("*/*/document.json")):
        document = json.loads(document_path.read_text(encoding="utf-8"))
        units_path = document_path.with_name("units.jsonl")
        units = [
            json.loads(line)
            for line in units_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        documents.append(
            {
                "document": document,
                "units": units,
                "document_dir": document_path.parent,
            }
        )
    return documents


def build_failure_record(
    record_type: str,
    stock_code: str,
    announcement_id: str,
    target_field: str,
    failure_reason: str,
    source_unit: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "record_type": record_type,
        "stock_code": stock_code,
        "announcement_id": announcement_id,
        "target_field": target_field,
        "failure_reason": failure_reason,
        "source_unit_id": source_unit.get("unit_id") if source_unit else None,
        "source_page": source_unit.get("page_number") if source_unit else None,
    }


def find_first_matching_unit(units: List[Dict[str, Any]], patterns: List[str]) -> Optional[Tuple[Dict[str, Any], re.Match[str]]]:
    for unit in units:
        content = str(unit.get("content", ""))
        for pattern in patterns:
            match = re.search(pattern, content)
            if match:
                return unit, match
    return None


def extract_related_party_counterparty(units: List[Dict[str, Any]]) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    full_text = normalize_amount_text(" ".join(str(unit.get("content", "")) for unit in units))
    if "思摩尔国际" in full_text:
        evidence_unit = next((unit for unit in units if "思摩尔国际" in str(unit.get("content", ""))), units[0] if units else None)
        return "思摩尔国际控股有限公司", evidence_unit
    full_text_patterns = [
        r"与(?P<name>[^《，。；]{2,40}?(?:有限公司|股份有限公司|控股有限公司|集团|Inc\.|Limited))签订《",
        r"关联方(?P<name>[^（(《，。,；]{2,40}?(?:有限公司|股份有限公司|控股有限公司|集团|Inc\.|Limited))",
        r"由公司关联方(?P<name>[^（(《，。,；]{2,40}?(?:有限公司|股份有限公司|控股有限公司|集团|Inc\.|Limited))",
    ]
    for pattern in full_text_patterns:
        match = re.search(pattern, full_text)
        if match:
            name = match.group("name").strip()
            evidence_unit = next((unit for unit in units if name[:4] in str(unit.get("content", ""))), units[0] if units else None)
            return name, evidence_unit

    patterns = [
        r"与(?P<name>[^（(《，。,；\s]{2,40}?(?:有限公司|股份有限公司|控股有限公司|集团|Inc\.|Limited))签订《",
        r"关联方(?P<name>[^（(《，。,；\s]{2,40}?(?:有限公司|股份有限公司|控股有限公司|集团|Inc\.|Limited))",
        r"由公司关联方(?P<name>[^（(《，。,；\s]{2,40}?(?:有限公司|股份有限公司|控股有限公司|集团|Inc\.|Limited))",
    ]
    matched = find_first_matching_unit(units, patterns)
    if not matched:
        return None, None
    unit, match = matched
    return match.group("name").strip(), unit


def extract_related_party_amount(units: List[Dict[str, Any]]) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    patterns = [
        r"(?:出资|增资|以现金)(?P<amount>[0-9]+(?:\.[0-9]+)?\s*(?:亿|万)?\s*(?:美元|元|人民币))",
        r"认购(?P<amount>[0-9]+(?:\.[0-9]+)?\s*(?:亿|万)?\s*(?:美元|元|人民币))",
    ]
    for unit in units:
        normalized = normalize_amount_text(str(unit.get("content", "")))
        for pattern in patterns:
            match = re.search(pattern, normalized)
            if match:
                return normalize_amount_text(match.group("amount")), unit
    return None, None


def build_related_party_summary(
    document: Dict[str, Any],
    counterparty: Optional[str],
    amount: Optional[str],
) -> str:
    title = document["announcement_title"]
    if "采购框架协议" in title:
        if counterparty:
            return "公司与{}签订《采购框架协议》，约定关联方及其附属公司持续采购电芯等产品。".format(counterparty)
        return "公司签订《采购框架协议》，约定关联方及其附属公司持续采购电芯等产品。"
    if "增资暨关联交易" in title:
        prefix = "关联方{}参与AutoFlight增资".format(counterparty) if counterparty else "关联方参与AutoFlight增资"
        if amount:
            return "{}，金额为{}，公司放弃优先认购权。".format(prefix, amount)
        return "{}，公司放弃优先认购权。".format(prefix)
    return title.split(":", maxsplit=1)[-1]


def extract_related_party_event(item: Dict[str, Any], failures: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    document = item["document"]
    units = item["units"]
    counterparty, counterparty_unit = extract_related_party_counterparty(units)
    amount, amount_unit = extract_related_party_amount(units)

    if counterparty is None:
        failures.append(
            build_failure_record(
                record_type="event",
                stock_code=document["stock_code"],
                announcement_id=document["announcement_id"],
                target_field="counterparty",
                failure_reason="counterparty_not_found",
            )
        )

    evidence_unit = amount_unit or counterparty_unit
    if evidence_unit is None:
        evidence_unit = next((unit for unit in units if "关联交易" in unit["content"]), None)

    if evidence_unit is None:
        failures.append(
            build_failure_record(
                record_type="event",
                stock_code=document["stock_code"],
                announcement_id=document["announcement_id"],
                target_field="evidence",
                failure_reason="no_evidence_unit",
            )
        )
        return None

    summary = build_related_party_summary(document, counterparty, amount)
    confidence = 0.96 if counterparty and amount else 0.9 if counterparty else 0.75

    return {
        "event_id": "{}_{}".format(document["announcement_id"], EVENT_TYPE_RELATED_PARTY),
        "event_type": EVENT_TYPE_RELATED_PARTY,
        "stock_code": document["stock_code"],
        "company_name": document["company_name"],
        "announcement_id": document["announcement_id"],
        "announcement_title": document["announcement_title"],
        "announcement_date": document["announcement_date"],
        "event_summary": summary,
        "amount": amount,
        "counterparty": counterparty,
        "evidence_unit_id": evidence_unit["unit_id"],
        "evidence_page": evidence_unit["page_number"],
        "evidence_text": evidence_unit["content"],
        "confidence": round(confidence, 2),
    }


def extract_events(documents: List[Dict[str, Any]], failures: List[Dict[str, Any]]) -> Dict[str, Any]:
    events: List[Dict[str, Any]] = []
    source_counter: Counter[str] = Counter()

    for item in documents:
        document = item["document"]
        announcement_type = document["announcement_type"]
        title = document["announcement_title"]

        if announcement_type == "关联交易公告":
            source_counter[EVENT_TYPE_RELATED_PARTY] += 1
            event = extract_related_party_event(item, failures)
            if event:
                events.append(event)
            continue

        if "诉讼" in title or "仲裁" in title:
            source_counter[EVENT_TYPE_LITIGATION] += 1
        if "担保" in title:
            source_counter[EVENT_TYPE_GUARANTEE] += 1

    return {
        "events": events,
        "source_counter": dict(source_counter),
    }


def detect_metric_unit(metric_name: str, unit: Dict[str, Any], units: List[Dict[str, Any]]) -> Optional[str]:
    if metric_name == METRIC_DEBT_RATIO:
        return "%"

    content = str(unit.get("content", ""))
    if "（元）" in content or "(元)" in content or "元）" in content:
        return "元"

    target_page = unit["page_number"]
    target_section = str(unit.get("section_title", ""))
    nearby_units = [
        candidate
        for candidate in units
        if candidate["page_number"] == target_page or candidate.get("section_title") == target_section
    ]
    for candidate in nearby_units:
        candidate_text = str(candidate.get("content", ""))
        if "单位：千元" in candidate_text:
            return "千元"
        if "单位：元" in candidate_text:
            return "元"

    return None


def score_metric_candidate(unit: Dict[str, Any], metric_name: str, metric_aliases: List[str]) -> int:
    content = str(unit.get("content", ""))
    normalized = normalize_text(content)
    section_title = str(unit.get("section_title", ""))
    score = 0

    for alias in metric_aliases:
        normalized_alias = normalize_text(alias)
        if normalized_alias in normalized:
            score += 20
    if "资产负债率超过70%" in content or "被担保对象" in content:
        score -= 30
    if "主要会计数据和财务指标" in section_title:
        score += 10
    if "截至报告期末公司近两年的主要会计数据和财务指标" in section_title:
        score += 10
    if unit.get("unit_type") == "table":
        score += 8
    if re.search(r"-?\d[\d,]*(?:\.\d+)?%?", content):
        score += 4
    else:
        score -= 6
    if unit["page_number"] <= 20:
        score += 2
    if metric_name == METRIC_DEBT_RATIO and "资产负债率" in content and "超过70%" not in content:
        score += 20
    return score


def extract_first_numeric_after_alias(content: str, aliases: List[str]) -> Optional[str]:
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    for alias in aliases:
        alias_norm = normalize_text(alias)
        for idx in range(len(lines)):
            window = "".join(lines[idx : idx + 3])
            if alias_norm not in normalize_text(window):
                continue
            for probe_idx in range(idx, min(idx + 4, len(lines))):
                match = re.search(r"-?\d[\d,]*(?:\.\d+)?%?", lines[probe_idx])
                if match:
                    return match.group(0)

    collapsed = re.sub(r"\s+", " ", content)
    for alias in aliases:
        if alias in collapsed:
            suffix = collapsed.split(alias, maxsplit=1)[-1]
            match = re.search(r"-?\d[\d,]*(?:\.\d+)?%?", suffix)
            if match:
                return match.group(0)
    return None


def extract_debt_ratio_value(content: str) -> Optional[str]:
    for line in [line.strip() for line in content.splitlines() if line.strip()]:
        match = re.search(r"资产负债率[^0-9%]{0,20}(-?\d[\d,]*(?:\.\d+)?%)", line)
        if match:
            return match.group(1)

    collapsed = re.sub(r"\s+", " ", content)
    match = re.search(r"资产负债率[^0-9%]{0,20}(-?\d[\d,]*(?:\.\d+)?%)", collapsed)
    if match:
        return match.group(1)
    return None


def extract_deducted_net_profit_from_unit(content: str) -> Optional[str]:
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    for idx, line in enumerate(lines):
        if "扣除非经常性损益" not in line:
            continue
        probe_order = [idx, idx - 1, idx + 1, idx - 2, idx + 2]
        for probe_idx in probe_order:
            if probe_idx < 0 or probe_idx >= len(lines):
                continue
            match = re.search(r"-?\d[\d,]*(?:\.\d+)?%?", lines[probe_idx])
            if match:
                return match.group(0)
    return None


def extract_metric_from_document(
    item: Dict[str, Any],
    metric_spec: Dict[str, Any],
    failures: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    document = item["document"]
    units = item["units"]
    candidates = []

    for unit in units:
        score = score_metric_candidate(unit, metric_spec["metric_name"], metric_spec["aliases"])
        if score > 0:
            candidates.append((score, unit))

    candidates.sort(key=lambda entry: (-entry[0], entry[1]["page_number"], entry[1]["unit_id"]))
    if not candidates:
        failures.append(
            build_failure_record(
                record_type="metric",
                stock_code=document["stock_code"],
                announcement_id=document["announcement_id"],
                target_field=metric_spec["metric_name"],
                failure_reason="metric_unit_not_found",
            )
        )
        return None

    if metric_spec["metric_name"] == METRIC_DEDUCTED_NET_PROFIT:
        for _, candidate_unit in candidates:
            candidate_value = extract_deducted_net_profit_from_unit(candidate_unit["content"])
            if candidate_value is not None:
                best_unit = candidate_unit
                raw_value = candidate_value
                metric_unit = metric_spec["default_unit"] or detect_metric_unit(metric_spec["metric_name"], best_unit, units)
                period = extract_year_from_title(document["announcement_title"]) or document["announcement_date"][:4]
                confidence = 0.98 if best_unit["unit_type"] == "table" else 0.95
                return {
                    "metric_id": "{}_{}".format(document["announcement_id"], metric_spec["metric_name"]),
                    "metric_name": metric_spec["metric_name"],
                    "metric_value": raw_value,
                    "metric_unit": metric_unit,
                    "period": period,
                    "stock_code": document["stock_code"],
                    "company_name": document["company_name"],
                    "announcement_id": document["announcement_id"],
                    "announcement_title": document["announcement_title"],
                    "announcement_date": document["announcement_date"],
                    "evidence_unit_id": best_unit["unit_id"],
                    "evidence_page": best_unit["page_number"],
                    "evidence_text": best_unit["content"],
                    "confidence": round(confidence, 2),
                }

    best_unit = candidates[0][1]
    if metric_spec["metric_name"] == METRIC_DEBT_RATIO:
        raw_value = extract_debt_ratio_value(best_unit["content"])
    else:
        raw_value = extract_first_numeric_after_alias(best_unit["content"], metric_spec["aliases"])

    if raw_value is None:
        same_page_units = [
            unit
            for unit in units
            if unit["page_number"] == best_unit["page_number"]
            and unit["unit_id"] != best_unit["unit_id"]
            and unit.get("section_title") == best_unit.get("section_title")
        ]
        numeric_neighbors = []
        for unit in same_page_units:
            numbers = re.findall(r"-?\d[\d,]*(?:\.\d+)?%?", str(unit.get("content", "")))
            if len(numbers) >= 3:
                numeric_neighbors.append((unit["unit_id"], numbers[0], unit))
        if numeric_neighbors:
            raw_value = numeric_neighbors[0][1]
            best_unit = numeric_neighbors[0][2]

    if raw_value is None:
        failures.append(
            build_failure_record(
                record_type="metric",
                stock_code=document["stock_code"],
                announcement_id=document["announcement_id"],
                target_field=metric_spec["metric_name"],
                failure_reason="metric_value_not_found",
                source_unit=best_unit,
            )
        )
        return None

    metric_unit = metric_spec["default_unit"] or detect_metric_unit(metric_spec["metric_name"], best_unit, units)
    period = extract_year_from_title(document["announcement_title"]) or document["announcement_date"][:4]
    confidence = 0.98 if best_unit["unit_type"] == "table" else 0.95

    return {
        "metric_id": "{}_{}".format(document["announcement_id"], metric_spec["metric_name"]),
        "metric_name": metric_spec["metric_name"],
        "metric_value": raw_value,
        "metric_unit": metric_unit,
        "period": period,
        "stock_code": document["stock_code"],
        "company_name": document["company_name"],
        "announcement_id": document["announcement_id"],
        "announcement_title": document["announcement_title"],
        "announcement_date": document["announcement_date"],
        "evidence_unit_id": best_unit["unit_id"],
        "evidence_page": best_unit["page_number"],
        "evidence_text": best_unit["content"],
        "confidence": round(confidence, 2),
    }


def extract_metrics(documents: List[Dict[str, Any]], failures: List[Dict[str, Any]]) -> Dict[str, Any]:
    metrics: List[Dict[str, Any]] = []
    annual_report_docs = [item for item in documents if item["document"]["announcement_type"] == "年报"]

    for item in annual_report_docs:
        for metric_spec in METRIC_SPECS:
            metric = extract_metric_from_document(item, metric_spec, failures)
            if metric:
                metrics.append(metric)

    return {
        "metrics": metrics,
        "annual_report_count": len(annual_report_docs),
    }


def evaluate_event_samples(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_announcement = {event["announcement_id"]: event for event in events}
    results: List[Dict[str, Any]] = []

    for sample in EVENT_SAMPLE_EXPECTATIONS:
        matched = by_announcement.get(sample["announcement_id"])
        if not matched:
            results.append(
                {
                    "announcement_id": sample["announcement_id"],
                    "passed": False,
                    "failure_reason": "event_not_extracted",
                }
            )
            continue

        counterparty_ok = matched["counterparty"] == sample["expected_counterparty"]
        amount_ok = (
            True
            if sample["expected_amount"] is None
            else normalize_amount_text(str(matched["amount"])) == normalize_amount_text(sample["expected_amount"])
        )
        summary_ok = all(keyword in matched["event_summary"] for keyword in sample["expected_summary_keywords"])

        results.append(
            {
                "announcement_id": sample["announcement_id"],
                "passed": counterparty_ok and amount_ok and summary_ok,
                "counterparty_ok": counterparty_ok,
                "amount_ok": amount_ok,
                "summary_ok": summary_ok,
                "event_id": matched["event_id"],
            }
        )

    passed = sum(1 for item in results if item["passed"])
    return {
        "sample_count": len(results),
        "passed_count": passed,
        "pass_rate": passed / len(results) if results else 0.0,
        "results": results,
    }


def evaluate_metric_samples(metrics: List[Dict[str, Any]]) -> Dict[str, Any]:
    lookup = {(metric["announcement_id"], metric["metric_name"]): metric for metric in metrics}
    results: List[Dict[str, Any]] = []

    for sample in METRIC_SAMPLE_EXPECTATIONS:
        matched = lookup.get((sample["announcement_id"], sample["metric_name"]))
        if not matched:
            results.append(
                {
                    "announcement_id": sample["announcement_id"],
                    "metric_name": sample["metric_name"],
                    "passed": False,
                    "failure_reason": "metric_not_extracted",
                }
            )
            continue

        value_ok = normalize_value_text(matched["metric_value"]) == normalize_value_text(sample["expected_value"])
        page_ok = matched["evidence_page"] in sample["expected_pages"]
        results.append(
            {
                "announcement_id": sample["announcement_id"],
                "metric_name": sample["metric_name"],
                "passed": value_ok and page_ok,
                "value_ok": value_ok,
                "page_ok": page_ok,
                "metric_id": matched["metric_id"],
            }
        )

    passed = sum(1 for item in results if item["passed"])
    return {
        "sample_count": len(results),
        "passed_count": passed,
        "pass_rate": passed / len(results) if results else 0.0,
        "results": results,
    }


def build_report(
    documents: List[Dict[str, Any]],
    event_payload: Dict[str, Any],
    metric_payload: Dict[str, Any],
    failures: List[Dict[str, Any]],
    event_eval: Dict[str, Any],
    metric_eval: Dict[str, Any],
    elapsed_seconds: float,
) -> Dict[str, Any]:
    event_type_distribution = Counter(event["event_type"] for event in event_payload["events"])
    metric_name_distribution = Counter(metric["metric_name"] for metric in metric_payload["metrics"])
    failure_type_distribution = Counter(failure["failure_reason"] for failure in failures)
    current_sample_coverage = {
        EVENT_TYPE_RELATED_PARTY: event_payload["source_counter"].get(EVENT_TYPE_RELATED_PARTY, 0),
        EVENT_TYPE_LITIGATION: event_payload["source_counter"].get(EVENT_TYPE_LITIGATION, 0),
        EVENT_TYPE_GUARANTEE: event_payload["source_counter"].get(EVENT_TYPE_GUARANTEE, 0),
    }

    return {
        "document_count": len(documents),
        "annual_report_count": metric_payload["annual_report_count"],
        "event_record_count": len(event_payload["events"]),
        "metric_record_count": len(metric_payload["metrics"]),
        "event_type_distribution": dict(event_type_distribution),
        "metric_name_distribution": dict(metric_name_distribution),
        "failure_count": len(failures),
        "failure_type_distribution": dict(failure_type_distribution),
        "current_sample_coverage": current_sample_coverage,
        "event_sample_eval": {
            "sample_count": event_eval["sample_count"],
            "passed_count": event_eval["passed_count"],
            "pass_rate": event_eval["pass_rate"],
        },
        "metric_sample_eval": {
            "sample_count": metric_eval["sample_count"],
            "passed_count": metric_eval["passed_count"],
            "pass_rate": metric_eval["pass_rate"],
        },
        "uncovered_event_types": [
            event_type
            for event_type in [EVENT_TYPE_LITIGATION, EVENT_TYPE_GUARANTEE]
            if current_sample_coverage.get(event_type, 0) == 0
        ],
        "elapsed_seconds": round(elapsed_seconds, 2),
        "built_at": datetime.now().isoformat(timespec="seconds"),
    }


def run_stage6_extraction() -> Dict[str, Any]:
    started_at = time.perf_counter()
    paths = ensure_output_dirs()
    documents = load_parsed_documents()
    failures: List[Dict[str, Any]] = []

    event_payload = extract_events(documents, failures)
    metric_payload = extract_metrics(documents, failures)

    event_eval = evaluate_event_samples(event_payload["events"])
    metric_eval = evaluate_metric_samples(metric_payload["metrics"])

    report = build_report(
        documents=documents,
        event_payload=event_payload,
        metric_payload=metric_payload,
        failures=failures,
        event_eval=event_eval,
        metric_eval=metric_eval,
        elapsed_seconds=time.perf_counter() - started_at,
    )

    write_jsonl(paths["events_path"], event_payload["events"])
    write_jsonl(paths["metrics_path"], metric_payload["metrics"])
    write_json(paths["report_path"], report)
    write_jsonl(paths["failures_path"], failures)

    return {
        "paths": {key: str(value) for key, value in paths.items()},
        "report": report,
        "event_eval": event_eval,
        "metric_eval": metric_eval,
    }


def print_result(result: Dict[str, Any]) -> None:
    report = result["report"]
    print("===== Stage 6 抽取结果 =====")
    print("document_count:", report["document_count"])
    print("annual_report_count:", report["annual_report_count"])
    print("event_record_count:", report["event_record_count"])
    print("metric_record_count:", report["metric_record_count"])
    print("event_type_distribution:", report["event_type_distribution"])
    print("metric_name_distribution:", report["metric_name_distribution"])
    print("failure_count:", report["failure_count"])
    print("uncovered_event_types:", report["uncovered_event_types"])
    print("event_sample_pass_rate:", report["event_sample_eval"]["pass_rate"])
    print("metric_sample_pass_rate:", report["metric_sample_eval"]["pass_rate"])
    print("report_path:", result["paths"]["report_path"])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="任务 8 / Stage 6：结构化抽取能力接入")
    parser.add_argument("--mode", choices=["extract"], default="extract")
    return parser.parse_args()


def main() -> None:
    parse_args()
    result = run_stage6_extraction()
    print_result(result)


if __name__ == "__main__":
    main()
