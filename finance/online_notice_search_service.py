"""Runtime online notice fetching for periodic reports and forecast notices."""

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

from finance.announcement_parser import build_pages_from_light, finalize_pages, finalize_units
from finance.stage2_config import DEFAULT_OUTPUT_ROOT, STAGE1_STOCK_POOL, Stage2Config


ONLINE_CACHE_DIR_NAME = "online_notice_cache"
ONLINE_INDEX_NAME = "notice_runtime_index.jsonl"
ONLINE_SOURCE_LAYER = "online_notice_cache"
PAGES_NAME = "pages.jsonl"
UNITS_NAME = "units.jsonl"
METADATA_NAME = "metadata.json"
SOURCE_PDF_NAME = "source.pdf"
PDF_MAGIC = b"%PDF-"
FORECAST_NOTICE_KIND = "forecast_notice"
PERIODIC_NOTICE_KIND = "periodic_report"
COMPANY_TO_STOCK_CODE = {company: code for code, company in STAGE1_STOCK_POOL.items()}
PERIODIC_KIND_LABELS = {
    "q1": "一季报",
    "half_year": "半年报",
    "q3": "三季报",
}


@dataclass(frozen=True)
class OnlineNoticeConfig:
    cache_root: Path = DEFAULT_OUTPUT_ROOT / ONLINE_CACHE_DIR_NAME
    request_timeout_seconds: int = 20
    user_agent: str = Stage2Config().user_agent
    list_fetch_symbols: Tuple[str, ...] = field(default_factory=lambda: tuple(Stage2Config().list_fetch_symbols))
    max_candidate_announcements: int = 6
    rolling_window_days: int = 420
    current_date: Optional[date] = None


def _require_announcement_fetcher():
    if announcement_fetcher_module is None:
        raise RuntimeError("announcement_fetcher dependencies are unavailable; install akshare to enable online notice fetching")
    return announcement_fetcher_module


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


def write_jsonl(path: Path, payload: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(item, ensure_ascii=False) for item in payload]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def normalize_query_text(query: str) -> str:
    return re.sub(r"\s+", " ", str(query or "")).strip()


def extract_year(query: str) -> str:
    match = re.search(r"(20\d{2})", str(query or ""))
    return match.group(1) if match else ""


def detect_company_name(query: str) -> str:
    text = str(query or "")
    for company in STAGE1_STOCK_POOL.values():
        if company in text:
            return company
    return ""


def sanitize_filename_component(value: str, max_length: int = 80) -> str:
    cleaned = re.sub(r"[\\\\/:*?\"<>|\s]+", "_", str(value or "").strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    if not cleaned:
        cleaned = "unknown"
    return cleaned[:max_length]


def ensure_cache_dirs(config: Optional[OnlineNoticeConfig] = None) -> Path:
    effective_config = config or OnlineNoticeConfig()
    effective_config.cache_root.mkdir(parents=True, exist_ok=True)
    return effective_config.cache_root


def load_cached_notice_index(config: Optional[OnlineNoticeConfig] = None) -> List[Dict[str, Any]]:
    index_path = ensure_cache_dirs(config) / ONLINE_INDEX_NAME
    return read_jsonl(index_path)


def save_cached_notice_index(records: List[Dict[str, Any]], config: Optional[OnlineNoticeConfig] = None) -> None:
    index_path = ensure_cache_dirs(config) / ONLINE_INDEX_NAME
    write_jsonl(index_path, records)


def build_session(config: OnlineNoticeConfig) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": config.user_agent,
            "Referer": "https://www.cninfo.com.cn/",
        }
    )
    return session


def build_stage2_query_config(
    company_name: str,
    stock_code: str,
    start_date: str,
    end_date: str,
    config: OnlineNoticeConfig,
) -> Stage2Config:
    return Stage2Config(
        stock_pool={stock_code: company_name},
        start_date=start_date,
        end_date=end_date,
        target_announcement_types=[],
        list_fetch_symbols=list(config.list_fetch_symbols),
        max_stocks_per_run=1,
        max_announcements_per_stock=config.max_candidate_announcements,
        max_announcements_total=config.max_candidate_announcements,
        request_timeout_seconds=config.request_timeout_seconds,
    )


