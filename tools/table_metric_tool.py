"""面向 Agent 的 deep-table / normalized 指标查询工具。"""

from __future__ import annotations

from typing import Dict, List, Optional

from tools.finance_tool_common import (
    build_followup_tool_payload,
    company_scope_error,
    extract_year,
    find_company_mentions,
    format_source,
    load_all_normalized_metric_records,
    normalize_numeric_string,
)


SUPPORTED_TABLE_METRICS: Dict[str, List[str]] = {
    "扣非净利润": ["扣非净利润", "扣除非经常性损益", "扣非"],
    "营业收入": ["营业收入"],
    "归母净利润": ["归母净利润", "归属于上市公司股东的净利润", "净利润"],
    "经营活动现金流": ["经营活动现金流", "经营活动产生的现金流量净额"],
    "资产负债率": ["资产负债率"],
}


def detect_table_metric_name(query: str) -> Optional[str]:
    for metric_name, aliases in SUPPORTED_TABLE_METRICS.items():
        if any(alias in query for alias in aliases):
            return metric_name
    return None


def table_metric_lookup(query: str) -> str:
    if not isinstance(query, str):
        return "增强指标查询失败，原因：查询内容必须是字符串。"

    cleaned_query = query.strip()
    if not cleaned_query:
        return "增强指标查询失败，原因：查询内容不能为空。"

    scope_error = company_scope_error(cleaned_query)
    if scope_error:
        return scope_error

    metric_name = detect_table_metric_name(cleaned_query)
    if metric_name is None:
        return "当前增强指标查询主要支持扣非净利润及 deep-table 指标定位。"

    company_name = find_company_mentions(cleaned_query)[0]
    year = extract_year(cleaned_query)
    candidates = [
        record
        for record in load_all_normalized_metric_records()
        if record["company_name"] == company_name and record["standard_metric_name"] == metric_name
    ]
    if year:
        candidates = [record for record in candidates if str(record["period_year"]) == year]

    if not candidates:
        retry_hint = "请先调用 online_annual_report_search 联网获取对应公司该年份年报，再重试当前增强指标查询。"
        online_query = "{} {} 年年报".format(company_name, year).strip() if year else "{} 年报".format(company_name)
        if year:
            return build_followup_tool_payload(
                tool_name="table_metric_lookup",
                planner_observation="{} {} 年未找到 {} 的增强指标记录。如需联网补抓年报，请先调用 online_annual_report_search。".format(
                    company_name,
                    year,
                    metric_name,
                ),
                retry_hint=retry_hint,
                next_tool_query=online_query,
                retry_with_same_tool=True,
                retry_query=cleaned_query,
                blocking_reason="local_data_missing",
                followup_triggered_by="table_metric_lookup",
            )
        return build_followup_tool_payload(
            tool_name="table_metric_lookup",
            planner_observation="未找到 {} 的 {} 增强指标记录。如需联网补抓年报，请先调用 online_annual_report_search。".format(
                company_name,
                metric_name,
            ),
            retry_hint=retry_hint,
            next_tool_query=online_query,
            retry_with_same_tool=True,
            retry_query=cleaned_query,
            blocking_reason="local_data_missing",
            followup_triggered_by="table_metric_lookup",
        )

    candidates.sort(
        key=lambda record: (
            str(record["announcement_date"]),
            str(record["announcement_id"]),
            int(record.get("evidence_page") or 0),
        ),
        reverse=True,
    )
    record = candidates[0]

    numeric_value = normalize_numeric_string(str(record["metric_value_numeric_text"]))
    unit_normalized = record.get("unit_normalized") or ""
    if unit_normalized and unit_normalized != "null":
        value_text = "{} {}".format(numeric_value, unit_normalized)
        raw_value_text = "{} {}".format(record["metric_value_raw"], unit_normalized)
    else:
        value_text = numeric_value
        raw_value_text = str(record["metric_value_raw"])

    if year:
        prefix = "{} {} 年{}为{}".format(company_name, year, metric_name, value_text)
    else:
        prefix = "{}最新一期{}为{}".format(company_name, metric_name, value_text)

    return "{}。公告原文数值：{}。来源：{}。".format(
        prefix,
        raw_value_text,
        format_source(record),
    )


def run_table_metric_tool_smoke_test() -> Dict[str, str]:
    return {
        "byd_deducted_profit_case": table_metric_lookup("比亚迪 2025 年扣非净利润是多少？"),
        "eve_deducted_profit_case": table_metric_lookup("亿纬锂能 2025 年扣非净利润是多少？"),
        "tongwei_missing_case": table_metric_lookup("通威股份 2025 年营业收入是多少？"),
    }


def assert_table_metric_tool_smoke_test_passed(result: Dict[str, str]) -> None:
    assert "比亚迪 2025 年扣非净利润为" in result["byd_deducted_profit_case"], "table_metric_lookup 比亚迪扣非净利润未命中"
    assert "亿纬锂能 2025 年扣非净利润为" in result["eve_deducted_profit_case"], "table_metric_lookup 亿纬锂能扣非净利润未命中"
    assert "未找到" in result["tongwei_missing_case"], "table_metric_lookup 未命中兜底异常"
