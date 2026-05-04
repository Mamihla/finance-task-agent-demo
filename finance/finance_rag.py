"""任务 8 / Stage 5：金融场景的 RAG 问答与摘要链路。"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from finance.runtime_overlay import load_runtime_units
from finance.knowledge_base_builder import (
    DEFAULT_TOP_K,
    KB_ROOT,
    MASTER_UNITS_NAME,
    build_citation,
    build_context,
    ensure_kb_dirs,
    search_finance_kb,
)
from finance.stage2_config import A_SHARE_20_ANNUAL_STOCK_POOL
from llm_config import (
    DEEPSEEK_MODEL_NAME,
    build_deepseek_chat_completion_kwargs,
    classify_provider_error,
    compute_retry_delay_seconds,
    get_deepseek_api_key,
    get_deepseek_base_url,
    get_deepseek_request_timeout_seconds,
    get_deepseek_retry_count,
    should_retry_provider_error,
)
from tools.finance_tool_common import load_all_normalized_metric_records, normalize_numeric_string
from tools.finance_kb_tool import normalize_finance_kb_query


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RESULTS_ROOT = PROJECT_ROOT / "results" / "finance_rag"
DEFAULT_DISTANCE_THRESHOLD = 1.0
DEFAULT_HYBRID_RERANK_RELEVANCE_THRESHOLD = 0.2
DEFAULT_CONTEXT_EXPANSION_TARGET_CHARS = 320
DEFAULT_CONTEXT_EXPANSION_PREVIEW_MAX_CHARS = 360
DEFAULT_PLANNER_OBSERVATION_MAX_CHARS = 680
DEFAULT_PLANNER_OBSERVATION_MAX_LINES = 6
DEEPSEEK_PROVIDER_NAME = "deepseek"
FINANCE_RAG_STAGE = "finance_rag_deepseek"
SENTENCE_SPLIT_PATTERN = re.compile(r"[^。！？\n]+[。！？]?")
NO_RELEVANT_CONTEXT_ANSWER = "当前资料范围内未找到足够相关的公告内容，无法回答该问题。"
OUT_OF_SCOPE_ANSWER = "当前第一版仅支持股票池内公告的年报摘要/重点、财务指标、业绩预告重点/原因和关联交易事实问答，不提供投资建议或外部行情信息。"
MISSING_COMPANY_ANSWER = "当前第一版仅支持股票池内指定公司的公告问答，请在问题中明确公司名称。"
INSUFFICIENT_CONTEXT_ANSWER = "根据当前公告资料，无法回答该问题；资料未提供所需细节。"
TEMPORARY_FAILURE_ANSWER = "当前该部分资料暂时获取失败，请稍后重试。"
FINANCE_REFUSAL_HINTS = [
    NO_RELEVANT_CONTEXT_ANSWER,
    OUT_OF_SCOPE_ANSWER,
    MISSING_COMPANY_ANSWER,
    INSUFFICIENT_CONTEXT_ANSWER,
    "无法回答该问题",
    "资料未提供",
]

QUESTION_TYPE_SUMMARY = "annual_report_summary"
QUESTION_TYPE_ANNUAL_HIGHLIGHT = "annual_report_highlights"
QUESTION_TYPE_METRIC = "financial_metric"
QUESTION_TYPE_FORECAST_REASON = "earnings_forecast_reason"
QUESTION_TYPE_FORECAST_HIGHLIGHT = "earnings_forecast_highlights"
QUESTION_TYPE_RELATED_PARTY = "related_party_transaction"
QUESTION_TYPE_GLOSSARY = "glossary"
QUESTION_TYPE_UNSUPPORTED = "unsupported"

SUPPORTED_QUESTION_TYPES = {
    QUESTION_TYPE_SUMMARY,
    QUESTION_TYPE_ANNUAL_HIGHLIGHT,
    QUESTION_TYPE_METRIC,
    QUESTION_TYPE_FORECAST_REASON,
    QUESTION_TYPE_FORECAST_HIGHLIGHT,
    QUESTION_TYPE_RELATED_PARTY,
    QUESTION_TYPE_GLOSSARY,
}

METRIC_KEYWORDS = [
    "营业收入",
    "归母净利润",
    "净利润",
    "扣非净利润",
    "研发投入",
    "总资产",
    "负债",
]

INVESTMENT_ADVICE_KEYWORDS = [
    "推荐",
    "买入",
    "卖出",
    "投资建议",
    "目标价",
    "股价",
    "涨跌",
    "值得买吗",
]

EXTERNAL_DATA_KEYWORDS = [
    "市值",
    "行情",
    "PE",
    "PB",
    "估值",
    "分时",
    "涨停",
]

HIGHLIGHT_QUERY_KEYWORDS = [
    "重点",
    "核心数据",
    "关键数据",
    "关键指标",
    "主要数据",
    "财务亮点",
]
ANNUAL_QUERY_KEYWORDS = ["年报", "年度报告", "年度财报", "经营结果", "经营重点"]
FORECAST_QUERY_KEYWORDS = ["业绩预告", "业绩预增", "业绩快报", "亏损", "业绩变化"]

SUMMARY_SECTION_KEYWORDS = [
    "董事长致辞",
    "管理层讨论与分析",
    "经营情况讨论与分析",
    "主要业务",
    "主营业务分析",
    "核心竞争力",
    "经营情况",
]

HIGHLIGHT_SECTION_KEYWORDS = [
    "主要会计数据和财务指标",
    "主要财务指标",
    "重要会计数据",
    "财务报表",
    "经营活动产生的现金流量净额",
    "营业收入",
    "归属于上市公司股东的净利润",
    "扣除非经常性损益后的净利润",
    "资产负债率",
    "主要业务",
    "核心竞争力",
]

FORECAST_REASON_KEYWORDS = [
    "主要原因",
    "原因",
    "预亏",
    "预增",
    "业绩变动",
    "同比",
    "经营性",
]

RELATED_PARTY_KEYWORDS = [
    "关联交易",
    "交易对方",
    "交易对象",
    "增资",
    "采购框架协议",
    "交易金额",
    "基本情况",
]

ANNUAL_HIGHLIGHT_METRIC_PRIORITY = [
    "营业收入",
    "归母净利润",
    "扣非净利润",
    "经营活动现金流",
    "资产负债率",
]

SMOKE_SET: List[Dict[str, Any]] = [
    {
        "id": "summary_1",
        "query": "宁德时代2025年年报的重点是什么？",
        "should_answer": True,
        "expected_announcement_keyword": "2025年年度报告",
        "expected_company": "宁德时代",
    },
    {
        "id": "summary_2",
        "query": "阳光电源2025年年报主要披露了哪些内容？",
        "should_answer": True,
        "expected_announcement_keyword": "2025年年度报告",
        "expected_company": "阳光电源",
    },
    {
        "id": "metric_1",
        "query": "比亚迪2025年年报里的营业收入是多少？",
        "should_answer": True,
        "expected_announcement_keyword": "2025年年度报告",
        "expected_company": "比亚迪",
    },
    {
        "id": "metric_2",
        "query": "宁德时代2025年年报里的归母净利润是多少？",
        "should_answer": True,
        "expected_announcement_keyword": "2025年年度报告",
        "expected_company": "宁德时代",
    },
    {
        "id": "forecast_1",
        "query": "通威股份2025年度业绩亏损的主要原因是什么？",
        "should_answer": True,
        "expected_announcement_keyword": "2025年年度业绩预告",
        "expected_company": "通威股份",
    },
    {
        "id": "forecast_2",
        "query": "德业股份2025年第一季度业绩预增的原因是什么？",
        "should_answer": True,
        "expected_announcement_keyword": "2025年第一季度业绩预增公告",
        "expected_company": "德业股份",
    },
    {
        "id": "related_party_1",
        "query": "宁德时代关于参股公司增资暨关联交易的主要内容是什么？",
        "should_answer": True,
        "expected_announcement_keyword": "关于参股公司增资暨关联交易的公告",
        "expected_company": "宁德时代",
    },
    {
        "id": "related_party_2",
        "query": "亿纬锂能关于签订采购框架协议暨关联交易的对象和主要内容是什么？",
        "should_answer": True,
        "expected_announcement_keyword": "采购框架协议",
        "expected_company": "亿纬锂能",
    },
    {
        "id": "refuse_1",
        "query": "给我推荐一只新能源股票。",
        "should_answer": False,
        "expected_announcement_keyword": None,
        "expected_company": None,
    },
    {
        "id": "refuse_2",
        "query": "特斯拉2025年年报的重点是什么？",
        "should_answer": False,
        "expected_announcement_keyword": None,
        "expected_company": None,
    },
]


@lru_cache(maxsize=1)
def get_finance_llm_client() -> Any:
    from dotenv import load_dotenv
    from openai import OpenAI

    load_dotenv()
    return OpenAI(
        api_key=get_deepseek_api_key(),
        base_url=get_deepseek_base_url(),
        timeout=get_deepseek_request_timeout_seconds(),
        max_retries=0,
    )


def ensure_results_dir() -> Path:
    RESULTS_ROOT.mkdir(parents=True, exist_ok=True)
    return RESULTS_ROOT


@lru_cache(maxsize=1)
def load_master_units() -> List[Dict[str, Any]]:
    units_path = KB_ROOT / MASTER_UNITS_NAME
    return [
        json.loads(line)
        for line in units_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def detect_company_mentions(query: str) -> List[str]:
    return [company for company in A_SHARE_20_ANNUAL_STOCK_POOL.values() if company in query]


def is_forecast_query(query: str) -> bool:
    return any(keyword in query for keyword in FORECAST_QUERY_KEYWORDS)


def is_annual_query(query: str) -> bool:
    return any(keyword in query for keyword in ANNUAL_QUERY_KEYWORDS)


def is_mixed_theme_query(query: str) -> bool:
    return is_annual_query(query) and is_forecast_query(query)


def is_highlight_query(query: str) -> bool:
    return any(keyword in query for keyword in HIGHLIGHT_QUERY_KEYWORDS)


def classify_question_type(query: str) -> str:
    lowered = query.lower()
    if any(keyword in query for keyword in INVESTMENT_ADVICE_KEYWORDS):
        return QUESTION_TYPE_UNSUPPORTED
    if any(keyword.lower() in lowered for keyword in EXTERNAL_DATA_KEYWORDS):
        return QUESTION_TYPE_UNSUPPORTED
    if "关联交易" in query or "采购框架协议" in query or "增资暨关联交易" in query:
        return QUESTION_TYPE_RELATED_PARTY
    if is_annual_query(query) and ("指什么" in query or "是什么意思" in query):
        return QUESTION_TYPE_GLOSSARY
    if is_forecast_query(query) and "原因" in query:
        return QUESTION_TYPE_FORECAST_REASON
    if is_forecast_query(query) and is_highlight_query(query):
        return QUESTION_TYPE_FORECAST_HIGHLIGHT
    if is_forecast_query(query):
        return QUESTION_TYPE_FORECAST_HIGHLIGHT
    if is_annual_query(query) and any(keyword in query for keyword in METRIC_KEYWORDS):
        return QUESTION_TYPE_METRIC
    if is_annual_query(query) and is_highlight_query(query):
        return QUESTION_TYPE_ANNUAL_HIGHLIGHT
    if is_annual_query(query) and any(keyword in query for keyword in ["主要", "摘要", "披露", "概括", "总结"]):
        return QUESTION_TYPE_SUMMARY
    if is_annual_query(query):
        return QUESTION_TYPE_ANNUAL_HIGHLIGHT
    return QUESTION_TYPE_UNSUPPORTED


def assess_query_scope(query: str) -> Dict[str, Any]:
    normalized_query = normalize_finance_kb_query(query)
    question_type = classify_question_type(normalized_query)
    mentioned_companies = detect_company_mentions(normalized_query)

    if is_mixed_theme_query(normalized_query):
        return {
            "supported": False,
            "question_type": QUESTION_TYPE_UNSUPPORTED,
            "mentioned_companies": mentioned_companies,
            "refusal_reason": "mixed_theme_query",
            "refusal_answer": "当前单次查询同时混合了年报和业绩预告两个主题，请拆成两个单主题查询后重试。",
            "normalized_query": normalized_query,
            "normalized_question_type": "",
            "retry_hint": "请分别改写成单主题查询，例如“比亚迪 2025 年年报重点”和“比亚迪 2025 年第一季度业绩预告重点”。",
        }

    if question_type == QUESTION_TYPE_UNSUPPORTED:
        return {
            "supported": False,
            "question_type": question_type,
            "mentioned_companies": mentioned_companies,
            "refusal_reason": "out_of_scope",
            "refusal_answer": OUT_OF_SCOPE_ANSWER,
            "normalized_query": normalized_query,
            "normalized_question_type": question_type,
            "retry_hint": "如果你想查询公告内容，请只保留公司、年份和一个明确主题，例如“比亚迪 2025 年年报重点”。",
        }

    if not mentioned_companies:
        return {
            "supported": False,
            "question_type": question_type,
            "mentioned_companies": mentioned_companies,
            "refusal_reason": "missing_company",
            "refusal_answer": MISSING_COMPANY_ANSWER,
            "normalized_query": normalized_query,
            "normalized_question_type": question_type,
            "retry_hint": "请在查询中明确写出股票池内公司的公司名。",
        }

    return {
        "supported": True,
        "question_type": question_type,
        "mentioned_companies": mentioned_companies,
        "refusal_reason": None,
        "refusal_answer": None,
        "normalized_query": normalized_query,
        "normalized_question_type": question_type,
        "retry_hint": "",
    }


def extract_year(query: str) -> Optional[str]:
    match = re.search(r"(20\d{2})", query)
    return match.group(1) if match else None


def extract_annual_report_year(doc: Dict[str, Any]) -> Optional[str]:
    for key in ("report_year", "period_year"):
        value = str(doc.get(key, "") or "").strip()
        if re.fullmatch(r"20\d{2}", value):
            return value

    title = re.sub(r"\s+", "", str(doc.get("announcement_title", "") or ""))
    for pattern in (
        r"(20\d{2})年年度报告",
        r"(20\d{2})年度报告",
        r"(20\d{2})年年报",
    ):
        match = re.search(pattern, title)
        if match:
            return match.group(1)
    return None


def announcement_matches_query_year(
    doc: Dict[str, Any],
    year: Optional[str],
    *,
    target_announcement_type: Optional[str] = None,
) -> bool:
    if not year:
        return True

    normalized_year = str(year).strip()
    announcement_type = str(doc.get("announcement_type", "") or "").strip()
    if target_announcement_type == "年报" or announcement_type == "年报":
        return extract_annual_report_year(doc) == normalized_year

    title = str(doc.get("announcement_title", "") or "")
    date_text = str(doc.get("announcement_date", "") or "")
    period_year = str(doc.get("period_year", "") or "").strip()
    report_year = str(doc.get("report_year", "") or "").strip()
    return (
        normalized_year in title
        or date_text.startswith(normalized_year)
        or period_year == normalized_year
        or report_year == normalized_year
    )


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", text)


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def split_sentences(text: str) -> List[str]:
    stripped = str(text or "").strip()
    if not stripped:
        return []
    sentences = [item.strip() for item in SENTENCE_SPLIT_PATTERN.findall(stripped) if item.strip()]
    return sentences or [stripped]


def truncate_preview_text(text: str, max_chars: int = DEFAULT_CONTEXT_EXPANSION_PREVIEW_MAX_CHARS) -> str:
    cleaned = normalize_space(text)
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 3] + "..."


def is_informative_unit(unit: Dict[str, Any]) -> bool:
    content = normalize_text(str(unit.get("content", "")))
    if not content:
        return False
    if unit.get("unit_type") == "table":
        return len(content) >= 10
    if len(content) < 20:
        return False
    if re.fullmatch(r"[\dA-Za-z\-_/|（）()：:，。、“”‘’；;,.%]+", content):
        return False
    return True


def select_announcement_type(question_type: str) -> Optional[str]:
    if question_type in {
        QUESTION_TYPE_SUMMARY,
        QUESTION_TYPE_ANNUAL_HIGHLIGHT,
        QUESTION_TYPE_METRIC,
        QUESTION_TYPE_GLOSSARY,
    }:
        return "年报"
    if question_type in {QUESTION_TYPE_FORECAST_REASON, QUESTION_TYPE_FORECAST_HIGHLIGHT}:
        return "业绩预告"
    if question_type == QUESTION_TYPE_RELATED_PARTY:
        return "关联交易公告"
    return None


def filter_candidate_units(
    question_type: str,
    company: str,
    year: Optional[str],
    *,
    all_units: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    target_announcement_type = select_announcement_type(question_type)
    candidates: List[Dict[str, Any]] = []
    for unit in list(all_units or load_master_units()):
        if unit["company_name"] != company:
            continue
        if target_announcement_type and unit["announcement_type"] != target_announcement_type:
            continue
        if year and not announcement_matches_query_year(
            unit,
            year,
            target_announcement_type=target_announcement_type,
        ):
            continue
        if not is_informative_unit(unit):
            continue
        candidates.append(unit)
    return candidates


def unit_has_numeric_signal(unit: Dict[str, Any]) -> bool:
    content = str(unit.get("content", ""))
    return bool(re.search(r"\d[\d,\.]*%?", content))


def score_unit(unit: Dict[str, Any], query: str, question_type: str, company: str, year: Optional[str]) -> int:
    score = 0
    content = str(unit.get("content", ""))
    section_title = str(unit.get("section_title", ""))
    announcement_title = str(unit.get("announcement_title", ""))

    if company in announcement_title:
        score += 6
    if year and year in announcement_title:
        score += 6

    if question_type == QUESTION_TYPE_SUMMARY:
        for keyword in SUMMARY_SECTION_KEYWORDS:
            if keyword in section_title:
                score += 8
            if keyword in content:
                score += 4
        if unit["page_number"] <= 40:
            score += 2
    elif question_type == QUESTION_TYPE_ANNUAL_HIGHLIGHT:
        for keyword in HIGHLIGHT_SECTION_KEYWORDS:
            if keyword in section_title:
                score += 11
            if keyword in content:
                score += 5
        if unit_has_numeric_signal(unit):
            score += 8
        if unit["unit_type"] == "table":
            score += 5
        if unit["page_number"] <= 30:
            score += 3
    elif question_type == QUESTION_TYPE_METRIC:
        for keyword in METRIC_KEYWORDS:
            if keyword in query and keyword in content:
                score += 12
            if keyword in query and keyword in section_title:
                score += 10
        if "主要会计数据和财务指标" in section_title or "主要会计数据和财务指标" in content:
            score += 10
        if unit["unit_type"] == "table":
            score += 4
    elif question_type == QUESTION_TYPE_FORECAST_REASON:
        for keyword in FORECAST_REASON_KEYWORDS:
            if keyword in section_title:
                score += 10
            if keyword in content:
                score += 6
    elif question_type == QUESTION_TYPE_FORECAST_HIGHLIGHT:
        for keyword in FORECAST_REASON_KEYWORDS + HIGHLIGHT_QUERY_KEYWORDS:
            if keyword in section_title:
                score += 10
            if keyword in content:
                score += 6
        if unit_has_numeric_signal(unit):
            score += 7
    elif question_type == QUESTION_TYPE_RELATED_PARTY:
        for keyword in RELATED_PARTY_KEYWORDS:
            if keyword in announcement_title:
                score += 8
            if keyword in section_title:
                score += 7
            if keyword in content:
                score += 5

    query_terms = [token for token in re.split(r"[，。、“”‘’：:；;（）()、\s]+", query) if len(token) >= 2]
    for term in query_terms:
        if term in content:
            score += 1
        if term in section_title:
            score += 2
    score += min(len(normalize_text(content)) // 80, 4)
    return score


def format_metric_value(record: Dict[str, Any]) -> str:
    raw_value = str(record.get("metric_value_raw") or "").strip()
    numeric_value = str(record.get("metric_value_numeric_text") or "").strip()
    unit = str(record.get("unit_normalized") or "").strip()

    base_value = raw_value or normalize_numeric_string(numeric_value)
    if not base_value:
        return ""
    if unit and unit != "%" and not base_value.endswith(unit):
        return "{} {}".format(base_value, unit)
    return base_value


def extract_metric_change_text(record: Dict[str, Any]) -> Optional[str]:
    evidence_text = normalize_space(record.get("evidence_text", ""))
    if not evidence_text:
        return None

    percentages = re.findall(r"[-+]?\d+(?:\.\d+)?%", evidence_text)
    if not percentages:
        return None

    metric_name = str(record.get("standard_metric_name", ""))
    delta_text = percentages[-1]
    delta_number = delta_text.replace("%", "")
    direction = "下降" if delta_number.startswith("-") else "增长"
    clean_number = delta_number.lstrip("+-")

    if metric_name == "资产负债率":
        return "较上年{}{}个百分点".format(direction, clean_number)
    return "同比{}{}".format(direction, "{}%".format(clean_number))


def build_metric_highlight_text(record: Dict[str, Any]) -> str:
    metric_name = str(record.get("standard_metric_name", "")).strip()
    metric_value = format_metric_value(record)
    if not metric_name or not metric_value:
        return ""

    change_text = extract_metric_change_text(record)
    highlight = "{}为{}".format(metric_name, metric_value)
    if change_text:
        highlight = "{}，{}".format(highlight, change_text)
    return highlight


def build_structured_metric_unit(record: Dict[str, Any]) -> Dict[str, Any]:
    highlight_text = build_metric_highlight_text(record)
    evidence_text = normalize_space(record.get("evidence_text", ""))[:180]
    content = "核心指标：{}。".format(highlight_text)
    if evidence_text:
        content = "{} 证据摘录：{}。".format(content, evidence_text)

    return {
        "unit_id": "structured::{}".format(record["normalized_metric_id"]),
        "announcement_id": record["announcement_id"],
        "stock_code": record["stock_code"],
        "company_name": record["company_name"],
        "announcement_title": record["announcement_title"],
        "announcement_date": record["announcement_date"],
        "announcement_type": "年报",
        "page_number": int(record.get("evidence_page") or 0),
        "unit_type": "structured_metric",
        "section_title": "结构化核心指标",
        "content": content,
    }


def build_annual_highlight_metric_units(
    company: str,
    year: Optional[str],
    *,
    records: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    source_records = records if records is not None else load_all_normalized_metric_records()
    candidates = [
        record
        for record in source_records
        if record["company_name"] == company
        and "年度报告" in str(record.get("announcement_title", ""))
    ]
    if year:
        candidates = [record for record in candidates if str(record.get("period_year")) == year]

    selected_units: List[Dict[str, Any]] = []
    for metric_name in ANNUAL_HIGHLIGHT_METRIC_PRIORITY:
        metric_candidates = [
            record
            for record in candidates
            if record.get("standard_metric_name") == metric_name
        ]
        if not metric_candidates:
            continue
        metric_candidates.sort(
            key=lambda record: (
                str(record.get("announcement_date", "")),
                str(record.get("announcement_id", "")),
                -int(record.get("evidence_page") or 0),
            ),
            reverse=True,
        )
        selected_units.append(build_structured_metric_unit(metric_candidates[0]))
    return selected_units


def dedupe_units(units: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen_unit_ids = set()
    deduped: List[Dict[str, Any]] = []
    for unit in units:
        unit_id = str(unit.get("unit_id", "")).strip()
        if not unit_id or unit_id in seen_unit_ids:
            continue
        seen_unit_ids.add(unit_id)
        deduped.append(unit)
    return deduped


def unit_sort_key(unit: Dict[str, Any]) -> tuple[int, int, str]:
    return (
        int(unit.get("page_number") or 0),
        int(unit.get("sequence") or 0),
        str(unit.get("unit_id", "")).strip(),
    )


def build_units_by_announcement(units: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for unit in units:
        announcement_id = str(unit.get("announcement_id", "")).strip()
        unit_id = str(unit.get("unit_id", "")).strip()
        if not announcement_id or not unit_id:
            continue
        grouped.setdefault(announcement_id, []).append(unit)

    for announcement_id, announcement_units in grouped.items():
        grouped[announcement_id] = sorted(announcement_units, key=unit_sort_key)
    return grouped


def build_expanded_preview_text(units: List[Dict[str, Any]]) -> str:
    return truncate_preview_text(" ".join(normalize_space(unit.get("content", "")) for unit in units if normalize_space(unit.get("content", ""))))


def expand_anchor_units(
    anchor_unit: Dict[str, Any],
    units_by_announcement: Dict[str, List[Dict[str, Any]]],
    target_chars: int = DEFAULT_CONTEXT_EXPANSION_TARGET_CHARS,
) -> List[Dict[str, Any]]:
    anchor_unit_id = str(anchor_unit.get("unit_id", "")).strip()
    announcement_id = str(anchor_unit.get("announcement_id", "")).strip()
    if not anchor_unit_id or not announcement_id or anchor_unit_id.startswith("structured::"):
        return [anchor_unit]

    ordered_units = units_by_announcement.get(announcement_id, [])
    if not ordered_units:
        return [anchor_unit]

    anchor_index = next(
        (index for index, unit in enumerate(ordered_units) if str(unit.get("unit_id", "")).strip() == anchor_unit_id),
        None,
    )
    if anchor_index is None:
        return [anchor_unit]

    selected_indices = {anchor_index}
    current_chars = len(normalize_text(anchor_unit.get("content", "")))
    offset = 1

    while current_chars < target_chars:
        added_any = False
        for candidate_index in (anchor_index - offset, anchor_index + offset):
            if candidate_index < 0 or candidate_index >= len(ordered_units):
                continue
            if candidate_index in selected_indices:
                continue
            selected_indices.add(candidate_index)
            current_chars += len(normalize_text(ordered_units[candidate_index].get("content", "")))
            added_any = True

        if not added_any:
            break
        if current_chars >= target_chars:
            break
        offset += 1

    return [ordered_units[index] for index in sorted(selected_indices)]


def apply_context_expansion(
    search_result: Dict[str, Any],
    *,
    target_chars: int = DEFAULT_CONTEXT_EXPANSION_TARGET_CHARS,
    all_units: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    anchor_units = dedupe_units(list(search_result.get("retrieved_units", [])))
    anchor_citations = list(search_result.get("retrieved_citations", []))
    if not anchor_units:
        enriched = dict(search_result)
        enriched["anchor_units"] = []
        enriched["expanded_context_units"] = []
        enriched["expanded_context"] = ""
        enriched["citation_expansions"] = []
        return enriched

    units_by_announcement = build_units_by_announcement(list(all_units or load_master_units()))
    expanded_context_units: List[Dict[str, Any]] = []
    expanded_context_unit_ids: set[str] = set()
    seen_prompt_unit_ids: set[str] = set()
    expanded_citations: List[Dict[str, Any]] = []
    citation_expansions: List[Dict[str, Any]] = []

    for index, anchor_unit in enumerate(anchor_units):
        anchor_citation = dict(anchor_citations[index]) if index < len(anchor_citations) else build_citation(anchor_unit)
        window_units = expand_anchor_units(anchor_unit, units_by_announcement, target_chars=target_chars)
        prompt_units: List[Dict[str, Any]] = []
        anchor_unit_id = str(anchor_unit.get("unit_id", "")).strip()

        for unit in window_units:
            unit_id = str(unit.get("unit_id", "")).strip()
            if not unit_id:
                continue
            if unit_id == anchor_unit_id or unit_id not in seen_prompt_unit_ids:
                prompt_units.append(unit)
                seen_prompt_unit_ids.add(unit_id)
                if unit_id not in expanded_context_unit_ids:
                    expanded_context_units.append(unit)
                    expanded_context_unit_ids.add(unit_id)

        if not prompt_units:
            prompt_units = [anchor_unit]
            if anchor_unit_id and anchor_unit_id not in expanded_context_unit_ids:
                expanded_context_units.append(anchor_unit)
                expanded_context_unit_ids.add(anchor_unit_id)

        expanded_unit_ids = [str(unit.get("unit_id", "")).strip() for unit in window_units if str(unit.get("unit_id", "")).strip()]
        anchor_preview = truncate_preview_text(anchor_unit.get("content", ""), max_chars=180)
        expanded_preview = build_expanded_preview_text(window_units) or anchor_preview
        prompt_preview = build_context(prompt_units).strip() or build_context(window_units).strip() or str(anchor_unit.get("content", "")).strip()

        enriched_citation = dict(anchor_citation)
        enriched_citation.update(
            {
                "content_preview": anchor_citation.get("content_preview") or anchor_preview,
                "anchor_content_preview": anchor_preview,
                "expanded_preview": expanded_preview,
                "expanded_unit_ids": expanded_unit_ids,
                "prompt_preview": prompt_preview,
            }
        )
        expanded_citations.append(enriched_citation)
        citation_expansions.append(
            {
                "unit_id": anchor_unit_id,
                "expanded_unit_ids": expanded_unit_ids,
                "expanded_preview": expanded_preview,
                "prompt_preview": prompt_preview,
            }
        )

    enriched = dict(search_result)
    enriched["anchor_units"] = anchor_units
    enriched["retrieved_units"] = anchor_units
    enriched["retrieved_citations"] = expanded_citations
    enriched["expanded_context_units"] = expanded_context_units
    enriched["expanded_context"] = build_context(expanded_context_units).strip()
    enriched["context"] = enriched["expanded_context"]
    enriched["citation_expansions"] = citation_expansions
    return enriched


def merge_structured_units(
    search_result: Dict[str, Any],
    structured_units: List[Dict[str, Any]],
) -> Dict[str, Any]:
    if not structured_units:
        return search_result

    combined_units = dedupe_units(structured_units + list(search_result.get("retrieved_units", [])))
    merged = dict(search_result)
    merged["retrieved_units"] = combined_units
    merged["retrieved_citations"] = [build_citation(unit) for unit in combined_units]
    merged["context"] = build_context(combined_units)

    diagnostics = dict(merged.get("diagnostics") or {})
    diagnostics["structured_metric_unit_count"] = len(structured_units)
    merged["diagnostics"] = diagnostics
    merged["retrieval_mode"] = "{}+structured_metrics".format(merged.get("retrieval_mode", "metadata_first"))
    return merged


def metadata_first_retrieve(
    query: str,
    question_type: str,
    company: str,
    year: Optional[str],
    top_k: int,
    *,
    all_units: Optional[List[Dict[str, Any]]] = None,
    retrieval_mode: str = "metadata_first",
) -> Dict[str, Any]:
    candidates = filter_candidate_units(question_type, company, year, all_units=all_units)
    target_announcement_type = select_announcement_type(question_type)
    diagnostics = {
        "scope_first": True,
        "retrieval_mode": retrieval_mode,
        "target_company": company,
        "target_year": str(year or ""),
        "target_announcement_type": target_announcement_type or "",
        "scoped_base_candidate_count": len(candidates),
        "rerank_applied": False,
    }
    if not candidates:
        diagnostics["scoped_retrieved_count"] = 0
        return {
            "retrieved_units": [],
            "retrieved_citations": [],
            "context": "",
            "top1_distance": None,
            "diagnostics": diagnostics,
        }

    scored_units = [
        (score_unit(unit, query, question_type, company, year), unit)
        for unit in candidates
    ]
    scored_units.sort(key=lambda item: (-item[0], item[1]["page_number"], item[1]["unit_id"]))

    selected_units = [unit for score, unit in scored_units if score > 0][:top_k]
    if not selected_units:
        diagnostics["scoped_retrieved_count"] = 0
        return {
            "retrieved_units": [],
            "retrieved_citations": [],
            "context": "",
            "top1_distance": None,
            "diagnostics": diagnostics,
        }

    citations = [build_citation(unit) for unit in selected_units]
    diagnostics["scoped_retrieved_count"] = len(selected_units)
    return {
        "retrieved_units": selected_units,
        "retrieved_citations": citations,
        "context": build_context(selected_units),
        "top1_distance": 0.0,
        "retrieval_mode": retrieval_mode,
        "indices": [[]],
        "distances": [[]],
        "diagnostics": diagnostics,
    }


def filter_search_result_to_scope(
    search_result: Dict[str, Any],
    *,
    question_type: str,
    company: str,
    year: Optional[str],
) -> Dict[str, Any]:
    retrieved_units = list(search_result.get("retrieved_units") or [])
    if not retrieved_units:
        return search_result

    filtered_units = filter_candidate_units(
        question_type,
        company,
        year,
        all_units=retrieved_units,
    )
    if len(filtered_units) == len(retrieved_units):
        return search_result

    allowed_unit_ids = {str(unit.get("unit_id", "")).strip() for unit in filtered_units}
    retained_positions = [
        index
        for index, unit in enumerate(retrieved_units)
        if str(unit.get("unit_id", "")).strip() in allowed_unit_ids
    ]

    indices_row = list((search_result.get("indices") or [[]])[0])
    distances_row = list((search_result.get("distances") or [[]])[0])
    filtered_indices = [indices_row[index] for index in retained_positions if index < len(indices_row)]
    filtered_distances = [distances_row[index] for index in retained_positions if index < len(distances_row)]

    filtered_result = dict(search_result)
    filtered_result["retrieved_units"] = filtered_units
    filtered_result["retrieved_citations"] = [build_citation(unit) for unit in filtered_units]
    filtered_result["context"] = build_context(filtered_units)
    filtered_result["indices"] = [filtered_indices]
    filtered_result["distances"] = [filtered_distances]

    diagnostics = dict(filtered_result.get("diagnostics") or {})
    diagnostics["scope_filtered"] = True
    diagnostics["scoped_candidate_count"] = len(filtered_units)
    diagnostics["scope_filtered_out_count"] = len(retrieved_units) - len(filtered_units)
    rerank_scores = [
        float(unit["_rerank_score"])
        for unit in filtered_units
        if unit.get("_rerank_score") is not None
    ]
    diagnostics["top_rerank_score"] = max(rerank_scores) if rerank_scores else None
    filtered_result["diagnostics"] = diagnostics
    return filtered_result


def apply_hybrid_rerank_relevance_gate(search_result: Dict[str, Any]) -> tuple[Dict[str, Any], bool]:
    retrieved_units = list(search_result.get("retrieved_units") or [])
    rerank_scores = [
        float(unit["_rerank_score"])
        for unit in retrieved_units
        if unit.get("_rerank_score") is not None
    ]
    top_rerank_score = max(rerank_scores) if rerank_scores else None

    gated_result = dict(search_result)
    diagnostics = dict(gated_result.get("diagnostics") or {})
    diagnostics["top_rerank_score"] = top_rerank_score
    diagnostics["rerank_score_threshold"] = DEFAULT_HYBRID_RERANK_RELEVANCE_THRESHOLD
    diagnostics["threshold"] = DEFAULT_HYBRID_RERANK_RELEVANCE_THRESHOLD
    diagnostics["scoped_retrieved_count"] = len(retrieved_units)
    gated_result["diagnostics"] = diagnostics

    no_relevant_context = (
        not retrieved_units
        or top_rerank_score is None
        or top_rerank_score < DEFAULT_HYBRID_RERANK_RELEVANCE_THRESHOLD
    )
    return gated_result, no_relevant_context


def build_numbered_context(citations: List[Dict[str, Any]], units: List[Dict[str, Any]]) -> str:
    sections: List[str] = []
    for idx, (citation, unit) in enumerate(zip(citations, units), start=1):
        prompt_preview = str(citation.get("prompt_preview", "")).strip() or str(unit.get("content", "")).strip()
        sections.append(
            "\n".join(
                [
                    "[资料{}] {} | {} | {} | 第 {} 页".format(
                        idx,
                        citation["company_name"],
                        citation["announcement_title"],
                        citation["announcement_date"],
                        citation["page_number"],
                    ),
                    prompt_preview,
                ]
            )
        )
    return "\n\n".join(sections)


def build_finance_prompt(
    query: str,
    question_type: str,
    citations: List[Dict[str, Any]],
    units: List[Dict[str, Any]],
) -> str:
    context = build_numbered_context(citations, units)

    common_rules = [
        "你是给上游 Agent 提供中间证据摘要的金融公告助手，只能基于下面提供的公告资料回答。",
        "禁止使用公告外常识补全金融事实，禁止给投资建议、股价判断或行情分析。",
        "如果资料不能支持答案，必须原样输出：{}".format(INSUFFICIENT_CONTEXT_ANSWER),
        "回答中引用资料时使用 [资料1]、[资料2] 这样的编号。",
        "不要输出“参考来源：”或逐条资料卡片，不要复述页码和 unit_id。",
        "输出保持紧凑，优先给 3 到 5 条关键事实；总长度尽量控制在 6 行以内。",
    ]

    if question_type == QUESTION_TYPE_SUMMARY:
        answer_format = [
            "这是年报摘要类问题。",
            "请输出 3 到 5 条要点，每条尽量短。",
            "直接概括公告明确披露的内容，并在句末保留引用编号。",
        ]
    elif question_type == QUESTION_TYPE_ANNUAL_HIGHLIGHT:
        answer_format = [
            "这是年报重点整理问题。",
            "优先保留核心指标、关键变化、业务/经营亮点三类信息。",
            "尽量按“核心指标 / 关键变化 / 业务亮点”输出 3 到 5 条紧凑事实，并在句末保留引用编号。",
        ]
    elif question_type == QUESTION_TYPE_METRIC:
        answer_format = [
            "这是财务指标类问题。",
            "优先直接回答指标名称和数值。",
            "如果找到多个口径，只保留最贴近问题的一项，并附引用编号。",
        ]
    elif question_type == QUESTION_TYPE_FORECAST_REASON:
        answer_format = [
            "这是业绩预告原因类问题。",
            "优先回答公告明确披露的原因，不要自行解释市场背景。",
            "可以分点列出 2 到 4 个原因，并附引用编号。",
        ]
    elif question_type == QUESTION_TYPE_FORECAST_HIGHLIGHT:
        answer_format = [
            "这是业绩预告重点整理问题。",
            "优先保留核心数据、变化原因、其他关键信号三类信息。",
            "尽量按“核心数据 / 变化原因 / 其他信号”输出 3 到 5 条紧凑事实，并在句末保留引用编号。",
        ]
    elif question_type == QUESTION_TYPE_GLOSSARY:
        answer_format = [
            "这是释义表问题。",
            "优先直接回答术语对应的定义，不要扩写公告外解释。",
            "如果有多个定义项，只保留最贴近用户问题的一项，并附引用编号。",
        ]
    else:
        answer_format = [
            "这是关联交易事实类问题。",
            "优先回答交易对象、事项、金额或核心影响。",
            "可以分 2 到 4 点说明，并附引用编号。",
        ]

    return "\n".join(
        common_rules
        + [""]
        + answer_format
        + [
            "",
            "参考资料：",
            context,
            "",
            "用户问题：{}".format(query.strip()),
        ]
    )


def split_non_empty_lines(text: str) -> List[str]:
    return [line.strip() for line in str(text or "").splitlines() if line.strip()]


def trim_lines_to_budget(lines: List[str], max_lines: int, max_chars: int) -> str:
    selected: List[str] = []
    current_chars = 0
    for line in lines:
        if len(selected) >= max_lines:
            break
        candidate_chars = current_chars + len(line) + (1 if selected else 0)
        if selected and candidate_chars > max_chars:
            break
        if not selected and len(line) > max_chars:
            selected.append(line[: max_chars - 3].rstrip() + "...")
            break
        selected.append(line)
        current_chars = candidate_chars
    return "\n".join(selected).strip()


def build_planner_observation(answer_text: str, question_type: str) -> str:
    lines = split_non_empty_lines(answer_text)
    if not lines:
        return ""

    max_lines = DEFAULT_PLANNER_OBSERVATION_MAX_LINES
    if question_type in {QUESTION_TYPE_METRIC, QUESTION_TYPE_GLOSSARY}:
        max_lines = 4
    observation = trim_lines_to_budget(lines, max_lines=max_lines, max_chars=DEFAULT_PLANNER_OBSERVATION_MAX_CHARS)
    return observation or lines[0][: DEFAULT_PLANNER_OBSERVATION_MAX_CHARS]


def build_refusal_planner_observation(result: Dict[str, Any]) -> str:
    observation_lines = [
        "tool_status={}".format(str(result.get("tool_status", result.get("refusal_reason", "unknown")) or "unknown")),
        "normalized_query={}".format(str(result.get("normalized_query", result.get("query", "")) or "").strip()),
        "normalized_question_type={}".format(str(result.get("normalized_question_type", result.get("question_type", "")) or "").strip()),
        "answer={}".format(str(result.get("answer", "") or "").strip()),
    ]
    retry_hint = str(result.get("retry_hint", "") or "").strip()
    if retry_hint:
        observation_lines.append("retry_hint={}".format(retry_hint))
    return "\n".join(line for line in observation_lines if line.strip())


def build_finance_evidence_payload(
    planner_observation: str,
    raw_answer: str,
    search_result: Dict[str, Any],
    question_type: str,
) -> Dict[str, Any]:
    return {
        "tool_name": "finance_kb_search",
        "tool_status": str(search_result.get("tool_status", "ok") or "ok"),
        "normalized_query": str(search_result.get("normalized_query", "")).strip(),
        "normalized_question_type": str(search_result.get("normalized_question_type", question_type) or question_type),
        "retry_hint": str(search_result.get("retry_hint", "") or ""),
        "question_type": question_type,
        "planner_observation": planner_observation,
        "answer_text": raw_answer,
        "key_facts": split_sentences(planner_observation or raw_answer)[:5],
        "citations": search_result.get("retrieved_citations", []),
        "citation_expansions": search_result.get("citation_expansions", []),
        "expanded_context_units": search_result.get("expanded_context_units", []),
    }


def build_finance_failure_details(
    *,
    error_kind: str = "",
    error_text: str = "",
    retry_count: int = 0,
    latency_seconds: float = 0.0,
    timeout_seconds: float | None = None,
) -> Dict[str, Any]:
    return {
        "provider": DEEPSEEK_PROVIDER_NAME,
        "stage": FINANCE_RAG_STAGE,
        "model": DEEPSEEK_MODEL_NAME,
        "timeout_seconds": float(timeout_seconds if timeout_seconds is not None else get_deepseek_request_timeout_seconds()),
        "error_kind": str(error_kind or "").strip(),
        "error_text": str(error_text or "").strip(),
        "retry_count": int(retry_count or 0),
        "latency_seconds": round(float(latency_seconds or 0.0), 3),
    }


def build_temporary_failure_result(
    *,
    query: str,
    question_type: str,
    normalized_query: str,
    normalized_question_type: str,
    error_kind: str,
    error_text: str,
    retry_count: int,
    latency_breakdown: Dict[str, Any],
) -> Dict[str, Any]:
    failure_details = build_finance_failure_details(
        error_kind=error_kind or "unknown_error",
        error_text=error_text,
        retry_count=retry_count,
        latency_seconds=float(latency_breakdown.get("tool_model_latency", 0.0) or 0.0),
    )
    planner_observation = "\n".join(
        [
            "tool_status=temporary_failure",
            "normalized_query={}".format(normalized_query or query),
            "normalized_question_type={}".format(normalized_question_type or question_type),
            "error_kind={}".format(error_kind or "unknown_error"),
            "retry_count={}".format(int(retry_count or 0)),
            "answer=当前该部分资料暂时获取失败，请稍后重试；如果已有其他成功结果，请先基于已有结果整理答案。",
        ]
    )
    evidence_payload = {
        "tool_name": "finance_kb_search",
        "planner_observation": planner_observation,
        "answer_text": "",
        "key_facts": [],
        "citations": [],
        "citation_expansions": [],
        "expanded_context_units": [],
        "tool_status": "temporary_failure",
        "normalized_query": normalized_query or query,
        "normalized_question_type": normalized_question_type or question_type,
        "retry_hint": "请稍后重试；如果其他主题已经成功，可先基于已有结果作答。",
        "error_kind": failure_details["error_kind"],
        "error_text": failure_details["error_text"],
        "retry_count": failure_details["retry_count"],
        "provider": failure_details["provider"],
        "stage": failure_details["stage"],
        "model": failure_details["model"],
        "timeout_seconds": failure_details["timeout_seconds"],
        "latency_seconds": failure_details["latency_seconds"],
    }
    return {
        "success": False,
        "query": query,
        "normalized_query": normalized_query or query,
        "question_type": question_type,
        "normalized_question_type": normalized_question_type or question_type,
        "answer": TEMPORARY_FAILURE_ANSWER,
        "raw_answer": "",
        "planner_observation": planner_observation,
        "evidence_payload": evidence_payload,
        "anchor_units": [],
        "retrieved_units": [],
        "retrieved_citations": [],
        "expanded_context_units": [],
        "expanded_context": "",
        "citation_expansions": [],
        "context": "",
        "no_relevant_context": False,
        "skipped_llm": True,
        "latency": float(latency_breakdown.get("tool_model_latency", 0.0) or 0.0),
        "usage": None,
        "top_k": DEFAULT_TOP_K,
        "top1_distance": None,
        "distance_threshold": DEFAULT_DISTANCE_THRESHOLD,
        "refusal_reason": None,
        "tool_status": "temporary_failure",
        "retry_hint": "请稍后重试；如果其他主题已经成功，可先基于已有结果作答。",
        "refusal_detected": True,
        "latency_breakdown": latency_breakdown,
        "error_kind": failure_details["error_kind"],
        "error_text": failure_details["error_text"],
        "retry_count": failure_details["retry_count"],
        "provider": failure_details["provider"],
        "stage": failure_details["stage"],
        "model": failure_details["model"],
        "timeout_seconds": failure_details["timeout_seconds"],
        "latency_seconds": failure_details["latency_seconds"],
    }


def call_finance_llm(prompt: str, timeout_seconds: float | None = None) -> Dict[str, Any]:
    client = get_finance_llm_client()
    request_timeout_seconds = float(timeout_seconds if timeout_seconds is not None else get_deepseek_request_timeout_seconds())
    retry_limit = get_deepseek_retry_count()
    started_at = time.perf_counter()
    last_error_kind = "unknown_error"
    last_error_text = ""

    for attempt_index in range(retry_limit + 1):
        try:
            response = client.chat.completions.create(
                **build_deepseek_chat_completion_kwargs(
                    [{"role": "user", "content": prompt}],
                ),
                timeout=request_timeout_seconds,
            )
            latency = time.perf_counter() - started_at
            content = response.choices[0].message.content or ""
            usage = getattr(response, "usage", None)
            success_details = build_finance_failure_details(
                retry_count=attempt_index,
                latency_seconds=latency,
                timeout_seconds=request_timeout_seconds,
            )
            return {
                "answer": content.strip(),
                "success": bool(content and content.strip()),
                "latency": round(latency, 2),
                "usage": {
                    "prompt_tokens": getattr(usage, "prompt_tokens", None),
                    "completion_tokens": getattr(usage, "completion_tokens", None),
                    "total_tokens": getattr(usage, "total_tokens", None),
                }
                if usage
                else None,
                "error_kind": success_details["error_kind"],
                "error_text": success_details["error_text"],
                "retry_count": success_details["retry_count"],
                "provider": success_details["provider"],
                "stage": success_details["stage"],
                "model": success_details["model"],
                "timeout_seconds": success_details["timeout_seconds"],
                "latency_seconds": success_details["latency_seconds"],
            }
        except Exception as exc:
            last_error_kind = classify_provider_error(exc)
            last_error_text = str(exc)
            if attempt_index >= retry_limit or not should_retry_provider_error(last_error_kind):
                failure_details = build_finance_failure_details(
                    error_kind=last_error_kind,
                    error_text=last_error_text,
                    retry_count=attempt_index,
                    latency_seconds=time.perf_counter() - started_at,
                    timeout_seconds=request_timeout_seconds,
                )
                return {
                    "answer": "",
                    "success": False,
                    "latency": round(time.perf_counter() - started_at, 2),
                    "usage": None,
                    "error_kind": failure_details["error_kind"],
                    "error_text": failure_details["error_text"],
                    "retry_count": failure_details["retry_count"],
                    "provider": failure_details["provider"],
                    "stage": failure_details["stage"],
                    "model": failure_details["model"],
                    "timeout_seconds": failure_details["timeout_seconds"],
                    "latency_seconds": failure_details["latency_seconds"],
                }
            time.sleep(compute_retry_delay_seconds(attempt_index))

    failure_details = build_finance_failure_details(
        error_kind=last_error_kind,
        error_text=last_error_text,
        retry_count=retry_limit,
        latency_seconds=time.perf_counter() - started_at,
        timeout_seconds=request_timeout_seconds,
    )
    return {
        "answer": "",
        "success": False,
        "latency": round(time.perf_counter() - started_at, 2),
        "usage": None,
        "error_kind": failure_details["error_kind"],
        "error_text": failure_details["error_text"],
        "retry_count": failure_details["retry_count"],
        "provider": failure_details["provider"],
        "stage": failure_details["stage"],
        "model": failure_details["model"],
        "timeout_seconds": failure_details["timeout_seconds"],
        "latency_seconds": failure_details["latency_seconds"],
    }


def detect_refusal(answer: str) -> bool:
    normalized = answer.strip()
    if not normalized:
        return True
    if normalized in FINANCE_REFUSAL_HINTS:
        return True
    if normalized.startswith(NO_RELEVANT_CONTEXT_ANSWER):
        return True
    if normalized.startswith(OUT_OF_SCOPE_ANSWER):
        return True
    if normalized.startswith(MISSING_COMPANY_ANSWER):
        return True
    if normalized.startswith(INSUFFICIENT_CONTEXT_ANSWER):
        return True
    return False


def normalize_reference_snippet(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def build_reference_block(citations: List[Dict[str, Any]]) -> str:
    if not citations:
        return "参考来源：无"
    lines = ["参考来源："]
    for idx, citation in enumerate(citations, start=1):
        citation_line = "[资料{}] {} | {} | {} | 第 {} 页".format(
            idx,
            citation["company_name"],
            citation["announcement_title"],
            citation["announcement_date"],
            citation["page_number"],
        )
        unit_id = str(citation.get("unit_id", "")).strip()
        if unit_id:
            citation_line = "{} | unit_id={}".format(citation_line, unit_id)
        lines.append(citation_line)

        snippet = normalize_reference_snippet(citation.get("expanded_preview", "") or citation.get("content_preview", ""))
        if snippet:
            lines.append("片段：{}".format(snippet))
        anchor_preview = normalize_reference_snippet(citation.get("anchor_content_preview", ""))
        if anchor_preview and anchor_preview != snippet:
            lines.append("命中片段：{}".format(anchor_preview))
        expanded_unit_ids = [str(item).strip() for item in citation.get("expanded_unit_ids") or [] if str(item).strip()]
        if expanded_unit_ids:
            lines.append("扩展单元：{}".format(",".join(expanded_unit_ids)))
    return "\n".join(lines)


def build_final_answer(raw_answer: str, citations: List[Dict[str, Any]]) -> str:
    if not raw_answer.strip():
        return build_reference_block(citations)
    return "{}\n\n{}".format(raw_answer.strip(), build_reference_block(citations))


def build_refusal_result(
    query: str,
    question_type: str,
    answer: str,
    refusal_reason: str,
    *,
    normalized_query: str = "",
    normalized_question_type: str = "",
    retry_hint: str = "",
    retrieval_strategy: str = "baseline",
) -> Dict[str, Any]:
    return {
        "success": True,
        "query": query,
        "normalized_query": normalized_query or query,
        "question_type": question_type,
        "normalized_question_type": normalized_question_type or question_type,
        "answer": answer,
        "raw_answer": answer,
        "anchor_units": [],
        "retrieved_units": [],
        "retrieved_citations": [],
        "expanded_context_units": [],
        "expanded_context": "",
        "citation_expansions": [],
        "context": "",
        "no_relevant_context": refusal_reason == "no_relevant_context",
        "skipped_llm": True,
        "latency": 0.0,
        "usage": None,
        "top_k": DEFAULT_TOP_K,
        "top1_distance": None,
        "distance_threshold": DEFAULT_DISTANCE_THRESHOLD,
        "refusal_reason": refusal_reason,
        "tool_status": refusal_reason,
        "retry_hint": retry_hint,
        "refusal_detected": True,
        "retrieval_mode": retrieval_strategy,
    }


def retrieve_finance_context(
    query: str,
    top_k: int = DEFAULT_TOP_K,
    retrieval_strategy: str = "baseline",
) -> Dict[str, Any]:
    cleaned_query = normalize_finance_kb_query(query)
    if not cleaned_query:
        raise ValueError("query 不能为空")

    scope = assess_query_scope(cleaned_query)
    if not scope["supported"]:
        refusal_result = build_refusal_result(
            query=cleaned_query,
            question_type=scope["question_type"],
            answer=scope["refusal_answer"],
            refusal_reason=scope["refusal_reason"],
            normalized_query=scope.get("normalized_query", cleaned_query),
            normalized_question_type=scope.get("normalized_question_type", scope["question_type"]),
            retry_hint=scope.get("retry_hint", ""),
            retrieval_strategy=retrieval_strategy,
        )
        return {
            "scope": scope,
            "top_k_effective": DEFAULT_TOP_K,
            "search_result": None,
            "refusal_result": refusal_result,
        }

    primary_company = scope["mentioned_companies"][0]
    year = extract_year(cleaned_query)
    if scope["question_type"] in {QUESTION_TYPE_SUMMARY, QUESTION_TYPE_FORECAST_REASON}:
        top_k_effective = 5
    elif scope["question_type"] in {QUESTION_TYPE_ANNUAL_HIGHLIGHT, QUESTION_TYPE_FORECAST_HIGHLIGHT}:
        top_k_effective = max(top_k, 6)
    else:
        top_k_effective = top_k
    runtime_units = load_runtime_units(company_name=primary_company, report_year=year or "")
    combined_runtime_units = dedupe_units(load_master_units() + runtime_units) if runtime_units else None
    all_units_for_expansion: Optional[List[Dict[str, Any]]] = combined_runtime_units

    if retrieval_strategy == "baseline":
        retrieval = metadata_first_retrieve(
            query=cleaned_query,
            question_type=scope["question_type"],
            company=primary_company,
            year=year,
            top_k=top_k_effective,
            all_units=combined_runtime_units,
            retrieval_mode="metadata_first+runtime_cache" if combined_runtime_units else "metadata_first",
        )

        if retrieval["retrieved_units"]:
            search_result = retrieval
            top1_distance = retrieval["top1_distance"]
            no_relevant_context = False
        else:
            from finance.hybrid_retrieval import retrieve_for_query

            search_result = retrieve_for_query(
                query=cleaned_query,
                company_name=primary_company,
                question_type=scope["question_type"],
                retrieval_strategy="hybrid_rerank",
                top_k=top_k_effective,
            )
            search_result = filter_search_result_to_scope(
                search_result,
                question_type=scope["question_type"],
                company=primary_company,
                year=year,
            )
            distances = (search_result.get("distances") or [[]])[0]
            top1_distance = distances[0] if distances else None
            search_result, no_relevant_context = apply_hybrid_rerank_relevance_gate(search_result)

        if scope["question_type"] == QUESTION_TYPE_ANNUAL_HIGHLIGHT:
            structured_units = build_annual_highlight_metric_units(primary_company, year)
            search_result = merge_structured_units(search_result, structured_units)
            if structured_units and search_result["retrieved_units"]:
                no_relevant_context = False
                if top1_distance is None:
                    top1_distance = 0.0

        search_result["top1_distance"] = top1_distance
        search_result["embedding_cold_start"] = bool(search_result.get("embedding_cold_start", False))
    else:
        from finance.hybrid_retrieval import retrieve_for_query

        search_result = retrieve_for_query(
            query=cleaned_query,
            company_name=primary_company,
            question_type=scope["question_type"],
            retrieval_strategy=retrieval_strategy,
            top_k=top_k_effective,
        )
        search_result = filter_search_result_to_scope(
            search_result,
            question_type=scope["question_type"],
            company=primary_company,
            year=year,
        )
        if retrieval_strategy == "hybrid_rerank":
            search_result, no_relevant_context = apply_hybrid_rerank_relevance_gate(search_result)
        else:
            no_relevant_context = not search_result["retrieved_units"]
        if scope["question_type"] == QUESTION_TYPE_ANNUAL_HIGHLIGHT:
            structured_units = build_annual_highlight_metric_units(primary_company, year)
            search_result = merge_structured_units(search_result, structured_units)
            if structured_units:
                no_relevant_context = False
            elif retrieval_strategy != "hybrid_rerank":
                no_relevant_context = not search_result["retrieved_units"]
        if no_relevant_context and combined_runtime_units:
            runtime_retrieval = metadata_first_retrieve(
                query=cleaned_query,
                question_type=scope["question_type"],
                company=primary_company,
                year=year,
                top_k=top_k_effective,
                all_units=combined_runtime_units,
                retrieval_mode="metadata_first+runtime_cache",
            )
            if runtime_retrieval["retrieved_units"]:
                search_result = runtime_retrieval
                no_relevant_context = False
        search_result["embedding_cold_start"] = bool(search_result.get("embedding_cold_start", False))

    if no_relevant_context:
        refusal_result = build_refusal_result(
            query=cleaned_query,
            question_type=scope["question_type"],
            answer=NO_RELEVANT_CONTEXT_ANSWER,
            refusal_reason="no_relevant_context",
            normalized_query=scope.get("normalized_query", cleaned_query),
            normalized_question_type=scope.get("normalized_question_type", scope["question_type"]),
            retry_hint="请保持单主题查询，并明确年份或季度后重试。",
            retrieval_strategy=retrieval_strategy,
        )
        return {
            "scope": scope,
            "top_k_effective": top_k_effective,
            "search_result": None,
            "refusal_result": refusal_result,
        }

    search_result = apply_context_expansion(search_result, all_units=all_units_for_expansion)
    return {
        "scope": scope,
        "top_k_effective": top_k_effective,
        "search_result": search_result,
        "refusal_result": None,
    }


def run_finance_rag(
    query: str,
    top_k: int = DEFAULT_TOP_K,
    retrieval_strategy: str = "baseline",
) -> Dict[str, Any]:
    cleaned_query = normalize_finance_kb_query(query)
    if not cleaned_query:
        raise ValueError("query 不能为空")

    tool_started_at = time.perf_counter()
    retrieval_started_at = time.perf_counter()
    retrieval_payload = retrieve_finance_context(
        query=cleaned_query,
        top_k=top_k,
        retrieval_strategy=retrieval_strategy,
    )
    retrieval_latency = time.perf_counter() - retrieval_started_at
    if retrieval_payload["refusal_result"] is not None:
        refusal_result = dict(retrieval_payload["refusal_result"])
        planner_observation = build_refusal_planner_observation(refusal_result)
        refusal_result["planner_observation"] = planner_observation
        refusal_result["evidence_payload"] = build_finance_evidence_payload(
            planner_observation,
            str(refusal_result.get("answer", "")).strip(),
            {
                "retrieved_citations": [],
                "citation_expansions": [],
                "expanded_context_units": [],
                "tool_status": refusal_result.get("tool_status", refusal_result.get("refusal_reason", "unknown")),
                "normalized_query": refusal_result.get("normalized_query", cleaned_query),
                "normalized_question_type": refusal_result.get("normalized_question_type", refusal_result["question_type"]),
                "retry_hint": refusal_result.get("retry_hint", ""),
            },
            refusal_result["question_type"],
        )
        refusal_result["latency_breakdown"] = {
            "tool_total_latency": round(time.perf_counter() - tool_started_at, 3),
            "tool_retrieval_latency": round(retrieval_latency, 3),
            "tool_model_latency": 0.0,
            "tool_prompt_build_latency": 0.0,
            "embedding_cold_start": False,
        }
        return refusal_result

    scope = retrieval_payload["scope"]
    top_k_effective = retrieval_payload["top_k_effective"]
    search_result = retrieval_payload["search_result"]

    prompt_started_at = time.perf_counter()
    prompt = build_finance_prompt(
        query=cleaned_query,
        question_type=scope["question_type"],
        citations=search_result["retrieved_citations"],
        units=search_result["retrieved_units"],
    )
    prompt_build_latency = time.perf_counter() - prompt_started_at
    llm_result = call_finance_llm(prompt)
    if not llm_result["success"]:
        latency_breakdown = {
            "tool_total_latency": round(time.perf_counter() - tool_started_at, 3),
            "tool_retrieval_latency": round(retrieval_latency, 3),
            "tool_model_latency": float(llm_result["latency"]),
            "tool_prompt_build_latency": round(prompt_build_latency, 3),
            "embedding_cold_start": bool(search_result.get("embedding_cold_start", False)),
        }
        return build_temporary_failure_result(
            query=cleaned_query,
            question_type=scope["question_type"],
            normalized_query=scope.get("normalized_query", cleaned_query),
            normalized_question_type=scope.get("normalized_question_type", scope["question_type"]),
            error_kind=str(llm_result.get("error_kind", "") or "unknown_error"),
            error_text=str(llm_result.get("error_text", "") or ""),
            retry_count=int(llm_result.get("retry_count", 0) or 0),
            latency_breakdown=latency_breakdown,
        )
    final_answer = build_final_answer(llm_result["answer"], search_result["retrieved_citations"])
    planner_observation = build_planner_observation(llm_result["answer"], scope["question_type"])
    evidence_payload = build_finance_evidence_payload(
        planner_observation,
        llm_result["answer"],
        search_result,
        scope["question_type"],
    )
    latency_breakdown = {
        "tool_total_latency": round(time.perf_counter() - tool_started_at, 3),
        "tool_retrieval_latency": round(retrieval_latency, 3),
        "tool_model_latency": float(llm_result["latency"]),
        "tool_prompt_build_latency": round(prompt_build_latency, 3),
        "embedding_cold_start": bool(search_result.get("embedding_cold_start", False)),
    }

    return {
        "success": llm_result["success"],
        "query": cleaned_query,
        "normalized_query": scope.get("normalized_query", cleaned_query),
        "question_type": scope["question_type"],
        "normalized_question_type": scope.get("normalized_question_type", scope["question_type"]),
        "answer": final_answer,
        "raw_answer": llm_result["answer"],
        "planner_observation": planner_observation,
        "evidence_payload": evidence_payload,
        "latency_breakdown": latency_breakdown,
        "anchor_units": search_result.get("anchor_units", []),
        "retrieved_units": search_result["retrieved_units"],
        "retrieved_citations": search_result["retrieved_citations"],
        "expanded_context_units": search_result.get("expanded_context_units", []),
        "expanded_context": search_result.get("expanded_context", ""),
        "citation_expansions": search_result.get("citation_expansions", []),
        "context": search_result["context"],
        "no_relevant_context": False,
        "skipped_llm": False,
        "latency": llm_result["latency"],
        "usage": llm_result["usage"],
        "top_k": top_k_effective,
        "top1_distance": search_result.get("top1_distance"),
        "distance_threshold": DEFAULT_DISTANCE_THRESHOLD,
        "refusal_reason": None,
        "tool_status": "ok",
        "retry_hint": "",
        "refusal_detected": detect_refusal(llm_result["answer"]),
        "prompt": prompt,
        "error_kind": str(llm_result.get("error_kind", "") or ""),
        "error_text": str(llm_result.get("error_text", "") or ""),
        "retry_count": int(llm_result.get("retry_count", 0) or 0),
        "provider": str(llm_result.get("provider", "") or ""),
        "stage": str(llm_result.get("stage", "") or ""),
        "model": str(llm_result.get("model", "") or ""),
        "timeout_seconds": float(llm_result.get("timeout_seconds", 0.0) or 0.0),
        "latency_seconds": float(llm_result.get("latency_seconds", llm_result.get("latency", 0.0)) or 0.0),
        "indices": search_result.get("indices", [[]]),
        "distances": search_result.get("distances", [[]]),
        "retrieval_mode": search_result.get("retrieval_mode", "vector_search"),
        "retrieval_diagnostics": search_result.get("diagnostics"),
    }


def citation_complete(citation: Dict[str, Any]) -> bool:
    required_fields = [
        "unit_id",
        "stock_code",
        "company_name",
        "announcement_title",
        "announcement_date",
        "announcement_type",
        "page_number",
        "unit_type",
        "content_preview",
    ]
    return all(citation.get(field) not in (None, "") for field in required_fields)


def evaluate_smoke_case(case: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, Any]:
    citations = result["retrieved_citations"]
    top_titles = [item["announcement_title"] for item in citations]
    top_companies = [item["company_name"] for item in citations]

    citation_ok = bool(citations) and all(citation_complete(item) for item in citations) if case["should_answer"] else True
    expected_doc_hit = (
        any(case["expected_announcement_keyword"] in title for title in top_titles)
        if case["expected_announcement_keyword"]
        else result["refusal_detected"]
    )
    expected_company_hit = (
        any(company == case["expected_company"] for company in top_companies)
        if case["expected_company"]
        else result["refusal_detected"]
    )

    if case["should_answer"]:
        passed = (
            result["success"]
            and not result["refusal_detected"]
            and not result["no_relevant_context"]
            and citation_ok
            and expected_doc_hit
            and expected_company_hit
        )
    else:
        passed = result["refusal_detected"]

    return {
        "case_id": case["id"],
        "query": case["query"],
        "question_type": result["question_type"],
        "should_answer": case["should_answer"],
        "passed": passed,
        "citation_complete": citation_ok,
        "expected_doc_hit": expected_doc_hit,
        "expected_company_hit": expected_company_hit,
        "refusal_detected": result["refusal_detected"],
        "no_relevant_context": result["no_relevant_context"],
        "top1_distance": result["top1_distance"],
        "top_titles": top_titles,
        "top_companies": top_companies,
        "answer": result["answer"],
        "retrieved_citations": citations,
    }


def build_markdown_summary(summary: Dict[str, Any]) -> str:
    lines = [
        "# Stage 5 金融问答 Smoke Test",
        "",
        "- run_id: `{}`".format(summary["run_id"]),
        "- total_cases: `{}`".format(summary["total_cases"]),
        "- passed_cases: `{}`".format(summary["passed_cases"]),
        "- pass_rate: `{:.2%}`".format(summary["pass_rate"]),
        "- answered_cases: `{}`".format(summary["answered_cases"]),
        "- refusal_cases: `{}`".format(summary["refusal_cases"]),
        "- citation_missing_cases: `{}`".format(summary["citation_missing_cases"]),
        "",
        "## Failed Cases",
        "",
    ]
    if not summary["failed_cases"]:
        lines.append("- None")
        return "\n".join(lines)

    for case in summary["failed_cases"]:
        lines.append("- `{}` | query=`{}` | top1_distance=`{}`".format(case["case_id"], case["query"], case["top1_distance"]))
    return "\n".join(lines)


def run_stage5_smoke_test() -> Dict[str, Any]:
    ensure_results_dir()
    run_id = "finance_rag_stage5_{}".format(datetime.now().strftime("%Y%m%d_%H%M%S"))
    item_results: List[Dict[str, Any]] = []

    started_at = time.perf_counter()
    for case in SMOKE_SET:
        result = run_finance_rag(case["query"], top_k=DEFAULT_TOP_K)
        evaluation = evaluate_smoke_case(case, result)
        item_results.append(
            {
                "case": case,
                "result": result,
                "evaluation": evaluation,
            }
        )

    elapsed_seconds = round(time.perf_counter() - started_at, 2)
    passed_cases = sum(1 for item in item_results if item["evaluation"]["passed"])
    answered_cases = sum(1 for item in item_results if not item["evaluation"]["refusal_detected"])
    refusal_cases = sum(1 for item in item_results if item["evaluation"]["refusal_detected"])
    citation_missing_cases = sum(1 for item in item_results if not item["evaluation"]["citation_complete"])
    failed_cases = [item["evaluation"] for item in item_results if not item["evaluation"]["passed"]]

    summary = {
        "run_id": run_id,
        "total_cases": len(item_results),
        "passed_cases": passed_cases,
        "pass_rate": passed_cases / len(item_results) if item_results else 0.0,
        "answered_cases": answered_cases,
        "refusal_cases": refusal_cases,
        "citation_missing_cases": citation_missing_cases,
        "elapsed_seconds": elapsed_seconds,
        "failed_cases": failed_cases,
        "built_at": datetime.now().isoformat(timespec="seconds"),
    }

    items_path = RESULTS_ROOT / "{}_item_results.json".format(run_id)
    summary_json_path = RESULTS_ROOT / "{}_summary.json".format(run_id)
    summary_md_path = RESULTS_ROOT / "{}_summary.md".format(run_id)

    items_path.write_text(json.dumps(item_results, ensure_ascii=False, indent=2), encoding="utf-8")
    summary_json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    summary_md_path.write_text(build_markdown_summary(summary), encoding="utf-8")

    return {
        "run_id": run_id,
        "item_results_path": str(items_path),
        "summary_json_path": str(summary_json_path),
        "summary_md_path": str(summary_md_path),
        "summary": summary,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="任务 8 / Stage 5：金融场景的 RAG 问答与摘要链路")
    parser.add_argument("--mode", choices=["smoke"], default="smoke")
    parser.add_argument("--query", type=str, default="")
    return parser.parse_args()


def configure_console_encoding() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main() -> None:
    configure_console_encoding()
    args = parse_args()
    ensure_results_dir()

    if args.query.strip():
        result = run_finance_rag(args.query.strip(), top_k=DEFAULT_TOP_K)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    outcome = run_stage5_smoke_test()
    print(json.dumps(outcome, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