def iter_dates_desc(start_date: str, end_date: str) -> Iterable[str]:
    start_dt = date.fromisoformat(start_date)
    end_dt = date.fromisoformat(end_date)
    current = end_dt
    while current >= start_dt:
        yield current.strftime("%Y%m%d")
        current -= timedelta(days=1)


def fetch_notice_list(symbol: str, date_yyyymmdd: str) -> List[Dict[str, Any]]:
    return _require_announcement_fetcher().fetch_notice_list(symbol, date_yyyymmdd)


def fetch_notice_detail(announcement_id: str, session: requests.Session, config: Stage2Config) -> Dict[str, Any]:
    return _require_announcement_fetcher().fetch_notice_detail(announcement_id, session, config)


def fetch_download_payload(file_url: str, session: requests.Session, config: Stage2Config) -> Dict[str, Any]:
    return _require_announcement_fetcher().fetch_download_payload(file_url, session, config)


def extract_announcement_id(detail_url: str) -> str:
    return _require_announcement_fetcher().extract_announcement_id(detail_url)


def normalize_file_url(detail_data: Dict[str, Any]) -> str:
    file_url = str(detail_data.get("attach_url_web") or detail_data.get("attach_url") or "").strip()
    if not file_url:
        raise ValueError("announcement detail payload does not include a downloadable file url")
    if file_url.startswith("//"):
        return "https:{}".format(file_url)
    if file_url.startswith("http://"):
        return file_url.replace("http://", "https://", 1)
    if file_url.startswith("https://"):
        return file_url
    raise ValueError("announcement detail payload returned an invalid file url")


def is_cache_record_complete(record: Dict[str, Any]) -> bool:
    required_path_keys = [
        "local_dir",
        "source_pdf_path",
        "metadata_path",
        "pages_path",
        "units_path",
    ]
    for key in required_path_keys:
        value = str(record.get(key, "")).strip()
        if not value or not Path(value).exists():
            return False
    pdf_path = Path(str(record.get("source_pdf_path", "")).strip())
    try:
        return pdf_path.read_bytes()[: len(PDF_MAGIC)].startswith(PDF_MAGIC)
    except OSError:
        return False


def build_notice_dir_name(record: Dict[str, Any]) -> str:
    return "{date}_{notice_type}_{announcement_id}".format(
        date=str(record.get("announcement_date", "")).strip(),
        notice_type=sanitize_filename_component(str(record.get("announcement_type", "")).strip(), max_length=24),
        announcement_id=str(record.get("announcement_id", "")).strip(),
    )


def build_cache_record(record: Dict[str, Any], notice_dir: Path) -> Dict[str, Any]:
    return {
        "stock_code": record["stock_code"],
        "company_name": record["company_name"],
        "announcement_id": record["announcement_id"],
        "announcement_title": record["announcement_title"],
        "announcement_date": record["announcement_date"],
        "announcement_type": record["announcement_type"],
        "notice_kind": record["notice_kind"],
        "period_label": str(record.get("period_label", "")).strip(),
        "query_year": str(record.get("query_year", "")).strip(),
        "local_dir": str(notice_dir),
        "source_pdf_path": str(notice_dir / SOURCE_PDF_NAME),
        "metadata_path": str(notice_dir / METADATA_NAME),
        "pages_path": str(notice_dir / PAGES_NAME),
        "units_path": str(notice_dir / UNITS_NAME),
    }


def upsert_cached_notice_record(record: Dict[str, Any], config: Optional[OnlineNoticeConfig] = None) -> None:
    effective_config = config or OnlineNoticeConfig()
    index_records = [
        item
        for item in load_cached_notice_index(effective_config)
        if str(item.get("announcement_id", "")).strip() != str(record.get("announcement_id", "")).strip()
    ]
    index_records.append(record)
    save_cached_notice_index(index_records, effective_config)


