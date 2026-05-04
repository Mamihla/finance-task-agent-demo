"""Runtime online event-notice fallback and cache helpers."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import requests

try:
    import fitz
except ImportError:  # pragma: no cover - dependency availability differs by runtime
    fitz = None

try:
    from finance import announcement_fetcher as announcement_fetcher_module
except Exception:  # pragma: no cover - dependency availability differs by runtime
    announcement_fetcher_module = None

from finance.announcement_parser import (
    build_document_payload,
    build_pages_from_light,
    finalize_pages,
    finalize_units,
)
from finance.stage2_config import DEFAULT_OUTPUT_ROOT, STAGE1_STOCK_POOL, Stage2Config
from finance.structured_extractor import EVENT_TYPE_RELATED_PARTY, extract_events


ONLINE_CACHE_DIR_NAME = "online_event_cache"
ONLINE_INDEX_NAME = "event_notices_index.jsonl"
ONLINE_SOURCE_LAYER = "online_event_cache"
RELATED_PARTY_ANNOUNCEMENT_TYPE = "关联交易公告"
EVENTS_NAME = "events.jsonl"
PAGES_NAME = "pages.jsonl"
UNITS_NAME = "units.jsonl"
METADATA_NAME = "metadata.json"
SOURCE_PDF_NAME = "source.pdf"
PDF_MAGIC = b"%PDF-"
COMPANY_TO_STOCK_CODE = {company: code for code, company in STAGE1_STOCK_POOL.items()}


@dataclass(frozen=True)
class OnlineEventNoticeConfig:
    cache_root: Path = DEFAULT_OUTPUT_ROOT / ONLINE_CACHE_DIR_NAME
    request_timeout_seconds: int = 20
    user_agent: str = Stage2Config().user_agent
    list_fetch_symbols: Tuple[str, ...] = field(default_factory=lambda: tuple(Stage2Config().list_fetch_symbols))
    max_candidate_announcements: int = 6
    max_successful_events: int = 3
    rolling_window_days: int = 400
    current_date: Optional[date] = None


def _require_announcement_fetcher():
    if announcement_fetcher_module is None:
        raise RuntimeError("announcement_fetcher dependencies are unavailable; install akshare to enable online event fetching")
    return announcement_fetcher_module


def sanitize_filename_component(value: str, max_length: int = 80) -> str:
    cleaned = re.sub(r"[\\\\/:*?\"<>|\s]+", "_", str(value or "").strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    if not cleaned:
        cleaned = "unknown"
    return cleaned[:max_length]


def iter_dates_desc(start_date: str, end_date: str) -> Iterable[str]:
    start_dt = date.fromisoformat(start_date)
    end_dt = date.fromisoformat(end_date)
    current = end_dt
    while current >= start_dt:
        yield current.strftime("%Y%m%d")
        current -= timedelta(days=1)


def fetch_notice_list(symbol: str, date_yyyymmdd: str) -> List[Dict[str, Any]]:
    return _require_announcement_fetcher().fetch_notice_list(symbol, date_yyyymmdd)


def filter_target_announcements(records: List[Dict[str, Any]], config: Stage2Config):
    return _require_announcement_fetcher().filter_target_announcements(records, config)


def fetch_notice_detail(announcement_id: str, session: requests.Session, config: Stage2Config) -> Dict[str, Any]:
    return _require_announcement_fetcher().fetch_notice_detail(announcement_id, session, config)


def fetch_download_payload(file_url: str, session: requests.Session, config: Stage2Config) -> Dict[str, Any]:
    return _require_announcement_fetcher().fetch_download_payload(file_url, session, config)


def deduplicate_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    deduped: List[Dict[str, Any]] = []
    for item in records:
        announcement_id = str(item.get("announcement_id", "")).strip()
        if not announcement_id or announcement_id in seen:
            continue
        seen.add(announcement_id)
        deduped.append(item)
    return deduped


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


def normalize_query_text(query: str) -> str:
    return re.sub(r"\s+", " ", str(query or "")).strip()


def extract_year(query: str) -> Optional[str]:
    match = re.search(r"(20\d{2})", str(query or ""))
    return match.group(1) if match else None


def detect_company_name(query: str) -> Optional[str]:
    query_text = str(query or "")
    matched_companies = [company_name for company_name in COMPANY_TO_STOCK_CODE if company_name in query_text]
    if len(matched_companies) != 1:
        return None
    return matched_companies[0]


def is_online_related_party_query_eligible(query: str) -> bool:
    query_text = normalize_query_text(query)
    if not query_text:
        return False
    if "关联交易" not in query_text:
        return False
    if "诉讼" in query_text or "仲裁" in query_text or "担保" in query_text:
        return False
    return detect_company_name(query_text) is not None


def ensure_cache_dirs(config: Optional[OnlineEventNoticeConfig] = None) -> Dict[str, Path]:
    effective_config = config or OnlineEventNoticeConfig()
    effective_config.cache_root.mkdir(parents=True, exist_ok=True)
    return {
        "cache_root": effective_config.cache_root,
        "index_path": effective_config.cache_root / ONLINE_INDEX_NAME,
    }


def load_cached_notice_index(config: Optional[OnlineEventNoticeConfig] = None) -> List[Dict[str, Any]]:
    return read_jsonl(ensure_cache_dirs(config)["index_path"])


def save_cached_notice_index(records: List[Dict[str, Any]], config: Optional[OnlineEventNoticeConfig] = None) -> None:
    effective_config = config or OnlineEventNoticeConfig()
    sorted_records = sorted(
        records,
        key=lambda item: (
            str(item.get("stock_code", "")),
            str(item.get("announcement_date", "")),
            str(item.get("announcement_id", "")),
        ),
        reverse=False,
    )
    write_jsonl(ensure_cache_dirs(effective_config)["index_path"], sorted_records)


def is_cache_record_complete(record: Dict[str, Any]) -> bool:
    required_path_keys = [
        "local_dir",
        "source_pdf_path",
        "metadata_path",
        "pages_path",
        "units_path",
        "events_path",
    ]
    for key in required_path_keys:
        value = str(record.get(key, "")).strip()
        if not value or not Path(value).exists():
            return False
    pdf_path = Path(str(record.get("source_pdf_path", "")).strip())
    if not pdf_path.exists():
        return False
    try:
        prefix = pdf_path.read_bytes()[: len(PDF_MAGIC)]
    except OSError:
        return False
    return prefix.startswith(PDF_MAGIC)


def find_cached_notice_record(
    announcement_id: str,
    config: Optional[OnlineEventNoticeConfig] = None,
) -> Optional[Dict[str, Any]]:
    for record in load_cached_notice_index(config):
        if str(record.get("announcement_id", "")).strip() != str(announcement_id).strip():
            continue
        if is_cache_record_complete(record):
            return record
    return None


def find_cached_records_for_query(
    company_name: str,
    query_year: str,
    config: Optional[OnlineEventNoticeConfig] = None,
) -> List[Dict[str, Any]]:
    effective_config = config or OnlineEventNoticeConfig()
    start_date, end_date = resolve_query_window(query_year or None, effective_config)
    matched_records: List[Dict[str, Any]] = []
    for record in load_cached_notice_index(effective_config):
        if str(record.get("company_name", "")).strip() != company_name:
            continue
        announcement_date = str(record.get("announcement_date", "")).strip()[:10]
        if query_year:
            if not announcement_date.startswith(query_year):
                continue
        elif announcement_date and not (start_date <= announcement_date <= end_date):
            continue
        if not is_cache_record_complete(record):
            continue
        matched_records.append(record)
    matched_records.sort(
        key=lambda item: (
            str(item.get("announcement_date", "")),
            str(item.get("announcement_id", "")),
        ),
        reverse=True,
    )
    return matched_records


def upsert_cached_notice_record(
    record: Dict[str, Any],
    config: Optional[OnlineEventNoticeConfig] = None,
) -> None:
    effective_config = config or OnlineEventNoticeConfig()
    index_records = [
        item
        for item in load_cached_notice_index(effective_config)
        if str(item.get("announcement_id", "")).strip() != str(record.get("announcement_id", "")).strip()
    ]
    index_records.append(record)
    save_cached_notice_index(index_records, effective_config)


def build_session(config: OnlineEventNoticeConfig) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": config.user_agent,
            "Referer": "https://www.cninfo.com.cn/",
        }
    )
    return session


def resolve_query_window(
    query_year: Optional[str],
    config: OnlineEventNoticeConfig,
) -> Tuple[str, str]:
    if query_year:
        return "{}-01-01".format(query_year), "{}-12-31".format(query_year)

    end_date = config.current_date or date.today()
    start_date = end_date - timedelta(days=int(config.rolling_window_days))
    return start_date.isoformat(), end_date.isoformat()


def build_stage2_query_config(
    company_name: str,
    stock_code: str,
    start_date: str,
    end_date: str,
    config: OnlineEventNoticeConfig,
) -> Stage2Config:
    return Stage2Config(
        stock_pool={stock_code: company_name},
        start_date=start_date,
        end_date=end_date,
        target_announcement_types=[RELATED_PARTY_ANNOUNCEMENT_TYPE],
        list_fetch_symbols=list(config.list_fetch_symbols),
        max_stocks_per_run=1,
        max_announcements_per_stock=config.max_candidate_announcements,
        max_announcements_total=config.max_candidate_announcements,
        request_timeout_seconds=config.request_timeout_seconds,
    )


def collect_candidate_announcements(
    company_name: str,
    stock_code: str,
    query_year: Optional[str],
    config: OnlineEventNoticeConfig,
) -> List[Dict[str, Any]]:
    start_date, end_date = resolve_query_window(query_year, config)
    stage2_config = build_stage2_query_config(company_name, stock_code, start_date, end_date, config)
    candidates: List[Dict[str, Any]] = []
    seen_announcement_ids = set()

    for date_yyyymmdd in iter_dates_desc(start_date, end_date):
        for list_symbol in stage2_config.list_fetch_symbols:
            try:
                listing = fetch_notice_list(list_symbol, date_yyyymmdd)
            except Exception:
                continue

            kept, _filtered_out = filter_target_announcements(listing, stage2_config)
            for record in deduplicate_records(kept):
                announcement_id = str(record.get("announcement_id", "")).strip()
                if not announcement_id or announcement_id in seen_announcement_ids:
                    continue
                if str(record.get("stock_code", "")).strip() != stock_code:
                    continue
                seen_announcement_ids.add(announcement_id)
                candidates.append(record)

            if len(candidates) >= config.max_candidate_announcements:
                break
        if len(candidates) >= config.max_candidate_announcements:
            break

    candidates.sort(
        key=lambda item: (
            str(item.get("announcement_date", "")),
            str(item.get("announcement_id", "")),
        ),
        reverse=True,
    )
    return candidates[: config.max_candidate_announcements]


def build_notice_dir_name(record: Dict[str, Any]) -> str:
    return "{date}_{notice_type}_{announcement_id}".format(
        date=str(record.get("announcement_date", "")).strip(),
        notice_type=sanitize_filename_component(str(record.get("announcement_type", "")).strip(), max_length=24),
        announcement_id=str(record.get("announcement_id", "")).strip(),
    )


def normalize_file_url(detail_data: Dict[str, Any], record: Dict[str, Any]) -> str:
    file_url = str(detail_data.get("attach_url_web") or detail_data.get("attach_url") or "").strip()
    if not file_url:
        raise ValueError("announcement detail payload does not include a downloadable file url")
    if file_url.startswith("//"):
        file_url = "https:{}".format(file_url)
    elif file_url.startswith("http://"):
        file_url = file_url.replace("http://", "https://", 1)
    elif not file_url.startswith("http"):
        raise ValueError("announcement detail payload returned an invalid file url")
    return file_url


def count_cached_events(cache_record: Dict[str, Any]) -> int:
    events_path = Path(str(cache_record.get("events_path", "")).strip())
    if not events_path.exists():
        return 0
    return len(
        [
            item
            for item in read_jsonl(events_path)
            if str(item.get("event_type", "")).strip() == EVENT_TYPE_RELATED_PARTY
        ]
    )


def extract_events_from_pdf(
    record: Dict[str, Any],
    pdf_path: Path,
    pdf_bytes: bytes,
) -> Dict[str, Any]:
    if fitz is None:
        raise RuntimeError("PyMuPDF (fitz) is required for online event notice parsing")

    parser_record = dict(record)
    parser_record["local_file_path"] = str(pdf_path)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        raw_pages, raw_units, _quality = build_pages_from_light(doc)
    finally:
        doc.close()

    pages = finalize_pages(parser_record, raw_pages)
    units = finalize_units(parser_record, raw_units)
    document_payload = build_document_payload(parser_record, len(pages), "online_pymupdf_light")
    document_item = {
        "document": document_payload,
        "units": units,
        "document_dir": pdf_path.parent,
    }

    failures: List[Dict[str, Any]] = []
    event_payload = extract_events([document_item], failures)
    events: List[Dict[str, Any]] = []
    for event in event_payload.get("events") or []:
        if str(event.get("event_type", "")).strip() != EVENT_TYPE_RELATED_PARTY:
            continue
        enriched = dict(event)
        enriched["source_layer"] = ONLINE_SOURCE_LAYER
        events.append(enriched)

    return {
        "pages": pages,
        "units": units,
        "events": events,
        "failures": failures,
    }


def build_cache_record(record: Dict[str, Any], notice_dir: Path) -> Dict[str, Any]:
    return {
        "stock_code": record["stock_code"],
        "company_name": record["company_name"],
        "announcement_id": record["announcement_id"],
        "announcement_title": record["announcement_title"],
        "announcement_date": record["announcement_date"],
        "announcement_type": record["announcement_type"],
        "local_dir": str(notice_dir),
        "source_pdf_path": str(notice_dir / SOURCE_PDF_NAME),
        "metadata_path": str(notice_dir / METADATA_NAME),
        "pages_path": str(notice_dir / PAGES_NAME),
        "units_path": str(notice_dir / UNITS_NAME),
        "events_path": str(notice_dir / EVENTS_NAME),
    }


def build_cache_artifacts(
    record: Dict[str, Any],
    query: str,
    session: requests.Session,
    *,
    config: OnlineEventNoticeConfig,
) -> Dict[str, Any]:
    single_day_config = build_stage2_query_config(
        record["company_name"],
        record["stock_code"],
        str(record["announcement_date"]),
        str(record["announcement_date"]),
        config,
    )
    detail_data = fetch_notice_detail(record["announcement_id"], session, single_day_config)
    file_url = normalize_file_url(detail_data, record)
    download_result = fetch_download_payload(file_url, session, single_day_config)
    classification = download_result["classification"]
    if classification["download_status"] != "success":
        raise ValueError(classification.get("failure_reason") or classification["download_status"])

    notice_dir = config.cache_root / record["stock_code"] / build_notice_dir_name(record)
    notice_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = notice_dir / SOURCE_PDF_NAME
    pdf_bytes = bytes(download_result["content"])
    pdf_path.write_bytes(pdf_bytes)

    extracted = extract_events_from_pdf(record, pdf_path, pdf_bytes)
    metadata = {
        "stock_code": record["stock_code"],
        "company_name": record["company_name"],
        "announcement_id": record["announcement_id"],
        "announcement_title": record["announcement_title"],
        "announcement_date": record["announcement_date"],
        "announcement_type": record["announcement_type"],
        "detail_url": record["detail_url"],
        "source_url": file_url,
        "query": query,
        "page_count": len(extracted["pages"]),
        "unit_count": len(extracted["units"]),
        "event_count": len(extracted["events"]),
        "failure_count": len(extracted["failures"]),
        "source_layer": ONLINE_SOURCE_LAYER,
    }

    write_json(notice_dir / METADATA_NAME, metadata)
    write_jsonl(notice_dir / PAGES_NAME, extracted["pages"])
    write_jsonl(notice_dir / UNITS_NAME, extracted["units"])
    write_jsonl(notice_dir / EVENTS_NAME, extracted["events"])

    cache_record = build_cache_record(record, notice_dir)
    upsert_cached_notice_record(cache_record, config)
    return {
        **cache_record,
        "events": extracted["events"],
        "metadata": metadata,
    }


def ensure_online_related_party_events_for_query(
    query: str,
    *,
    config: Optional[OnlineEventNoticeConfig] = None,
) -> Dict[str, Any]:
    effective_config = config or OnlineEventNoticeConfig()
    ensure_cache_dirs(effective_config)

    query_text = normalize_query_text(query)
    company_name = detect_company_name(query_text) or ""
    query_year = extract_year(query_text) or ""
    if not is_online_related_party_query_eligible(query_text):
        return {
            "success": False,
            "cache_hit": False,
            "reason": "query_not_eligible",
            "company_name": company_name,
            "event_type": EVENT_TYPE_RELATED_PARTY,
            "query_year": query_year,
        }

    stock_code = COMPANY_TO_STOCK_CODE[company_name]
    cached_records = find_cached_records_for_query(company_name, query_year, effective_config)
    cached_event_count = sum(count_cached_events(record) for record in cached_records)
    if cached_event_count > 0:
        return {
            "success": True,
            "cache_hit": True,
            "reason": "ok",
            "company_name": company_name,
            "stock_code": stock_code,
            "event_type": EVENT_TYPE_RELATED_PARTY,
            "query_year": query_year,
            "candidate_count": len(cached_records),
            "processed_announcements": [
                {
                    "announcement_id": record["announcement_id"],
                    "announcement_title": record["announcement_title"],
                    "announcement_date": record["announcement_date"],
                    "cache_hit": True,
                    "event_count": count_cached_events(record),
                }
                for record in cached_records[: effective_config.max_candidate_announcements]
            ],
            "event_count": cached_event_count,
        }

    candidates = collect_candidate_announcements(company_name, stock_code, query_year or None, effective_config)
    if not candidates:
        return {
            "success": False,
            "cache_hit": False,
            "reason": "notice_not_found",
            "company_name": company_name,
            "stock_code": stock_code,
            "event_type": EVENT_TYPE_RELATED_PARTY,
            "query_year": query_year,
            "candidate_count": 0,
        }

    processed_announcements: List[Dict[str, Any]] = []
    extracted_event_count = 0
    used_network = False
    session = build_session(effective_config)

    try:
        for record in candidates[: effective_config.max_candidate_announcements]:
            cached_record = find_cached_notice_record(record["announcement_id"], effective_config)
            if cached_record is not None:
                event_count = count_cached_events(cached_record)
                processed_announcements.append(
                    {
                        "announcement_id": record["announcement_id"],
                        "announcement_title": record["announcement_title"],
                        "announcement_date": record["announcement_date"],
                        "cache_hit": True,
                        "event_count": event_count,
                    }
                )
                extracted_event_count += event_count
            else:
                try:
                    artifact = build_cache_artifacts(record, query_text, session, config=effective_config)
                    event_count = len(artifact["events"])
                    processed_announcements.append(
                        {
                            "announcement_id": record["announcement_id"],
                            "announcement_title": record["announcement_title"],
                            "announcement_date": record["announcement_date"],
                            "cache_hit": False,
                            "event_count": event_count,
                        }
                    )
                    extracted_event_count += event_count
                    used_network = True
                except Exception as exc:
                    processed_announcements.append(
                        {
                            "announcement_id": record["announcement_id"],
                            "announcement_title": record["announcement_title"],
                            "announcement_date": record["announcement_date"],
                            "cache_hit": False,
                            "event_count": 0,
                            "error_text": str(exc),
                        }
                    )

            if extracted_event_count >= effective_config.max_successful_events:
                break
    finally:
        session.close()

    return {
        "success": extracted_event_count > 0,
        "cache_hit": extracted_event_count > 0 and not used_network,
        "reason": "ok" if extracted_event_count > 0 else "event_not_extracted",
        "company_name": company_name,
        "stock_code": stock_code,
        "event_type": EVENT_TYPE_RELATED_PARTY,
        "query_year": query_year,
        "candidate_count": len(candidates),
        "processed_announcements": processed_announcements,
        "event_count": extracted_event_count,
    }


def _load_records_from_cached_paths(
    path_key: str,
    config: Optional[OnlineEventNoticeConfig] = None,
) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for item in load_cached_notice_index(config):
        if not is_cache_record_complete(item):
            continue
        path = Path(str(item.get(path_key, "")).strip())
        if not path.exists():
            continue
        records.extend(read_jsonl(path))
    return records


def load_online_event_records(config: Optional[OnlineEventNoticeConfig] = None) -> List[Dict[str, Any]]:
    return _load_records_from_cached_paths("events_path", config)


def load_online_event_units(config: Optional[OnlineEventNoticeConfig] = None) -> List[Dict[str, Any]]:
    return _load_records_from_cached_paths("units_path", config)
