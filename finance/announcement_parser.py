"""任务 8 / Stage 3：公告解析与知识单元重构。"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from threading import Semaphore
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    import fitz
except ImportError:  # pragma: no cover - dependency availability differs by runtime
    fitz = None

from finance.stage2_config import DEFAULT_OUTPUT_ROOT


MASTER_MANIFEST_NAME = "announcements_master.jsonl"
PARSE_FAILURE_LOG_NAME = "parse_failures.jsonl"
PARSE_RUNS_DIR_NAME = "parse_runs"
PARSED_DIR_NAME = "parsed"
RAW_DIR_NAME = "raw"
MANIFESTS_DIR_NAME = "manifests"
LIGHT_PARSER_NAME = "pymupdf-light"
MINERU_PARSER_NAME = "mineru-pipeline"


@dataclass
class Stage3Config:
    output_root: Path = DEFAULT_OUTPUT_ROOT
    mode: str = "smoke"
    limit: Optional[int] = None
    stock_codes: Optional[List[str]] = None
    report_years: List[int] = field(default_factory=list)
    announcement_type: str = ""
    parse_workers: int = 1
    mineru_workers: int = 1
    skip_existing: bool = False
    force: bool = False
    force_mineru: bool = False
    run_id: str = ""

    def __post_init__(self) -> None:
        self.output_root = Path(self.output_root)
        if self.stock_codes is not None:
            self.stock_codes = [str(code).strip().zfill(6) for code in self.stock_codes if str(code).strip()]
        self.report_years = [int(year) for year in self.report_years]
        self.parse_workers = max(int(self.parse_workers), 1)
        self.mineru_workers = max(int(self.mineru_workers), 1)
        if not self.run_id:
            self.run_id = "finance_parse_{}_{}".format(
                self.mode, datetime.now().strftime("%Y%m%d_%H%M%S")
            )


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(path: Path, items: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file_obj:
        for item in items:
            file_obj.write(json.dumps(item, ensure_ascii=False) + "\n")


def append_jsonl(path: Path, item: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file_obj:
        file_obj.write(json.dumps(item, ensure_ascii=False) + "\n")


def record_parse_progress(
    path: Path,
    config: Stage3Config,
    event_type: str,
    record: Optional[Dict[str, Any]] = None,
    **fields: Any,
) -> None:
    occurred_at = datetime.now().isoformat(timespec="seconds")
    event: Dict[str, Any] = {
        "run_id": config.run_id,
        "event_type": event_type,
        "occurred_at": occurred_at,
    }
    if record:
        for key in (
            "announcement_id",
            "stock_code",
            "company_name",
            "announcement_title",
            "announcement_date",
            "announcement_type",
            "report_year",
            "download_status",
            "local_dir",
            "local_file_path",
            "output_dir",
            "final_parser",
            "page_count",
            "paragraph_unit_count",
            "table_unit_count",
        ):
            if key in record:
                event[key] = record.get(key)
    event.update(fields)
    append_jsonl(path, event)
    write_json(
        path.with_name("{}.heartbeat.json".format(config.run_id)),
        {
            "run_id": config.run_id,
            "event_type": event_type,
            "timestamp": occurred_at,
        },
    )


def ensure_stage3_dirs(config: Stage3Config) -> Dict[str, Path]:
    parsed_root = config.output_root / PARSED_DIR_NAME
    manifests_root = config.output_root / MANIFESTS_DIR_NAME
    parse_runs_root = manifests_root / PARSE_RUNS_DIR_NAME
    parse_failure_log_path = manifests_root / PARSE_FAILURE_LOG_NAME
    parsed_root.mkdir(parents=True, exist_ok=True)
    manifests_root.mkdir(parents=True, exist_ok=True)
    parse_runs_root.mkdir(parents=True, exist_ok=True)
    parse_failure_log_path.touch(exist_ok=True)
    return {
        "parsed_root": parsed_root,
        "manifests_root": manifests_root,
        "parse_runs_root": parse_runs_root,
        "master_manifest_path": manifests_root / MASTER_MANIFEST_NAME,
        "parse_failure_log_path": parse_failure_log_path,
        "progress_log_path": parse_runs_root / "{}.progress.jsonl".format(config.run_id),
    }


def load_manifest(path: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    if not path.exists():
        return records
    with path.open("r", encoding="utf-8") as file_obj:
        for line in file_obj:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def select_records(records: List[Dict[str, Any]], config: Stage3Config) -> List[Dict[str, Any]]:
    selected = [item for item in records if item.get("download_status") == "success"]
    explicit_scope = bool(config.stock_codes or config.report_years or config.announcement_type)
    if config.mode == "smoke" and not explicit_scope:
        annual_reports = [item for item in selected if item.get("announcement_type") == "年报"]
        selected = annual_reports[:1] if annual_reports else selected[:1]
        if config.limit is not None:
            selected = selected[: config.limit]
        return selected

    if config.stock_codes:
        stock_code_set = set(config.stock_codes)
        selected = [item for item in selected if str(item.get("stock_code", "")).zfill(6) in stock_code_set]
    if config.report_years:
        report_year_set = set(config.report_years)
        selected = [
            item
            for item in selected
            if parse_optional_int(item.get("report_year")) in report_year_set
        ]
    if config.announcement_type:
        selected = [
            item
            for item in selected
            if item.get("announcement_type") == config.announcement_type
        ]
    if config.limit is not None:
        selected = selected[: config.limit]
    return selected


def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in text.split("\n")]
    compact_lines = [line for line in lines if line]
    return "\n".join(compact_lines).strip()


def join_non_empty(parts: Iterable[str], sep: str = "\n") -> str:
    cleaned = [part.strip() for part in parts if part and part.strip()]
    return sep.join(cleaned)


def looks_like_heading(text: str) -> bool:
    if not text:
        return False
    candidate = text.strip()
    if len(candidate) > 40:
        return False
    if any(mark in candidate for mark in ["。", "；", "？", "！"]):
        return False
    heading_prefixes = ("第", "一、", "二、", "三、", "四、", "五、", "六、", "七、", "八、", "九、", "十、", "（一）", "（二）", "（三）", "（四）")
    return candidate.startswith(heading_prefixes) or candidate.endswith(("节", "章", "情况", "说明", "释义", "提示", "信"))


def garbled_ratio(text: str) -> float:
    if not text:
        return 0.0
    bad_patterns = ["�", "\x00", "(cid:", "□", "■"]
    bad_count = sum(text.count(pattern) for pattern in bad_patterns)
    return bad_count / max(len(text), 1)


def render_table_rows(rows: List[List[Any]]) -> str:
    rendered_rows: List[str] = []
    for row in rows:
        cells = []
        for cell in row:
            value = "" if cell is None else str(cell).strip()
            cells.append(value)
        rendered_rows.append(" | ".join(cells).strip())
    return "\n".join(line for line in rendered_rows if line.strip())


def build_unit_id(announcement_id: str, page_number: int, unit_type: str, sequence: int) -> str:
    return "{}_p{}_{}_{}".format(announcement_id, page_number, unit_type, sequence)


def build_output_dir(parsed_root: Path, record: Dict[str, Any]) -> Path:
    source_dir = Path(record["local_dir"]).name
    return parsed_root / record["stock_code"] / source_dir


def should_skip_existing_output(output_dir: Path, force: bool) -> bool:
    if force:
        return False
    units_path = output_dir / "units.jsonl"
    return units_path.exists() and units_path.is_file() and units_path.stat().st_size > 0


def try_extract_light_tables(page: fitz.Page) -> List[str]:
    if not hasattr(page, "find_tables"):
        return []
    try:
        tables = page.find_tables()
    except Exception:
        return []

    table_contents: List[str] = []
    for table in tables.tables:
        try:
            rows = table.extract()
        except Exception:
            continue
        content = render_table_rows(rows)
        if content:
            table_contents.append(content)
    return table_contents


def extract_light_text_blocks(page: fitz.Page) -> List[str]:
    blocks = page.get_text("blocks", sort=True)
    texts: List[str] = []
    for block in blocks:
        if len(block) < 5:
            continue
        text = normalize_text(str(block[4]))
        if text:
            texts.append(text)
    return texts


def build_pages_from_light(doc: fitz.Document) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    pages: List[Dict[str, Any]] = []
    units: List[Dict[str, Any]] = []
    current_section_title = ""
    table_unit_count = 0
    paragraph_unit_count = 0
    empty_page_count = 0
    garbled_page_count = 0

    for page_index in range(doc.page_count):
        page = doc[page_index]
        page_number = page_index + 1
        text_blocks = extract_light_text_blocks(page)
        page_text = join_non_empty(text_blocks, sep="\n\n")
        table_contents = try_extract_light_tables(page)
        page_warning = ""

        if not page_text:
            empty_page_count += 1
            page_warning = "empty_text_page"
        if garbled_ratio(page_text) > 0.02:
            garbled_page_count += 1
            page_warning = join_non_empty([page_warning, "garbled_text_suspected"], sep="; ")

        pages.append(
            {
                "page_number": page_number,
                "raw_text": page_text,
                "char_count": len(page_text),
                "has_table_like_content": bool(table_contents),
                "parse_warning": page_warning,
            }
        )

        page_section_title = current_section_title
        unit_sequence = 1
        for block_text in text_blocks:
            if looks_like_heading(block_text):
                current_section_title = block_text
                page_section_title = block_text

            units.append(
                {
                    "page_number": page_number,
                    "section_title": page_section_title,
                    "unit_type": "paragraph",
                    "content": block_text,
                    "content_length": len(block_text),
                    "sequence": unit_sequence,
                }
            )
            paragraph_unit_count += 1
            unit_sequence += 1

        for table_content in table_contents:
            units.append(
                {
                    "page_number": page_number,
                    "section_title": page_section_title,
                    "unit_type": "table",
                    "content": table_content,
                    "content_length": len(table_content),
                    "sequence": unit_sequence,
                }
            )
            table_unit_count += 1
            unit_sequence += 1

    quality = {
        "page_count": doc.page_count,
        "paragraph_unit_count": paragraph_unit_count,
        "table_unit_count": table_unit_count,
        "empty_page_count": empty_page_count,
        "garbled_page_count": garbled_page_count,
        "total_char_count": sum(item["char_count"] for item in pages),
        "avg_chars_per_page": round(
            sum(item["char_count"] for item in pages) / max(doc.page_count, 1), 2
        ),
    }
    return pages, units, quality


def should_trigger_mineru(record: Dict[str, Any], quality: Dict[str, Any], force_mineru: bool) -> List[str]:
    reasons: List[str] = []
    if force_mineru:
        reasons.append("force_mineru")
        return reasons

    page_count = quality["page_count"]
    avg_chars = quality["avg_chars_per_page"]
    empty_ratio = quality["empty_page_count"] / max(page_count, 1)
    garbled_ratio_value = quality["garbled_page_count"] / max(page_count, 1)

    if avg_chars < 80:
        reasons.append("low_text_density")
    if empty_ratio >= 0.3:
        reasons.append("too_many_empty_pages")
    if garbled_ratio_value >= 0.2:
        reasons.append("garbled_text_suspected")
    if record.get("announcement_type") == "年报" and page_count >= 50 and quality["table_unit_count"] == 0:
        reasons.append("no_table_units_on_complex_report")
    return reasons


def mineru_executable() -> Path:
    return Path(sys.executable).with_name("mineru.exe")


def run_mineru_parse(pdf_path: Path, work_root: Path) -> Path:
    if work_root.exists():
        shutil.rmtree(work_root)
    work_root.mkdir(parents=True, exist_ok=True)

    command = [
        str(mineru_executable()),
        "-p",
        str(pdf_path),
        "-o",
        str(work_root),
        "-b",
        "pipeline",
        "-l",
        "ch",
    ]
    subprocess.run(command, check=True, cwd=str(pdf_path.parent.parent.parent.parent))

    source_dir = work_root / pdf_path.stem / "auto"
    content_list_path = source_dir / "{}_content_list.json".format(pdf_path.stem)
    if not content_list_path.exists():
        raise FileNotFoundError("MinerU 未生成 content_list.json: {}".format(content_list_path))
    return content_list_path


def transform_mineru_content_list(record: Dict[str, Any], content_list_path: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    content_items = json.loads(content_list_path.read_text(encoding="utf-8"))
    page_items: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for item in content_items:
        page_items[int(item.get("page_idx", 0))].append(item)

    pages: List[Dict[str, Any]] = []
    units: List[Dict[str, Any]] = []
    current_section_title = ""
    paragraph_unit_count = 0
    table_unit_count = 0
    empty_page_count = 0
    garbled_page_count = 0
    page_count = max(page_items.keys(), default=-1) + 1

    for page_index in range(page_count):
        items = page_items.get(page_index, [])
        page_number = page_index + 1
        page_text_parts: List[str] = []
        page_warning = ""
        unit_sequence = 1
        page_section_title = current_section_title

        for item in items:
            item_type = item.get("type")
            if item_type == "page_number":
                continue
            if item_type == "header":
                continue

            if item_type == "text":
                text = normalize_text(str(item.get("text", "")))
                if not text:
                    continue
                page_text_parts.append(text)
                if int(item.get("text_level") or 99) <= 2 or looks_like_heading(text):
                    current_section_title = text
                    page_section_title = text

                units.append(
                    {
                        "page_number": page_number,
                        "section_title": page_section_title,
                        "unit_type": "paragraph",
                        "content": text,
                        "content_length": len(text),
                        "sequence": unit_sequence,
                    }
                )
                paragraph_unit_count += 1
                unit_sequence += 1
                continue

            if item_type == "table":
                parts = []
                parts.extend(item.get("table_caption") or [])
                parts.append(str(item.get("table_body", "")))
                parts.extend(item.get("table_footnote") or [])
                table_text = join_non_empty(parts, sep="\n")
                if not table_text:
                    continue
                page_text_parts.append(table_text)
                units.append(
                    {
                        "page_number": page_number,
                        "section_title": page_section_title,
                        "unit_type": "table",
                        "content": table_text,
                        "content_length": len(table_text),
                        "sequence": unit_sequence,
                    }
                )
                table_unit_count += 1
                unit_sequence += 1

        page_text = join_non_empty(page_text_parts, sep="\n\n")
        if not page_text:
            empty_page_count += 1
            page_warning = "empty_text_page"
        if garbled_ratio(page_text) > 0.02:
            garbled_page_count += 1
            page_warning = join_non_empty([page_warning, "garbled_text_suspected"], sep="; ")

        pages.append(
            {
                "page_number": page_number,
                "raw_text": page_text,
                "char_count": len(page_text),
                "has_table_like_content": any(item.get("type") == "table" for item in items),
                "parse_warning": page_warning,
            }
        )

    quality = {
        "page_count": page_count,
        "paragraph_unit_count": paragraph_unit_count,
        "table_unit_count": table_unit_count,
        "empty_page_count": empty_page_count,
        "garbled_page_count": garbled_page_count,
        "total_char_count": sum(item["char_count"] for item in pages),
        "avg_chars_per_page": round(
            sum(item["char_count"] for item in pages) / max(page_count, 1), 2
        ),
    }
    return pages, units, quality


def is_mineru_better(light_quality: Dict[str, Any], mineru_quality: Dict[str, Any]) -> bool:
    if mineru_quality["table_unit_count"] > light_quality["table_unit_count"]:
        return True
    if mineru_quality["empty_page_count"] < light_quality["empty_page_count"]:
        return True
    return mineru_quality["total_char_count"] >= light_quality["total_char_count"] * 1.1


def finalize_units(record: Dict[str, Any], units: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    finalized: List[Dict[str, Any]] = []
    per_page_seq: Dict[Tuple[int, str], int] = defaultdict(int)

    for item in units:
        content = item["content"].strip()
        if not content:
            continue
        page_number = int(item["page_number"])
        unit_type = item["unit_type"]
        per_page_seq[(page_number, unit_type)] += 1
        finalized.append(
            {
                "unit_id": build_unit_id(
                    record["announcement_id"],
                    page_number,
                    unit_type,
                    per_page_seq[(page_number, unit_type)],
                ),
                "announcement_id": record["announcement_id"],
                "stock_code": record["stock_code"],
                "company_name": record["company_name"],
                "announcement_title": record["announcement_title"],
                "announcement_date": record["announcement_date"],
                "announcement_type": record["announcement_type"],
                "page_number": page_number,
                "section_title": item.get("section_title") or "",
                "unit_type": unit_type,
                "content": content,
                "content_length": len(content),
                "source_file": record["local_file_path"],
            }
        )
    return finalized


def finalize_pages(record: Dict[str, Any], pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    finalized: List[Dict[str, Any]] = []
    for item in pages:
        finalized.append(
            {
                "announcement_id": record["announcement_id"],
                "page_number": item["page_number"],
                "raw_text": item["raw_text"],
                "char_count": item["char_count"],
                "has_table_like_content": item["has_table_like_content"],
                "parse_warning": item["parse_warning"],
            }
        )
    return finalized


def build_document_payload(record: Dict[str, Any], page_count: int, parser_name: str) -> Dict[str, Any]:
    return {
        "announcement_id": record["announcement_id"],
        "stock_code": record["stock_code"],
        "company_name": record["company_name"],
        "announcement_title": record["announcement_title"],
        "announcement_date": record["announcement_date"],
        "announcement_type": record["announcement_type"],
        "source_pdf_path": record["local_file_path"],
        "page_count": page_count,
        "parsed_at": datetime.now().isoformat(timespec="seconds"),
        "parser_name": parser_name,
        "parse_status": "success",
    }


def parse_single_record(
    record: Dict[str, Any],
    paths: Dict[str, Path],
    config: Stage3Config,
    mineru_semaphore: Optional[Semaphore] = None,
) -> Dict[str, Any]:
    started_at = time.perf_counter()
    output_dir = build_output_dir(paths["parsed_root"], record)
    output_dir.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(record["local_file_path"])
    light_pages, light_units, light_quality = build_pages_from_light(doc)
    doc.close()

    fallback_reasons = should_trigger_mineru(record, light_quality, config.force_mineru)
    parser_used = LIGHT_PARSER_NAME
    mineru_triggered = bool(fallback_reasons)
    mineru_better: Optional[bool] = None
    mineru_quality: Optional[Dict[str, Any]] = None
    final_pages = light_pages
    final_units = light_units
    final_quality = light_quality

    if mineru_triggered:
        mineru_work_root = output_dir / "_mineru_work"
        if mineru_semaphore is None:
            content_list_path = run_mineru_parse(Path(record["local_file_path"]), mineru_work_root)
        else:
            with mineru_semaphore:
                content_list_path = run_mineru_parse(Path(record["local_file_path"]), mineru_work_root)
        mineru_pages, mineru_units, mineru_quality = transform_mineru_content_list(record, content_list_path)
        mineru_better = is_mineru_better(light_quality, mineru_quality)
        if mineru_better:
            parser_used = MINERU_PARSER_NAME
            final_pages = mineru_pages
            final_units = mineru_units
            final_quality = mineru_quality
        shutil.rmtree(mineru_work_root, ignore_errors=True)

    finalized_pages = finalize_pages(record, final_pages)
    finalized_units = finalize_units(record, final_units)
    document_payload = build_document_payload(record, final_quality["page_count"], parser_used)
    parse_report = {
        "announcement_id": record["announcement_id"],
        "stock_code": record["stock_code"],
        "announcement_title": record["announcement_title"],
        "page_count": final_quality["page_count"],
        "parsed_page_count": len(finalized_pages),
        "paragraph_unit_count": len([item for item in finalized_units if item["unit_type"] == "paragraph"]),
        "table_unit_count": len([item for item in finalized_units if item["unit_type"] == "table"]),
        "empty_page_count": final_quality["empty_page_count"],
        "warning_count": len([item for item in finalized_pages if item["parse_warning"]]),
        "parse_status": "success",
        "elapsed_seconds": round(time.perf_counter() - started_at, 2),
        "primary_parser": LIGHT_PARSER_NAME,
        "final_parser": parser_used,
        "mineru_triggered": mineru_triggered,
        "mineru_trigger_reasons": fallback_reasons,
        "mineru_quality_better": mineru_better,
        "light_quality": light_quality,
        "mineru_quality": mineru_quality,
        "final_quality": final_quality,
    }

    write_json(output_dir / "metadata.json", document_payload)
    write_json(output_dir / "document.json", document_payload)
    write_jsonl(output_dir / "pages.jsonl", finalized_pages)
    write_jsonl(output_dir / "units.jsonl", finalized_units)
    write_json(output_dir / "parse_report.json", parse_report)

    return {
        "announcement_id": record["announcement_id"],
        "stock_code": record["stock_code"],
        "announcement_type": record["announcement_type"],
        "output_dir": str(output_dir),
        "final_parser": parser_used,
        "mineru_triggered": mineru_triggered,
        "mineru_trigger_reasons": fallback_reasons,
        "mineru_quality_better": mineru_better,
        "page_count": final_quality["page_count"],
        "paragraph_unit_count": parse_report["paragraph_unit_count"],
        "table_unit_count": parse_report["table_unit_count"],
        "elapsed_seconds": parse_report["elapsed_seconds"],
    }


def record_parse_failure(path: Path, record: Dict[str, Any], exc: Exception, config: Stage3Config) -> None:
    append_jsonl(
        path,
        {
            "announcement_id": record.get("announcement_id"),
            "stock_code": record.get("stock_code"),
            "report_year": record.get("report_year"),
            "announcement_title": record.get("announcement_title"),
            "source_pdf_path": record.get("local_file_path"),
            "error_type": type(exc).__name__,
            "error_message": str(exc),
            "fetch_run_id": config.run_id,
            "failed_at": datetime.now().isoformat(timespec="seconds"),
        },
    )


def run_stage3_parse(config: Stage3Config) -> Dict[str, Any]:
    paths = ensure_stage3_dirs(config)
    manifest_records = load_manifest(paths["master_manifest_path"])
    target_records = select_records(manifest_records, config)

    for record in target_records:
        record_parse_progress(paths["progress_log_path"], config, "selected", record)

    print("===== Stage 3 运行配置 =====")
    print("run_id:", config.run_id)
    print("mode:", config.mode)
    print("stock_codes:", config.stock_codes)
    print("report_years:", config.report_years)
    print("announcement_type:", config.announcement_type)
    print("parse_workers:", config.parse_workers)
    print("mineru_workers:", config.mineru_workers)
    print("skip_existing:", config.skip_existing)
    print("force:", config.force)
    print("force_mineru:", config.force_mineru)
    print("target_count:", len(target_records))
    print("output_root:", config.output_root)

    success_results: List[Dict[str, Any]] = []
    skipped_results: List[Dict[str, Any]] = []
    failure_count = 0
    parser_counter: Counter[str] = Counter()
    trigger_reason_counter: Counter[str] = Counter()
    mineru_better_count = 0
    started_at = time.perf_counter()
    parse_jobs: List[Dict[str, Any]] = []

    for record in target_records:
        output_dir = build_output_dir(paths["parsed_root"], record)
        if config.skip_existing and should_skip_existing_output(output_dir, config.force):
            skipped_results.append(
                {
                    "announcement_id": record.get("announcement_id"),
                    "stock_code": record.get("stock_code"),
                    "announcement_type": record.get("announcement_type"),
                    "output_dir": str(output_dir),
                    "skip_reason": "existing_units_jsonl",
                }
            )
            record_parse_progress(
                paths["progress_log_path"],
                config,
                "skipped_existing",
                record,
                output_dir=str(output_dir),
                skip_reason="existing_units_jsonl",
            )
            continue
        parse_jobs.append(record)

    result_by_id: Dict[str, Dict[str, Any]] = {}
    failure_by_id: Dict[str, Exception] = {}
    mineru_semaphore = Semaphore(config.mineru_workers)
    if parse_jobs:
        worker_count = min(config.parse_workers, len(parse_jobs))
        if worker_count == 1:
            for record in parse_jobs:
                try:
                    result_by_id[record["announcement_id"]] = parse_single_record(
                        record,
                        paths,
                        config,
                        mineru_semaphore,
                    )
                except Exception as exc:
                    failure_by_id[record["announcement_id"]] = exc
        else:
            with ThreadPoolExecutor(max_workers=worker_count) as executor:
                future_to_record = {
                    executor.submit(
                        parse_single_record,
                        record,
                        paths,
                        config,
                        mineru_semaphore,
                    ): record
                    for record in parse_jobs
                }
                for future in as_completed(future_to_record):
                    record = future_to_record[future]
                    try:
                        result_by_id[record["announcement_id"]] = future.result()
                    except Exception as exc:
                        failure_by_id[record["announcement_id"]] = exc

    for record in parse_jobs:
        announcement_id = record["announcement_id"]
        failure = failure_by_id.get(announcement_id)
        if failure is not None:
            failure_count += 1
            record_parse_failure(paths["parse_failure_log_path"], record, failure, config)
            record_parse_progress(
                paths["progress_log_path"],
                config,
                "failure",
                record,
                error_type=type(failure).__name__,
                error_message=str(failure),
            )
            continue

        result = result_by_id[announcement_id]
        success_results.append(result)
        record_parse_progress(paths["progress_log_path"], config, "success", {**record, **result})
        parser_counter[result["final_parser"]] += 1
        for reason in result["mineru_trigger_reasons"]:
            trigger_reason_counter[reason] += 1
        if result["mineru_quality_better"]:
            mineru_better_count += 1

    summary = {
        "run_id": config.run_id,
        "mode": config.mode,
        "stock_codes": config.stock_codes,
        "report_years": config.report_years,
        "announcement_type": config.announcement_type,
        "parse_workers": config.parse_workers,
        "mineru_workers": config.mineru_workers,
        "skip_existing": config.skip_existing,
        "force": config.force,
        "force_mineru": config.force_mineru,
        "target_count": len(target_records),
        "success_count": len(success_results),
        "skipped_existing_count": len(skipped_results),
        "failure_count": failure_count,
        "parser_usage": dict(parser_counter),
        "mineru_trigger_reason_counts": dict(trigger_reason_counter),
        "mineru_quality_better_count": mineru_better_count,
        "elapsed_seconds": round(time.perf_counter() - started_at, 2),
        "sample_results": success_results[:5],
        "sample_skipped_results": skipped_results[:5],
        "finished_at": datetime.now().isoformat(timespec="seconds"),
    }
    write_json(paths["parse_runs_root"] / "{}.json".format(config.run_id), summary)
    write_json(paths["parse_runs_root"] / "run_summary.json", summary)
    record_parse_progress(
        paths["progress_log_path"],
        config,
        "finished",
        target_count=len(target_records),
        success_count=len(success_results),
        skipped_existing_count=len(skipped_results),
        failure_count=failure_count,
        elapsed_seconds=summary["elapsed_seconds"],
    )
    return summary


def parse_csv_values(raw_value: Optional[str]) -> List[str]:
    if not raw_value:
        return []
    return [item.strip() for item in raw_value.split(",") if item.strip()]


def parse_optional_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_csv_ints(raw_value: Optional[str]) -> List[int]:
    parsed_values: List[int] = []
    for item in parse_csv_values(raw_value):
        parsed_value = parse_optional_int(item)
        if parsed_value is None:
            raise ValueError("invalid integer value: {}".format(item))
        parsed_values.append(parsed_value)
    return parsed_values


def report_years_arg(raw_value: str) -> str:
    try:
        parse_csv_ints(raw_value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc
    return raw_value


def build_cli_config(args: argparse.Namespace) -> Stage3Config:
    stock_codes = parse_csv_values(args.stock_codes)
    return Stage3Config(
        output_root=Path(args.output_root),
        mode=args.mode,
        limit=args.limit,
        stock_codes=stock_codes or None,
        report_years=parse_csv_ints(args.report_years),
        announcement_type=args.announcement_type,
        parse_workers=args.parse_workers,
        mineru_workers=args.mineru_workers,
        skip_existing=args.skip_existing,
        force=args.force,
        force_mineru=args.force_mineru,
        run_id=args.run_id,
    )


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="任务 8 / Stage 3：公告解析与知识单元重构")
    parser.add_argument("--mode", choices=["smoke", "full"], default="smoke")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT))
    parser.add_argument("--stock-codes", default="")
    parser.add_argument("--report-years", type=report_years_arg, default="")
    parser.add_argument("--announcement-type", default="")
    parser.add_argument("--parse-workers", type=int, default=1)
    parser.add_argument("--mineru-workers", type=int, default=1)
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--force-mineru", action="store_true")
    parser.add_argument("--run-id", default="")
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()
    config = build_cli_config(args)
    summary = run_stage3_parse(config)
    print()
    print("===== Stage 3 运行结果 =====")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