def _periodic_query_kind(query: str) -> str:
    text = str(query or "")
    if any(token in text for token in ["一季报", "第一季度", "1季度", "Q1"]):
        return "q1"
    if any(token in text for token in ["半年报", "半年度", "中报"]):
        return "half_year"
    if any(token in text for token in ["三季报", "第三季度", "3季度", "Q3"]):
        return "q3"
    return ""


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def _matches_periodic_title(title: str, query_year: str, period_kind: str) -> bool:
    normalized_title = _normalize_text(title)
    if not query_year or query_year not in normalized_title:
        return False
    if "摘要" in normalized_title or "英文版" in normalized_title:
        return False
    if "年度报告" in normalized_title:
        return False
    if period_kind == "q1":
        return any(token in normalized_title for token in ["第一季度报告", "一季度报告", "1季度报告", "季度报告全文"])
    if period_kind == "half_year":
        return any(token in normalized_title for token in ["半年度报告", "半年报"])
    if period_kind == "q3":
        return any(token in normalized_title for token in ["第三季度报告", "三季度报告", "3季度报告", "季度报告全文"])
    return False


def _matches_forecast_title(title: str, query_year: str) -> bool:
    normalized_title = _normalize_text(title)
    if query_year and query_year not in normalized_title:
        return False
    if any(token in normalized_title for token in ["业绩预告", "业绩快报", "业绩预增", "业绩预减", "业绩预亏", "业绩预盈"]):
        return True
    return False


def _resolve_query_window(query_year: str, config: OnlineNoticeConfig, *, kind: str) -> Tuple[str, str]:
    if query_year:
        if kind == PERIODIC_NOTICE_KIND:
            return "{}-01-01".format(query_year), "{}-12-31".format(query_year)
        return "{}-01-01".format(query_year), "{}-12-31".format(query_year)
    end_date = config.current_date or date.today()
    start_date = end_date - timedelta(days=int(config.rolling_window_days))
    return start_date.isoformat(), end_date.isoformat()


def _collect_notice_candidates(
    *,
    company_name: str,
    stock_code: str,
    query_year: str,
    config: OnlineNoticeConfig,
    notice_kind: str,
    period_kind: str = "",
) -> List[Dict[str, Any]]:
    start_date, end_date = _resolve_query_window(query_year, config, kind=notice_kind)
    stage2_config = build_stage2_query_config(company_name, stock_code, start_date, end_date, config)
    candidates: List[Dict[str, Any]] = []
    seen_announcement_ids = set()
    for date_yyyymmdd in iter_dates_desc(start_date, end_date):
        for list_symbol in stage2_config.list_fetch_symbols:
            try:
                listing = fetch_notice_list(list_symbol, date_yyyymmdd)
            except Exception:
                continue
            for item in listing:
                if str(item.get("stock_code", "")).strip() != stock_code:
                    continue
                title = str(item.get("announcement_title", "")).strip()
                if notice_kind == PERIODIC_NOTICE_KIND:
                    if not _matches_periodic_title(title, query_year, period_kind):
                        continue
                    announcement_type = PERIODIC_KIND_LABELS.get(period_kind, "定期报告")
                else:
                    if not _matches_forecast_title(title, query_year):
                        continue
                    announcement_type = "业绩预告"
                announcement_id = extract_announcement_id(str(item.get("detail_url", "")).strip())
                if not announcement_id or announcement_id in seen_announcement_ids:
                    continue
                seen_announcement_ids.add(announcement_id)
                candidates.append(
                    {
                        **item,
                        "announcement_id": announcement_id,
                        "announcement_type": announcement_type,
                        "notice_kind": notice_kind,
                        "period_label": PERIODIC_KIND_LABELS.get(period_kind, ""),
                        "query_year": query_year,
                    }
                )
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


