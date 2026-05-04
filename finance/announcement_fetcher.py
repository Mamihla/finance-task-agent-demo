"""任务 8 / Stage 2：公告数据获取与文件落盘。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import akshare as ak
import requests

from finance.stage2_config import (
    A_SHARE_20_ANNUAL_STOCK_POOL,
    Stage2Config,
    build_annual_20x3_full_config,
    build_annual_20x3_smoke_config,
    build_full_config,
    build_smoke_config,
)


NOTICE_CONTENT_API = "https://np-cnotice-stock.eastmoney.com/api/content/ann"
MASTER_MANIFEST_NAME = "announcements_master.jsonl"
FAILURE_LOG_NAME = "download_failures.jsonl"
FETCH_RUNS_DIR_NAME = "fetch_runs"
RAW_DIR_NAME = "raw"
MANIFESTS_DIR_NAME = "manifests"
DEFAULT_SOURCE_FILENAME = "source.pdf"
INVALID_RESPONSE_FILENAME = "download_response.bin"
PDF_MAGIC = b"%PDF-"
MIN_VALID_PDF_BYTES = 1024
MAX_SNIPPET_BYTES = 160
MAX_DETECTION_BYTES = 4096
CHINESE_YEAR_DIGITS = {
    "零": "0",
    "〇": "0",
    "一": "1",
    "二": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
    "九": "9",
}


def normalize_date_string(value: str) -> str:
    return value.replace("-", "")


def sanitize_filename_component(value: str, max_length: int = 80) -> str:
    cleaned = re.sub(r"[\\\\/:*?\"<>|\\s]+", "_", value.strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    if not cleaned:
        cleaned = "unknown"
    return cleaned[:max_length]


def extract_announcement_id(detail_url: str) -> str:
    match = re.search(r"/(AN\d+)\.html", detail_url)
    if match:
        return match.group(1)
    fallback = hashlib.sha256(detail_url.encode("utf-8")).hexdigest()[:16]
    return "URL_{}".format(fallback)


def extract_report_year(title: str) -> Optional[int]:
    if "年度报告" not in title or "半年度报告" in title or "季度报告" in title or "摘要" in title:
        return None

    arabic_match = re.search(r"(?<!\d)(20\d{2})\s*年?\s*年度报告", title)
    if arabic_match:
        return int(arabic_match.group(1))

    chinese_match = re.search(r"([二两〇零一三四五六七八九]{4})\s*年?\s*年度报告", title)
    if not chinese_match:
        return None

    digits = []
    for char in chinese_match.group(1).replace("两", "二"):
        digit = CHINESE_YEAR_DIGITS.get(char)
        if digit is None:
            return None
        digits.append(digit)
    return int("".join(digits))


def build_active_stock_pool(config: Stage2Config) -> Dict[str, str]:
    if config.max_stocks_per_run <= 0:
        return {}
    return dict(list(config.stock_pool.items())[: config.max_stocks_per_run])


def parse_jsonp_payload(text: str) -> Dict[str, Any]:
    start = text.find("(")
    end = text.rfind(")")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("无法解析 JSONP 响应")
    return json.loads(text[start + 1 : end])


def iter_dates_desc(start_date: str, end_date: str) -> Iterable[str]:
    start_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
    end_dt = datetime.strptime(end_date, "%Y-%m-%d").date()
    current = end_dt
    while current >= start_dt:
        yield current.strftime("%Y%m%d")
        current -= timedelta(days=1)


def ensure_output_dirs(config: Stage2Config) -> Dict[str, Path]:
    raw_root = config.output_root / RAW_DIR_NAME
    manifests_root = config.output_root / MANIFESTS_DIR_NAME
    fetch_runs_root = manifests_root / FETCH_RUNS_DIR_NAME
    raw_root.mkdir(parents=True, exist_ok=True)
    manifests_root.mkdir(parents=True, exist_ok=True)
    fetch_runs_root.mkdir(parents=True, exist_ok=True)
    return {
        "raw_root": raw_root,
        "manifests_root": manifests_root,
        "fetch_runs_root": fetch_runs_root,
        "master_manifest_path": manifests_root / MASTER_MANIFEST_NAME,
        "failure_log_path": manifests_root / FAILURE_LOG_NAME,
        "progress_log_path": fetch_runs_root / "{}.progress.jsonl".format(config.run_id),
    }


def print_run_config(config: Stage2Config) -> None:
    print("===== Stage 2 运行配置 =====")
    print("run_id:", config.run_id)
    print("dataset:", config.dataset)
    print("stock_count:", len(config.stock_pool))
    print("start_date:", config.start_date)
    print("end_date:", config.end_date)
    print("target_report_years:", config.target_report_years)
    print("target_announcement_types:", config.target_announcement_types)
    print("list_fetch_symbols:", config.list_fetch_symbols)
    print("max_stocks_per_run:", config.max_stocks_per_run)
    print("max_announcements_per_stock:", config.max_announcements_per_stock)
    print("max_announcements_total:", config.max_announcements_total)
    print("download_workers:", config.download_workers)
    print("output_root:", config.output_root)


def configure_console_encoding() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def fetch_notice_list(symbol: str, date_yyyymmdd: str) -> List[Dict[str, Any]]:
    try:
        df = ak.stock_notice_report(symbol=symbol, date=date_yyyymmdd)
    except KeyError as exc:
        if str(exc) == "'代码'":
            return []
        raise
    if df is None or df.empty:
        return []

    records: List[Dict[str, Any]] = []
    for row in df.to_dict(orient="records"):
        records.append(
            {
                "stock_code": str(row.get("代码", "")).zfill(6),
                "company_name": str(row.get("名称", "")).strip(),
                "announcement_title": str(row.get("公告标题", "")).strip(),
                "announcement_type_raw": str(row.get("公告类型", "")).strip(),
                "announcement_date": str(row.get("公告日期", "")).strip(),
                "detail_url": str(row.get("网址", "")).strip(),
                "list_symbol": symbol,
            }
        )
    return records


def classify_announcement(title: str, notice_type: str) -> Optional[str]:
    text = "{} {}".format(title, notice_type)

    if "半年度报告" in text or "季度报告" in text:
        return None
    if ("年度报告" in text or "年报" in text) and "摘要" not in text:
        return "年报"
    if "业绩预告" in text:
        return "业绩预告"
    if "业绩快报" in text:
        return "业绩快报"
    if "诉讼" in text or "仲裁" in text:
        return "诉讼 / 仲裁公告"
    if "担保" in text:
        return "对外担保公告"
    if "关联交易" in text:
        return "关联交易公告"
    return None


def filter_target_announcements(records: List[Dict[str, Any]], config: Stage2Config) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    kept: List[Dict[str, Any]] = []
    filtered_out: List[Dict[str, Any]] = []
    active_stock_pool = build_active_stock_pool(config)

    for item in records:
        if item["stock_code"] not in active_stock_pool:
            filtered_out.append({**item, "filter_reason": "stock_out_of_scope"})
            continue

        normalized_type = classify_announcement(item["announcement_title"], item["announcement_type_raw"])
        if normalized_type is None:
            filtered_out.append({**item, "filter_reason": "type_not_target"})
            continue

        if normalized_type not in config.target_announcement_types:
            filtered_out.append({**item, "filter_reason": "normalized_type_not_allowed"})
            continue

        report_year = extract_report_year(item["announcement_title"]) if normalized_type == "年报" else None
        if normalized_type == "年报" and config.target_report_years and report_year not in config.target_report_years:
            filtered_out.append(
                {
                    **item,
                    "announcement_type": normalized_type,
                    "report_year": report_year,
                    "filter_reason": "report_year_not_in_scope",
                }
            )
            continue

        kept.append(
            {
                **item,
                "announcement_type": normalized_type,
                "announcement_id": extract_announcement_id(item["detail_url"]),
                "report_year": report_year,
            }
        )

    return kept, filtered_out


def deduplicate_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    deduped: List[Dict[str, Any]] = []
    seen = set()
    for item in records:
        announcement_id = item["announcement_id"]
        if announcement_id in seen:
            continue
        seen.add(announcement_id)
        deduped.append(item)
    return deduped


def fetch_notice_detail(announcement_id: str, session: requests.Session, config: Stage2Config) -> Dict[str, Any]:
    response = session.get(
        NOTICE_CONTENT_API,
        params={
            "art_code": announcement_id,
            "client_source": "web",
            "page_index": 1,
            "cb": "jQuery",
        },
        timeout=config.request_timeout_seconds,
    )
    response.raise_for_status()
    payload = parse_jsonp_payload(response.text)
    data = payload.get("data") or {}
    if not data:
        raise ValueError("公告详情接口未返回 data")
    return data


def build_download_session(config: Stage2Config) -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": config.user_agent, "Referer": "https://data.eastmoney.com/"})
    return session


def build_announcement_dir(raw_root: Path, record: Dict[str, Any]) -> Path:
    dir_name = "{}_{}_{}".format(
        record["announcement_date"],
        sanitize_filename_component(record["announcement_type"], max_length=24),
        record["announcement_id"],
    )
    return raw_root / record["stock_code"] / dir_name


def compute_sha256(file_path: Path) -> str:
    digest = hashlib.sha256()
    with file_path.open("rb") as file_obj:
        for chunk in iter(lambda: file_obj.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_response_snippet(content: bytes) -> str:
    snippet = content[:MAX_SNIPPET_BYTES]
    try:
        return snippet.decode("utf-8", errors="ignore").replace("\r", " ").replace("\n", " ").strip()
    except Exception:
        return repr(snippet)


def classify_download_result(content: bytes, content_type: str) -> Dict[str, Any]:
    file_size = len(content)
    snippet = build_response_snippet(content)
    snippet_lower = snippet.lower()
    detection_text = content[:MAX_DETECTION_BYTES].decode("utf-8", errors="ignore")
    detection_lower = detection_text.lower()
    content_type_lower = (content_type or "").lower()
    has_pdf_magic = content.startswith(PDF_MAGIC)

    if file_size == 0:
        return {
            "download_status": "empty_file",
            "failure_reason": "下载结果为空文件",
            "file_size": file_size,
            "response_snippet": snippet,
            "is_valid_pdf": False,
        }

    if has_pdf_magic and file_size >= MIN_VALID_PDF_BYTES:
        return {
            "download_status": "success",
            "failure_reason": None,
            "file_size": file_size,
            "response_snippet": snippet,
            "is_valid_pdf": True,
        }

    if "<script" in detection_lower and (
        "location.href" in detection_lower
        or "__tst_status" in detection_lower
        or "eo_bot_ssid" in detection_lower
    ):
        return {
            "download_status": "script_challenge",
            "failure_reason": "命中脚本挑战页，未获取真实 PDF",
            "file_size": file_size,
            "response_snippet": snippet,
            "is_valid_pdf": False,
        }

    if "<html" in detection_lower or "<!doctype html" in detection_lower or "text/html" in content_type_lower:
        return {
            "download_status": "html_response",
            "failure_reason": "下载结果为 HTML 页面，不是真实 PDF",
            "file_size": file_size,
            "response_snippet": snippet,
            "is_valid_pdf": False,
        }

    if has_pdf_magic:
        return {
            "download_status": "invalid_pdf",
            "failure_reason": "命中 PDF 文件头但文件大小异常，判定为无效 PDF",
            "file_size": file_size,
            "response_snippet": snippet,
            "is_valid_pdf": False,
        }

    return {
        "download_status": "unknown_binary",
        "failure_reason": "下载结果不是可识别的 PDF/HTML/脚本挑战页",
        "file_size": file_size,
        "response_snippet": snippet,
        "is_valid_pdf": False,
    }


def extract_pdf_challenge_cookies(content: bytes) -> Optional[Dict[str, str]]:
    text = content.decode("utf-8", errors="ignore")
    wtk_match = re.search(r"WTKkN:(\d+)", text)
    boy_match = re.search(r"bOYDu:(\d+)", text)
    wye_match = re.search(r"wyeCN:(\d+)", text)
    ssid_match = re.search(r't=a\[_0x649a\("0x7"\)\]\(t,(\d+)\)', text)

    if not (wtk_match and boy_match and wye_match and ssid_match):
        return None

    status_value = str(
        int(wtk_match.group(1)) + int(boy_match.group(1)) + int(wye_match.group(1))
    ) + "#"

    return {
        "__tst_status": status_value,
        "EO_Bot_Ssid": ssid_match.group(1),
    }


def set_challenge_cookies(session: requests.Session, file_url: str, cookies: Dict[str, str]) -> None:
    host = urlparse(file_url).hostname or ""
    for key, value in cookies.items():
        session.cookies.set(key, value, domain=host, path="/")


def fetch_download_payload(file_url: str, session: requests.Session, config: Stage2Config) -> Dict[str, Any]:
    last_result: Optional[Dict[str, Any]] = None

    for attempt in range(2):
        response = session.get(file_url, timeout=config.request_timeout_seconds)
        response.raise_for_status()
        content = response.content
        content_type = response.headers.get("Content-Type", "")
        classification = classify_download_result(content, content_type)

        result = {
            "http_status": response.status_code,
            "content_type": content_type,
            "content": content,
            "classification": classification,
            "attempt": attempt + 1,
        }
        last_result = result

        if classification["download_status"] == "success":
            return result

        if classification["download_status"] != "script_challenge" or attempt == 1:
            return result

        cookies = extract_pdf_challenge_cookies(content)
        if not cookies:
            return result
        set_challenge_cookies(session, file_url, cookies)

    if last_result is None:
        raise ValueError("下载流程未返回任何结果")
    return last_result


def write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def remove_if_exists(path: Path) -> None:
    if path.exists():
        path.unlink()


def validate_local_pdf(file_path: Path) -> Dict[str, Any]:
    if not file_path.exists():
        return {
            "download_status": "missing_file",
            "failure_reason": "本地文件不存在",
            "file_size": 0,
            "response_snippet": "",
            "is_valid_pdf": False,
        }

    file_size = file_path.stat().st_size
    with file_path.open("rb") as file_obj:
        prefix = file_obj.read(max(MAX_SNIPPET_BYTES, len(PDF_MAGIC)))

    classification = classify_download_result(prefix, "")
    classification["file_size"] = file_size
    classification["is_valid_pdf"] = prefix.startswith(PDF_MAGIC) and file_size >= MIN_VALID_PDF_BYTES
    if classification["is_valid_pdf"]:
        classification["download_status"] = "success"
        classification["failure_reason"] = None
    elif classification["download_status"] == "success":
        classification["download_status"] = "invalid_pdf"
        classification["failure_reason"] = "本地文件通过前缀判定但文件大小异常"
    return classification


def build_metadata(
    record: Dict[str, Any],
    detail_data: Dict[str, Any],
    announcement_dir: Path,
    local_file_path: Path,
    content_type: str,
    http_status: int,
    file_size: int,
    download_status: str,
    response_snippet: str,
    failure_stage: Optional[str],
    failure_reason: Optional[str],
    file_sha256: Optional[str],
    config: Stage2Config,
) -> Dict[str, Any]:
    metadata = {
        "dataset": config.dataset,
        "announcement_id": record["announcement_id"],
        "stock_code": record["stock_code"],
        "company_name": record["company_name"],
        "announcement_title": record["announcement_title"],
        "announcement_date": record["announcement_date"],
        "announcement_type": record["announcement_type"],
        "report_year": record.get("report_year"),
        "source_url": detail_data.get("attach_url_web") or record["detail_url"],
        "detail_url": record["detail_url"],
        "local_dir": str(announcement_dir),
        "local_file_path": str(local_file_path),
        "download_status": download_status,
        "fetch_run_id": config.run_id,
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "content_type": content_type,
        "http_status": http_status,
        "file_size_bytes": file_size,
        "response_snippet": response_snippet,
        "failure_stage": failure_stage,
        "failure_reason": failure_reason,
    }
    if file_sha256:
        metadata["file_sha256"] = file_sha256
    return metadata


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def append_jsonl(path: Path, item: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file_obj:
        file_obj.write(json.dumps(item, ensure_ascii=False) + "\n")


def record_fetch_progress(
    path: Path,
    config: Stage2Config,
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


def load_manifest_index(path: Path) -> Dict[str, Dict[str, Any]]:
    if not path.exists():
        return {}

    index: Dict[str, Dict[str, Any]] = {}
    with path.open("r", encoding="utf-8") as file_obj:
        for line in file_obj:
            cleaned = line.strip()
            if not cleaned:
                continue
            item = json.loads(cleaned)
            announcement_id = item.get("announcement_id")
            if announcement_id:
                index[announcement_id] = item
    return index


def rewrite_manifest(path: Path, records: Dict[str, Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file_obj:
        for item in records.values():
            file_obj.write(json.dumps(item, ensure_ascii=False) + "\n")


def record_failure(
    path: Path,
    record: Dict[str, Any],
    error_type: str,
    error_message: str,
    config: Stage2Config,
    *,
    failure_stage: Optional[str] = None,
    failure_reason: Optional[str] = None,
    http_status: Optional[int] = None,
    content_type: Optional[str] = None,
    file_size: Optional[int] = None,
    response_snippet: Optional[str] = None,
) -> None:
    append_jsonl(
        path,
        {
            "dataset": config.dataset,
            "stock_code": record.get("stock_code"),
            "announcement_title": record.get("announcement_title"),
            "report_year": record.get("report_year"),
            "source_url": record.get("detail_url"),
            "announcement_id": record.get("announcement_id"),
            "error_type": error_type,
            "error_message": error_message,
            "failure_stage": failure_stage,
            "failure_reason": failure_reason,
            "http_status": http_status,
            "content_type": content_type,
            "file_size": file_size,
            "response_snippet": response_snippet,
            "fetch_run_id": config.run_id,
            "failed_at": datetime.now().isoformat(timespec="seconds"),
        },
    )


def scrub_invalid_manifest_entries(
    path: Path,
    failure_log_path: Path,
    config: Stage2Config,
) -> Tuple[Dict[str, Dict[str, Any]], int]:
    manifest_index = load_manifest_index(path)
    if not manifest_index:
        return {}, 0

    cleaned: Dict[str, Dict[str, Any]] = {}
    removed_count = 0

    for announcement_id, item in manifest_index.items():
        local_path_value = item.get("local_file_path")
        local_path = Path(local_path_value) if local_path_value else None
        if not local_path:
            removed_count += 1
            record_failure(
                failure_log_path,
                item,
                "ManifestValidationError",
                "manifest 记录缺少 local_file_path",
                config,
                failure_stage="manifest_revalidation",
                failure_reason="manifest 记录缺少本地路径",
            )
            continue

        validation = validate_local_pdf(local_path)
        if validation["download_status"] == "success":
            cleaned[announcement_id] = item
            continue

        removed_count += 1
        record_failure(
            failure_log_path,
            item,
            "InvalidExistingPdf",
            validation["failure_reason"] or "历史落盘文件不是真实 PDF",
            config,
            failure_stage="manifest_revalidation",
            failure_reason=validation["failure_reason"],
            file_size=validation["file_size"],
            response_snippet=validation["response_snippet"],
        )

    rewrite_manifest(path, cleaned)
    return cleaned, removed_count


def should_stop(selected_counts: Dict[str, int], total_selected: int, config: Stage2Config) -> bool:
    if total_selected >= config.max_announcements_total:
        return True

    target_codes = list(build_active_stock_pool(config))
    for code in target_codes:
        if selected_counts.get(code, 0) < config.max_announcements_per_stock:
            return False
    return True


def collect_candidate_announcements(config: Stage2Config) -> Dict[str, Any]:
    selected_counts: Dict[str, int] = defaultdict(int)
    selected_pairs = set()
    candidates: List[Dict[str, Any]] = []
    samples: List[Dict[str, Any]] = []
    list_failures: List[Dict[str, Any]] = []
    raw_total = 0
    filtered_total = 0
    kept_total = 0
    list_calls = 0

    for date_yyyymmdd in iter_dates_desc(config.start_date, config.end_date):
        for symbol in config.list_fetch_symbols:
            list_calls += 1
            try:
                records = fetch_notice_list(symbol, date_yyyymmdd)
            except Exception as exc:
                list_failures.append(
                    {
                        "stock_code": None,
                        "announcement_title": "LIST_FETCH::{}::{}".format(symbol, date_yyyymmdd),
                        "detail_url": None,
                        "announcement_id": None,
                        "error_type": type(exc).__name__,
                        "error_message": str(exc),
                        "stage": "list_fetch",
                    }
                )
                continue
            raw_total += len(records)
            kept, filtered_out = filter_target_announcements(records, config)
            filtered_total += len(filtered_out)
            kept = deduplicate_records(kept)

            for item in kept:
                stock_code = item["stock_code"]
                report_year = item.get("report_year")
                if config.target_report_years and report_year is not None:
                    pair_key = (stock_code, report_year)
                    if pair_key in selected_pairs:
                        continue
                if selected_counts[stock_code] >= config.max_announcements_per_stock:
                    continue
                if any(existing["announcement_id"] == item["announcement_id"] for existing in candidates):
                    continue
                candidates.append(item)
                selected_counts[stock_code] += 1
                if config.target_report_years and report_year is not None:
                    selected_pairs.add((stock_code, report_year))
                kept_total += 1
                if len(samples) < 3:
                    samples.append(
                        {
                            "stock_code": stock_code,
                            "announcement_date": item["announcement_date"],
                            "announcement_type": item["announcement_type"],
                            "report_year": report_year,
                            "announcement_title": item["announcement_title"],
                            "detail_url": item["detail_url"],
                        }
                    )
                if should_stop(selected_counts, len(candidates), config):
                    return {
                        "candidates": candidates,
                        "selected_counts": dict(selected_counts),
                        "selected_pairs": [
                            {"stock_code": code, "report_year": year}
                            for code, year in sorted(selected_pairs)
                        ],
                        "raw_total": raw_total,
                        "filtered_total": filtered_total,
                        "kept_total": kept_total,
                        "list_calls": list_calls,
                        "samples": samples,
                        "list_failures": list_failures,
                    }

    return {
        "candidates": candidates,
        "selected_counts": dict(selected_counts),
        "selected_pairs": [
            {"stock_code": code, "report_year": year}
            for code, year in sorted(selected_pairs)
        ],
        "raw_total": raw_total,
        "filtered_total": filtered_total,
        "kept_total": kept_total,
        "list_calls": list_calls,
        "samples": samples,
        "list_failures": list_failures,
    }


def save_announcement_record(
    record: Dict[str, Any],
    raw_root: Path,
    session: requests.Session,
    config: Stage2Config,
) -> Dict[str, Any]:
    detail_data = fetch_notice_detail(record["announcement_id"], session, config)
    source_url = detail_data.get("attach_url_web") or detail_data.get("attach_url")
    if not source_url:
        raise ValueError("公告详情未提供可下载附件链接")

    announcement_dir = build_announcement_dir(raw_root, record)
    announcement_dir.mkdir(parents=True, exist_ok=True)
    source_file_path = announcement_dir / DEFAULT_SOURCE_FILENAME
    invalid_response_path = announcement_dir / INVALID_RESPONSE_FILENAME

    remove_if_exists(source_file_path)
    remove_if_exists(invalid_response_path)

    download_result = fetch_download_payload(source_url, session, config)
    classification = download_result["classification"]
    content = download_result["content"]
    content_type = download_result["content_type"]
    http_status = download_result["http_status"]
    file_size_bytes = classification["file_size"]

    file_sha256: Optional[str] = None
    local_file_path = source_file_path
    failure_stage: Optional[str] = None
    failure_reason: Optional[str] = None

    if classification["download_status"] == "success":
        write_bytes(source_file_path, content)
        file_sha256 = compute_sha256(source_file_path)
    else:
        write_bytes(invalid_response_path, content)
        local_file_path = invalid_response_path
        failure_stage = "download_validation"
        failure_reason = classification["failure_reason"]

    metadata = build_metadata(
        record=record,
        detail_data=detail_data,
        announcement_dir=announcement_dir,
        local_file_path=local_file_path,
        content_type=content_type,
        http_status=http_status,
        file_size=file_size_bytes,
        download_status=classification["download_status"],
        response_snippet=classification["response_snippet"],
        failure_stage=failure_stage,
        failure_reason=failure_reason,
        file_sha256=file_sha256,
        config=config,
    )
    write_json(announcement_dir / "metadata.json", metadata)

    if classification["download_status"] != "success":
        raise ValueError(classification["failure_reason"] or classification["download_status"])

    manifest_record = {
        "dataset": metadata["dataset"],
        "announcement_id": metadata["announcement_id"],
        "stock_code": metadata["stock_code"],
        "company_name": metadata["company_name"],
        "announcement_title": metadata["announcement_title"],
        "announcement_date": metadata["announcement_date"],
        "announcement_type": metadata["announcement_type"],
        "report_year": metadata["report_year"],
        "source_url": metadata["source_url"],
        "local_dir": metadata["local_dir"],
        "local_file_path": metadata["local_file_path"],
        "download_status": metadata["download_status"],
        "fetched_at": metadata["fetched_at"],
    }

    return {
        "metadata": metadata,
        "manifest_record": manifest_record,
        "file_size_bytes": file_size_bytes,
    }


def save_announcement_record_with_fresh_session(
    record: Dict[str, Any],
    raw_root: Path,
    config: Stage2Config,
) -> Dict[str, Any]:
    session = build_download_session(config)
    return save_announcement_record(
        record=record,
        raw_root=raw_root,
        session=session,
        config=config,
    )


def build_run_coverage_summary(
    config: Stage2Config,
    success_records: List[Dict[str, Any]],
    existing_manifest_records: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    expected_pairs = [
        {"stock_code": stock_code, "report_year": report_year}
        for stock_code in build_active_stock_pool(config)
        for report_year in config.target_report_years
    ]
    covered_set = set()
    coverage_records: List[Dict[str, Any]] = []
    if existing_manifest_records:
        coverage_records.extend(existing_manifest_records.values())
    coverage_records.extend(success_records)

    for record in coverage_records:
        manifest_record = record.get("manifest_record", record)
        stock_code = manifest_record.get("stock_code")
        report_year = manifest_record.get("report_year")
        if stock_code is None or report_year is None:
            continue
        covered_set.add((str(stock_code), int(report_year)))

    covered_pairs = [
        pair
        for pair in expected_pairs
        if (pair["stock_code"], pair["report_year"]) in covered_set
    ]
    missing_pairs = [
        pair
        for pair in expected_pairs
        if (pair["stock_code"], pair["report_year"]) not in covered_set
    ]
    return {
        "expected_pair_count": len(expected_pairs),
        "covered_pair_count": len(covered_pairs),
        "missing_pair_count": len(missing_pairs),
        "covered_pairs": covered_pairs,
        "missing_pairs": missing_pairs,
    }


def run_stage2_fetch(config: Stage2Config) -> Dict[str, Any]:
    started_at = time.perf_counter()
    print_run_config(config)
    paths = ensure_output_dirs(config)

    candidate_result = collect_candidate_announcements(config)
    candidates = candidate_result["candidates"]
    list_failures = candidate_result["list_failures"]

    for record in candidates:
        record_fetch_progress(paths["progress_log_path"], config, "candidate", record)

    for failure in list_failures:
        record_failure(
            paths["failure_log_path"],
            failure,
            failure["error_type"],
            failure["error_message"],
            config,
        )

    print()
    print("===== 单轮列表白盒观测 =====")
    print("公告列表总条数:", candidate_result["raw_total"])
    print("过滤剔除条数:", candidate_result["filtered_total"])
    print("过滤保留条数:", candidate_result["kept_total"])
    print("列表接口调用次数:", candidate_result["list_calls"])
    print("列表获取失败数:", len(list_failures))
    print("每只股票选中条数:", candidate_result["selected_counts"])
    print("前 3 条样本:")
    for sample in candidate_result["samples"]:
        print(sample)

    existing_manifest, invalid_manifest_removed = scrub_invalid_manifest_entries(
        paths["master_manifest_path"],
        paths["failure_log_path"],
        config,
    )
    new_manifest_records: List[Dict[str, Any]] = []
    success_records: List[Dict[str, Any]] = []
    duplicate_skipped = 0
    download_failures = 0
    pending_records: List[Dict[str, Any]] = []

    for record in candidates:
        if record["announcement_id"] in existing_manifest:
            duplicate_skipped += 1
            record_fetch_progress(paths["progress_log_path"], config, "duplicate", record)
            continue
        pending_records.append(record)

    saved_by_id: Dict[str, Dict[str, Any]] = {}
    failure_by_id: Dict[str, Exception] = {}

    if pending_records:
        worker_count = min(max(int(config.download_workers), 1), len(pending_records))
        if worker_count == 1:
            session = build_download_session(config)
            for record in pending_records:
                try:
                    saved_by_id[record["announcement_id"]] = save_announcement_record(
                        record=record,
                        raw_root=paths["raw_root"],
                        session=session,
                        config=config,
                    )
                except Exception as exc:
                    failure_by_id[record["announcement_id"]] = exc
        else:
            with ThreadPoolExecutor(max_workers=worker_count) as executor:
                future_to_record = {
                    executor.submit(
                        save_announcement_record_with_fresh_session,
                        record,
                        paths["raw_root"],
                        config,
                    ): record
                    for record in pending_records
                }
                for future in as_completed(future_to_record):
                    record = future_to_record[future]
                    try:
                        saved_by_id[record["announcement_id"]] = future.result()
                    except Exception as exc:
                        failure_by_id[record["announcement_id"]] = exc

    for record in pending_records:
        announcement_id = record["announcement_id"]
        failure = failure_by_id.get(announcement_id)
        if failure is not None:
            download_failures += 1
            record_failure(
                paths["failure_log_path"],
                record,
                type(failure).__name__,
                str(failure),
                config,
                failure_stage="save_announcement_record",
            )
            record_fetch_progress(
                paths["progress_log_path"],
                config,
                "failure",
                record,
                error_type=type(failure).__name__,
                error_message=str(failure),
                failure_stage="save_announcement_record",
            )
            continue

        saved = saved_by_id[announcement_id]
        success_records.append(saved)
        new_manifest_records.append(saved["manifest_record"])
        record_fetch_progress(paths["progress_log_path"], config, "success", saved["manifest_record"])

    for manifest_record in new_manifest_records:
        append_jsonl(paths["master_manifest_path"], manifest_record)

    elapsed_seconds = round(time.perf_counter() - started_at, 2)
    total_manifest_count = len(load_manifest_index(paths["master_manifest_path"]))
    file_size_counter = Counter(
        record["manifest_record"]["stock_code"] for record in success_records
    )

    run_summary = {
        "run_id": config.run_id,
        "dataset": config.dataset,
        "config": config.as_dict(),
        "candidate_count": len(candidates),
        "selected_counts": candidate_result["selected_counts"],
        "selected_pairs": candidate_result["selected_pairs"],
        "raw_total": candidate_result["raw_total"],
        "filtered_total": candidate_result["filtered_total"],
        "kept_total": candidate_result["kept_total"],
        "list_calls": candidate_result["list_calls"],
        "list_failure_count": len(list_failures),
        "new_manifest_records": len(new_manifest_records),
        "invalid_manifest_removed": invalid_manifest_removed,
        "duplicate_skipped": duplicate_skipped,
        "download_success_count": len(success_records),
        "download_failure_count": download_failures,
        "manifest_total_count": total_manifest_count,
        "success_by_stock": dict(file_size_counter),
        "coverage": build_run_coverage_summary(
            config,
            success_records,
            existing_manifest_records=existing_manifest,
        ),
        "download_workers": config.download_workers,
        "sample_successes": [record["metadata"] for record in success_records[:3]],
        "elapsed_seconds": elapsed_seconds,
        "finished_at": datetime.now().isoformat(timespec="seconds"),
    }

    write_json(paths["fetch_runs_root"] / "{}.json".format(config.run_id), run_summary)
    write_json(paths["fetch_runs_root"] / "run_summary.json", run_summary)
    record_fetch_progress(
        paths["progress_log_path"],
        config,
        "finished",
        candidate_count=len(candidates),
        duplicate_skipped=duplicate_skipped,
        download_success_count=len(success_records),
        download_failure_count=download_failures,
        manifest_total_count=total_manifest_count,
        elapsed_seconds=elapsed_seconds,
    )
    return run_summary


def build_cli_config(args: argparse.Namespace) -> Stage2Config:
    dataset = getattr(args, "dataset", "legacy")
    mode = getattr(args, "mode", "smoke")
    if dataset == "annual_20x3":
        config = build_annual_20x3_smoke_config() if mode == "smoke" else build_annual_20x3_full_config()
    else:
        config = build_smoke_config() if mode == "smoke" else build_full_config()

    if getattr(args, "report_years", None):
        report_years = [int(value.strip()) for value in args.report_years.split(",") if value.strip()]
        config = replace(config, target_report_years=report_years)
    if getattr(args, "stock_codes", None):
        stock_codes = [value.strip().zfill(6) for value in args.stock_codes.split(",") if value.strip()]
        stock_pool = {
            code: config.stock_pool.get(code) or A_SHARE_20_ANNUAL_STOCK_POOL.get(code) or code
            for code in stock_codes
        }
        config = replace(
            config,
            stock_pool=stock_pool,
            max_stocks_per_run=min(config.max_stocks_per_run, len(stock_pool)) if stock_pool else 0,
        )
    if getattr(args, "start_date", None) is not None:
        config = replace(config, start_date=args.start_date)
    if getattr(args, "end_date", None) is not None:
        config = replace(config, end_date=args.end_date)
    if getattr(args, "download_workers", None) is not None:
        config = replace(config, download_workers=args.download_workers)
    if getattr(args, "run_id", None) is not None:
        config = replace(config, run_id=args.run_id)
    if args.max_announcements_per_stock is not None:
        config = replace(config, max_announcements_per_stock=args.max_announcements_per_stock)
    if args.max_announcements_total is not None:
        config = replace(config, max_announcements_total=args.max_announcements_total)
    if args.max_stocks_per_run is not None:
        config = replace(config, max_stocks_per_run=args.max_stocks_per_run)
    if args.output_root is not None:
        config = replace(config, output_root=Path(args.output_root))

    return config


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="任务 8 / Stage 2：公告抓取与落盘")
    parser.add_argument("--mode", choices=["smoke", "full"], default="smoke", help="smoke=单股票最小闭环, full=8 只股票批量运行")
    parser.add_argument("--dataset", choices=["legacy", "annual_20x3"], default="legacy", help="legacy=原 Stage 2 范围, annual_20x3=20 家三年年报扩库")
    parser.add_argument("--report-years", type=str, default=None, help="逗号分隔的目标报告年度，例如 2023,2024,2025")
    parser.add_argument("--stock-codes", type=str, default=None, help="逗号分隔的股票代码覆盖范围")
    parser.add_argument("--start-date", type=str, default=None, help="覆盖披露窗口开始日期 YYYY-MM-DD")
    parser.add_argument("--end-date", type=str, default=None, help="覆盖披露窗口结束日期 YYYY-MM-DD")
    parser.add_argument("--download-workers", type=int, default=None, help="下载 worker 数；当前主线程统一写 manifest/failure log")
    parser.add_argument("--run-id", type=str, default=None, help="覆盖本次运行 ID")
    parser.add_argument("--max-announcements-per-stock", type=int, default=None, help="覆盖每只股票公告上限")
    parser.add_argument("--max-announcements-total", type=int, default=None, help="覆盖本次运行公告总上限")
    parser.add_argument("--max-stocks-per-run", type=int, default=None, help="覆盖本次运行股票数量上限")
    parser.add_argument("--output-root", type=str, default=None, help="覆盖输出根目录")
    return parser.parse_args()


def main() -> None:
    configure_console_encoding()
    args = parse_args()
    config = build_cli_config(args)
    summary = run_stage2_fetch(config)
    print()
    print("===== Stage 2 运行结果 =====")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
