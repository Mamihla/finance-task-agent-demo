"""任务 8 / Stage 9：表格解析增强与跨文档结构对齐。"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance.structured_extractor import (
    EVENTS_NAME,
    METRICS_NAME,
    METRIC_DEBT_RATIO,
    METRIC_DEDUCTED_NET_PROFIT,
    METRIC_OPERATING_CASHFLOW,
    METRIC_PARENT_NET_PROFIT,
    METRIC_REVENUE,
    METRIC_SPECS,
    detect_metric_unit,
    evaluate_metric_samples,
    load_parsed_documents,
)

DATA_ROOT = PROJECT_ROOT / "data" / "finance_reports"
PARSED_TABLES_ROOT = DATA_ROOT / "parsed_tables"
NORMALIZED_ROOT = DATA_ROOT / "normalized"
STRUCTURED_ROOT = DATA_ROOT / "structured"
RESULTS_ROOT = PROJECT_ROOT / "results" / "finance_stage9"

TABLE_BLOCKS_NAME = "table_blocks.jsonl"
TABLE_ROWS_NAME = "table_rows.jsonl"
TABLE_PARSE_REPORT_NAME = "table_parse_report.json"
GLOSSARY_TERMS_NAME = "glossary_terms.jsonl"
METRICS_NORMALIZED_NAME = "metrics_normalized.jsonl"
EVENTS_NORMALIZED_NAME = "events_normalized.jsonl"
ALIGNMENT_REPORT_NAME = "alignment_report.json"
SUMMARY_NAME = "stage9_summary.json"
SUMMARY_MD_NAME = "stage9_summary.md"

REPRESENTATIVE_DOC_IDS = [
    "AN202603091820421719",
    "AN202603271820812475",
    "AN202504291664630665",
]

NUMBER_PATTERN = re.compile(r"-?\d[\d,]*(?:\.\d+)?%?")
GLOSSARY_SECTION_KEYWORD = "释义"
MAIN_METRIC_SECTION_KEYWORDS = [
    "主要会计数据和财务指标",
    "分季度主要财务指标",
]


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(path: Path, items: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file_obj:
        for item in items:
            file_obj.write(json.dumps(item, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def ensure_stage9_dirs() -> Dict[str, Path]:
    PARSED_TABLES_ROOT.mkdir(parents=True, exist_ok=True)
    NORMALIZED_ROOT.mkdir(parents=True, exist_ok=True)
    RESULTS_ROOT.mkdir(parents=True, exist_ok=True)
    return {
        "parsed_tables_root": PARSED_TABLES_ROOT,
        "normalized_root": NORMALIZED_ROOT,
        "results_root": RESULTS_ROOT,
        "metrics_normalized_path": NORMALIZED_ROOT / METRICS_NORMALIZED_NAME,
        "events_normalized_path": NORMALIZED_ROOT / EVENTS_NORMALIZED_NAME,
        "alignment_report_path": NORMALIZED_ROOT / ALIGNMENT_REPORT_NAME,
        "summary_json_path": RESULTS_ROOT / SUMMARY_NAME,
        "summary_md_path": RESULTS_ROOT / SUMMARY_MD_NAME,
    }


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def extract_numeric_values(text: str) -> List[str]:
    return NUMBER_PATTERN.findall(text)


def split_table_line(line: str) -> List[str]:
    cleaned = line.strip()
    if not cleaned:
        return []
    if "|" not in cleaned:
        return [cleaned]
    if cleaned.startswith("|"):
        cleaned = cleaned[1:]
    if cleaned.endswith("|"):
        cleaned = cleaned[:-1]
    return [cell.strip() for cell in cleaned.split("|")]


def count_non_empty(cells: List[str]) -> int:
    return sum(1 for cell in cells if cell.strip())


def has_numeric(cells: List[str]) -> bool:
    return any(extract_numeric_values(cell) for cell in cells if cell.strip())


def merge_table_rows(rows: List[List[str]]) -> List[List[str]]:
    merged: List[List[str]] = []
    for cells in rows:
        if not any(cell.strip() for cell in cells):
            continue

        current_cells = [cell.strip() for cell in cells]
        non_empty = [cell for cell in current_cells if cell]
        first_non_empty = non_empty[0] if non_empty else ""

        should_append_to_previous = (
            bool(merged)
            and not has_numeric(current_cells)
            and count_non_empty(current_cells) <= 2
            and first_non_empty not in {"项目", "释义项", "指", "释义内容"}
            and (
                first_non_empty.startswith("的")
                or first_non_empty.startswith("损益")
                or first_non_empty.endswith("净利润")
                or first_non_empty.endswith("（元）")
                or first_non_empty.endswith("（元/股）")
                or first_non_empty.endswith("率")
            )
        )

        if should_append_to_previous:
            previous = merged[-1]
            previous_first = previous[0].strip()
            previous[0] = "{}{}".format(previous_first, first_non_empty).strip()
            continue

        merged.append(current_cells)
    return merged


def build_table_row_text(cells: List[str]) -> str:
    return " | ".join([cell for cell in cells if cell.strip()])


def row_label(cells: List[str]) -> str:
    for cell in cells:
        if cell.strip():
            return cell.strip()
    return ""


def is_header_row(cells: List[str]) -> bool:
    text = build_table_row_text(cells)
    header_tokens = ["项目", "释义项", "释义内容", "本报告期", "上年同期", "2025 年", "2024 年"]
    return any(token in text for token in header_tokens)


def parse_table_unit(unit: Dict[str, Any], table_index: int) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    lines = [line for line in str(unit["content"]).splitlines() if line.strip()]
    raw_rows = [split_table_line(line) for line in lines]
    merged_rows = merge_table_rows(raw_rows)
    block_id = "{}_tb{}".format(unit["unit_id"], table_index)

    block_record = {
        "table_block_id": block_id,
        "announcement_id": unit["announcement_id"],
        "stock_code": unit["stock_code"],
        "company_name": unit["company_name"],
        "announcement_title": unit["announcement_title"],
        "announcement_date": unit["announcement_date"],
        "page_number": unit["page_number"],
        "section_title": unit["section_title"],
        "source_unit_id": unit["unit_id"],
        "row_count": len(merged_rows),
        "raw_text": unit["content"],
    }

    row_records: List[Dict[str, Any]] = []
    for row_index, cells in enumerate(merged_rows, start=1):
        label = row_label(cells)
        row_text = build_table_row_text(cells)
        row_records.append(
            {
                "table_block_id": block_id,
                "row_id": "{}_r{}".format(block_id, row_index),
                "announcement_id": unit["announcement_id"],
                "stock_code": unit["stock_code"],
                "company_name": unit["company_name"],
                "announcement_title": unit["announcement_title"],
                "announcement_date": unit["announcement_date"],
                "page_number": unit["page_number"],
                "section_title": unit["section_title"],
                "source_unit_id": unit["unit_id"],
                "row_index": row_index,
                "row_label": label,
                "row_text": row_text,
                "cells": cells,
                "numeric_values": extract_numeric_values(row_text),
                "is_header_row": is_header_row(cells),
            }
        )
    return block_record, row_records


def extract_glossary_from_paragraph(unit: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    content = str(unit["content"])
    if "\n指\n" not in content:
        return None
    parts = [part.strip() for part in content.split("\n指\n", maxsplit=1)]
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None
    return {
        "term": parts[0].replace("\n", ""),
        "definition": parts[1].replace("\n", ""),
        "announcement_id": unit["announcement_id"],
        "stock_code": unit["stock_code"],
        "company_name": unit["company_name"],
        "announcement_title": unit["announcement_title"],
        "announcement_date": unit["announcement_date"],
        "evidence_page": unit["page_number"],
        "evidence_unit_id": unit["unit_id"],
        "evidence_text": unit["content"],
        "source_type": "paragraph",
    }


def extract_glossary_from_row(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    cells = [cell for cell in row["cells"] if cell.strip()]
    if not cells or "释义项" in cells[0]:
        return None
    if "指" not in cells:
        return None
    indicator_index = cells.index("指")
    if indicator_index == 0 or indicator_index == len(cells) - 1:
        return None
    term = "".join(cells[:indicator_index]).strip()
    definition = "".join(cells[indicator_index + 1 :]).strip()
    if not term or not definition:
        return None
    return {
        "term": term,
        "definition": definition,
        "announcement_id": row["announcement_id"],
        "stock_code": row["stock_code"],
        "company_name": row["company_name"],
        "announcement_title": row["announcement_title"],
        "announcement_date": row["announcement_date"],
        "evidence_page": row["page_number"],
        "evidence_unit_id": row["source_unit_id"],
        "evidence_text": row["row_text"],
        "source_type": "table_row",
    }


def doc_output_dir(paths: Dict[str, Path], item: Dict[str, Any]) -> Path:
    doc_dir_name = item["document_dir"].name
    output_dir = paths["parsed_tables_root"] / item["document"]["stock_code"] / doc_dir_name
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def process_document_tables(paths: Dict[str, Path], item: Dict[str, Any]) -> Dict[str, Any]:
    output_dir = doc_output_dir(paths, item)
    table_units = [unit for unit in item["units"] if unit["unit_type"] == "table"]

    block_records: List[Dict[str, Any]] = []
    row_records: List[Dict[str, Any]] = []
    glossary_records: List[Dict[str, Any]] = []

    for table_index, unit in enumerate(table_units, start=1):
        block_record, rows = parse_table_unit(unit, table_index)
        block_records.append(block_record)
        row_records.extend(rows)
        for row in rows:
            glossary_item = extract_glossary_from_row(row)
            if glossary_item:
                glossary_records.append(glossary_item)

    for unit in item["units"]:
        if GLOSSARY_SECTION_KEYWORD in str(unit.get("section_title", "")) or "\n指\n" in str(unit.get("content", "")):
            glossary_item = extract_glossary_from_paragraph(unit)
            if glossary_item:
                glossary_records.append(glossary_item)

    unique_glossary: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    for glossary in glossary_records:
        key = (glossary["term"], glossary["definition"], glossary["evidence_page"])
        unique_glossary[key] = glossary
    glossary_records = list(unique_glossary.values())

    report = {
        "announcement_id": item["document"]["announcement_id"],
        "announcement_title": item["document"]["announcement_title"],
        "table_block_count": len(block_records),
        "table_row_count": len(row_records),
        "glossary_term_count": len(glossary_records),
        "sample_glossary_terms": glossary_records[:5],
        "built_at": datetime.now().isoformat(timespec="seconds"),
    }

    write_jsonl(output_dir / TABLE_BLOCKS_NAME, block_records)
    write_jsonl(output_dir / TABLE_ROWS_NAME, row_records)
    write_jsonl(output_dir / GLOSSARY_TERMS_NAME, glossary_records)
    write_json(output_dir / TABLE_PARSE_REPORT_NAME, report)

    return {
        "announcement_id": item["document"]["announcement_id"],
        "announcement_title": item["document"]["announcement_title"],
        "output_dir": str(output_dir),
        "table_blocks": block_records,
        "table_rows": row_records,
        "glossary_terms": glossary_records,
        "report": report,
    }


def build_paragraph_metric_candidate(unit: Dict[str, Any], metric_name: str, aliases: List[str], doc_units: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    content = str(unit["content"])
    normalized_content = normalize_text(content)
    if not any(normalize_text(alias) in normalized_content for alias in aliases):
        return None

    lines = [line.strip() for line in content.splitlines() if line.strip()]
    label_lines: List[str] = []
    numeric_lines: List[str] = []
    for line in lines:
        if extract_numeric_values(line):
            numeric_lines.append(line)
        elif not numeric_lines:
            label_lines.append(line)

    first_value = extract_numeric_values(numeric_lines[0])[0] if numeric_lines else None
    metric_unit = detect_metric_unit(metric_name, unit, doc_units)
    return {
        "source_type": "paragraph_unit",
        "source_unit_id": unit["unit_id"],
        "page_number": unit["page_number"],
        "section_title": unit["section_title"],
        "label": "".join(label_lines).strip() or content,
        "content": content,
        "value": first_value,
        "metric_unit": metric_unit,
        "unit": unit,
    }


def build_table_metric_candidate(row: Dict[str, Any], metric_name: str, aliases: List[str], doc_units: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    normalized_row = normalize_text(row["row_text"])
    if not any(normalize_text(alias) in normalized_row for alias in aliases):
        return None
    if row["is_header_row"]:
        return None

    source_unit = next((unit for unit in doc_units if unit["unit_id"] == row["source_unit_id"]), None)
    numeric_values = row["numeric_values"]
    first_value = numeric_values[0] if numeric_values else None
    metric_unit = detect_metric_unit(metric_name, source_unit, doc_units) if source_unit else None
    return {
        "source_type": "table_row",
        "source_unit_id": row["source_unit_id"],
        "page_number": row["page_number"],
        "section_title": row["section_title"],
        "label": row["row_label"],
        "content": row["row_text"],
        "value": first_value,
        "metric_unit": metric_unit,
        "unit": source_unit,
    }


def score_enhanced_metric_candidate(candidate: Dict[str, Any], metric_name: str) -> int:
    score = 0
    page_number = int(candidate["page_number"])
    section_title = str(candidate.get("section_title", ""))
    content = str(candidate.get("content", ""))
    label = str(candidate.get("label", ""))
    metric_unit = candidate.get("metric_unit")

    if candidate["value"]:
        score += 10
    if candidate["source_type"] == "table_row":
        score += 20
    if any(keyword in section_title for keyword in MAIN_METRIC_SECTION_KEYWORDS):
        score += 25
    if page_number <= 20:
        score += 25
    if metric_unit in {"元", "千元", "%"}:
        score += 5

    if metric_name == METRIC_DEBT_RATIO:
        if "%" in content:
            score += 20
        if page_number > 50:
            score += 10
    else:
        if page_number > 50:
            score -= 15

    if metric_name == METRIC_DEDUCTED_NET_PROFIT:
        if page_number <= 20:
            score += 35
        if "本报告期末" in content or "截至报告期末公司近两年的主要会计数据和财务指标" in section_title:
            score -= 25
        if "扣除非经常性损益后净利润" in content:
            score -= 15
        if "归属于上市公司股东的扣除非经常性损益" in content or "归属于上市公司股东的扣除非经常性" in content:
            score += 20
    elif metric_name in {METRIC_REVENUE, METRIC_PARENT_NET_PROFIT, METRIC_OPERATING_CASHFLOW}:
        if any(keyword in section_title for keyword in MAIN_METRIC_SECTION_KEYWORDS):
            score += 10

    if "释义" in section_title:
        score -= 20
    if label in {"项目", "释义项"}:
        score -= 30
    return score


def extract_metric_from_enhanced_candidates(
    document: Dict[str, Any],
    doc_units: List[Dict[str, Any]],
    table_rows: List[Dict[str, Any]],
    metric_spec: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []
    metric_name = metric_spec["metric_name"]
    aliases = metric_spec["aliases"]

    for row in table_rows:
        candidate = build_table_metric_candidate(row, metric_name, aliases, doc_units)
        if candidate:
            candidates.append(candidate)

    for unit in doc_units:
        candidate = build_paragraph_metric_candidate(unit, metric_name, aliases, doc_units)
        if candidate:
            candidates.append(candidate)

    if not candidates:
        return None

    candidates.sort(
        key=lambda item: (
            -score_enhanced_metric_candidate(item, metric_name),
            item["page_number"],
            item["source_unit_id"],
        )
    )
    best = candidates[0]
    if not best["value"]:
        return None

    return {
        "metric_id": "{}_{}".format(document["announcement_id"], metric_name),
        "metric_name": metric_name,
        "metric_value": best["value"],
        "metric_unit": best["metric_unit"],
        "period": re.search(r"(20\d{2})", document["announcement_title"]).group(1),
        "stock_code": document["stock_code"],
        "company_name": document["company_name"],
        "announcement_id": document["announcement_id"],
        "announcement_title": document["announcement_title"],
        "announcement_date": document["announcement_date"],
        "evidence_unit_id": best["source_unit_id"],
        "evidence_page": best["page_number"],
        "evidence_text": best["content"],
        "confidence": 0.99 if best["source_type"] == "table_row" else 0.96,
        "source_layer": best["source_type"],
        "standard_metric_name": metric_name,
    }


def normalize_metric_record(record: Dict[str, Any]) -> Dict[str, Any]:
    value_text = str(record["metric_value"])
    numeric_text = value_text.replace(",", "")
    return {
        "normalized_metric_id": "{}::{}::{}".format(
            record["stock_code"],
            record["period"],
            record["metric_name"],
        ),
        "standard_metric_name": record["metric_name"],
        "metric_value_raw": value_text,
        "metric_value_numeric_text": numeric_text,
        "unit_normalized": record["metric_unit"],
        "period_year": record["period"],
        "stock_code": record["stock_code"],
        "company_name": record["company_name"],
        "announcement_id": record["announcement_id"],
        "announcement_title": record["announcement_title"],
        "announcement_date": record["announcement_date"],
        "evidence_page": record["evidence_page"],
        "evidence_unit_id": record["evidence_unit_id"],
        "evidence_text": record["evidence_text"],
        "source_layer": record["source_layer"],
    }


def normalize_event_record(record: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "normalized_event_id": "{}::{}::{}".format(
            record["stock_code"],
            record["announcement_id"],
            record["event_type"],
        ),
        "standard_event_type": record["event_type"],
        "stock_code": record["stock_code"],
        "company_name": record["company_name"],
        "announcement_id": record["announcement_id"],
        "announcement_title": record["announcement_title"],
        "announcement_date": record["announcement_date"],
        "counterparty_name": record["counterparty"],
        "amount_text": record["amount"],
        "event_summary": record["event_summary"],
        "evidence_page": record["evidence_page"],
        "evidence_unit_id": record["evidence_unit_id"],
        "evidence_text": record["evidence_text"],
        "confidence": record["confidence"],
    }


def build_alignment_report(metrics_normalized: List[Dict[str, Any]], events_normalized: List[Dict[str, Any]], glossary_records: List[Dict[str, Any]], table_outputs: List[Dict[str, Any]], base_metric_eval: Dict[str, Any], enhanced_metric_eval: Dict[str, Any]) -> Dict[str, Any]:
    metric_name_distribution = Counter(item["standard_metric_name"] for item in metrics_normalized)
    event_type_distribution = Counter(item["standard_event_type"] for item in events_normalized)
    metric_unit_distribution: Dict[str, Dict[str, int]] = {}
    for metric_name in metric_name_distribution:
        unit_counter = Counter(item["unit_normalized"] for item in metrics_normalized if item["standard_metric_name"] == metric_name)
        metric_unit_distribution[metric_name] = dict(unit_counter)

    company_metric_coverage: Dict[str, List[str]] = defaultdict(list)
    for item in metrics_normalized:
        company_metric_coverage[item["company_name"]].append(item["standard_metric_name"])

    glossary_by_company = Counter(item["company_name"] for item in glossary_records)
    representative_outputs = [
        {
            "announcement_id": item["announcement_id"],
            "announcement_title": item["announcement_title"],
            "table_block_count": item["report"]["table_block_count"],
            "table_row_count": item["report"]["table_row_count"],
            "glossary_term_count": item["report"]["glossary_term_count"],
            "output_dir": item["output_dir"],
        }
        for item in table_outputs
        if item["announcement_id"] in REPRESENTATIVE_DOC_IDS
    ]

    improved_cases = []
    base_lookup = {(item["announcement_id"], item["metric_name"]): item for item in base_metric_eval["results"]}
    for item in enhanced_metric_eval["results"]:
        key = (item["announcement_id"], item["metric_name"])
        base_item = base_lookup.get(key)
        if base_item and not base_item["passed"] and item["passed"]:
            improved_cases.append(
                {
                    "announcement_id": item["announcement_id"],
                    "metric_name": item["metric_name"],
                }
            )

    return {
        "built_at": datetime.now().isoformat(timespec="seconds"),
        "representative_doc_ids": REPRESENTATIVE_DOC_IDS,
        "table_enhancement": {
            "annual_report_count": len([item for item in table_outputs]),
            "table_block_count": sum(item["report"]["table_block_count"] for item in table_outputs),
            "table_row_count": sum(item["report"]["table_row_count"] for item in table_outputs),
            "glossary_term_count": len(glossary_records),
            "glossary_by_company": dict(glossary_by_company),
            "representative_outputs": representative_outputs,
        },
        "metric_alignment": {
            "metrics_normalized_count": len(metrics_normalized),
            "metric_name_distribution": dict(metric_name_distribution),
            "metric_unit_distribution": metric_unit_distribution,
            "company_metric_coverage": {
                company: sorted(set(metrics))
                for company, metrics in company_metric_coverage.items()
            },
            "base_metric_sample_pass_rate": base_metric_eval["pass_rate"],
            "enhanced_metric_sample_pass_rate": enhanced_metric_eval["pass_rate"],
            "improved_cases": improved_cases,
        },
        "event_alignment": {
            "events_normalized_count": len(events_normalized),
            "event_type_distribution": dict(event_type_distribution),
        },
    }


def build_markdown_summary(summary: Dict[str, Any]) -> str:
    lines = [
        "# Stage 9 表格解析增强与跨文档结构对齐",
        "",
        "## 表格增强",
        "",
        "- 年报数：`{}`".format(summary["table_enhancement"]["annual_report_count"]),
        "- 表格块数：`{}`".format(summary["table_enhancement"]["table_block_count"]),
        "- 表格行数：`{}`".format(summary["table_enhancement"]["table_row_count"]),
        "- 释义项数量：`{}`".format(summary["table_enhancement"]["glossary_term_count"]),
        "",
        "## 指标对齐",
        "",
        "- 标准化指标数：`{}`".format(summary["metric_alignment"]["metrics_normalized_count"]),
        "- 样本通过率（base）：`{:.2%}`".format(summary["metric_alignment"]["base_metric_sample_pass_rate"]),
        "- 样本通过率（enhanced）：`{:.2%}`".format(summary["metric_alignment"]["enhanced_metric_sample_pass_rate"]),
        "- 改善案例：`{}`".format(summary["metric_alignment"]["improved_cases"]),
        "",
        "## 事件对齐",
        "",
        "- 标准化事件数：`{}`".format(summary["event_alignment"]["events_normalized_count"]),
    ]
    return "\n".join(lines)


def run_stage9() -> Dict[str, Any]:
    paths = ensure_stage9_dirs()
    documents = load_parsed_documents()
    annual_docs = [item for item in documents if item["document"]["announcement_type"] == "年报"]

    table_outputs: List[Dict[str, Any]] = []
    all_glossary_terms: List[Dict[str, Any]] = []
    table_rows_by_doc: Dict[str, List[Dict[str, Any]]] = {}

    for item in annual_docs:
        output = process_document_tables(paths, item)
        table_outputs.append(output)
        all_glossary_terms.extend(output["glossary_terms"])
        table_rows_by_doc[item["document"]["announcement_id"]] = output["table_rows"]

    enhanced_metrics: List[Dict[str, Any]] = []
    for item in annual_docs:
        document = item["document"]
        doc_units = item["units"]
        table_rows = table_rows_by_doc.get(document["announcement_id"], [])
        for metric_spec in METRIC_SPECS:
            metric = extract_metric_from_enhanced_candidates(document, doc_units, table_rows, metric_spec)
            if metric:
                enhanced_metrics.append(metric)

    base_metrics = read_jsonl(STRUCTURED_ROOT / METRICS_NAME)
    enhanced_metric_index = {
        (item["announcement_id"], item["metric_name"]): item
        for item in enhanced_metrics
    }
    merged_metrics = list(enhanced_metrics)
    for record in base_metrics:
        key = (record["announcement_id"], record["metric_name"])
        if key in enhanced_metric_index:
            continue
        fallback_record = dict(record)
        fallback_record["source_layer"] = "stage6_fallback"
        fallback_record["standard_metric_name"] = fallback_record["metric_name"]
        merged_metrics.append(fallback_record)

    metrics_normalized = [normalize_metric_record(item) for item in merged_metrics]
    events_normalized = [normalize_event_record(item) for item in read_jsonl(STRUCTURED_ROOT / EVENTS_NAME)]
    write_jsonl(paths["metrics_normalized_path"], metrics_normalized)
    write_jsonl(paths["events_normalized_path"], events_normalized)

    base_metric_eval = evaluate_metric_samples(base_metrics)
    enhanced_metric_eval = evaluate_metric_samples(enhanced_metrics)

    alignment_report = build_alignment_report(
        metrics_normalized=metrics_normalized,
        events_normalized=events_normalized,
        glossary_records=all_glossary_terms,
        table_outputs=table_outputs,
        base_metric_eval=base_metric_eval,
        enhanced_metric_eval=enhanced_metric_eval,
    )
    write_json(paths["alignment_report_path"], alignment_report)
    write_json(paths["summary_json_path"], alignment_report)
    paths["summary_md_path"].write_text(build_markdown_summary(alignment_report), encoding="utf-8")

    return {
        "parsed_tables_root": str(paths["parsed_tables_root"]),
        "normalized_root": str(paths["normalized_root"]),
        "summary_json_path": str(paths["summary_json_path"]),
        "summary_md_path": str(paths["summary_md_path"]),
        "alignment_report": alignment_report,
    }


def main() -> None:
    result = run_stage9()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