def _extract_notice_units_from_pdf(record: Dict[str, Any], pdf_path: Path, pdf_bytes: bytes) -> Dict[str, Any]:
    if fitz is None:
        raise RuntimeError("PyMuPDF (fitz) is required for online notice parsing")
    parser_record = dict(record)
    parser_record["local_file_path"] = str(pdf_path)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        raw_pages, raw_units, _quality = build_pages_from_light(doc)
    finally:
        doc.close()

    pages = finalize_pages(parser_record, raw_pages)
    units = finalize_units(parser_record, raw_units)
    enriched_units: List[Dict[str, Any]] = []
    for unit in units:
        enriched_unit = dict(unit)
        enriched_unit.setdefault("source_layer", ONLINE_SOURCE_LAYER)
        enriched_units.append(enriched_unit)
    return {
        "pages": pages,
        "units": enriched_units,
    }


def build_cache_artifacts(
    record: Dict[str, Any],
    query: str,
    session: requests.Session,
    *,
    config: OnlineNoticeConfig,
) -> Dict[str, Any]:
    cache_root = ensure_cache_dirs(config)
    notice_dir = cache_root / record["stock_code"] / build_notice_dir_name(record)
    notice_dir.mkdir(parents=True, exist_ok=True)

    single_day_config = build_stage2_query_config(
        record["company_name"],
        record["stock_code"],
        record["announcement_date"],
        record["announcement_date"],
        config,
    )
    detail_data = fetch_notice_detail(record["announcement_id"], session, single_day_config)
    file_url = normalize_file_url(detail_data)
    download_payload = fetch_download_payload(file_url, session, single_day_config)
    classification = download_payload.get("classification") or {}
    pdf_bytes = bytes(download_payload.get("content") or b"")
    if str(classification.get("download_status", "")).strip() != "success" or not pdf_bytes.startswith(PDF_MAGIC):
        raise ValueError("failed to download a valid PDF for {}".format(record["announcement_id"]))

    pdf_path = notice_dir / SOURCE_PDF_NAME
    pdf_path.write_bytes(pdf_bytes)
    extracted = _extract_notice_units_from_pdf(record, pdf_path, pdf_bytes)
    metadata = {
        "announcement_id": record["announcement_id"],
        "announcement_title": record["announcement_title"],
        "announcement_date": record["announcement_date"],
        "company_name": record["company_name"],
        "stock_code": record["stock_code"],
        "notice_kind": record["notice_kind"],
        "period_label": str(record.get("period_label", "")).strip(),
        "query_year": str(record.get("query_year", "")).strip(),
        "source_url": file_url,
        "query": query,
        "page_count": len(extracted["pages"]),
        "unit_count": len(extracted["units"]),
        "source_layer": ONLINE_SOURCE_LAYER,
    }
    write_json(notice_dir / METADATA_NAME, metadata)
    write_jsonl(notice_dir / PAGES_NAME, extracted["pages"])
    write_jsonl(notice_dir / UNITS_NAME, extracted["units"])

    cache_record = build_cache_record(record, notice_dir)
    upsert_cached_notice_record(cache_record, config)
    return {
        **cache_record,
        "pages": extracted["pages"],
        "units": extracted["units"],
        "metadata": metadata,
    }


def _find_cached_records(
    *,
    company_name: str,
    query_year: str,
    notice_kind: str,
    period_label: str = "",
    config: Optional[OnlineNoticeConfig] = None,
) -> List[Dict[str, Any]]:
    matches: List[Dict[str, Any]] = []
    for item in load_cached_notice_index(config):
        if not is_cache_record_complete(item):
            continue
        if str(item.get("company_name", "")).strip() != company_name:
            continue
        if str(item.get("notice_kind", "")).strip() != notice_kind:
            continue
        if period_label and str(item.get("period_label", "")).strip() != period_label:
            continue
        announcement_title = str(item.get("announcement_title", "")).strip()
        announcement_date = str(item.get("announcement_date", "")).strip()
        if query_year and query_year not in announcement_title and not announcement_date.startswith(query_year):
            continue
        matches.append(item)
    matches.sort(
        key=lambda item: (
            str(item.get("announcement_date", "")),
            str(item.get("announcement_id", "")),
        ),
        reverse=True,
    )
    return matches


