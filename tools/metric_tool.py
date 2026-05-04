"""面向 Agent 的结构化指标查询工具。"""

from __future__ import annotations

from typing import Dict, List, Optional

from tools.finance_tool_common import (
    build_followup_tool_payload,
    company_scope_error,
    extract_year,
    find_company_mentions,
    format_source,
    load_all_metric_records,
    normalize_numeric_string,
)


SUPPORTED_METRICS: Dict[str, List[str]] = {
    "营业收入": ["营业收入"],
    "归母净利润": ["归母净利润", "归属于上市公司股东的净利润", "净利润"],
    "经营活动现金流": ["经营活动现金流", "经营活动产生的现金流量净额", "现金流量净额"],
    "资产负债率": ["资产负债率"],
}
UNSTABLE_METRICS = {"扣非净利润": ["扣非净利润", "扣除非经常性损益", "扣非"]}


def detect_metric_name(query: str) -> Optional[str]:
    for metric_name, aliases in UNSTABLE_METRICS.items():
        if any(alias in query for alias in aliases):
            return metric_name

    for metric_name, aliases in SUPPORTED_METRICS.items():
        if any(alias in query for alias in aliases):
            return metric_name

    return None


def metric_lookup(query: str) -> str:
    if not isinstance(query, str):
        return "指标查询失败，原因：查询内容必须是字符串。"

    cleaned_query = query.strip()
    if not cleaned_query:
        return "指标查询失败，原因：查询内容不能为空。"

    scope_error = company_scope_error(cleaned_query)
    if scope_error:
        return scope_error

    metric_name = detect_metric_name(cleaned_query)
    if metric_name is None:
        return "当前结构化指标查询仅稳定支持营业收入、归母净利润、经营活动现金流、资产负债率。"

    if metric_name in UNSTABLE_METRICS:
        return "扣非净利润当前不作为稳定的结构化指标能力暴露。请改用 finance_kb_search 进一步确认公告原文。"

    company_name = find_company_mentions(cleaned_query)[0]
    year = extract_year(cleaned_query)
    candidates = [
        record
        for record in load_all_metric_records()
        if record["company_name"] == company_name and record["metric_name"] == metric_name
    ]

    if year:
        candidates = [record for record in candidates if str(record["period"]) == year]

    if not candidates:
        retry_hint = "请先调用 online_annual_report_search 联网获取对应公司该年份年报，再重试当前指标查询。"
        online_query = "{} {} 年年报".format(company_name, year).strip() if year else "{} 年报".format(company_name)
        if year:
            return build_followup_tool_payload(
                tool_name="metric_lookup",
                planner_observation="{} {} 年未找到 {} 的结构化记录。如需联网补抓年报，请先调用 online_annual_report_search。".format(
                    company_name,
                    year,
                    metric_name,
                ),
                retry_hint=retry_hint,
                next_tool_query=online_query,
                retry_with_same_tool=True,
                retry_query=cleaned_query,
                blocking_reason="local_data_missing",
                followup_triggered_by="metric_lookup",
            )
        return build_followup_tool_payload(
            tool_name="metric_lookup",
            planner_observation="未找到 {} 的 {} 结构化记录。如需联网补抓年报，请先调用 online_annual_report_search。".format(
                company_name,
                metric_name,
            ),
            retry_hint=retry_hint,
            next_tool_query=online_query,
            retry_with_same_tool=True,
            retry_query=cleaned_query,
            blocking_reason="local_data_missing",
            followup_triggered_by="metric_lookup",
        )

    candidates.sort(key=lambda record: (record["announcement_date"], record["announcement_id"]), reverse=True)
    record = candidates[0]
    numeric_value = normalize_numeric_string(str(record["metric_value"]))
    metric_unit = record.get("metric_unit") or ""

    if metric_unit:
        value_text = "{} {}".format(numeric_value, metric_unit)
        original_value_text = "{} {}".format(record["metric_value"], metric_unit)
    else:
        value_text = numeric_value
        original_value_text = str(record["metric_value"])

    if year:
        prefix = "{} {} 年{}为{}".format(company_name, year, metric_name, value_text)
    else:
        prefix = "{}最新一期{}为{}".format(company_name, metric_name, value_text)

    return "{}。公告原文数值：{}。来源：{}。".format(
        prefix,
        original_value_text,
        format_source(record),
    )


def run_metric_tool_smoke_test() -> Dict[str, str]:
    return {
        "supported_case": metric_lookup("比亚迪 2025 年营业收入是多少？"),
        "unstable_case": metric_lookup("比亚迪 2025 年扣非净利润是多少？"),
        "out_of_scope_case": metric_lookup("特斯拉 2025 年营业收入是多少？"),
    }


def assert_metric_tool_smoke_test_passed(result: Dict[str, str]) -> None:
    assert "比亚迪 2025 年营业收入为" in result["supported_case"], "supported_case 未返回结构化答案"
    assert "扣非净利润当前不作为稳定的结构化指标能力暴露" in result["unstable_case"], "unstable_case 边界异常"
    assert "仅支持股票池内公司" in result["out_of_scope_case"], "out_of_scope_case 边界异常"
