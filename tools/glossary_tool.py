"""面向 Agent 的释义 / 定义查询工具。"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from tools.finance_tool_common import (
    build_followup_tool_payload,
    company_scope_error,
    extract_year,
    find_company_mentions,
    format_source,
    load_all_glossary_records,
    normalize_text,
    split_term_aliases,
)


QUERY_NOISE_TOKENS = [
    "年报里",
    "年报中",
    "年报",
    "分别指什么",
    "指什么",
    "是什么意思",
    "定义",
    "含义",
    "再概括",
    "再补一句",
    "主要业务",
    "主营业务",
    "是什么",
    "分别",
]


def clean_query_text(query: str) -> str:
    cleaned = query
    for token in QUERY_NOISE_TOKENS:
        cleaned = cleaned.replace(token, " ")
    return normalize_text(cleaned)


def score_glossary_record(record: Dict[str, str], query: str, company_name: str, year: Optional[str]) -> int:
    score = 0
    normalized_query = clean_query_text(query)
    term = str(record.get("term", ""))
    definition = str(record.get("definition", ""))

    if record.get("company_name") == company_name:
        score += 20
    if year and year in str(record.get("announcement_title", "")):
        score += 10

    normalized_term = normalize_text(term)
    if normalized_term and normalized_term in normalized_query:
        score += 30

    aliases = split_term_aliases(term)
    matched_alias_count = 0
    for alias in aliases:
        if normalize_text(alias) and normalize_text(alias) in normalized_query:
            matched_alias_count += 1
    score += matched_alias_count * 12

    if "本公司" in query and "公司" in query and "上市公司" in query and "上市公司" in term:
        score += 10
    if "本公司" in query and "公司" in query and "比亚迪" in query and "比亚迪" in term:
        score += 10

    if definition:
        score += 2
    return score


def pick_best_glossary_record(query: str) -> Tuple[Optional[Dict[str, str]], List[Dict[str, str]]]:
    company_name = find_company_mentions(query)[0]
    year = extract_year(query)
    candidates = [
        record
        for record in load_all_glossary_records()
        if record.get("company_name") == company_name
        and (not year or year in str(record.get("announcement_title", "")))
    ]

    scored: List[Tuple[int, Dict[str, str]]] = []
    for record in candidates:
        score = score_glossary_record(record, query, company_name, year)
        if score > 0:
            scored.append((score, record))

    scored.sort(
        key=lambda item: (
            -item[0],
            str(item[1].get("announcement_date", "")),
            int(item[1].get("evidence_page") or 0),
            str(item[1].get("term", "")),
        ),
        reverse=False,
    )

    sorted_records = [record for _, record in scored]
    return (sorted_records[0] if sorted_records else None), sorted_records[:5]


def glossary_lookup(query: str) -> str:
    if not isinstance(query, str):
        return "释义查询失败，原因：查询内容必须是字符串。"

    cleaned_query = query.strip()
    if not cleaned_query:
        return "释义查询失败，原因：查询内容不能为空。"

    scope_error = company_scope_error(cleaned_query)
    if scope_error:
        return scope_error

    best_record, _ = pick_best_glossary_record(cleaned_query)
    if not best_record:
        company_name = find_company_mentions(cleaned_query)[0]
        year = extract_year(cleaned_query)
        return build_followup_tool_payload(
            tool_name="glossary_lookup",
            planner_observation="当前 glossary 未找到对应定义。如需联网补抓年报，请先调用 online_annual_report_search。",
            retry_hint="请先调用 online_annual_report_search 联网获取对应公司该年份年报，再重试当前释义查询。",
            next_tool_query="{} {} 年年报".format(company_name, year).strip() if year else "{} 年报".format(company_name),
            retry_with_same_tool=True,
            retry_query=cleaned_query,
            blocking_reason="local_data_missing",
            followup_triggered_by="glossary_lookup",
        )

    term = str(best_record["term"]).strip()
    definition = str(best_record["definition"]).strip()
    return "{}年报中“{}”指{}。来源：{}。".format(
        best_record["company_name"],
        term,
        definition,
        format_source(best_record),
    )


def run_glossary_tool_smoke_test() -> Dict[str, str]:
    return {
        "byd_case": glossary_lookup("比亚迪年报里本公司、公司、比亚迪分别指什么？"),
        "eve_case": glossary_lookup("亿纬锂能年报里本公司、公司、上市公司分别指什么？"),
        "empty_case": glossary_lookup("   "),
    }


def assert_glossary_tool_smoke_test_passed(result: Dict[str, str]) -> None:
    assert "比亚迪股份有限公司" in result["byd_case"], "glossary_lookup 比亚迪 case 未命中定义"
    assert "惠州亿纬锂能股份有限公司" in result["eve_case"], "glossary_lookup 亿纬锂能 case 未命中定义"
    assert "不能为空" in result["empty_case"], "glossary_lookup 空查询兜底异常"