def is_online_periodic_report_query_eligible(query: str) -> bool:
    query_text = normalize_query_text(query)
    return bool(detect_company_name(query_text) and extract_year(query_text) and _periodic_query_kind(query_text))


def is_online_forecast_notice_query_eligible(query: str) -> bool:
    query_text = normalize_query_text(query)
    return bool(detect_company_name(query_text) and any(token in query_text for token in ["业绩预告", "业绩快报", "业绩预增", "业绩预减", "预告"]))


def _ensure_online_notice_for_query(
    query: str,
    *,
    config: Optional[OnlineNoticeConfig],
    notice_kind: str,
) -> Dict[str, Any]:
    effective_config = config or OnlineNoticeConfig()
    ensure_cache_dirs(effective_config)
    query_text = normalize_query_text(query)
    company_name = detect_company_name(query_text)
    query_year = extract_year(query_text)
    period_kind = _periodic_query_kind(query_text) if notice_kind == PERIODIC_NOTICE_KIND else ""
    if notice_kind == PERIODIC_NOTICE_KIND:
        if not is_online_periodic_report_query_eligible(query_text):
            return {
                "success": False,
                "cache_hit": False,
                "reason": "query_not_eligible",
                "company_name": company_name,
                "query_year": query_year,
                "notice_kind": notice_kind,
                "period_label": PERIODIC_KIND_LABELS.get(period_kind, ""),
            }
    elif not is_online_forecast_notice_query_eligible(query_text):
        return {
            "success": False,
            "cache_hit": False,
            "reason": "query_not_eligible",
            "company_name": company_name,
            "query_year": query_year,
            "notice_kind": notice_kind,
        }

    stock_code = COMPANY_TO_STOCK_CODE[company_name]
    period_label = PERIODIC_KIND_LABELS.get(period_kind, "")
    cached_records = _find_cached_records(
        company_name=company_name,
        query_year=query_year,
        notice_kind=notice_kind,
        period_label=period_label,
        config=effective_config,
    )
    if cached_records:
        selected_record = cached_records[0]
        selected_pages = [
            int(item.get("page_number") or 0)
            for item in read_jsonl(Path(str(selected_record.get("pages_path", "")).strip()))
            if int(item.get("page_number") or 0) > 0
        ][:8]
        return {
            "success": True,
            "cache_hit": True,
            "reason": "ok",
            "company_name": company_name,
            "stock_code": stock_code,
            "query_year": query_year,
            "notice_kind": notice_kind,
            "period_label": period_label,
            "selected_document_title": str(selected_record.get("announcement_title", "")).strip(),
            "selected_pages": selected_pages,
            "candidate_count": 0,
            "processed_announcements": [],
            "online_fetch_reason": notice_kind,
        }

    candidates = _collect_notice_candidates(
        company_name=company_name,
        stock_code=stock_code,
        query_year=query_year,
        config=effective_config,
        notice_kind=notice_kind,
        period_kind=period_kind,
    )
    if not candidates:
        return {
            "success": False,
            "cache_hit": False,
            "reason": "notice_not_found",
            "company_name": company_name,
            "stock_code": stock_code,
            "query_year": query_year,
            "notice_kind": notice_kind,
            "period_label": period_label,
            "candidate_count": 0,
            "online_fetch_reason": notice_kind,
        }

    processed_announcements: List[Dict[str, Any]] = []
    session = build_session(effective_config)
    try:
        for candidate in candidates:
            cached_record = next(
                (
                    item
                    for item in _find_cached_records(
                        company_name=company_name,
                        query_year=query_year,
                        notice_kind=notice_kind,
                        period_label=period_label,
                        config=effective_config,
                    )
                    if str(item.get("announcement_id", "")).strip() == str(candidate.get("announcement_id", "")).strip()
                ),
                None,
            )
            if cached_record is not None:
                processed_announcements.append(
                    {
                        "announcement_id": cached_record["announcement_id"],
                        "announcement_title": cached_record["announcement_title"],
                        "announcement_date": cached_record["announcement_date"],
                        "cache_hit": True,
                    }
                )
                return {
                    "success": True,
                    "cache_hit": True,
                    "reason": "ok",
                    "company_name": company_name,
                    "stock_code": stock_code,
                    "query_year": query_year,
                    "notice_kind": notice_kind,
                    "period_label": period_label,
                    "selected_document_title": str(cached_record.get("announcement_title", "")).strip(),
                    "selected_pages": [],
                    "candidate_count": len(candidates),
                    "processed_announcements": processed_announcements,
                    "online_fetch_reason": notice_kind,
                }
            try:
                artifact = build_cache_artifacts(candidate, query_text, session, config=effective_config)
                processed_announcements.append(
                    {
                        "announcement_id": candidate["announcement_id"],
                        "announcement_title": candidate["announcement_title"],
                        "announcement_date": candidate["announcement_date"],
                        "cache_hit": False,
                    }
                )
                selected_pages = [
                    int(item.get("page_number") or 0)
                    for item in artifact.get("pages") or []
                    if int(item.get("page_number") or 0) > 0
                ][:8]
                return {
                    "success": True,
                    "cache_hit": False,
                    "reason": "ok",
                    "company_name": company_name,
                    "stock_code": stock_code,
                    "query_year": query_year,
                    "notice_kind": notice_kind,
                    "period_label": period_label,
                    "selected_document_title": str(candidate.get("announcement_title", "")).strip(),
                    "selected_pages": selected_pages,
                    "candidate_count": len(candidates),
                    "processed_announcements": processed_announcements,
                    "online_fetch_reason": notice_kind,
                }
            except Exception as exc:
                processed_announcements.append(
                    {
                        "announcement_id": candidate["announcement_id"],
                        "announcement_title": candidate["announcement_title"],
                        "announcement_date": candidate["announcement_date"],
                        "cache_hit": False,
                        "error_text": str(exc),
                    }
                )
    finally:
        session.close()

    return {
        "success": False,
        "cache_hit": False,
        "reason": "notice_not_extracted",
        "company_name": company_name,
        "stock_code": stock_code,
        "query_year": query_year,
        "notice_kind": notice_kind,
        "period_label": period_label,
        "candidate_count": len(candidates),
        "processed_announcements": processed_announcements,
        "online_fetch_reason": notice_kind,
    }


