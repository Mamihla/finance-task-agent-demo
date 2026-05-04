"""Online annual-report fallback and cache helpers."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

try:
    import akshare.stock_feature.stock_disclosure_cninfo as cninfo_mod
except ModuleNotFoundError:  # pragma: no cover - optional runtime dependency
    cninfo_mod = None
try:
    import fitz
except ModuleNotFoundError:  # pragma: no cover - optional runtime dependency
    fitz = None
import requests

from finance.stage2_config import STAGE1_STOCK_POOL
from finance.stage9_runner import (
    extract_glossary_from_paragraph,
    extract_glossary_from_row,
    normalize_metric_record,
    parse_table_unit,
    write_json,
    write_jsonl,
)
from finance.structured_extractor import extract_metrics


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "data" / "finance_reports"
ONLINE_CACHE_DIR_NAME = "online_annual_cache"
ONLINE_INDEX_NAME = "annual_reports_index.jsonl"
ONLINE_SOURCE_LAYER = "online_annual_cache"
DEFAULT_CACHE_ROOT = DEFAULT_OUTPUT_ROOT / ONLINE_CACHE_DIR_NAME
DEFAULT_INDEX_PATH = DEFAULT_CACHE_ROOT / ONLINE_INDEX_NAME
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0 Safari/537.36"
)
PDF_MAGIC = b"%PDF-"
ANNUAL_REPORT_TITLE_TEMPLATE = "{year}年年度报告"
ANNUAL_REPORT_SUMMARY_TOKEN = "摘要"
ANNUAL_REPORT_REVIEW_TOKENS = ("书面审核意见", "审核意见")
ANNUAL_REPORT_DERIVED_NOTICE_TOKENS = ("公告",)
ANNUAL_REPORT_OUTDATED_VERSION_TOKENS = ("更新前",)
ANNUAL_REPORT_REVISION_TOKENS = ("修订", "更新后", "更正后")
ANNUAL_REPORT_ENGLISH_TOKENS = ("英文版", "英文简版", "英文")
ANNUAL_REPORT_VARIANT_PRIORITIES = {
    "standard_cn": 0,
    "revised_cn": 1,
    "english": 2,
}

METADATA_NAME = "metadata.json"
PAGES_NAME = "pages.jsonl"
UNITS_NAME = "units.jsonl"
SOURCE_PDF_NAME = "source.pdf"
METRICS_NAME = "metrics.jsonl"
METRICS_NORMALIZED_NAME = "metrics_normalized.jsonl"
TABLE_ROWS_NAME = "table_rows.jsonl"
GLOSSARY_TERMS_NAME = "glossary_terms.jsonl"

PATH_KEY_TO_FILENAME = {
    "metadata_path": METADATA_NAME,
    "pages_path": PAGES_NAME,
    "units_path": UNITS_NAME,
    "source_pdf_path": SOURCE_PDF_NAME,
    "metrics_path": METRICS_NAME,
    "metrics_normalized_path": METRICS_NORMALIZED_NAME,
    "table_rows_path": TABLE_ROWS_NAME,
    "glossary_terms_path": GLOSSARY_TERMS_NAME,
}
BASE_PATH_KEYS = {"metadata_path", "pages_path", "units_path", "source_pdf_path"}

ONLINE_ANNUAL_QUESTION_TYPES = {
    "annual_report_summary",
    "annual_report_highlights",
    "financial_metric",
    "glossary",
}
BASE_PAGE_KEYWORDS = [
    "管理层讨论与分析",
    "经营情况讨论与分析",
    "主要会计数据和财务指标",
    "主要财务指标",
    "主要业务",
    "核心竞争力",
    "释义",
    "营业收入",
    "归属于上市公司股东的净利润",
    "归属于上市公司股东的扣除非经常性损益的净利润",
    "经营活动产生的现金流量净额",
    "资产负债率",
]
ANNUAL_QUERY_KEYWORDS = [
    "年报",
    "年度报告",
    "年度财报",
    "经营结果",
    "经营重点",
    "主要业务",
    "主营业务",
    "营业收入",
    "归母净利润",
    "净利润",
    "扣非净利润",
    "经营活动现金流",
    "资产负债率",
    "释义",
    "指什么",
    "本公司",
    "上市公司",
]
EXCLUDED_QUERY_KEYWORDS = [
    "业绩预告",
    "业绩快报",
    "季度",
    "半年度",
    "关联交易",
    "诉讼",
    "担保",
]
QUERY_TERM_PATTERN = re.compile(r"[\u4e00-\u9fa5A-Za-z0-9]{2,}")
RAW_METRIC_REQUIRED_KEYS = {
    "metric_name",
    "metric_value",
    "period",
    "announcement_id",
    "announcement_title",
    "announcement_date",
    "company_name",
}
NORMALIZED_METRIC_REQUIRED_KEYS = {
    "standard_metric_name",
    "metric_value_numeric_text",
    "period_year",
    "announcement_id",
    "company_name",
}
GLOSSARY_REQUIRED_KEYS = {
    "term",
    "definition",
    "announcement_id",
    "company_name",
    "evidence_page",
}
TABLE_ROW_REQUIRED_KEYS = {
    "row_id",
    "row_text",
    "cells",
    "source_unit_id",
    "announcement_id",
}

SHANGHAI_TZ = timezone(timedelta(hours=8))
COMPANY_TO_STOCK_CODE = {company: code for code, company in STAGE1_STOCK_POOL.items()}


@dataclass(frozen=True)
class OnlineAnnualReportConfig:
    cache_root: Path = DEFAULT_CACHE_ROOT
    request_timeout_seconds: int = 20
    max_selected_pages: int = 12
    user_agent: str = DEFAULT_USER_AGENT


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def ensure_cache_dirs(config: Optional[OnlineAnnualReportConfig] = None) -> Path:
    config = config or OnlineAnnualReportConfig()
    cache_root = Path(config.cache_root)
    cache_root.mkdir(parents=True, exist_ok=True)
    return cache_root


def _normalize_record_paths(record: Dict[str, Any]) -> Dict[str, Any]:
    normalized = dict(record or {})
    local_dir_text = str(normalized.get("local_dir", "") or "").strip()
    if not local_dir_text:
        metadata_path_text = str(normalized.get("metadata_path", "") or "").strip()
        if metadata_path_text:
            local_dir_text = str(Path(metadata_path_text).parent)
    if local_dir_text:
        normalized["local_dir"] = local_dir_text
        local_dir = Path(local_dir_text)
        for path_key, filename in PATH_KEY_TO_FILENAME.items():
            normalized.setdefault(path_key, str(local_dir / filename))
    return normalized


def load_cached_report_index(config: Optional[OnlineAnnualReportConfig] = None) -> List[Dict[str, Any]]:
    config = config or OnlineAnnualReportConfig()
    index_path = Path(config.cache_root) / ONLINE_INDEX_NAME
    return [_normalize_record_paths(item) for item in read_jsonl(index_path)]


def save_cached_report_index(records: Iterable[Dict[str, Any]], *, config: Optional[OnlineAnnualReportConfig] = None) -> None:
    config = config or OnlineAnnualReportConfig()
    cache_root = ensure_cache_dirs(config)
    write_jsonl(cache_root / ONLINE_INDEX_NAME, [_normalize_record_paths(item) for item in records])


def upsert_cached_record(record: Dict[str, Any], *, config: Optional[OnlineAnnualReportConfig] = None) -> Dict[str, Any]:
    normalized_record = _normalize_record_paths(record)
    records = load_cached_report_index(config=config)
    deduped: List[Dict[str, Any]] = []
    for item in records:
        if (
            str(item.get("stock_code", "")).strip() == str(normalized_record.get("stock_code", "")).strip()
            and str(item.get("report_year", "")).strip() == str(normalized_record.get("report_year", "")).strip()
        ):
            continue
        deduped.append(item)
    deduped.append(normalized_record)
    save_cached_report_index(deduped, config=config)
    return normalized_record


def find_cached_record(
    stock_code: str,
    report_year: str,
    config: Optional[OnlineAnnualReportConfig] = None,
) -> Optional[Dict[str, Any]]:
    for record in load_cached_report_index(config=config):
        if (
            str(record.get("stock_code", "")).strip() == str(stock_code or "").strip()
            and str(record.get("report_year", "")).strip() == str(report_year or "").strip()
        ):
            return record
    return None


def is_cache_record_complete(record: Dict[str, Any]) -> bool:
    normalized_record = _normalize_record_paths(record)
    return all(Path(str(normalized_record.get(path_key, "") or "")).exists() for path_key in BASE_PATH_KEYS)


def _validate_base_artifacts(record: Dict[str, Any]) -> None:
    missing_paths = [
        str(record.get(path_key, "") or "")
        for path_key in BASE_PATH_KEYS
        if not Path(str(record.get(path_key, "") or "")).exists()
    ]
    if missing_paths:
        raise FileNotFoundError("Missing cached annual-report artifacts: {}".format(", ".join(missing_paths)))


def detect_company_name(query: str) -> str:
    query_text = str(query or "").strip()
    for company_name in COMPANY_TO_STOCK_CODE:
        if company_name in query_text:
            return company_name
    return ""


def extract_year(query: str) -> str:
    match = re.search(r"(20\d{2})", str(query or ""))
    return match.group(1) if match else ""


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def normalize_title(value: str) -> str:
    return re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", str(value or "")))


def _build_listing_record(item: Dict[str, Any], stock_code: str, report_year: str) -> Dict[str, Any]:
    announcement_date = _format_announcement_date(item.get("announcementTime"))
    return {
        "stock_code": str(item.get("secCode", "")).strip() or stock_code,
        "company_name": STAGE1_STOCK_POOL.get(stock_code, "") or str(item.get("secName", "")).strip(),
        "announcement_id": str(item.get("announcementId", "")).strip(),
        "announcement_title": str(item.get("announcementTitle", "")).strip(),
        "announcement_date": announcement_date,
        "report_year": str(report_year),
        "org_id": str(item.get("orgId", "")).strip(),
        "adjunct_url": str(item.get("adjunctUrl", "")).strip(),
        "pdf_url": normalize_pdf_url(item.get("adjunctUrl", "")),
        "detail_url": (
            "https://www.cninfo.com.cn/new/disclosure/detail?stockCode={stock}&announcementId={announcement}"
            "&orgId={org_id}&announcementTime={date}"
        ).format(
            stock=stock_code,
            announcement=item.get("announcementId", ""),
            org_id=item.get("orgId", ""),
            date=announcement_date,
        ),
    }


def classify_annual_report_title(title: str, report_year: str) -> Dict[str, str]:
    normalized_title = normalize_title(title)
    required_fragment = ANNUAL_REPORT_TITLE_TEMPLATE.format(year=report_year)
    if required_fragment not in normalized_title:
        return {"accepted": "", "variant": "", "reason": "missing_target_fragment"}
    if ANNUAL_REPORT_SUMMARY_TOKEN in normalized_title:
        return {"accepted": "", "variant": "", "reason": "summary"}
    if any(token in normalized_title for token in ANNUAL_REPORT_REVIEW_TOKENS):
        return {"accepted": "", "variant": "", "reason": "review_notice"}
    if any(token in normalized_title for token in ANNUAL_REPORT_OUTDATED_VERSION_TOKENS):
        return {"accepted": "", "variant": "", "reason": "outdated_version"}
    if any(token in normalized_title for token in ANNUAL_REPORT_DERIVED_NOTICE_TOKENS):
        return {"accepted": "", "variant": "", "reason": "derived_notice"}
    if any(token in normalized_title for token in ANNUAL_REPORT_ENGLISH_TOKENS):
        return {"accepted": "true", "variant": "english", "reason": ""}
    if any(token in normalized_title for token in ANNUAL_REPORT_REVISION_TOKENS):
        return {"accepted": "true", "variant": "revised_cn", "reason": ""}
    return {"accepted": "true", "variant": "standard_cn", "reason": ""}


def select_best_annual_report(
    announcements: List[Dict[str, Any]],
    report_year: str,
) -> tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    diagnostics: Dict[str, Any] = {
        "candidate_count": len(announcements),
        "accepted_candidate_count": 0,
        "selected_title": "",
        "selected_variant": "",
        "excluded_reason_counts": {},
        "raw_titles": [str(item.get("announcement_title", "")).strip() for item in announcements[:8]],
        "accepted_titles": [],
    }
    accepted_candidates: List[tuple[int, str, Dict[str, Any]]] = []

    for announcement in announcements:
        title = str(announcement.get("announcement_title", "")).strip()
        classified = classify_annual_report_title(title, report_year)
        if not classified["accepted"]:
            reason = classified["reason"] or "filtered_out"
            diagnostics["excluded_reason_counts"][reason] = diagnostics["excluded_reason_counts"].get(reason, 0) + 1
            continue
        variant = classified["variant"] or "standard_cn"
        accepted_candidates.append(
            (
                ANNUAL_REPORT_VARIANT_PRIORITIES[variant],
                variant,
                dict(announcement),
            )
        )

    diagnostics["accepted_candidate_count"] = len(accepted_candidates)
    accepted_candidates.sort(
        key=lambda item: (
            str(item[2].get("announcement_date", "")),
            str(item[2].get("announcement_id", "")),
        ),
        reverse=True,
    )
    accepted_candidates.sort(key=lambda item: item[0])
    diagnostics["accepted_titles"] = [item[2]["announcement_title"] for item in accepted_candidates[:8]]

    if not accepted_candidates:
        return None, diagnostics

    _, selected_variant, selected_announcement = accepted_candidates[0]
    diagnostics["selected_title"] = str(selected_announcement.get("announcement_title", "")).strip()
    diagnostics["selected_variant"] = selected_variant
    return selected_announcement, diagnostics


def is_online_annual_report_query_eligible(query: str) -> bool:
    query_text = str(query or "").strip()
    if not query_text:
        return False
    if not detect_company_name(query_text):
        return False
    if not extract_year(query_text):
        return False
    if any(keyword in query_text for keyword in EXCLUDED_QUERY_KEYWORDS):
        return False
    return any(keyword in query_text for keyword in ANNUAL_QUERY_KEYWORDS)


def is_online_annual_question_type(question_type: str) -> bool:
    return str(question_type or "").strip() in ONLINE_ANNUAL_QUESTION_TYPES


def build_session(config: OnlineAnnualReportConfig) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": config.user_agent,
            "Referer": "https://www.cninfo.com.cn/",
            "Origin": "https://www.cninfo.com.cn",
            "Accept": "application/json, text/plain, */*",
            "X-Requested-With": "XMLHttpRequest",
        }
    )
    return session


def normalize_pdf_url(url: str) -> str:
    url_text = str(url or "").strip()
    if not url_text:
        return ""
    if url_text.startswith("http://") or url_text.startswith("https://"):
        return url_text
    return "https://static.cninfo.com.cn/{}".format(url_text.lstrip("/"))


def _format_announcement_date(timestamp_ms: Any) -> str:
    try:
        timestamp_value = int(timestamp_ms)
    except (TypeError, ValueError):
        return ""
    return (
        datetime.fromtimestamp(timestamp_value / 1000, tz=timezone.utc)
        .astimezone(SHANGHAI_TZ)
        .strftime("%Y-%m-%d")
    )


def fetch_annual_report_candidates(stock_code: str, report_year: str) -> List[Dict[str, Any]]:
    if cninfo_mod is None:
        raise RuntimeError("akshare is required to fetch online annual reports")
    stock_id_map = cninfo_mod.__get_stock_json("沪深京")
    category_dict = cninfo_mod.__get_category_dict()
    report_year_int = int(report_year)
    payload = {
        "pageNum": "1",
        "pageSize": "30",
        "column": "szse",
        "tabName": "fulltext",
        "plate": "",
        "stock": "{},{}".format(stock_code, stock_id_map[stock_code]),
        "searchkey": "",
        "secid": "",
        "category": category_dict["年报"],
        "trade": "",
        "seDate": "{}-01-01~{}-12-31".format(report_year, report_year_int + 1),
        "sortName": "",
        "sortType": "",
        "isHLtitle": "true",
    }

    response = requests.post(
        "http://www.cninfo.com.cn/new/hisAnnouncement/query",
        data=payload,
        timeout=20,
    )
    response.raise_for_status()
    payload_json = response.json()
    total_count = int(payload_json.get("totalAnnouncement") or 0)
    page_count = max(1, math.ceil(total_count / 30)) if total_count else 1

    announcements: List[Dict[str, Any]] = []
    for page_num in range(1, page_count + 1):
        payload["pageNum"] = str(page_num)
        page_response = requests.post(
            "http://www.cninfo.com.cn/new/hisAnnouncement/query",
            data=payload,
            timeout=20,
        )
        page_response.raise_for_status()
        page_json = page_response.json()
        for item in page_json.get("announcements") or []:
            announcements.append(_build_listing_record(item, stock_code, report_year))

    announcements.sort(
        key=lambda item: (
            str(item.get("announcement_date", "")),
            str(item.get("announcement_id", "")),
        ),
        reverse=True,
    )
    return announcements


def fetch_annual_report_listing(stock_code: str, report_year: str) -> List[Dict[str, Any]]:
    selected_announcement, _ = select_best_annual_report(
        fetch_annual_report_candidates(stock_code, report_year),
        report_year,
    )
    return [selected_announcement] if selected_announcement else []


def fetch_bulletin_detail(
    report: Dict[str, Any],
    session: requests.Session,
    config: OnlineAnnualReportConfig,
) -> Dict[str, Any]:
    detail_payload = {
        "announcementId": str(report.get("announcement_id", "")).strip(),
        "stockCode": str(report.get("stock_code", "")).strip(),
        "announcementTime": str(report.get("announcement_date", "")).strip(),
        "orgId": str(report.get("org_id", "")).strip(),
    }

    try:
        response = session.post(
            "https://www.cninfo.com.cn/new/announcement/bulletin_detail",
            data=detail_payload,
            timeout=config.request_timeout_seconds,
        )
        if response.ok:
            payload = response.json()
            if isinstance(payload, dict):
                file_url = normalize_pdf_url(
                    payload.get("fileUrl")
                    or payload.get("adjunctUrl")
                    or ((payload.get("announcement") or {}).get("adjunctUrl"))
                )
                if file_url:
                    enriched = dict(report)
                    enriched["pdf_url"] = file_url
                    return enriched
    except Exception:
        pass

    return dict(report)


def download_pdf_bytes(
    report: Dict[str, Any],
    session: requests.Session,
    config: OnlineAnnualReportConfig,
) -> bytes:
    pdf_url = str(report.get("pdf_url", "") or "").strip()
    if not pdf_url:
        raise ValueError("Missing pdf_url for report {}".format(report.get("announcement_id", "")))
    response = session.get(pdf_url, timeout=config.request_timeout_seconds)
    response.raise_for_status()
    pdf_bytes = response.content
    if not pdf_bytes.startswith(PDF_MAGIC):
        raise ValueError("Downloaded file is not a valid PDF: {}".format(pdf_url))
    return pdf_bytes


def scan_pdf_pages(doc: fitz.Document) -> List[Dict[str, Any]]:
    scanned_pages: List[Dict[str, Any]] = []
    for page_index in range(len(doc)):
        page = doc.load_page(page_index)
        text = str(page.get_text("text") or "").strip()
        scanned_pages.append(
            {
                "page_number": page_index + 1,
                "text": text,
                "normalized_text": normalize_text(text),
            }
        )
    return scanned_pages


def build_query_keywords(query: str) -> List[str]:
    keywords = list(BASE_PAGE_KEYWORDS)
    query_text = str(query or "").strip()
    if "归母净利润" in query_text and "归属于上市公司股东的净利润" not in keywords:
        keywords.append("归属于上市公司股东的净利润")
    if "扣非净利润" in query_text and "归属于上市公司股东的扣除非经常性损益的净利润" not in keywords:
        keywords.append("归属于上市公司股东的扣除非经常性损益的净利润")
    if "经营活动现金流" in query_text and "经营活动产生的现金流量净额" not in keywords:
        keywords.append("经营活动产生的现金流量净额")
    for token in QUERY_TERM_PATTERN.findall(query_text):
        if token not in keywords:
            keywords.append(token)
    return keywords


def select_key_pages(scanned_pages: List[Dict[str, Any]], query: str, max_selected_pages: int) -> List[int]:
    keywords = build_query_keywords(query)
    scored_pages: List[tuple[int, int]] = []
    for page in scanned_pages:
        normalized_text = str(page.get("normalized_text", "") or "")
        score = sum(1 for keyword in keywords if normalize_text(keyword) and normalize_text(keyword) in normalized_text)
        if score > 0:
            scored_pages.append((score, int(page["page_number"])))

    if not scored_pages:
        return [page["page_number"] for page in scanned_pages[: min(len(scanned_pages), max_selected_pages)]]

    scored_pages.sort(key=lambda item: (-item[0], item[1]))
    selected_pages: List[int] = []
    seen_pages: set[int] = set()
    for _, page_number in scored_pages:
        for candidate in (page_number - 1, page_number, page_number + 1):
            if candidate < 1 or candidate > len(scanned_pages):
                continue
            if candidate in seen_pages:
                continue
            seen_pages.add(candidate)
            selected_pages.append(candidate)
            if len(selected_pages) >= max_selected_pages:
                return sorted(selected_pages)
    return sorted(selected_pages)


def looks_like_heading(block_text: str) -> bool:
    stripped = str(block_text or "").strip()
    if not stripped:
        return False
    if len(stripped) > 30:
        return False
    return not bool(re.search(r"\d", stripped))


def extract_light_text_blocks(
    page: fitz.Page,
    *,
    report: Dict[str, Any],
    source_file: Path,
) -> List[Dict[str, Any]]:
    blocks = page.get_text("blocks") or []
    units: List[Dict[str, Any]] = []
    heading_hint = ""
    sequence = 1
    for block in blocks:
        raw_text = str(block[4] or "").strip()
        if not raw_text:
            continue
        lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
        content = "\n".join(lines).strip()
        if not content:
            continue
        if looks_like_heading(content):
            heading_hint = content
            continue
        unit_type = "table" if "|" in content or ("指" in lines and len(lines) >= 3) else "paragraph"
        units.append(
            {
                "unit_id": "{}_p{}_{}_{}".format(report["announcement_id"], page.number + 1, unit_type, sequence),
                "announcement_id": report["announcement_id"],
                "stock_code": report["stock_code"],
                "company_name": report["company_name"],
                "announcement_title": report["announcement_title"],
                "announcement_date": report["announcement_date"],
                "announcement_type": "年报",
                "page_number": page.number + 1,
                "section_title": heading_hint,
                "unit_type": unit_type,
                "sequence": sequence,
                "content": content,
                "content_length": len(content),
                "source_file": str(source_file),
                "source_layer": ONLINE_SOURCE_LAYER,
            }
        )
        sequence += 1

    if units:
        return units

    page_text = str(page.get_text("text") or "").strip()
    if not page_text:
        return []
    return [
        {
            "unit_id": "{}_p{}_paragraph_1".format(report["announcement_id"], page.number + 1),
            "announcement_id": report["announcement_id"],
            "stock_code": report["stock_code"],
            "company_name": report["company_name"],
            "announcement_title": report["announcement_title"],
            "announcement_date": report["announcement_date"],
            "announcement_type": "年报",
            "page_number": page.number + 1,
            "section_title": "",
            "unit_type": "paragraph",
            "sequence": 1,
            "content": page_text,
            "content_length": len(page_text),
            "source_file": str(source_file),
            "source_layer": ONLINE_SOURCE_LAYER,
        }
    ]


def build_report_dir_name(report: Dict[str, Any]) -> str:
    title = re.sub(r'[\\/:*?"<>|]+', "_", str(report.get("announcement_title", "")).strip())
    return "{}_{}_{}".format(report.get("announcement_date", ""), title, report.get("announcement_id", ""))


def build_cache_record(report: Dict[str, Any], report_dir: Path, selected_pages: List[int]) -> Dict[str, Any]:
    record = {
        "stock_code": report["stock_code"],
        "company_name": report["company_name"],
        "report_year": report["report_year"],
        "announcement_id": report["announcement_id"],
        "announcement_title": report["announcement_title"],
        "announcement_date": report["announcement_date"],
        "selected_pages": selected_pages,
        "local_dir": str(report_dir),
    }
    return _normalize_record_paths(record)


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _records_are_compatible(records: List[Dict[str, Any]], required_keys: set[str]) -> bool:
    if not records:
        return False
    return all(required_keys.issubset(set(item.keys())) for item in records)


def _build_document_item(record: Dict[str, Any], metadata: Dict[str, Any], units: List[Dict[str, Any]]) -> Dict[str, Any]:
    document = {
        "announcement_id": str(record.get("announcement_id", "")).strip(),
        "stock_code": str(record.get("stock_code", "")).strip(),
        "company_name": str(record.get("company_name", "")).strip(),
        "announcement_title": str(record.get("announcement_title", "")).strip(),
        "announcement_date": str(record.get("announcement_date", "")).strip(),
        "announcement_type": "年报",
        "source_pdf_path": str(record.get("source_pdf_path", "")).strip(),
        "page_count": int(metadata.get("page_count") or 0),
        "selected_pages": list(record.get("selected_pages") or metadata.get("selected_pages") or []),
        "parser_name": "online_pymupdf_light",
        "parse_status": "success",
    }
    return {"document": document, "units": units}


def _build_table_rows(units: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for table_index, unit in enumerate((item for item in units if item.get("unit_type") == "table"), start=1):
        _, parsed_rows = parse_table_unit(unit, table_index)
        rows.extend(parsed_rows)
    return rows


def _build_glossary_records(units: List[Dict[str, Any]], table_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    glossary_records: List[Dict[str, Any]] = []
    for row in table_rows:
        glossary_item = extract_glossary_from_row(row)
        if glossary_item:
            glossary_records.append(glossary_item)
    for unit in units:
        section_title = str(unit.get("section_title", "") or "")
        content = str(unit.get("content", "") or "")
        if "释义" in section_title or "\n指\n" in content:
            glossary_item = extract_glossary_from_paragraph(unit)
            if glossary_item:
                glossary_records.append(glossary_item)

    deduped: Dict[tuple[str, str, int], Dict[str, Any]] = {}
    for glossary in glossary_records:
        key = (
            str(glossary.get("term", "")).strip(),
            str(glossary.get("definition", "")).strip(),
            int(glossary.get("evidence_page") or 0),
        )
        deduped[key] = glossary
    return list(deduped.values())


def _build_metric_records(units: List[Dict[str, Any]], record: Dict[str, Any], metadata: Dict[str, Any]) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    document_item = _build_document_item(record, metadata, units)
    failures: List[Dict[str, Any]] = []
    metric_payload = extract_metrics([document_item], failures)
    units_by_id = {
        str(unit.get("unit_id", "")).strip(): unit
        for unit in units
        if str(unit.get("unit_id", "")).strip()
    }
    metric_records: List[Dict[str, Any]] = []
    for item in list(metric_payload.get("metrics") or []):
        metric_record = dict(item)
        evidence_unit = units_by_id.get(str(metric_record.get("evidence_unit_id", "")).strip())
        if evidence_unit and str(evidence_unit.get("unit_type", "")).strip() == "table":
            source_layer = "table_row"
        else:
            source_layer = "paragraph_unit"
        metric_record.setdefault("source_layer", source_layer)
        metric_record.setdefault("standard_metric_name", metric_record.get("metric_name"))
        metric_records.append(metric_record)
    normalized_metric_records = [normalize_metric_record(item) for item in metric_records]
    return metric_records, normalized_metric_records


def ensure_cache_entry_ready(
    record: Dict[str, Any],
    *,
    config: Optional[OnlineAnnualReportConfig] = None,
) -> Dict[str, Any]:
    del config
    normalized_record = _normalize_record_paths(record)
    _validate_base_artifacts(normalized_record)

    metadata = _read_json(Path(normalized_record["metadata_path"]))
    units = read_jsonl(Path(normalized_record["units_path"]))

    table_rows_path = Path(normalized_record["table_rows_path"])
    table_rows = read_jsonl(table_rows_path)
    if not _records_are_compatible(table_rows, TABLE_ROW_REQUIRED_KEYS):
        table_rows = _build_table_rows(units)
        write_jsonl(table_rows_path, table_rows)

    metrics_path = Path(normalized_record["metrics_path"])
    metrics_normalized_path = Path(normalized_record["metrics_normalized_path"])
    metric_records = read_jsonl(metrics_path)
    normalized_metric_records = read_jsonl(metrics_normalized_path)
    if (
        not _records_are_compatible(metric_records, RAW_METRIC_REQUIRED_KEYS)
        or not _records_are_compatible(normalized_metric_records, NORMALIZED_METRIC_REQUIRED_KEYS)
    ):
        metric_records, normalized_metric_records = _build_metric_records(units, normalized_record, metadata)
        write_jsonl(metrics_path, metric_records)
        write_jsonl(metrics_normalized_path, normalized_metric_records)

    glossary_path = Path(normalized_record["glossary_terms_path"])
    glossary_records = read_jsonl(glossary_path)
    if not _records_are_compatible(glossary_records, GLOSSARY_REQUIRED_KEYS):
        glossary_records = _build_glossary_records(units, table_rows)
        write_jsonl(glossary_path, glossary_records)

    metadata["metrics_count"] = len(read_jsonl(metrics_path))
    metadata["glossary_term_count"] = len(read_jsonl(glossary_path))
    write_json(Path(normalized_record["metadata_path"]), metadata)
    return normalized_record


def build_cache_artifacts(
    report: Dict[str, Any],
    pdf_bytes: bytes,
    query: str,
    *,
    config: OnlineAnnualReportConfig,
) -> Dict[str, Any]:
    if fitz is None:
        raise RuntimeError("PyMuPDF (fitz) is required to parse online annual reports")
    cache_root = ensure_cache_dirs(config)
    report_dir = cache_root / report["stock_code"] / build_report_dir_name(report)
    report_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = report_dir / SOURCE_PDF_NAME
    pdf_path.write_bytes(pdf_bytes)

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    scanned_pages = scan_pdf_pages(doc)
    selected_pages = select_key_pages(scanned_pages, query, config.max_selected_pages)
    selected_page_set = set(selected_pages)

    pages_payload = [page for page in scanned_pages if page["page_number"] in selected_page_set]
    units: List[Dict[str, Any]] = []
    for page_number in selected_pages:
        page = doc.load_page(page_number - 1)
        units.extend(extract_light_text_blocks(page, report=report, source_file=pdf_path))

    metadata = {
        "stock_code": report["stock_code"],
        "company_name": report["company_name"],
        "report_year": report["report_year"],
        "announcement_id": report["announcement_id"],
        "announcement_title": report["announcement_title"],
        "announcement_date": report["announcement_date"],
        "detail_url": report.get("detail_url", ""),
        "selected_pages": selected_pages,
        "page_count": len(doc),
        "query_keywords": build_query_keywords(query),
        "metrics_count": 0,
        "glossary_term_count": 0,
    }
    write_json(report_dir / METADATA_NAME, metadata)
    write_jsonl(report_dir / PAGES_NAME, pages_payload)
    write_jsonl(report_dir / UNITS_NAME, units)

    record = build_cache_record(report, report_dir, selected_pages)
    upsert_cached_record(record, config=config)
    ensure_cache_entry_ready(record, config=config)
    return record


def ensure_online_annual_report_for_query(
    query: str,
    *,
    config: Optional[OnlineAnnualReportConfig] = None,
) -> Dict[str, Any]:
    config = config or OnlineAnnualReportConfig()
    company_name = detect_company_name(query)
    report_year = extract_year(query)
    if not is_online_annual_report_query_eligible(query):
        return {
            "success": False,
            "cache_hit": False,
            "reason": "query_not_eligible",
            "company_name": company_name,
            "report_year": report_year,
        }

    stock_code = COMPANY_TO_STOCK_CODE[company_name]
    cached_record = find_cached_record(stock_code, report_year, config=config)
    if cached_record and is_cache_record_complete(cached_record):
        ready_record = ensure_cache_entry_ready(cached_record, config=config)
        return {
            "success": True,
            "cache_hit": True,
            **ready_record,
            "diagnostics": {
                "candidate_count": 0,
                "accepted_candidate_count": 0,
                "selected_title": str(ready_record.get("announcement_title", "")).strip(),
                "selected_variant": "cache",
                "excluded_reason_counts": {},
                "raw_titles": [],
                "accepted_titles": [],
            },
        }

    selected_report, diagnostics = select_best_annual_report(
        fetch_annual_report_candidates(stock_code, report_year),
        report_year,
    )
    if not selected_report:
        return {
            "success": False,
            "cache_hit": False,
            "reason": "annual_report_not_found",
            "stock_code": stock_code,
            "company_name": company_name,
            "report_year": report_year,
            "diagnostics": diagnostics,
        }

    report = dict(selected_report)
    report["company_name"] = company_name
    report["stock_code"] = stock_code
    report["report_year"] = report_year
    session = build_session(config)
    report = fetch_bulletin_detail(report, session, config)
    pdf_bytes = download_pdf_bytes(report, session, config)
    record = build_cache_artifacts(report, pdf_bytes, query, config=config)
    return {"success": True, "cache_hit": False, **record, "diagnostics": diagnostics}


def _ensure_all_cached_records_ready(config: Optional[OnlineAnnualReportConfig] = None) -> None:
    for record in load_cached_report_index(config=config):
        if is_cache_record_complete(record):
            ensure_cache_entry_ready(record, config=config)


def load_online_units(config: Optional[OnlineAnnualReportConfig] = None) -> List[Dict[str, Any]]:
    records = [record for record in load_cached_report_index(config=config) if is_cache_record_complete(record)]
    units: List[Dict[str, Any]] = []
    for record in records:
        units.extend(read_jsonl(Path(record["units_path"])))
    return units


def load_runtime_units(
    *,
    company_name: str = "",
    report_year: str = "",
    config: Optional[OnlineAnnualReportConfig] = None,
) -> List[Dict[str, Any]]:
    units = load_online_units(config=config)
    company_name = str(company_name or "").strip()
    report_year = str(report_year or "").strip()
    filtered: List[Dict[str, Any]] = []
    for unit in units:
        if company_name and str(unit.get("company_name", "")).strip() != company_name:
            continue
        if report_year:
            announcement_title = str(unit.get("announcement_title", "")).strip()
            announcement_date = str(unit.get("announcement_date", "")).strip()
            if report_year not in announcement_title and not announcement_date.startswith(report_year):
                continue
        filtered.append(unit)
    return filtered


def load_runtime_pages(
    *,
    company_name: str = "",
    report_year: str = "",
    config: Optional[OnlineAnnualReportConfig] = None,
) -> List[Dict[str, Any]]:
    pages: List[Dict[str, Any]] = []
    for record in load_cached_report_index(config=config):
        if company_name and str(record.get("company_name", "")).strip() != str(company_name or "").strip():
            continue
        if report_year and str(record.get("report_year", "")).strip() != str(report_year or "").strip():
            continue
        if not is_cache_record_complete(record):
            continue
        pages.extend(read_jsonl(Path(record["pages_path"])))
    return pages


def _load_records_from_cached_paths(path_key: str, config: Optional[OnlineAnnualReportConfig] = None) -> List[Dict[str, Any]]:
    records = [record for record in load_cached_report_index(config=config) if is_cache_record_complete(record)]
    loaded: List[Dict[str, Any]] = []
    for record in records:
        loaded.extend(read_jsonl(Path(record[path_key])))
    return loaded


def load_online_metric_records(config: Optional[OnlineAnnualReportConfig] = None) -> List[Dict[str, Any]]:
    _ensure_all_cached_records_ready(config=config)
    return _load_records_from_cached_paths("metrics_path", config=config)


def load_online_normalized_metric_records(config: Optional[OnlineAnnualReportConfig] = None) -> List[Dict[str, Any]]:
    _ensure_all_cached_records_ready(config=config)
    return _load_records_from_cached_paths("metrics_normalized_path", config=config)


def load_online_glossary_records(config: Optional[OnlineAnnualReportConfig] = None) -> List[Dict[str, Any]]:
    _ensure_all_cached_records_ready(config=config)
    return _load_records_from_cached_paths("glossary_terms_path", config=config)


def load_online_table_rows(config: Optional[OnlineAnnualReportConfig] = None) -> List[Dict[str, Any]]:
    _ensure_all_cached_records_ready(config=config)
    return _load_records_from_cached_paths("table_rows_path", config=config)


__all__ = [
    "DEFAULT_CACHE_ROOT",
    "DEFAULT_INDEX_PATH",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_USER_AGENT",
    "ONLINE_ANNUAL_QUESTION_TYPES",
    "ONLINE_CACHE_DIR_NAME",
    "ONLINE_INDEX_NAME",
    "ONLINE_SOURCE_LAYER",
    "OnlineAnnualReportConfig",
    "ensure_cache_dirs",
    "ensure_cache_entry_ready",
    "ensure_online_annual_report_for_query",
    "fetch_annual_report_candidates",
    "fetch_annual_report_listing",
    "fetch_bulletin_detail",
    "find_cached_record",
    "is_cache_record_complete",
    "is_online_annual_question_type",
    "is_online_annual_report_query_eligible",
    "load_cached_report_index",
    "load_online_glossary_records",
    "load_online_metric_records",
    "load_online_normalized_metric_records",
    "load_online_table_rows",
    "load_online_units",
    "load_runtime_pages",
    "load_runtime_units",
    "read_jsonl",
    "save_cached_report_index",
    "scan_pdf_pages",
    "select_best_annual_report",
    "select_key_pages",
    "write_json",
    "write_jsonl",
]