def ensure_online_periodic_report_for_query(
    query: str,
    *,
    config: Optional[OnlineNoticeConfig] = None,
) -> Dict[str, Any]:
    return _ensure_online_notice_for_query(query, config=config, notice_kind=PERIODIC_NOTICE_KIND)


def ensure_online_forecast_notice_for_query(
    query: str,
    *,
    config: Optional[OnlineNoticeConfig] = None,
) -> Dict[str, Any]:
    return _ensure_online_notice_for_query(query, config=config, notice_kind=FORECAST_NOTICE_KIND)


def load_online_notice_units(config: Optional[OnlineNoticeConfig] = None) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for item in load_cached_notice_index(config):
        if not is_cache_record_complete(item):
            continue
        path = Path(str(item.get("units_path", "")).strip())
        if path.exists():
            records.extend(read_jsonl(path))
    return records


__all__ = [
    "FORECAST_NOTICE_KIND",
    "ONLINE_CACHE_DIR_NAME",
    "ONLINE_INDEX_NAME",
    "ONLINE_SOURCE_LAYER",
    "OnlineNoticeConfig",
    "PERIODIC_KIND_LABELS",
    "PERIODIC_NOTICE_KIND",
    "build_cache_artifacts",
    "ensure_online_forecast_notice_for_query",
    "ensure_online_periodic_report_for_query",
    "is_online_forecast_notice_query_eligible",
    "is_online_periodic_report_query_eligible",
    "load_cached_notice_index",
    "load_online_notice_units",
    "upsert_cached_notice_record",
]
