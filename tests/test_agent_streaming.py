from __future__ import annotations

import json
import threading
import time
import unittest
from unittest.mock import patch

from agent import (
    AGENT_FINAL_SYNTHESIS_STAGE,
    AGENT_PLANNER_STAGE,
    Agent,
    KIMI_PROVIDER_NAME,
    build_runtime_system_prompt,
    resolve_finance_kb_action_plan,
    scripted_llm_caller_factory,
    should_use_single_tool_fast_path,
)
from tools.dispatcher import build_openai_tool_definitions

BYD_COMPANY = "\u6bd4\u4e9a\u8fea"
BYD_ANNUAL_HIGHLIGHT_QUERY = "\u6bd4\u4e9a\u8fea 2025 \u5e74\u5e74\u62a5\u91cd\u70b9"
BYD_ANNUAL_HIGHLIGHT_USER_QUERY = "\u6bd4\u4e9a\u8fea 2025 \u5e74\u5e74\u62a5\u91cd\u70b9\u662f\u4ec0\u4e48\uff1f"
BYD_ANNUAL_TREND_USER_QUERY = "\u6bd4\u4e9a\u8fea 2025 \u5e74\u5e74\u62a5\u8d8b\u52bf\u600e\u4e48\u770b\uff1f"
BYD_MARKET_STATE_USER_QUERY = (
    "\u5e2e\u6211\u770b\u4e0b\u6bd4\u4e9a\u8fea\u5f53\u524d\u5e02\u573a\u72b6\u51b5\uff0c"
    "\u4ece\u57fa\u672c\u9762\u3001\u516c\u544a\u548c\u6280\u672f\u9762\u7efc\u5408\u7814\u5224\u3002"
)
BYD_MCP_USER_QUERY = "\u57fa\u4e8e A \u80a1 MCP / Baostock \u4e13\u4e1a\u5206\u6790\u4e00\u4e0b\u6bd4\u4e9a\u8fea\u5f53\u524d\u60c5\u51b5\u3002"
BYD_PROFESSIONAL_RESEARCH_USER_QUERY = (
    "\u8bf7\u7ed9\u6211\u505a\u4e00\u4efd\u6bd4\u4e9a\u8fea\u4e13\u4e1a\u7814\u62a5\u5206\u6790\uff0c"
    "\u91cd\u70b9\u505a\u540c\u4e1a\u6bd4\u8f83\u3001\u9884\u671f\u5dee\u548c\u6838\u5fc3\u9a71\u52a8\u62c6\u89e3\u3002"
)
BYD_PROFESSIONAL_MCP_USER_QUERY = (
    "\u57fa\u4e8e Baostock / MCP \u7ed9\u6211\u505a\u4e00\u4efd\u6bd4\u4e9a\u8fea\u4e13\u4e1a\u7814\u62a5\u5206\u6790\uff0c"
    "\u8981\u6709\u540c\u4e1a\u6bd4\u8f83\u548c\u9884\u671f\u5dee\u3002"
)
BYD_2022_ANNUAL_TREND_USER_QUERY = "\u6bd4\u4e9a\u8fea 2022 \u5e74\u5e74\u62a5\u8d8b\u52bf\u600e\u4e48\u770b\uff1f"
BYD_FORECAST_TOPIC_QUERY = "\u6bd4\u4e9a\u8fea 2025 \u5e74\u7b2c\u4e00\u5b63\u5ea6\u4e1a\u7ee9\u9884\u544a \u91cd\u70b9"
BYD_FORECAST_USER_QUERY = "\u6bd4\u4e9a\u8fea 2025 \u5e74\u7b2c\u4e00\u5b63\u5ea6\u4e1a\u7ee9\u9884\u544a\u91cd\u70b9\u662f\u4ec0\u4e48\uff1f"
BYD_MULTI_THEME_USER_QUERY = (
    "\u5e2e\u6211\u628a\u6bd4\u4e9a\u8fea\u5f53\u524d\u77e5\u8bc6\u5e93\u91cc\u7684"
    "\u4e1a\u7ee9\u9884\u544a\u548c\u5e74\u62a5\u91cd\u70b9\u5206\u5f00\u6574\u7406\uff0c\u5e76\u5206\u522b\u6982\u62ec\u91cd\u70b9\u3002"
)
EVE_COMPANY = "\u4ebf\u7eac\u9502\u80fd"
EVE_TABLE_METRIC_QUERY = "\u4ebf\u7eac\u9502\u80fd 2025 \u5e74 \u6263\u975e\u51c0\u5229\u6da6"
EVE_ANNUAL_HIGHLIGHT_QUERY = "\u4ebf\u7eac\u9502\u80fd 2025 \u5e74\u5e74\u62a5\u91cd\u70b9"
EVE_METRIC_AND_ANNUAL_USER_QUERY = (
    "\u4ebf\u7eac\u9502\u80fd 2025 \u5e74\u6263\u975e\u51c0\u5229\u6da6\u662f\u591a\u5c11\uff1f"
    "\u5e76\u6982\u62ec\u5e74\u62a5\u4e2d\u7684\u7ecf\u8425\u91cd\u70b9\u3002"
)


def build_finance_tool_payload(
    *,
    question_type: str,
    answer_text: str,
    planner_observation: str | None = None,
) -> str:
    return json.dumps(
        {
            "tool_name": "finance_kb_search",
            "success": True,
            "tool_status": "ok",
            "planner_observation": planner_observation or answer_text,
            "evidence_payload": {
                "tool_name": "finance_kb_search",
                "answer_text": answer_text,
                "citations": [],
            },
            "latency_breakdown": {
                "tool_total_latency": 1.0,
                "tool_retrieval_latency": 0.2,
                "tool_model_latency": 0.8,
                "embedding_cold_start": False,
            },
            "question_type": question_type,
            "normalized_query": "",
            "normalized_question_type": question_type,
            "retry_hint": "",
        },
        ensure_ascii=False,
    )


def build_finance_retryable_tool_payload(
    *,
    question_type: str,
    tool_status: str = "no_relevant_context",
    answer_text: str = "当前资料范围内未找到足够相关的公告内容，无法回答该问题。",
    retry_hint: str = "请保持单主题查询，并明确年份或季度后重试。",
) -> str:
    return json.dumps(
        {
            "tool_name": "finance_kb_search",
            "success": False,
            "tool_status": tool_status,
            "planner_observation": answer_text,
            "evidence_payload": {
                "tool_name": "finance_kb_search",
                "answer_text": answer_text,
                "citations": [],
            },
            "latency_breakdown": {
                "tool_total_latency": 1.0,
                "tool_retrieval_latency": 0.2,
                "tool_model_latency": 0.8,
                "embedding_cold_start": False,
            },
            "question_type": question_type,
            "normalized_query": "",
            "normalized_question_type": question_type,
            "retry_hint": retry_hint,
        },
        ensure_ascii=False,
    )


def build_finance_tool_call(query: str, *, call_id: str) -> dict[str, object]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "finance_kb_search",
            "arguments": json.dumps({"query": query}, ensure_ascii=False),
        },
    }


def build_online_annual_report_tool_call(query: str, *, call_id: str) -> dict[str, object]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "online_annual_report_search",
            "arguments": json.dumps({"query": query}, ensure_ascii=False),
        },
    }


def build_online_event_notice_tool_call(query: str, *, call_id: str) -> dict[str, object]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "online_event_notice_search",
            "arguments": json.dumps({"query": query}, ensure_ascii=False),
        },
    }


def build_online_periodic_report_tool_call(query: str, *, call_id: str) -> dict[str, object]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "online_periodic_report_search",
            "arguments": json.dumps({"query": query}, ensure_ascii=False),
        },
    }


def build_online_forecast_notice_tool_call(query: str, *, call_id: str) -> dict[str, object]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "online_forecast_notice_search",
            "arguments": json.dumps({"query": query}, ensure_ascii=False),
        },
    }


def build_online_annual_report_tool_payload(
    *,
    company_name: str = BYD_COMPANY,
    report_year: str = "2025",
    cache_hit: bool = False,
) -> str:
    planner_observation = (
        f"已从官方入口获取并缓存{company_name} {report_year} 年年报，后续请继续调用本地工具查询。"
    )
    return json.dumps(
        {
            "tool_name": "online_annual_report_search",
            "success": True,
            "tool_status": "ok",
            "planner_observation": planner_observation,
            "evidence_payload": {
                "tool_name": "online_annual_report_search",
                "answer_text": planner_observation,
                "key_facts": [planner_observation],
                "citations": [],
            },
            "company_name": company_name,
            "report_year": report_year,
            "cache_hit": cache_hit,
            "selected_pages": [10, 11],
            "retry_hint": "",
        },
        ensure_ascii=False,
    )


def build_online_annual_report_failure_payload(
    *,
    company_name: str = BYD_COMPANY,
    report_year: str = "2025",
    tool_status: str = "annual_report_not_found",
) -> str:
    return json.dumps(
        {
            "tool_name": "online_annual_report_search",
            "success": False,
            "tool_status": tool_status,
            "planner_observation": "{} {} 年年报未从官方入口找到。".format(company_name, report_year),
            "evidence_payload": {
                "tool_name": "online_annual_report_search",
                "answer_text": "{} {} 年年报未从官方入口找到。".format(company_name, report_year),
                "key_facts": [],
                "citations": [],
            },
            "company_name": company_name,
            "report_year": report_year,
            "cache_hit": False,
            "selected_pages": [],
            "retry_hint": "请确认公司名和年份是否正确。",
        },
        ensure_ascii=False,
    )


def build_online_event_notice_tool_payload(
    *,
    company_name: str = "宁德时代",
) -> str:
    planner_observation = "已从官方入口获取并缓存{}的关联交易公告，后续请继续调用本地工具查询。".format(company_name)
    return json.dumps(
        {
            "tool_name": "online_event_notice_search",
            "success": True,
            "tool_status": "ok",
            "planner_observation": planner_observation,
            "evidence_payload": {
                "tool_name": "online_event_notice_search",
                "answer_text": planner_observation,
                "key_facts": [planner_observation],
                "citations": [],
            },
            "company_name": company_name,
            "query_year": "",
            "cache_hit": False,
            "selected_document_title": "{}关于关联交易的公告".format(company_name),
            "online_fetch_reason": "event_notice",
            "retry_hint": "",
        },
        ensure_ascii=False,
    )


def build_online_periodic_report_tool_payload(
    *,
    company_name: str = "阳光电源",
    query_year: str = "2025",
    period_label: str = "半年报",
) -> str:
    planner_observation = "已从官方入口获取并缓存{} {} {}，后续请继续调用本地工具查询。".format(
        company_name,
        query_year,
        period_label,
    )
    return json.dumps(
        {
            "tool_name": "online_periodic_report_search",
            "success": True,
            "tool_status": "ok",
            "planner_observation": planner_observation,
            "evidence_payload": {
                "tool_name": "online_periodic_report_search",
                "answer_text": planner_observation,
                "key_facts": [planner_observation],
                "citations": [],
            },
            "company_name": company_name,
            "query_year": query_year,
            "cache_hit": False,
            "selected_document_title": "{}{}{}".format(company_name, query_year, period_label),
            "online_fetch_reason": "periodic_report",
            "retry_hint": "",
        },
        ensure_ascii=False,
    )


def build_online_forecast_notice_tool_payload(
    *,
    company_name: str = BYD_COMPANY,
    query_year: str = "2025",
) -> str:
    planner_observation = "已从官方入口获取并缓存{} {} 的业绩预告/快报公告，后续请继续调用本地工具查询。".format(
        company_name,
        query_year,
    )
    return json.dumps(
        {
            "tool_name": "online_forecast_notice_search",
            "success": True,
            "tool_status": "ok",
            "planner_observation": planner_observation,
            "evidence_payload": {
                "tool_name": "online_forecast_notice_search",
                "answer_text": planner_observation,
                "key_facts": [planner_observation],
                "citations": [],
            },
            "company_name": company_name,
            "query_year": query_year,
            "cache_hit": False,
            "selected_document_title": "{}{}年第一季度业绩预告".format(company_name, query_year),
            "online_fetch_reason": "forecast_notice",
            "retry_hint": "",
        },
        ensure_ascii=False,
    )


def build_followup_tool_payload(
    *,
    tool_name: str,
    planner_observation: str,
    retry_hint: str = "请先调用 online_annual_report_search 联网获取对应公司该年份年报，再重试当前查询。",
    next_tool_hint: str = "online_annual_report_search",
    next_tool_query: str = "比亚迪 2025 年年报",
    retry_query: str = "比亚迪 2025 年营业收入是多少？",
    retry_with_same_tool: bool = True,
    blocking_reason: str = "local_data_missing",
) -> str:
    return json.dumps(
        {
            "tool_name": tool_name,
            "success": False,
            "tool_status": "local_data_missing",
            "planner_observation": planner_observation,
            "evidence_payload": {
                "tool_name": tool_name,
                "answer_text": planner_observation,
                "key_facts": [planner_observation],
                "citations": [],
                "tool_status": "local_data_missing",
                "retry_hint": retry_hint,
                "next_tool_hint": next_tool_hint,
                "next_tool_query": next_tool_query,
                "retry_query": retry_query,
                "retry_with_same_tool": retry_with_same_tool,
                "blocking_reason": blocking_reason,
                "followup_triggered_by": tool_name,
                "requires_followup": True,
            },
            "retry_hint": retry_hint,
            "next_tool_hint": next_tool_hint,
            "next_tool_query": next_tool_query,
            "retry_query": retry_query,
            "retry_with_same_tool": retry_with_same_tool,
            "blocking_reason": blocking_reason,
            "followup_triggered_by": tool_name,
            "requires_followup": True,
        },
        ensure_ascii=False,
    )


def build_trace_tool_item(
    tool_name: str,
    payload_text: str,
    *,
    tool_intent_index: int | None = None,
) -> dict[str, object]:
    item: dict[str, object] = {
        "type": "tool_call",
        "tool_name": tool_name,
        "evidence": {
            "structured_payload": json.loads(payload_text),
        },
    }
    if tool_intent_index is not None:
        item["tool_intent_index"] = tool_intent_index
    return item


def build_metric_trend_tool_call(query: str, *, call_id: str) -> dict[str, object]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "metric_trend_lookup",
            "arguments": json.dumps({"query": query}, ensure_ascii=False),
        },
    }


def build_market_state_tool_call(query: str, *, call_id: str) -> dict[str, object]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "market_state_research",
            "arguments": json.dumps({"query": query}, ensure_ascii=False),
        },
    }


def build_a_share_mcp_tool_call(query: str, *, call_id: str) -> dict[str, object]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "a_share_mcp_research",
            "arguments": json.dumps({"query": query}, ensure_ascii=False),
        },
    }


def build_professional_research_tool_call(query: str, *, call_id: str) -> dict[str, object]:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "professional_research",
            "arguments": json.dumps({"query": query}, ensure_ascii=False),
        },
    }


def build_metric_trend_tool_payload(
    *,
    eligible: bool,
    company_name: str = BYD_COMPANY,
    reason: str | None = None,
    start_year: int = 2023,
    end_year: int = 2025,
    available_start_year: int | None = None,
    available_end_year: int | None = None,
) -> str:
    planner_observation = (
        f"{company_name} trend payload is ready."
        if eligible
        else (
            f"{company_name} 当前趋势数据可展示范围为 {available_start_year or start_year}-{available_end_year or end_year} 年，暂未覆盖 2022 年。"
            if reason == "requested_year_unavailable"
            else f"{company_name} does not have enough consecutive yearly metrics."
        )
    )
    eligibility = {
        "eligible": eligible,
        "reason": reason or ("ok" if eligible else "insufficient_consecutive_years"),
        "message": planner_observation,
        "available_start_year": available_start_year,
        "available_end_year": available_end_year,
    }
    chart_payload = None
    citations = []
    if eligible:
        years = list(range(start_year, end_year + 1))
        revenue_values = ["1000000", "1200000", "1500000", "1800000", "2100000", "2400000"]
        profit_values = ["200000", "260000", "320000", "380000", "440000", "500000"]
        source_refs = []
        revenue_points = []
        profit_points = []
        for index, year in enumerate(years):
            revenue_ref_id = f"revenue::{year}"
            profit_ref_id = f"profit::{year}"
            revenue_value = revenue_values[min(index, len(revenue_values) - 1)]
            profit_value = profit_values[min(index, len(profit_values) - 1)]
            source_refs.append(
                {
                    "source_ref_id": revenue_ref_id,
                    "company_name": company_name,
                    "metric_name": "Revenue",
                    "year": str(year),
                    "value_display": revenue_value,
                    "announcement_id": f"annual-{year}",
                    "announcement_title": f"{company_name} {year} Annual Report",
                    "announcement_date": f"{year + 1}-03-28",
                    "page_number": 11,
                    "source_text": f"{company_name} | {company_name} {year} Annual Report | {year + 1}-03-28 | Page 11",
                    "content_preview": f"Revenue {revenue_value}",
                    "evidence_unit_id": f"u-revenue-{year}",
                }
            )
            source_refs.append(
                {
                    "source_ref_id": profit_ref_id,
                    "company_name": company_name,
                    "metric_name": "Parent Net Profit",
                    "year": str(year),
                    "value_display": profit_value,
                    "announcement_id": f"profit-{year}",
                    "announcement_title": f"{company_name} {year} Annual Report",
                    "announcement_date": f"{year + 1}-03-28",
                    "page_number": 15,
                    "source_text": f"{company_name} | {company_name} {year} Annual Report | {year + 1}-03-28 | Page 15",
                    "content_preview": f"Parent Net Profit {profit_value}",
                    "evidence_unit_id": f"u-profit-{year}",
                }
            )
            revenue_points.append(
                {
                    "year": str(year),
                    "value": float(revenue_value),
                    "value_display": revenue_value,
                    "unit": "CNY",
                    "source_ref_id": revenue_ref_id,
                }
            )
            profit_points.append(
                {
                    "year": str(year),
                    "value": float(profit_value),
                    "value_display": profit_value,
                    "unit": "CNY",
                    "source_ref_id": profit_ref_id,
                }
            )
        revenue_source_refs = [item for item in source_refs if item["metric_name"] == "Revenue"]
        profit_source_refs = [item for item in source_refs if item["metric_name"] == "Parent Net Profit"]
        chart_payload = {
            "card_type": "financial_trend",
            "title": f"{company_name} Financial Trend",
            "subtitle": "Multi-year core metrics extracted from annual reports",
            "company_name": company_name,
            "query": BYD_ANNUAL_TREND_USER_QUERY,
            "start_year": start_year,
            "end_year": end_year,
            "default_metric": "Revenue",
            "metrics": [
                {
                    "metric_name": "Revenue",
                    "label": "Revenue",
                    "unit": "CNY",
                    "default_enabled": True,
                    "points": revenue_points,
                    "source_refs": revenue_source_refs,
                },
                {
                    "metric_name": "Parent Net Profit",
                    "label": "Parent Net Profit",
                    "unit": "CNY",
                    "default_enabled": True,
                    "points": profit_points,
                    "source_refs": profit_source_refs,
                },
            ],
            "source_refs": source_refs,
        }
        citations = [
            {
                "marker": "[Source1]",
                "company_name": company_name,
                "document_title": f"{company_name} {years[-1]} Annual Report",
                "announcement_date": f"{years[-1] + 1}-03-28",
                "page_text": "Page 11",
                "preview_text": f"Revenue {years[-1]}: {revenue_points[-1]['value_display']}",
                "unit_id": f"u-revenue-{years[-1]}",
            }
        ]

    return json.dumps(
        {
            "tool_name": "metric_trend_lookup",
            "success": eligible,
            "tool_status": reason or ("ok" if eligible else "insufficient_consecutive_years"),
            "planner_observation": planner_observation,
            "evidence_payload": {
                "tool_name": "metric_trend_lookup",
                "answer_text": planner_observation,
                "key_facts": [
                    "Revenue rose from 1000000 to 1500000.",
                    "Parent net profit rose from 200000 to 320000.",
                ]
                if eligible
                else [],
                "citations": citations,
                "tool_status": reason or ("ok" if eligible else "insufficient_consecutive_years"),
                "next_tool_hint": "online_annual_report_search" if reason == "requested_year_unavailable" else "",
                "next_tool_query": "{} 2022 年年报".format(company_name) if reason == "requested_year_unavailable" else "",
                "retry_query": BYD_2022_ANNUAL_TREND_USER_QUERY if reason == "requested_year_unavailable" else "",
                "retry_with_same_tool": reason == "requested_year_unavailable",
                "blocking_reason": reason or "",
                "followup_triggered_by": "metric_trend_lookup",
                "requires_followup": reason == "requested_year_unavailable",
                "display_only": True,
            },
            "chart_payload": chart_payload,
            "eligibility": eligibility,
            "available_start_year": available_start_year,
            "available_end_year": available_end_year,
            "next_tool_hint": "online_annual_report_search" if reason == "requested_year_unavailable" else "",
            "next_tool_query": "{} 2022 年年报".format(company_name) if reason == "requested_year_unavailable" else "",
            "retry_query": BYD_2022_ANNUAL_TREND_USER_QUERY if reason == "requested_year_unavailable" else "",
            "retry_with_same_tool": reason == "requested_year_unavailable",
            "blocking_reason": reason or "",
            "followup_triggered_by": "metric_trend_lookup",
            "requires_followup": reason == "requested_year_unavailable",
        },
        ensure_ascii=False,
    )


def build_market_state_tool_payload(
    *,
    company_name: str = BYD_COMPANY,
    overall_state: str = "\u504f\u5f3a",
    tool_status: str = "ok",
) -> str:
    planner_observation = (
        f"{company_name} \u5f53\u524d\u5e02\u573a\u72b6\u51b5\u6574\u4f53{overall_state}\uff1b"
        "\u57fa\u672c\u9762\u504f\u5f3a\u3001\u516c\u544a/\u4e8b\u4ef6\u4e2d\u6027\u3001\u6280\u672f\u9762\u504f\u5f3a\u3002"
    )
    answer_text = (
        "1. \u603b\u4f53\u5224\u65ad\n"
        f"{planner_observation}\n\n"
        "- \u4e13\u4e1a\u6570\u636e\u589e\u5f3a\u89c6\u89d2\uff1a\u622a\u81f3 2026-04-13\uff0c\u6536\u76d8\u4ef7 230.20 \u5143\uff0cMA20/MA60 \u4e0a\u65b9\u8fd0\u884c\uff0cPE(TTM) 25.40 \u500d\uff0c\u57fa\u672c\u9762\u4ee5 2025Q4 \u4e3a\u6700\u65b0\u62ab\u9732\u671f\u3002\n\n"
        "2. \u57fa\u672c\u9762\n"
        f"- {company_name} \u57fa\u672c\u9762\u7ef4\u5ea6\u504f\u5f3a\u3002\n\n"
        "3. \u516c\u544a/\u4e8b\u4ef6\n"
        f"- {company_name} \u516c\u544a/\u4e8b\u4ef6\u7ef4\u5ea6\u4e2d\u6027\u3002\n\n"
        "4. \u6280\u672f\u9762\n"
        f"- {company_name} \u6280\u672f\u9762\u7ef4\u5ea6\u504f\u5f3a\u3002\n\n"
        "5. \u4e09\u7ef4\u4e00\u81f4\u6027\u6216\u51b2\u7a81\u70b9\n"
        "\u57fa\u672c\u9762\u4e0e\u6280\u672f\u9762\u540c\u5411\uff0c\u516c\u544a/\u4e8b\u4ef6\u4fe1\u53f7\u66f4\u504f\u4e2d\u6027\u3002\n\n"
        "6. \u4e3b\u8981\u98ce\u9669\n"
        "- \u4ecd\u9700\u7ee7\u7eed\u8ddf\u8e2a\u540e\u7eed\u516c\u544a\u3002\n\n"
        "7. \u4fe1\u606f\u7f3a\u53e3\n"
        "- \u6682\u65e0\u989d\u5916\u4fe1\u606f\u7f3a\u53e3\u3002"
    )
    return json.dumps(
        {
            "tool_name": "market_state_research",
            "success": True,
            "tool_status": tool_status,
            "planner_observation": planner_observation,
            "evidence_payload": {
                "tool_name": "market_state_research",
                "fact_type": "market_state_research",
                "answer_text": answer_text,
                "key_facts": [
                    planner_observation,
                    f"{company_name} \u57fa\u672c\u9762\u504f\u5f3a\u3002",
                    f"{company_name} \u516c\u544a/\u4e8b\u4ef6\u4e2d\u6027\u3002",
                    f"{company_name} \u6280\u672f\u9762\u504f\u5f3a\u3002",
                ],
                "citations": [],
            },
            "analysis_payload": {
                "company_name": company_name,
                "analysis_date": "2026-04-13",
                "overall_state": overall_state,
                "dimensions": [
                    {"dimension": "\u57fa\u672c\u9762", "status": "\u504f\u5f3a", "summary": "\u57fa\u672c\u9762\u504f\u5f3a", "key_facts": [], "citations": [], "data_gap": ""},
                    {"dimension": "\u516c\u544a/\u4e8b\u4ef6", "status": "\u4e2d\u6027", "summary": "\u516c\u544a/\u4e8b\u4ef6\u4e2d\u6027", "key_facts": [], "citations": [], "data_gap": ""},
                    {"dimension": "\u6280\u672f\u9762", "status": "\u504f\u5f3a", "summary": "\u6280\u672f\u9762\u504f\u5f3a", "key_facts": [], "citations": [], "data_gap": ""},
                ],
                "key_risks": ["\u4ecd\u9700\u7ee7\u7eed\u8ddf\u8e2a\u540e\u7eed\u516c\u544a\u3002"],
                "missing_data": ["\u6682\u65e0\u989d\u5916\u4fe1\u606f\u7f3a\u53e3\u3002"],
                "mcp_enhanced": True,
                "enhancement_source": "a-share-mcp / Baostock",
                "latest_trading_date": "2026-04-13",
                "analysis_timeframe": "2026-03-01 至 2026-04-13",
                "mcp_analysis_summary": "截至 2026-04-13，收盘价 230.20 元，MA20/MA60 上方运行，PE(TTM) 25.40 倍，基本面以 2025Q4 为最新披露期。",
                "snapshots": {
                    "technical": {"latest_close": 230.2, "ma20": 221.8, "ma60": 215.6, "macd_hist": 0.82, "rsi14": 68.4},
                    "market": {"change_20d": 8.5, "change_60d": 15.4, "volume_ratio": 1.2},
                    "valuation": {"latest_pe_ttm": 25.4, "latest_pb_mrq": 4.2},
                    "fundamental": {"latest_period": "2025Q4", "quarters": [{"period": "2025Q4", "roe_avg": 18.6}]},
                },
                "series_window": {
                    "history_start_date": "2025-01-20",
                    "history_end_date": "2026-04-13",
                    "timeframe_start_date": "2026-03-01",
                    "timeframe_end_date": "2026-04-13",
                    "kline_points": 180,
                    "fundamental_quarters": 4,
                },
            },
            "render_payload": {
                "cards": [
                    {
                        "card_type": "market_state_summary",
                        "title": f"{company_name} 市场状况综合研判",
                        "subtitle": "固定覆盖基本面、公告/事件和技术面三维信号。",
                        "company_name": company_name,
                        "analysis_date": "2026-04-13",
                        "overall_state": overall_state,
                        "planner_observation": planner_observation,
                        "dimensions": [
                            {"dimension": "\u57fa\u672c\u9762", "status": "\u504f\u5f3a", "summary": "\u57fa\u672c\u9762\u504f\u5f3a", "data_gap": ""},
                            {"dimension": "\u516c\u544a/\u4e8b\u4ef6", "status": "\u4e2d\u6027", "summary": "\u516c\u544a/\u4e8b\u4ef6\u4e2d\u6027", "data_gap": ""},
                            {"dimension": "\u6280\u672f\u9762", "status": "\u504f\u5f3a", "summary": "\u6280\u672f\u9762\u504f\u5f3a", "data_gap": ""},
                        ],
                        "consistency_note": "\u57fa\u672c\u9762\u4e0e\u6280\u672f\u9762\u540c\u5411\uff0c\u516c\u544a/\u4e8b\u4ef6\u4fe1\u53f7\u66f4\u504f\u4e2d\u6027\u3002",
                        "key_risks": ["\u4ecd\u9700\u7ee7\u7eed\u8ddf\u8e2a\u540e\u7eed\u516c\u544a\u3002"],
                        "missing_data": ["\u6682\u65e0\u989d\u5916\u4fe1\u606f\u7f3a\u53e3\u3002"],
                        "mcp_enhanced": True,
                        "enhancement_source": "a-share-mcp / Baostock",
                        "latest_trading_date": "2026-04-13",
                        "analysis_timeframe": "2026-03-01 至 2026-04-13",
                        "mcp_analysis_summary": "截至 2026-04-13，收盘价 230.20 元，MA20/MA60 上方运行，PE(TTM) 25.40 倍，基本面以 2025Q4 为最新披露期。",
                    },
                    {
                        "card_type": "technical_market_chart",
                        "title": f"{company_name} 技术面图卡",
                        "subtitle": "近阶段价格、量能与指标快照",
                        "company_name": company_name,
                        "window_start": "2026-03-01",
                        "window_end": "2026-04-13",
                        "candles": [
                            {"date": "2026-04-09", "open": 220.1, "high": 225.0, "low": 218.8, "close": 223.5},
                            {"date": "2026-04-10", "open": 223.8, "high": 228.2, "low": 222.4, "close": 227.1},
                            {"date": "2026-04-13", "open": 227.0, "high": 231.5, "low": 226.1, "close": 230.2},
                        ],
                        "moving_averages": [
                            {"date": "2026-04-09", "ma20": 219.5, "ma60": 214.3},
                            {"date": "2026-04-10", "ma20": 220.4, "ma60": 214.9},
                            {"date": "2026-04-13", "ma20": 221.8, "ma60": 215.6},
                        ],
                        "volume_series": [
                            {"date": "2026-04-09", "volume": 18200000, "turnover": 4050000000},
                            {"date": "2026-04-10", "volume": 19500000, "turnover": 4420000000},
                            {"date": "2026-04-13", "volume": 22300000, "turnover": 5110000000},
                        ],
                        "indicator_series": [
                            {"date": "2026-04-09", "macd_dif": 1.12, "macd_dea": 0.98, "macd_hist": 0.28, "rsi14": 61.2},
                            {"date": "2026-04-10", "macd_dif": 1.35, "macd_dea": 1.08, "macd_hist": 0.54, "rsi14": 64.9},
                            {"date": "2026-04-13", "macd_dif": 1.62, "macd_dea": 1.21, "macd_hist": 0.82, "rsi14": 68.4},
                        ],
                        "latest_snapshot": {
                            "close": 230.2,
                            "change_pct": 1.37,
                            "ma20": 221.8,
                            "ma60": 215.6,
                            "volume": 22300000,
                            "turnover": 5110000000,
                            "macd_hist": 0.82,
                            "rsi14": 68.4,
                        },
                    },
                ]
            },
        },
        ensure_ascii=False,
    )


def build_a_share_mcp_tool_payload(*, company_name: str = BYD_COMPANY) -> str:
    planner_observation = (
        f"{company_name} 已结合 a-share-mcp / Baostock 完成专业 A 股研究；"
        "最新交易日 2026-04-13，分析窗口 2026-03-01 至 2026-04-13。"
    )
    return json.dumps(
        {
            "tool_name": "a_share_mcp_research",
            "success": True,
            "tool_status": "ok",
            "planner_observation": planner_observation,
            "evidence_payload": {
                "tool_name": "a_share_mcp_research",
                "answer_text": (
                    "1. 技术面\n"
                    "截至 2026-04-13，收盘价 230.20 元，MA20/MA60 上方运行，MACD 柱值 0.82，RSI14 68.4，技术面偏强。\n\n"
                    "2. 市场表现\n"
                    "近 20 / 60 个交易日涨跌幅分别为 8.50% / 15.40%，量比 1.20，近 20 日平均换手率约 3.40%。\n\n"
                    "3. 估值\n"
                    "PE(TTM) / PB(MRQ) 分别为 25.40 / 4.20，总市值 / 流通市值约 8200.00 / 5100.00 亿元。\n\n"
                    "4. 基本面\n"
                    "最新披露期 2025Q4 的 ROE 均值为 18.60%，盈利与现金流匹配度仍在可跟踪区间。\n\n"
                    "5. 风险与数据边界\n"
                    "本轮结论基于 2026-03-01 至 2026-04-13 的结构化窗口，后续披露更新后研判可能调整。"
                ).format(company_name),
                "key_facts": [planner_observation],
                "citations": [],
            },
            "analysis_payload": {
                "company_name": company_name,
                "stock_code": "sz.002594",
                "latest_trading_date": "2026-04-13",
                "analysis_timeframe": "2026-03-01 至 2026-04-13",
                "analysis_source": "a-share-mcp / Baostock",
                "analysis_type": "comprehensive",
                "sections": [
                    {"title": "市场表现与交易特征", "body": "基本面与技术面均偏稳。", "tool_name": "get_stock_analysis", "status": "ok"}
                ],
                "snapshots": {
                    "technical": {"latest_close": 230.2, "ma20": 221.8, "ma60": 215.6, "macd_hist": 0.82, "rsi14": 68.4},
                    "market": {"change_20d": 8.5, "change_60d": 15.4, "volume_ratio": 1.2, "turnover_avg_20d": 3.4},
                    "valuation": {"latest_pe_ttm": 25.4, "latest_pb_mrq": 4.2, "pe_ttm_60d_position": 0.66, "pb_mrq_60d_position": 0.58},
                    "fundamental": {"latest_period": "2025Q4", "quarters": [{"period": "2025Q4", "roe_avg": 18.6}]},
                },
                "series_window": {
                    "history_start_date": "2025-01-20",
                    "history_end_date": "2026-04-13",
                    "timeframe_start_date": "2026-03-01",
                    "timeframe_end_date": "2026-04-13",
                    "kline_points": 180,
                    "fundamental_quarters": 4,
                },
            },
        },
        ensure_ascii=False,
    )


def build_professional_research_tool_payload(*, company_name: str = BYD_COMPANY) -> str:
    planner_observation = (
        f"{company_name} \u4e13\u4e1a\u7814\u62a5\u5206\u6790\u5df2\u5b8c\u6210\uff0c"
        "\u5df2\u8986\u76d6\u540c\u4e1a\u6bd4\u8f83\u3001\u9884\u671f\u5dee\u548c\u6838\u5fc3\u9a71\u52a8\u3002"
    )
    answer_text = (
        "## \u4e13\u4e1a\u7814\u62a5\u5206\u6790\n\n"
        "### \u6838\u5fc3\u89c2\u70b9\n"
        f"- {planner_observation}\n\n"
        "### \u540c\u4e1a\u6bd4\u8f83\n"
        f"- {company_name} \u76f8\u5bf9\u53ef\u6bd4\u516c\u53f8\u5728\u6210\u957f\u4e0e\u76c8\u5229\u97e7\u6027\u4e0a\u66f4\u5360\u4f18\u3002\n\n"
        "### \u9884\u671f\u5dee\n"
        f"- \u5e02\u573a\u5bf9 {company_name} \u7684\u6d77\u5916\u4ea7\u80fd\u722c\u5761\u548c\u65b0\u8f66\u578b\u5468\u671f\u5b58\u5728\u4f4e\u4f30\u3002\n\n"
        "### \u4e3b\u8981\u98ce\u9669\n"
        "- \u9700\u8ddf\u8e2a\u4ef7\u683c\u6218\u3001\u9700\u6c42\u6ce2\u52a8\u548c\u653f\u7b56\u53d8\u5316\u3002"
    )
    return json.dumps(
        {
            "tool_name": "professional_research",
            "success": True,
            "tool_status": "ok",
            "planner_observation": planner_observation,
            "evidence_payload": {
                "tool_name": "professional_research",
                "fact_type": "professional_research",
                "answer_text": answer_text,
                "key_facts": [
                    planner_observation,
                    f"{company_name} \u5177\u5907\u540c\u4e1a\u6bd4\u8f83\u4f18\u52bf\u3002",
                    f"\u5e02\u573a\u5bf9 {company_name} \u5b58\u5728\u9884\u671f\u5dee\u3002",
                ],
                "citations": [],
            },
            "analysis_payload": {
                "company_name": company_name,
                "analysis_type": "\u4e13\u4e1a\u7814\u62a5\u5206\u6790",
                "coverage": ["\u540c\u4e1a\u6bd4\u8f83", "\u9884\u671f\u5dee", "\u6838\u5fc3\u9a71\u52a8", "\u98ce\u9669\u63d0\u793a"],
                "render_payload": {
                    "analyst_cards": [],
                    "chief_report_card": {"type": "chief_report_card", "title": f"{company_name}\u7814\u62a5\u603b\u89c8"},
                    "chief_report_block": {"type": "chief_report", "sections": []},
                    "display_blocks": [{"type": "research_report_layout"}],
                },
            },
        },
        ensure_ascii=False,
    )


class AgentRunEventTests(unittest.TestCase):
    def test_run_keeps_reasoning_content_across_tool_rounds(self) -> None:
        seen_messages: list[list[dict[str, object]]] = []
        responses = [
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "Call the calculator first.",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {
                            "name": "calc",
                            "arguments": "{\"expression\": \"1 + 1\"}",
                        },
                    }
                ],
            },
            {
                "role": "assistant",
                "content": "The final answer is 2.",
                "reasoning_content": "I have the tool result.",
            },
        ]

        def fake_llm_caller(messages, client=None):
            del client
            seen_messages.append(messages)
            return responses[len(seen_messages) - 1]

        agent = Agent(client="fake-client", llm_caller=fake_llm_caller)

        answer = agent.run("Calculate 1 + 1")

        self.assertEqual(answer, "The final answer is 2.")
        self.assertEqual(len(seen_messages), 2)
        assistant_messages = [item for item in seen_messages[1] if item.get("role") == "assistant"]
        self.assertTrue(any(item.get("reasoning_content") == "Call the calculator first." for item in assistant_messages))
        tool_messages = [item for item in seen_messages[1] if item.get("role") == "tool"]
        self.assertEqual(len(tool_messages), 1)
        self.assertEqual(tool_messages[0]["content"], "2")

    def test_run_retries_legacy_action_text_without_executing_fake_tool_call(self) -> None:
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": (
                            "Thought: collect forecast highlights\n"
                            "Action:finance_kb_search\n"
                            f"Action Input:{BYD_FORECAST_TOPIC_QUERY}\n"
                            "Thought: I have the result\n"
                            "Final Answer: this should not be used directly"
                        ),
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "Use a real finance_kb_search tool call.",
                        "tool_calls": [
                            build_finance_tool_call(BYD_FORECAST_TOPIC_QUERY, call_id="call-1"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "Final answer with citations.",
                    },
                ]
            ),
        )

        with patch(
            "agent.execute_tool",
            return_value=build_finance_tool_payload(
                question_type="earnings_forecast_highlights",
                answer_text="Forecast highlights",
            ),
        ) as tool_mock:
            answer = agent.run(BYD_MULTI_THEME_USER_QUERY)

        self.assertTrue((answer or "").startswith("Final answer with citations."))
        self.assertEqual(agent.last_run_trace[0]["tool_name"], "finance_kb_search")
        self.assertEqual(agent.last_run_trace[0]["tool_input_raw"], BYD_FORECAST_TOPIC_QUERY)
        self.assertEqual(agent.last_run_trace[-1]["type"], "final_answer")
        self.assertEqual(tool_mock.call_count, 1)
        self.assertTrue(
            any(
                item.get("role") == "user" and "native assistant tool_calls" in str(item.get("content", ""))
                for item in agent.last_run_messages
            )
        )

    def test_run_supports_explicit_online_annual_report_then_local_query(self) -> None:
        user_query = "请联网获取官方比亚迪 2025 年年报重点是什么？"
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "本地年报资料可能未命中，先调用 online_annual_report_search 联网抓取年报。",
                        "tool_calls": [
                            build_online_annual_report_tool_call("比亚迪 2025 年年报", call_id="call-1"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "年报已缓存，现在调用 finance_kb_search 查询年报重点。",
                        "tool_calls": [
                            build_finance_tool_call(BYD_ANNUAL_HIGHLIGHT_QUERY, call_id="call-2"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "Final answer with annual highlights.",
                        "reasoning_content": "I have the local tool result.",
                    },
                ]
            ),
        )

        with patch(
            "agent.execute_tool",
            side_effect=[
                build_online_annual_report_tool_payload(),
                build_finance_tool_payload(
                    question_type="annual_report_highlights",
                    answer_text="Annual highlights",
                ),
            ],
        ) as tool_mock:
            answer = agent.run(user_query)

        self.assertEqual(answer, "Final answer with annual highlights.")
        self.assertEqual(tool_mock.call_args_list[0][0][0], "online_annual_report_search")
        self.assertEqual(tool_mock.call_args_list[1][0][0], "finance_kb_search")
        self.assertEqual(agent.last_run_trace[0]["tool_name"], "online_annual_report_search")
        self.assertEqual(agent.last_run_trace[1]["tool_name"], "finance_kb_search")
        assistant_messages = [item for item in agent.last_run_messages if item.get("role") == "assistant"]
        self.assertTrue(any(item.get("reasoning_content") for item in assistant_messages if item.get("tool_calls")))

    def test_pre_tool_governor_forces_online_annual_first_for_official_query(self) -> None:
        seen_messages: list[list[dict[str, object]]] = []
        user_query = "请联网获取官方比亚迪 2025 年年报重点是什么？"
        responses = [
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "先试试本地年报摘要。",
                "tool_calls": [
                    build_finance_tool_call(BYD_ANNUAL_HIGHLIGHT_QUERY, call_id="call-1"),
                ],
            },
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "按控制器要求，先联网获取官方年报。",
                "tool_calls": [
                    build_online_annual_report_tool_call("比亚迪 2025 年年报", call_id="call-2"),
                ],
            },
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "年报已缓存，继续查询重点。",
                "tool_calls": [
                    build_finance_tool_call(BYD_ANNUAL_HIGHLIGHT_QUERY, call_id="call-3"),
                ],
            },
            {
                "role": "assistant",
                "content": "Final answer with annual highlights.",
            },
        ]

        def fake_llm_caller(messages, client=None, **kwargs):
            del client, kwargs
            seen_messages.append(messages)
            return responses[len(seen_messages) - 1]

        agent = Agent(client="fake-client", llm_caller=fake_llm_caller)

        with patch(
            "agent.execute_tool",
            side_effect=[
                build_online_annual_report_tool_payload(),
                build_finance_tool_payload(
                    question_type="annual_report_highlights",
                    answer_text="Annual highlights",
                ),
            ],
        ) as tool_mock:
            answer = agent.run(user_query)

        self.assertEqual(answer, "Final answer with annual highlights.")
        self.assertEqual(tool_mock.call_count, 2)
        self.assertEqual(tool_mock.call_args_list[0][0][0], "online_annual_report_search")
        self.assertEqual(tool_mock.call_args_list[0][0][1], "比亚迪 2025 年年报")
        self.assertEqual(tool_mock.call_args_list[1][0][0], "finance_kb_search")
        self.assertTrue(
            any(
                item.get("role") == "user"
                and "online_annual_report_search" in str(item.get("content", ""))
                for item in seen_messages[1]
            )
        )
        self.assertEqual(agent.last_run_trace[0]["router_primary_tool"], "online_annual_report_search")
        self.assertEqual(agent.last_run_trace[0]["router_online_policy"], "online_first")
        self.assertEqual(agent.last_run_trace[0]["router_canonical_query"], "比亚迪 2025 年年报")
        self.assertEqual(agent.last_run_trace[0]["tool_input_raw"], "比亚迪 2025 年年报")
        self.assertEqual(agent.last_run_trace[0]["tool_input_normalized"], "比亚迪 2025 年年报")
        self.assertEqual(agent.last_run_trace[1]["network_policy_action"], "retry_local_tool")
        self.assertEqual(agent.last_run_trace[1]["network_policy_target_tool"], "online_annual_report_search")
        assistant_messages = [item for item in agent.last_run_messages if item.get("role") == "assistant"]
        self.assertTrue(any(item.get("tool_calls") for item in assistant_messages))
        self.assertTrue(all(item.get("reasoning_content") for item in assistant_messages if item.get("tool_calls")))

    def test_pre_tool_governor_forces_online_event_first_for_recent_event_query(self) -> None:
        seen_messages: list[list[dict[str, object]]] = []
        user_query = "宁德时代最近有没有关联交易公告？"
        responses = [
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "先查本地关联交易事件。",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {
                            "name": "event_lookup",
                            "arguments": json.dumps({"query": user_query}, ensure_ascii=False),
                        },
                    }
                ],
            },
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "按控制器要求，先联网抓事件公告。",
                "tool_calls": [
                    build_online_event_notice_tool_call(user_query, call_id="call-2"),
                ],
            },
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "公告已缓存，重新查询事件。",
                "tool_calls": [
                    {
                        "id": "call-3",
                        "type": "function",
                        "function": {
                            "name": "event_lookup",
                            "arguments": json.dumps({"query": user_query}, ensure_ascii=False),
                        },
                    }
                ],
            },
            {
                "role": "assistant",
                "content": "宁德时代最近有一则关联交易公告。",
            },
        ]

        def fake_llm_caller(messages, client=None, **kwargs):
            del client, kwargs
            seen_messages.append(messages)
            return responses[len(seen_messages) - 1]

        agent = Agent(client="fake-client", llm_caller=fake_llm_caller)

        with patch(
            "agent.execute_tool",
            side_effect=[
                build_online_event_notice_tool_payload(company_name="宁德时代"),
                json.dumps(
                    {
                        "tool_name": "event_lookup",
                        "tool_status": "ok",
                        "planner_observation": "命中 1 条关联交易公告。",
                        "evidence_payload": {
                            "tool_name": "event_lookup",
                            "fact_type": "event_fact",
                            "key_facts": ["2026-04-08：公司与关联方签署采购框架协议。"],
                            "citations": [],
                        },
                    },
                    ensure_ascii=False,
                ),
            ],
        ) as tool_mock:
            answer = agent.run(user_query)

        self.assertIn("关联交易公告", answer or "")
        self.assertEqual(tool_mock.call_args_list[0][0][0], "online_event_notice_search")
        self.assertEqual(tool_mock.call_args_list[1][0][0], "event_lookup")
        self.assertTrue(
            any(
                item.get("role") == "user"
                and "online_event_notice_search" in str(item.get("content", ""))
                for item in seen_messages[1]
            )
        )
        self.assertEqual(agent.last_run_trace[0]["router_primary_tool"], "online_event_notice_search")
        self.assertEqual(agent.last_run_trace[0]["router_online_policy"], "online_first")
        self.assertEqual(agent.last_run_trace[1]["network_policy_action"], "retry_local_tool")
        self.assertEqual(agent.last_run_trace[1]["network_policy_target_tool"], "online_event_notice_search")

    def test_pre_tool_governor_skips_low_yield_online_annual_without_year(self) -> None:
        seen_messages: list[list[dict[str, object]]] = []
        user_query = "请联网查比亚迪年报重点"
        responses = [
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "先联网抓年报。",
                "tool_calls": [
                    build_online_annual_report_tool_call("比亚迪 年报", call_id="call-1"),
                ],
            },
            {
                "role": "assistant",
                "content": "当前不建议直接联网抓取，因为问题缺少明确年份，无法稳定定位年报。",
            },
        ]

        def fake_llm_caller(messages, client=None, **kwargs):
            del client, kwargs
            seen_messages.append(messages)
            return responses[len(seen_messages) - 1]

        agent = Agent(client="fake-client", llm_caller=fake_llm_caller)

        with patch("agent.execute_tool") as tool_mock:
            answer = agent.run(user_query)

        self.assertIn("缺少明确年份", answer or "")
        self.assertEqual(tool_mock.call_count, 0)
        self.assertTrue(
            any(
                item.get("role") == "user"
                and "reason_code=missing_year" in str(item.get("content", ""))
                for item in seen_messages[1]
            )
        )
        self.assertEqual(agent.last_run_trace[-1]["router_route_status"], "abstain")
        self.assertEqual(agent.last_run_trace[-1]["router_reason_code"], "missing_year")

    def test_pre_tool_governor_blocks_repeated_online_annual_after_terminal_failure(self) -> None:
        seen_messages: list[list[dict[str, object]]] = []
        user_query = "请联网获取官方隆基绿能 2025 年年报重点是什么？"
        responses = [
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "先联网抓年报。",
                "tool_calls": [
                    build_online_annual_report_tool_call("隆基绿能 2025 年年报", call_id="call-1"),
                ],
            },
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "再试一次联网抓年报。",
                "tool_calls": [
                    build_online_annual_report_tool_call("隆基绿能 2025 年年报", call_id="call-2"),
                ],
            },
            {
                "role": "assistant",
                "content": "当前无法从官方入口获取到隆基绿能 2025 年年报，暂无法提供年报重点信息。",
            },
        ]

        def fake_llm_caller(messages, client=None, **kwargs):
            del client, kwargs
            seen_messages.append(messages)
            return responses[len(seen_messages) - 1]

        agent = Agent(client="fake-client", llm_caller=fake_llm_caller)

        with patch(
            "agent.execute_tool",
            return_value=build_online_annual_report_failure_payload(
                company_name="隆基绿能",
                report_year="2025",
            ),
        ) as tool_mock:
            answer = agent.run(user_query)

        self.assertIn("暂无法提供", answer or "")
        self.assertEqual(tool_mock.call_count, 1)
        self.assertTrue(
            any(
                item.get("role") == "user"
                and "do not retry `online_annual_report_search`" in str(item.get("content", ""))
                for item in seen_messages[2]
            )
        )
        self.assertEqual(agent.last_run_trace[-1]["network_policy_action"], "stop_after_online_failure")
        self.assertTrue(agent.last_run_trace[-1]["network_policy_saved_online_attempt"])

    def test_run_marks_finance_retry_as_online_refresh_allowance_after_online_annual_success(self) -> None:
        first_retryable_payload = build_finance_retryable_tool_payload(
            question_type="annual_report_highlights",
        )
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "先查本地年报重点。",
                        "tool_calls": [
                            build_finance_tool_call(BYD_ANNUAL_HIGHLIGHT_QUERY, call_id="call-1"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "本地未命中，先联网抓年报。",
                        "tool_calls": [
                            build_online_annual_report_tool_call("比亚迪 2025 年年报", call_id="call-2"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "年报已缓存，再查一次本地重点。",
                        "tool_calls": [
                            build_finance_tool_call(BYD_ANNUAL_HIGHLIGHT_QUERY, call_id="call-3"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "Final answer with refreshed annual highlights.",
                    },
                ]
            ),
        )

        with patch(
            "agent.execute_tool",
            side_effect=[
                first_retryable_payload,
                build_online_annual_report_tool_payload(),
                build_finance_tool_payload(
                    question_type="annual_report_highlights",
                    answer_text="Refreshed annual highlights",
                ),
            ],
        ) as tool_mock:
            answer = agent.run(BYD_ANNUAL_HIGHLIGHT_USER_QUERY)

        self.assertEqual(answer, "Final answer with refreshed annual highlights.")
        self.assertEqual(tool_mock.call_count, 3)
        self.assertEqual(agent.last_run_trace[2]["tool_name"], "finance_kb_search")
        self.assertTrue(agent.last_run_trace[2]["online_refresh_allowance_used"])

    def test_run_retries_metric_lookup_after_online_annual_report_refresh(self) -> None:
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "先查本地结构化指标。",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "type": "function",
                                "function": {
                                    "name": "metric_lookup",
                                    "arguments": json.dumps({"query": "阳光电源 2023 年营业收入"}, ensure_ascii=False),
                                },
                            },
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "本地结构化指标未命中，先联网抓年报。",
                        "tool_calls": [
                            build_online_annual_report_tool_call("阳光电源 2023 年年报", call_id="call-2"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "年报已缓存，重新查询结构化指标。",
                        "tool_calls": [
                            {
                                "id": "call-3",
                                "type": "function",
                                "function": {
                                    "name": "metric_lookup",
                                    "arguments": json.dumps({"query": "阳光电源 2023 年营业收入"}, ensure_ascii=False),
                                },
                            },
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "阳光电源 2023 年营业收入为 722.51 亿元。",
                        "reasoning_content": "现在可以基于本地结构化结果回答。",
                    },
                ]
            ),
        )

        with patch(
            "agent.execute_tool",
            side_effect=[
                build_followup_tool_payload(
                    tool_name="metric_lookup",
                    planner_observation="阳光电源 2023 年未找到 营业收入 的结构化记录。如需联网补抓年报，请先调用 online_annual_report_search。",
                ),
                build_online_annual_report_tool_payload(company_name="阳光电源", report_year="2023"),
                "阳光电源 2023 年营业收入为722.51 亿元。公告原文数值：72,251,000,000.00 元。来源：2023年年度报告 | 2024-04-23 | 第 15 页。",
            ],
        ) as tool_mock:
            answer = agent.run("阳光电源 2023 年营业收入是多少？")

        self.assertIn("阳光电源 2023 年营业收入为 722.51 亿元。", answer or "")
        self.assertIn("参考资料：", answer or "")
        self.assertEqual(tool_mock.call_count, 3)
        self.assertEqual([item["tool_name"] for item in agent.last_run_trace[:3]], ["metric_lookup", "online_annual_report_search", "metric_lookup"])
        assistant_messages = [item for item in agent.last_run_messages if item.get("role") == "assistant"]
        self.assertTrue(any(item.get("reasoning_content") for item in assistant_messages if item.get("tool_calls")))

    def test_run_retries_event_lookup_after_online_event_notice_refresh(self) -> None:
        event_query = "宁德时代有没有关联交易公告？"
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "先查本地关联交易事件。",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "type": "function",
                                "function": {
                                    "name": "event_lookup",
                                    "arguments": json.dumps({"query": event_query}, ensure_ascii=False),
                                },
                            },
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "本地事件未命中，先联网抓公告。",
                        "tool_calls": [
                            build_online_event_notice_tool_call(event_query, call_id="call-2"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "公告已缓存，重新查询结构化事件。",
                        "tool_calls": [
                            {
                                "id": "call-3",
                                "type": "function",
                                "function": {
                                    "name": "event_lookup",
                                    "arguments": json.dumps({"query": event_query}, ensure_ascii=False),
                                },
                            },
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "宁德时代最近有一则关联交易公告。",
                        "reasoning_content": "现在可以回答。",
                    },
                ]
            ),
        )

        with patch(
            "agent.execute_tool",
            side_effect=[
                build_followup_tool_payload(
                    tool_name="event_lookup",
                    planner_observation="宁德时代 当前未找到关联交易事件记录。如需联网补抓公告，请先调用 online_event_notice_search。",
                    retry_hint="请先调用 online_event_notice_search 联网获取对应公司的关联交易公告，再重试当前事件查询。",
                    next_tool_hint="online_event_notice_search",
                    next_tool_query=event_query,
                    retry_query=event_query,
                ),
                build_online_event_notice_tool_payload(company_name="宁德时代"),
                json.dumps(
                    {
                        "tool_name": "event_lookup",
                        "tool_status": "ok",
                        "planner_observation": "命中 1 条关联交易公告，以下展示最近 1 条。",
                        "evidence_payload": {
                            "tool_name": "event_lookup",
                            "fact_type": "event_fact",
                            "key_facts": ["2026-04-08：公司与关联方签署采购框架协议。"],
                            "citations": [],
                        },
                    },
                    ensure_ascii=False,
                ),
            ],
        ) as tool_mock:
            answer = agent.run(event_query)

        self.assertIn("关联交易公告", answer or "")
        self.assertEqual(
            [item["tool_name"] for item in agent.last_run_trace[:3]],
            ["event_lookup", "online_event_notice_search", "event_lookup"],
        )
        self.assertEqual(tool_mock.call_count, 3)

    def test_run_routes_periodic_report_miss_to_online_periodic_then_retries_finance(self) -> None:
        user_query = "阳光电源 2025 年半年报重点是什么？"
        local_query = "阳光电源 2025 年半年报重点"
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "先查本地定期报告重点。",
                        "tool_calls": [
                            build_finance_tool_call(local_query, call_id="call-1"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "本地未命中，改走在线定期报告抓取。",
                        "tool_calls": [
                            build_online_periodic_report_tool_call("阳光电源 2025 年半年报", call_id="call-2"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "报告已缓存，重新查询重点。",
                        "tool_calls": [
                            build_finance_tool_call(local_query, call_id="call-3"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "阳光电源 2025 年半年报重点已整理完成。",
                    },
                ]
            ),
        )

        with patch(
            "agent.execute_tool",
            side_effect=[
                build_finance_retryable_tool_payload(
                    question_type="annual_report_highlights",
                    tool_status="no_relevant_context",
                ),
                build_online_periodic_report_tool_payload(company_name="阳光电源", query_year="2025", period_label="半年报"),
                build_finance_tool_payload(
                    question_type="annual_report_highlights",
                    answer_text="Periodic report highlights",
                ),
            ],
        ) as tool_mock:
            answer = agent.run(user_query)

        self.assertIn("重点已整理完成", answer or "")
        self.assertEqual(
            [tool_mock.call_args_list[index][0][0] for index in range(3)],
            ["finance_kb_search", "online_periodic_report_search", "finance_kb_search"],
        )
        self.assertEqual(agent.last_run_trace[1]["network_policy_action"], "force_online_tool")
        self.assertEqual(agent.last_run_trace[1]["network_policy_target_tool"], "online_periodic_report_search")
        self.assertEqual(agent.last_run_trace[2]["network_policy_action"], "retry_local_tool")

    def test_run_routes_forecast_miss_to_online_forecast_then_retries_finance(self) -> None:
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "先查本地业绩预告重点。",
                        "tool_calls": [
                            build_finance_tool_call(BYD_FORECAST_TOPIC_QUERY, call_id="call-1"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "本地未命中，改走在线业绩预告抓取。",
                        "tool_calls": [
                            build_online_forecast_notice_tool_call("比亚迪 2025 年第一季度业绩预告", call_id="call-2"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "公告已缓存，重新查询业绩预告重点。",
                        "tool_calls": [
                            build_finance_tool_call(BYD_FORECAST_TOPIC_QUERY, call_id="call-3"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "比亚迪 2025 年第一季度业绩预告重点已整理完成。",
                    },
                ]
            ),
        )

        with patch(
            "agent.execute_tool",
            side_effect=[
                build_finance_retryable_tool_payload(
                    question_type="earnings_forecast_highlights",
                    tool_status="no_relevant_context",
                ),
                build_online_forecast_notice_tool_payload(company_name=BYD_COMPANY, query_year="2025"),
                build_finance_tool_payload(
                    question_type="earnings_forecast_highlights",
                    answer_text="Forecast highlights",
                ),
            ],
        ) as tool_mock:
            answer = agent.run(BYD_FORECAST_USER_QUERY)

        self.assertIn("业绩预告重点已整理完成", answer or "")
        self.assertEqual(
            [tool_mock.call_args_list[index][0][0] for index in range(3)],
            ["finance_kb_search", "online_forecast_notice_search", "finance_kb_search"],
        )
        self.assertEqual(agent.last_run_trace[1]["network_policy_action"], "force_online_tool")
        self.assertEqual(agent.last_run_trace[1]["network_policy_target_tool"], "online_forecast_notice_search")
        self.assertEqual(agent.last_run_trace[2]["network_policy_action"], "retry_local_tool")

    def test_resolve_finance_kb_action_plan_blocks_after_online_refresh_allowance_is_consumed(self) -> None:
        run_trace = [
            build_trace_tool_item(
                "finance_kb_search",
                build_finance_retryable_tool_payload(question_type="annual_report_highlights"),
                tool_intent_index=0,
            ),
            build_trace_tool_item(
                "online_annual_report_search",
                build_online_annual_report_tool_payload(),
            ),
            build_trace_tool_item(
                "finance_kb_search",
                build_finance_retryable_tool_payload(question_type="annual_report_highlights"),
                tool_intent_index=0,
            ),
        ]

        action_plan = resolve_finance_kb_action_plan(
            BYD_ANNUAL_HIGHLIGHT_USER_QUERY,
            BYD_ANNUAL_HIGHLIGHT_QUERY,
            run_trace,
        )

        self.assertTrue(action_plan["retry_limit_reached"])
        self.assertFalse(action_plan["online_refresh_allowance_used"])

    def test_resolve_finance_kb_action_plan_does_not_grant_allowance_for_other_company_or_year(self) -> None:
        run_trace = [
            build_trace_tool_item(
                "finance_kb_search",
                build_finance_retryable_tool_payload(question_type="annual_report_highlights"),
                tool_intent_index=0,
            ),
            build_trace_tool_item(
                "online_annual_report_search",
                build_online_annual_report_tool_payload(company_name=EVE_COMPANY, report_year="2024"),
            ),
        ]

        action_plan = resolve_finance_kb_action_plan(
            BYD_ANNUAL_HIGHLIGHT_USER_QUERY,
            BYD_ANNUAL_HIGHLIGHT_QUERY,
            run_trace,
        )

        self.assertTrue(action_plan["retry_limit_reached"])
        self.assertFalse(action_plan["online_refresh_allowance_used"])

    def test_resolve_finance_kb_action_plan_does_not_grant_allowance_for_forecast_theme(self) -> None:
        run_trace = [
            build_trace_tool_item(
                "finance_kb_search",
                build_finance_retryable_tool_payload(question_type="earnings_forecast_highlights"),
                tool_intent_index=0,
            ),
            build_trace_tool_item(
                "online_annual_report_search",
                build_online_annual_report_tool_payload(report_year="2025"),
            ),
        ]

        action_plan = resolve_finance_kb_action_plan(
            BYD_FORECAST_USER_QUERY,
            BYD_FORECAST_TOPIC_QUERY,
            run_trace,
        )

        self.assertTrue(action_plan["retry_limit_reached"])
        self.assertFalse(action_plan["online_refresh_allowance_used"])

    def test_run_safely_fails_when_legacy_action_text_repeats(self) -> None:
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "Thought: first try\nAction:finance_kb_search\nAction Input:比亚迪 2025 年年报重点",
                    },
                    {
                        "role": "assistant",
                        "content": "Thought: second try\nAction:finance_kb_search\nAction Input:比亚迪 2025 年年报重点",
                    },
                ]
            ),
        )

        with patch("agent.execute_tool") as tool_mock:
            answer = agent.run(BYD_ANNUAL_HIGHLIGHT_USER_QUERY)

        self.assertEqual(answer, "当前未收到合规的模型工具调用输出，本轮已停止执行；请重试。")
        self.assertEqual(tool_mock.call_count, 0)
        self.assertEqual(agent.last_run_trace[0]["type"], "planner_format_error")
        self.assertEqual(agent.last_run_trace[-1]["error_kind"], "planner_format_error")

    def test_single_finance_tool_runs_final_synthesis_for_quality_queries(self) -> None:
        tool_payload = build_finance_tool_payload(
            question_type="annual_report_highlights",
            answer_text="Core metric: revenue 8039.65.",
        )

        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "Use finance_kb_search to collect annual-report highlights.",
                        "tool_calls": [
                            build_finance_tool_call(BYD_ANNUAL_HIGHLIGHT_QUERY, call_id="call-1"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "## Annual Report Highlights\n\n| Metric | Value |\n| --- | --- |\n| Revenue | 8039.65 |",
                    },
                ]
            ),
        )

        with patch("agent.execute_tool", return_value=tool_payload):
            answer = agent.run(BYD_ANNUAL_HIGHLIGHT_USER_QUERY)

        self.assertIn("| Metric | Value |", answer or "")
        self.assertEqual(len(agent.last_run_trace), 2)
        self.assertEqual(agent.last_run_trace[-1]["type"], "final_answer")
        self.assertFalse(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_single_finance_query_still_uses_planner_when_direct_tool_flag_enabled(self) -> None:
        tool_payload = build_finance_tool_payload(
            question_type="annual_report_highlights",
            answer_text="Annual report summary",
        )
        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            side_effect=[
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "Use finance_kb_search to collect annual-report highlights.",
                    "tool_calls": [
                        build_finance_tool_call(BYD_ANNUAL_HIGHLIGHT_QUERY, call_id="call-1"),
                    ],
                },
                {
                    "role": "assistant",
                    "content": "## Annual Report Highlights\n\n| Metric | Value |\n| --- | --- |\n| Revenue | 8039.65 |",
                    "reasoning_content": "I have the tool result and can now produce the final answer.",
                },
            ],
        ) as llm_mock, patch("agent.execute_tool", return_value=tool_payload) as tool_mock:
            answer = agent.run(BYD_ANNUAL_HIGHLIGHT_USER_QUERY)

        self.assertIn("| Metric | Value |", answer or "")
        self.assertEqual(tool_mock.call_count, 1)
        self.assertEqual(llm_mock.call_count, 2)
        self.assertEqual(llm_mock.call_args_list[0][1]["stage"], AGENT_PLANNER_STAGE)
        self.assertEqual(llm_mock.call_args_list[1][1]["stage"], AGENT_FINAL_SYNTHESIS_STAGE)
        self.assertFalse(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_single_finance_query_uses_initial_planner_by_default(self) -> None:
        tool_payload = build_finance_tool_payload(
            question_type="annual_report_highlights",
            answer_text="Annual report summary",
        )
        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            side_effect=[
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "Use finance_kb_search to collect annual-report highlights.",
                    "tool_calls": [
                        build_finance_tool_call(BYD_ANNUAL_HIGHLIGHT_QUERY, call_id="call-1"),
                    ],
                },
                {
                    "role": "assistant",
                    "content": "## Annual Report Highlights\n\n| Metric | Value |\n| --- | --- |\n| Revenue | 8039.65 |",
                    "reasoning_content": "I have the tool result and can now produce the final answer.",
                },
            ],
        ) as llm_mock, patch("agent.execute_tool", return_value=tool_payload) as tool_mock:
            answer = agent.run(BYD_ANNUAL_HIGHLIGHT_USER_QUERY)

        self.assertIn("| Metric | Value |", answer or "")
        self.assertEqual(tool_mock.call_count, 1)
        self.assertEqual(llm_mock.call_count, 2)
        self.assertEqual(llm_mock.call_args_list[0][1]["stage"], AGENT_PLANNER_STAGE)
        self.assertEqual(llm_mock.call_args_list[1][1]["stage"], AGENT_FINAL_SYNTHESIS_STAGE)
        assistant_messages = [item for item in agent.last_run_messages if item.get("role") == "assistant"]
        self.assertTrue(
            any(
                item.get("reasoning_content") == "Use finance_kb_search to collect annual-report highlights."
                for item in assistant_messages
            )
        )
        self.assertFalse(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_annual_trend_query_auto_triggers_metric_trend_lookup_when_direct_calls_disabled(self) -> None:
        trend_payload = build_metric_trend_tool_payload(eligible=True)
        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            side_effect=[
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "Call metric_trend_lookup first for the annual-report trend view.",
                    "tool_calls": [
                        build_metric_trend_tool_call(BYD_ANNUAL_TREND_USER_QUERY, call_id="call-1"),
                    ],
                },
                {
                    "role": "assistant",
                    "content": "## Annual Report Trend\n\nTrend summary is ready.",
                    "reasoning_content": "I have the trend payload and can produce the final answer.",
                },
            ],
        ) as llm_mock, patch("agent.execute_tool", return_value=trend_payload) as tool_mock:
            answer = agent.run(BYD_ANNUAL_TREND_USER_QUERY)

        self.assertIn("Annual Report Trend", answer or "")
        self.assertEqual(tool_mock.call_count, 1)
        self.assertEqual(tool_mock.call_args[0][0], "metric_trend_lookup")
        self.assertEqual(llm_mock.call_count, 2)
        self.assertEqual(llm_mock.call_args_list[0][1]["stage"], AGENT_PLANNER_STAGE)
        self.assertEqual(llm_mock.call_args_list[1][1]["stage"], AGENT_FINAL_SYNTHESIS_STAGE)
        assistant_messages = [item for item in agent.last_run_messages if item.get("role") == "assistant"]
        self.assertTrue(all(item.get("reasoning_content") for item in assistant_messages if item.get("tool_calls")))
        self.assertEqual(agent.last_run_trace[0]["tool_name"], "metric_trend_lookup")
        self.assertTrue(agent.last_run_trace[0]["evidence"]["display_only"])
        self.assertFalse(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_ineligible_metric_trend_requires_model_to_emit_real_finance_fallback_call(self) -> None:
        trend_payload = build_metric_trend_tool_payload(eligible=False)
        finance_payload = build_finance_tool_payload(
            question_type="annual_report_highlights",
            answer_text="Annual-report highlights are ready.",
        )
        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            side_effect=[
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "Call metric_trend_lookup first for the annual-report trend view.",
                    "tool_calls": [
                        build_metric_trend_tool_call(BYD_ANNUAL_TREND_USER_QUERY, call_id="call-1"),
                    ],
                },
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "The trend payload was ineligible, so I will call finance_kb_search next.",
                    "tool_calls": [
                        build_finance_tool_call(BYD_ANNUAL_HIGHLIGHT_QUERY, call_id="call-2"),
                    ],
                },
                {
                    "role": "assistant",
                    "content": "## Annual Report Highlights\n\nHighlights are ready.",
                    "reasoning_content": "I have the fallback tool result and can produce the final answer.",
                },
            ],
        ) as llm_mock, patch("agent.execute_tool", side_effect=[trend_payload, finance_payload]) as tool_mock:
            answer = agent.run(BYD_ANNUAL_TREND_USER_QUERY)

        self.assertIn("Annual Report Highlights", answer or "")
        self.assertEqual(tool_mock.call_count, 2)
        self.assertEqual(tool_mock.call_args_list[0][0][0], "metric_trend_lookup")
        self.assertEqual(tool_mock.call_args_list[1][0][0], "finance_kb_search")
        self.assertEqual(tool_mock.call_args_list[1][0][1], BYD_ANNUAL_HIGHLIGHT_QUERY)
        self.assertEqual(llm_mock.call_count, 3)
        self.assertEqual(agent.last_run_trace[0]["tool_name"], "metric_trend_lookup")
        self.assertEqual(agent.last_run_trace[1]["tool_name"], "finance_kb_search")
        self.assertTrue(agent.last_run_trace[0]["evidence"]["display_only"])
        self.assertTrue(
            all(str(item.get("tool_call_id", "")).strip() != "auto-finance-kb-fallback-1" for item in agent.last_run_trace)
        )

    def test_requested_year_unavailable_trend_routes_to_online_annual_then_retries_trend(self) -> None:
        seen_messages: list[list[dict[str, object]]] = []
        responses = [
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "Call metric_trend_lookup first for the annual-report trend view.",
                "tool_calls": [
                    build_metric_trend_tool_call(BYD_2022_ANNUAL_TREND_USER_QUERY, call_id="call-1"),
                ],
            },
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "The missing year should be fetched online first.",
                "tool_calls": [
                    build_online_annual_report_tool_call("比亚迪 2022 年年报", call_id="call-2"),
                ],
            },
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "The report is cached, retry metric_trend_lookup.",
                "tool_calls": [
                    build_metric_trend_tool_call(BYD_2022_ANNUAL_TREND_USER_QUERY, call_id="call-3"),
                ],
            },
            {
                "role": "assistant",
                "content": "## Annual Report Trend\n\nTrend summary now covers 2022-2025.",
                "reasoning_content": "I have the refreshed trend payload and can answer.",
            },
        ]

        def fake_llm_caller(messages, client=None, **kwargs):
            del client, kwargs
            seen_messages.append(messages)
            return responses[len(seen_messages) - 1]

        agent = Agent(client="fake-client", llm_caller=fake_llm_caller)

        with patch(
            "agent.execute_tool",
            side_effect=[
                build_metric_trend_tool_payload(
                    eligible=False,
                    reason="requested_year_unavailable",
                    available_start_year=2023,
                    available_end_year=2025,
                ),
                build_online_annual_report_tool_payload(company_name=BYD_COMPANY, report_year="2022"),
                build_metric_trend_tool_payload(eligible=True, start_year=2022, end_year=2025),
            ],
        ) as tool_mock:
            answer = agent.run(BYD_2022_ANNUAL_TREND_USER_QUERY)

        self.assertIn("Trend summary now covers 2022-2025", answer or "")
        self.assertEqual(tool_mock.call_count, 3)
        self.assertEqual(
            [tool_mock.call_args_list[index][0][0] for index in range(3)],
            ["metric_trend_lookup", "online_annual_report_search", "metric_trend_lookup"],
        )
        self.assertTrue(
            any(
                item.get("role") == "user"
                and "online_annual_report_search" in str(item.get("content", ""))
                and "requested_year_unavailable" in str(item.get("content", ""))
                for item in seen_messages[1]
            )
        )
        self.assertTrue(all(item.get("tool_name") != "finance_kb_search" for item in agent.last_run_trace if item.get("type") == "tool_call"))

    def test_auto_trend_retry_prompts_llm_to_call_metric_trend_lookup(self) -> None:
        seen_messages: list[list[dict[str, object]]] = []
        trend_payload = build_metric_trend_tool_payload(eligible=True)
        responses = [
            {
                "role": "assistant",
                "content": "I can answer this directly without tools.",
                "reasoning_content": "I will summarize directly.",
            },
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "The correction requires a trend tool call first.",
                "tool_calls": [
                    build_metric_trend_tool_call(BYD_ANNUAL_TREND_USER_QUERY, call_id="call-1"),
                ],
            },
            {
                "role": "assistant",
                "content": "## Annual Report Trend\n\nTrend summary is ready.",
                "reasoning_content": "I have the trend payload and can produce the final answer.",
            },
        ]

        def fake_llm_caller(messages, client=None, **kwargs):
            del client, kwargs
            seen_messages.append(messages)
            return responses[len(seen_messages) - 1]

        agent = Agent(client="fake-client", llm_caller=fake_llm_caller)

        with patch("agent.execute_tool", return_value=trend_payload) as tool_mock:
            answer = agent.run(BYD_ANNUAL_TREND_USER_QUERY)

        self.assertIn("Annual Report Trend", answer or "")
        self.assertEqual(len(seen_messages), 3)
        self.assertTrue(
            any(
                item.get("role") == "user" and "metric_trend_lookup" in str(item.get("content", ""))
                for item in seen_messages[1]
            )
        )
        self.assertEqual(tool_mock.call_count, 1)
        self.assertEqual(tool_mock.call_args[0][0], "metric_trend_lookup")

    def test_market_state_query_auto_triggers_market_state_research(self) -> None:
        market_state_payload = build_market_state_tool_payload()
        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            return_value={
                "role": "assistant",
                "content": "",
                "reasoning_content": "Call market_state_research first for the market-state view.",
                "tool_calls": [
                    build_market_state_tool_call(BYD_MARKET_STATE_USER_QUERY, call_id="call-1"),
                ],
            },
        ) as llm_mock, patch("agent.execute_tool", return_value=market_state_payload) as tool_mock:
            answer = agent.run(BYD_MARKET_STATE_USER_QUERY)

        self.assertIn("总体判断", answer or "")
        self.assertEqual(tool_mock.call_count, 1)
        self.assertEqual(tool_mock.call_args[0][0], "market_state_research")
        self.assertEqual(llm_mock.call_count, 1)
        self.assertEqual(agent.last_run_trace[0]["tool_name"], "market_state_research")
        self.assertTrue(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_market_state_retry_prompts_llm_to_call_market_state_research(self) -> None:
        seen_messages: list[list[dict[str, object]]] = []
        market_state_payload = build_market_state_tool_payload()
        responses = [
            {
                "role": "assistant",
                "content": "我先直接给出结论。",
                "reasoning_content": "I will answer directly.",
            },
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "The correction requires market_state_research first.",
                "tool_calls": [
                    build_market_state_tool_call(BYD_MARKET_STATE_USER_QUERY, call_id="call-1"),
                ],
            },
        ]

        def fake_llm_caller(messages, client=None, **kwargs):
            del client, kwargs
            seen_messages.append(messages)
            return responses[len(seen_messages) - 1]

        agent = Agent(client="fake-client", llm_caller=fake_llm_caller)

        with patch("agent.execute_tool", return_value=market_state_payload) as tool_mock:
            answer = agent.run(BYD_MARKET_STATE_USER_QUERY)

        self.assertIn("总体判断", answer or "")
        self.assertEqual(len(seen_messages), 2)
        self.assertTrue(
            any(
                item.get("role") == "user" and "market_state_research" in str(item.get("content", ""))
                for item in seen_messages[1]
            )
        )
        self.assertEqual(tool_mock.call_count, 1)
        self.assertEqual(tool_mock.call_args[0][0], "market_state_research")

    def test_professional_research_query_auto_triggers_professional_research(self) -> None:
        research_payload = build_professional_research_tool_payload()
        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            return_value={
                "role": "assistant",
                "content": "",
                "reasoning_content": "Call professional_research first for the deep-dive research request.",
                "tool_calls": [
                    build_professional_research_tool_call(BYD_PROFESSIONAL_RESEARCH_USER_QUERY, call_id="call-1"),
                ],
            },
        ) as llm_mock, patch("agent.execute_tool", return_value=research_payload) as tool_mock:
            answer = agent.run(BYD_PROFESSIONAL_RESEARCH_USER_QUERY)

        self.assertIn("专业研报分析", answer or "")
        self.assertEqual(tool_mock.call_count, 1)
        self.assertEqual(tool_mock.call_args[0][0], "professional_research")
        self.assertEqual(llm_mock.call_count, 1)
        self.assertEqual(agent.last_run_trace[0]["tool_name"], "professional_research")
        assistant_messages = [item for item in agent.last_run_messages if item.get("role") == "assistant"]
        self.assertTrue(any(item.get("reasoning_content") for item in assistant_messages if item.get("tool_calls")))
        self.assertTrue(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_professional_research_partial_with_render_payload_skips_final_synthesis(self) -> None:
        answer_text = "## 专业研报分析\n\n### 核心观点\n比亚迪报告已生成。"
        research_payload = json.dumps(
            {
                "tool_name": "professional_research",
                "success": True,
                "tool_status": "partial",
                "planner_observation": "比亚迪专业研报分析已完成，部分数据降级。",
                "evidence_payload": {
                    "tool_name": "professional_research",
                    "fact_type": "professional_research",
                    "answer_text": answer_text,
                    "key_facts": ["比亚迪专业研报分析已完成，部分数据降级。"],
                    "citations": [],
                },
                "analysis_payload": {
                    "company_name": BYD_COMPANY,
                    "analysis_type": "专业研报分析",
                    "render_payload": {
                        "analyst_cards": [],
                        "chief_report_card": {"type": "chief_report_card", "title": "比亚迪研报总览"},
                        "chief_report_block": {"type": "chief_report", "sections": []},
                        "display_blocks": [{"type": "research_report_layout"}],
                    },
                },
            },
            ensure_ascii=False,
        )
        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            return_value={
                "role": "assistant",
                "content": "",
                "reasoning_content": "Call professional_research for the deep-dive research request.",
                "tool_calls": [
                    build_professional_research_tool_call(BYD_PROFESSIONAL_RESEARCH_USER_QUERY, call_id="call-1"),
                ],
            },
        ) as llm_mock, patch("agent.execute_tool", return_value=research_payload):
            answer = agent.run(BYD_PROFESSIONAL_RESEARCH_USER_QUERY)

        self.assertIn("比亚迪报告已生成", answer)
        self.assertEqual(llm_mock.call_count, 1)
        self.assertTrue(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_professional_research_auto_trigger_uses_only_professional_tool(self) -> None:
        research_payload = build_professional_research_tool_payload()
        agent = Agent(client="fake-client", max_steps=1)

        with patch.object(
            Agent,
            "_call_llm",
            return_value={
                "role": "assistant",
                "content": "I will gather the research pack and supporting evidence.",
                "reasoning_content": "The request needs professional_research, plus extra source checks.",
                "tool_calls": [
                    build_professional_research_tool_call(BYD_PROFESSIONAL_RESEARCH_USER_QUERY, call_id="call-1"),
                    build_metric_trend_tool_call(BYD_PROFESSIONAL_RESEARCH_USER_QUERY, call_id="call-2"),
                    build_finance_tool_call(BYD_PROFESSIONAL_RESEARCH_USER_QUERY, call_id="call-3"),
                    build_online_annual_report_tool_call(BYD_PROFESSIONAL_RESEARCH_USER_QUERY, call_id="call-4"),
                ],
            },
        ) as llm_mock, patch("agent.execute_tool", return_value=research_payload) as tool_mock:
            answer = agent.run(BYD_PROFESSIONAL_RESEARCH_USER_QUERY)

        self.assertIn("专业研报分析", answer or "")
        self.assertEqual(llm_mock.call_count, 1)
        self.assertEqual([call.args[0] for call in tool_mock.call_args_list], ["professional_research"])
        tool_steps = [item for item in agent.last_run_trace if item.get("type") == "tool_call"]
        self.assertEqual([item["tool_name"] for item in tool_steps], ["professional_research"])
        self.assertTrue(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_professional_research_retry_prompts_llm_to_call_professional_research(self) -> None:
        seen_messages: list[list[dict[str, object]]] = []
        research_payload = build_professional_research_tool_payload()
        responses = [
            {
                "role": "assistant",
                "content": "我先直接给结论。",
                "reasoning_content": "I will answer directly.",
            },
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "The correction requires professional_research first.",
                "tool_calls": [
                    build_professional_research_tool_call(BYD_PROFESSIONAL_RESEARCH_USER_QUERY, call_id="call-1"),
                ],
            },
        ]

        def fake_llm_caller(messages, client=None, **kwargs):
            del client, kwargs
            seen_messages.append(messages)
            return responses[len(seen_messages) - 1]

        agent = Agent(client="fake-client", llm_caller=fake_llm_caller)

        with patch("agent.execute_tool", return_value=research_payload) as tool_mock:
            answer = agent.run(BYD_PROFESSIONAL_RESEARCH_USER_QUERY)

        self.assertIn("专业研报分析", answer or "")
        self.assertEqual(len(seen_messages), 2)
        self.assertTrue(
            any(
                item.get("role") == "user" and "professional_research" in str(item.get("content", ""))
                for item in seen_messages[1]
            )
        )
        self.assertEqual(tool_mock.call_count, 1)
        self.assertEqual(tool_mock.call_args[0][0], "professional_research")

    def test_explicit_mcp_query_auto_triggers_a_share_mcp_research(self) -> None:
        mcp_payload = build_a_share_mcp_tool_payload()
        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            return_value={
                "role": "assistant",
                "content": "",
                "reasoning_content": "Call a_share_mcp_research first for the professional A-share data view.",
                "tool_calls": [
                    build_a_share_mcp_tool_call(BYD_MCP_USER_QUERY, call_id="call-1"),
                ],
            },
        ) as llm_mock, patch("agent.execute_tool", return_value=mcp_payload) as tool_mock:
            answer = agent.run(BYD_MCP_USER_QUERY)

        self.assertIn("1. 技术面", answer or "")
        self.assertEqual(tool_mock.call_count, 1)
        self.assertEqual(tool_mock.call_args[0][0], "a_share_mcp_research")
        self.assertEqual(llm_mock.call_count, 1)
        self.assertEqual(agent.last_run_trace[0]["tool_name"], "a_share_mcp_research")
        self.assertTrue(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_professional_research_beats_a_share_mcp_for_deep_mcp_request(self) -> None:
        research_payload = build_professional_research_tool_payload()
        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            return_value={
                "role": "assistant",
                "content": "",
                "reasoning_content": "Call professional_research first for the deep MCP-backed research request.",
                "tool_calls": [
                    build_professional_research_tool_call(BYD_PROFESSIONAL_MCP_USER_QUERY, call_id="call-1"),
                ],
            },
        ) as llm_mock, patch("agent.execute_tool", return_value=research_payload) as tool_mock:
            answer = agent.run(BYD_PROFESSIONAL_MCP_USER_QUERY)

        self.assertIn("专业研报分析", answer or "")
        self.assertEqual(tool_mock.call_count, 1)
        self.assertEqual(tool_mock.call_args[0][0], "professional_research")
        self.assertEqual(llm_mock.call_count, 1)
        self.assertEqual(agent.last_run_trace[0]["tool_name"], "professional_research")

    def test_agent_default_max_steps_is_six(self) -> None:
        self.assertEqual(Agent(client="fake-client").max_steps, 6)

    def test_forecast_query_does_not_auto_trigger_metric_trend_lookup(self) -> None:
        finance_payload = build_finance_tool_payload(
            question_type="earnings_forecast_highlights",
            answer_text="Forecast highlights",
        )
        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            side_effect=[
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "Use finance_kb_search for the earnings forecast highlights.",
                    "tool_calls": [
                        build_finance_tool_call(BYD_FORECAST_TOPIC_QUERY, call_id="call-1"),
                    ],
                },
                {
                    "role": "assistant",
                    "content": "## Forecast Highlights\n\nForecast highlights",
                },
            ],
        ) as llm_mock, patch("agent.execute_tool", return_value=finance_payload) as tool_mock:
            answer = agent.run(BYD_FORECAST_USER_QUERY)

        self.assertIn("Forecast Highlights", answer or "")
        self.assertEqual(llm_mock.call_count, 2)
        self.assertEqual(tool_mock.call_count, 1)
        self.assertEqual(tool_mock.call_args[0][0], "finance_kb_search")
        self.assertNotEqual(agent.last_run_trace[0]["tool_name"], "metric_trend_lookup")

    def test_direct_metric_query_does_not_auto_trigger_market_state_research(self) -> None:
        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            side_effect=[
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "Use metric_lookup for the direct metric query.",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "type": "function",
                            "function": {
                                "name": "metric_lookup",
                                "arguments": json.dumps({"query": "比亚迪 2025 年营业收入是多少？"}, ensure_ascii=False),
                            },
                        },
                    ],
                },
                {
                    "role": "assistant",
                    "content": "比亚迪 2025 年营业收入为 803964958000.00 元。",
                },
            ],
        ) as llm_mock, patch(
            "agent.execute_tool",
            return_value="比亚迪 2025 年营业收入为 803964958000.00 元。公告原文数值：803,964,958,000.00 元。来源：比亚迪:2025年年度报告 | 2026-03-28 | 第 11 页。",
        ) as tool_mock:
            answer = agent.run("比亚迪 2025 年营业收入是多少？")

        self.assertIn("803964958000.00", answer or "")
        self.assertEqual(llm_mock.call_count, 1)
        self.assertEqual(tool_mock.call_count, 1)
        self.assertEqual(tool_mock.call_args[0][0], "metric_lookup")
        self.assertNotEqual(agent.last_run_trace[0]["tool_name"], "market_state_research")
        self.assertNotEqual(agent.last_run_trace[0]["tool_name"], "professional_research")
        self.assertTrue(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_runtime_prompt_and_tool_definitions_include_professional_research(self) -> None:
        tool_names = [item["function"]["name"] for item in build_openai_tool_definitions()]
        prompt = build_runtime_system_prompt(BYD_PROFESSIONAL_RESEARCH_USER_QUERY)

        self.assertIn("professional_research", tool_names)
        self.assertIn("professional_research", prompt)
        self.assertIn("专业研报", prompt)

    def test_missing_reasoning_content_in_tool_call_message_raises_invalid_request(self) -> None:
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "type": "function",
                                "function": {"name": "calc", "arguments": "{\"expression\": \"1 + 1\"}"},
                            }
                        ],
                    }
                ]
            ),
        )

        with self.assertRaises(RuntimeError) as error_context:
            agent.run("Calculate 1 + 1")

        self.assertEqual(getattr(error_context.exception, "error_kind", ""), "invalid_request")
        self.assertIn("reasoning_content is missing", str(error_context.exception))

    def test_multi_finance_digest_still_uses_planner_when_direct_tool_flag_enabled(self) -> None:
        forecast_payload = build_finance_tool_payload(
            question_type="earnings_forecast_highlights",
            answer_text="Forecast highlights",
        )
        annual_payload = build_finance_tool_payload(
            question_type="annual_report_highlights",
            answer_text="Annual-report highlights",
        )

        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            side_effect=[
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "Collect both topics before writing the final answer.",
                    "tool_calls": [
                        build_finance_tool_call(BYD_FORECAST_TOPIC_QUERY, call_id="call-1"),
                        build_finance_tool_call(BYD_ANNUAL_HIGHLIGHT_QUERY, call_id="call-2"),
                    ],
                },
                {
                    "role": "assistant",
                    "content": "## Topic 1\n- Forecast highlights\n\n## Topic 2\n- Annual-report highlights",
                    "reasoning_content": "I have both tool results and can produce the final answer.",
                },
            ],
        ) as llm_mock, patch("agent.execute_tool", side_effect=[forecast_payload, annual_payload]) as tool_mock:
            answer = agent.run(BYD_MULTI_THEME_USER_QUERY)

        self.assertEqual(tool_mock.call_count, 2)
        self.assertEqual(llm_mock.call_count, 2)
        self.assertEqual(llm_mock.call_args_list[0][1]["stage"], AGENT_PLANNER_STAGE)
        self.assertEqual(llm_mock.call_args_list[1][1]["stage"], AGENT_FINAL_SYNTHESIS_STAGE)
        self.assertIn("Topic 1", answer or "")
        self.assertIn("Topic 2", answer or "")
        self.assertFalse(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_multi_finance_digest_uses_initial_planner_by_default(self) -> None:
        forecast_payload = build_finance_tool_payload(
            question_type="earnings_forecast_highlights",
            answer_text="Forecast highlights",
        )
        annual_payload = build_finance_tool_payload(
            question_type="annual_report_highlights",
            answer_text="Annual-report highlights",
        )

        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            side_effect=[
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "Collect both topics before writing the final answer.",
                    "tool_calls": [
                        build_finance_tool_call(BYD_FORECAST_TOPIC_QUERY, call_id="call-1"),
                        build_finance_tool_call(BYD_ANNUAL_HIGHLIGHT_QUERY, call_id="call-2"),
                    ],
                },
                {
                    "role": "assistant",
                    "content": "## Topic 1\n- Forecast highlights\n\n## Topic 2\n- Annual-report highlights",
                    "reasoning_content": "I have both tool results and can produce the final answer.",
                },
            ],
        ) as llm_mock, patch("agent.execute_tool", side_effect=[forecast_payload, annual_payload]) as tool_mock:
            answer = agent.run(BYD_MULTI_THEME_USER_QUERY)

        self.assertEqual(tool_mock.call_count, 2)
        self.assertEqual(llm_mock.call_count, 2)
        self.assertEqual(llm_mock.call_args_list[0][1]["stage"], AGENT_PLANNER_STAGE)
        self.assertEqual(llm_mock.call_args_list[1][1]["stage"], AGENT_FINAL_SYNTHESIS_STAGE)
        self.assertIn("Topic 1", answer or "")
        self.assertIn("Topic 2", answer or "")
        self.assertEqual(len(agent.last_run_trace), 3)
        self.assertFalse(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_metric_and_annual_summary_still_uses_planner_when_direct_tool_flag_enabled(self) -> None:
        finance_payload = build_finance_tool_payload(
            question_type="annual_report_highlights",
            answer_text="Operating focus: storage and overseas business.",
        )

        def tool_side_effect(tool_name: str, tool_input: str) -> str:
            if tool_name == "table_metric_lookup":
                return f"{EVE_COMPANY} 2025 deduct-non-recurring net profit is 31.20."
            self.assertEqual(tool_name, "finance_kb_search")
            self.assertEqual(tool_input, EVE_ANNUAL_HIGHLIGHT_QUERY)
            return finance_payload

        agent = Agent(client="fake-client")
        with patch.object(
            Agent,
            "_call_llm",
            side_effect=[
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "Fetch the table metric and annual highlights before writing the summary.",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "type": "function",
                            "function": {
                                "name": "table_metric_lookup",
                                "arguments": json.dumps({"query": EVE_TABLE_METRIC_QUERY}, ensure_ascii=False),
                            },
                        },
                        build_finance_tool_call(EVE_ANNUAL_HIGHLIGHT_QUERY, call_id="call-2"),
                    ],
                },
                {
                    "role": "assistant",
                    "content": (
                        "## Core Conclusion\n\n| Metric | Value |\n| --- | --- |\n| Deducted net profit | 31.20 |\n\n"
                        "## Operating Focus\n\n- Storage and overseas business"
                    ),
                    "reasoning_content": "I have both tool results and can produce the final answer.",
                },
            ],
        ), patch("agent.execute_tool", side_effect=tool_side_effect) as tool_mock:
            answer = agent.run(EVE_METRIC_AND_ANNUAL_USER_QUERY)

        self.assertIn("Deducted net profit", answer or "")
        self.assertEqual(tool_mock.call_count, 2)
        self.assertFalse(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_partial_success_returns_degraded_answer_when_final_synthesis_fails(self) -> None:
        forecast_payload = build_finance_tool_payload(
            question_type="earnings_forecast_highlights",
            answer_text="Forecast highlights",
        )

        agent = Agent(client="fake-client")

        with patch.object(
            Agent,
            "_call_llm",
            side_effect=[
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "Collect both topics before writing the final answer.",
                    "tool_calls": [
                        build_finance_tool_call(BYD_FORECAST_TOPIC_QUERY, call_id="call-1"),
                        build_finance_tool_call(BYD_ANNUAL_HIGHLIGHT_QUERY, call_id="call-2"),
                    ],
                },
                RuntimeError("provider down"),
            ],
        ), patch(
            "agent.execute_tool",
            side_effect=[forecast_payload, RuntimeError("timeout")],
        ):
            answer = agent.run(BYD_MULTI_THEME_USER_QUERY)

        self.assertIn("Forecast highlights", answer or "")
        self.assertTrue(answer)
        self.assertTrue(agent.last_run_trace[-1]["degraded_answer"])
        self.assertTrue(agent.last_run_trace[-1]["partial_success"])
        self.assertEqual(agent.last_run_trace[-1]["failed_tool_count"], 1)
        self.assertEqual(agent.last_run_trace[-1]["error_text"], "provider down")
        self.assertEqual(agent.last_run_trace[-1]["stage"], AGENT_FINAL_SYNTHESIS_STAGE)
        self.assertEqual(agent.last_run_trace[-1]["provider"], KIMI_PROVIDER_NAME)
        self.assertEqual(agent.last_run_trace[-1]["failure_details"]["error_text"], "provider down")
        self.assertEqual(agent.last_run_trace[-1]["failure_details"]["stage"], AGENT_FINAL_SYNTHESIS_STAGE)

    def test_should_use_single_tool_fast_path_rejects_followup_metric_payload(self) -> None:
        run_trace = [
            {
                "type": "tool_call",
                "tool_name": "metric_lookup",
                "assistant_content": "",
                "evidence": {
                    "structured_payload": json.loads(
                        build_followup_tool_payload(
                            tool_name="metric_lookup",
                            planner_observation="阳光电源 2023 年未找到 营业收入 的结构化记录。如需联网补抓年报，请先调用 online_annual_report_search。",
                        )
                    ),
                },
            }
        ]

        self.assertFalse(should_use_single_tool_fast_path("阳光电源 2023 年营业收入是多少？", run_trace))

    def test_should_use_single_tool_fast_path_allows_successful_metric_payload(self) -> None:
        run_trace = [
            {
                "type": "tool_call",
                "tool_name": "metric_lookup",
                "assistant_content": "",
                "evidence": {
                    "structured_payload": {
                        "tool_name": "metric_lookup",
                        "success": True,
                        "tool_status": "ok",
                        "planner_observation": "比亚迪 2025 年营业收入为803964958000.00 元。",
                        "evidence_payload": {
                            "tool_name": "metric_lookup",
                            "answer_text": "比亚迪 2025 年营业收入为803964958000.00 元。",
                            "citations": [],
                        },
                    },
                },
            }
        ]

        self.assertTrue(should_use_single_tool_fast_path("比亚迪 2025 年营业收入是多少？", run_trace))

    def test_successful_single_metric_lookup_still_uses_fast_path(self) -> None:
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "先查结构化指标。",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "type": "function",
                                "function": {
                                    "name": "metric_lookup",
                                    "arguments": json.dumps({"query": "比亚迪 2025 年营业收入"}, ensure_ascii=False),
                                },
                            },
                        ],
                    },
                ]
            ),
        )

        with patch(
            "agent.execute_tool",
            return_value="比亚迪 2025 年营业收入为803964958000.00 元。公告原文数值：803,964,958,000.00 元。来源：2025年年度报告 | 2026-03-28 | 第 11 页。",
        ):
            answer = agent.run("比亚迪 2025 年营业收入是多少？")

        self.assertIn("比亚迪 2025 年营业收入为803964958000.00 元。", answer or "")
        self.assertTrue(agent.last_run_trace[-1]["final_synthesis_skipped"])

    def test_pre_router_enforces_online_first_then_retries_preferred_local_tool(self) -> None:
        annual_payload = build_finance_tool_payload(
            question_type="annual_report_highlights",
            answer_text="比亚迪 2025 年年报重点包括动力电池业务进展和海外布局。",
        )
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "先试试本地年报摘要。",
                        "tool_calls": [
                            build_finance_tool_call("比亚迪 2025 年年报重点", call_id="call-1"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "按控制器要求先联网获取官方年报。",
                        "tool_calls": [
                            build_online_annual_report_tool_call("比亚迪 2025 年年报", call_id="call-2"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "联网成功后回到本地摘要工具。",
                        "tool_calls": [
                            build_finance_tool_call("比亚迪 2025 年年报重点", call_id="call-3"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "比亚迪 2025 年年报重点包括动力电池业务进展和海外布局。",
                        "reasoning_content": "现在我已经有了最终答案。",
                    },
                ]
            ),
        )

        with patch(
            "agent.execute_tool",
            side_effect=[
                build_online_annual_report_tool_payload(company_name=BYD_COMPANY, report_year="2025"),
                annual_payload,
            ],
        ) as tool_mock:
            answer = agent.run("请联网获取官方比亚迪 2025 年年报重点是什么？")

        self.assertIn("动力电池业务进展", answer or "")
        self.assertEqual(
            [call.args[0] for call in tool_mock.call_args_list],
            ["online_annual_report_search", "finance_kb_search"],
        )
        self.assertEqual(agent.last_run_trace[0]["router_primary_tool"], "online_annual_report_search")
        self.assertEqual(agent.last_run_trace[0]["router_online_policy"], "online_first")
        self.assertEqual(agent.last_run_trace[1]["network_policy_action"], "retry_local_tool")
        self.assertTrue(
            any(
                item.get("role") == "user" and "Pre-router decision" in str(item.get("content", ""))
                for item in agent.last_run_messages
            )
        )

    def test_pre_router_abstain_blocks_tool_calls_and_allows_direct_answer(self) -> None:
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "先联网看看。",
                        "tool_calls": [
                            build_online_annual_report_tool_call("比亚迪 2025 年年报", call_id="call-1"),
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "这个问题属于股价行情，不在当前公告问答范围内。",
                        "reasoning_content": "这是非公告类问题，直接解释限制。",
                    },
                ]
            ),
        )

        with patch("agent.execute_tool") as tool_mock:
            answer = agent.run("比亚迪股价最新走势如何？")

        self.assertIn("股价行情", answer or "")
        tool_mock.assert_not_called()
        self.assertEqual(agent.last_run_trace[-1]["router_route_status"], "abstain")
        self.assertEqual(agent.last_run_trace[-1]["router_reason_code"], "non_announcement_query")

    def test_parallel_safe_tool_calls_execute_concurrently(self) -> None:
        agent = Agent(
            client="fake-client",
            llm_caller=scripted_llm_caller_factory(
                [
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "Call both metric lookups in parallel.",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "type": "function",
                                "function": {
                                    "name": "metric_lookup",
                                    "arguments": json.dumps(
                                        {"query": "\u6bd4\u4e9a\u8fea 2025 \u5e74\u8425\u4e1a\u6536\u5165\u662f\u591a\u5c11\uff1f"},
                                        ensure_ascii=False,
                                    ),
                                },
                            },
                            {
                                "id": "call-2",
                                "type": "function",
                                "function": {
                                    "name": "metric_lookup",
                                    "arguments": json.dumps(
                                        {"query": "\u6bd4\u4e9a\u8fea 2025 \u5e74\u5f52\u6bcd\u51c0\u5229\u6da6\u662f\u591a\u5c11\uff1f"},
                                        ensure_ascii=False,
                                    ),
                                },
                            },
                        ],
                    },
                    {
                        "role": "assistant",
                        "content": "Both metrics are available.",
                    },
                ]
            ),
        )

        start_times: list[float] = []
        lock = threading.Lock()

        def slow_tool(tool_name: str, tool_input: str) -> str:
            self.assertEqual(tool_name, "metric_lookup")
            with lock:
                start_times.append(time.perf_counter())
            time.sleep(0.12)
            return "Revenue is 8039.65" if "\u8425\u4e1a\u6536\u5165" in tool_input else "Parent net profit is 326.19"

        started_at = time.perf_counter()
        with patch("agent.execute_tool", side_effect=slow_tool):
            answer = agent.run("Query two metrics separately")
        elapsed = time.perf_counter() - started_at

        self.assertEqual(answer, "Both metrics are available.")
        self.assertEqual(len(start_times), 2)
        self.assertLess(max(start_times) - min(start_times), 0.08)
        self.assertLess(elapsed, 0.23)
        self.assertTrue(all(item.get("parallel_group_latency") is not None for item in agent.last_run_trace[:2]))


if __name__ == "__main__":
    unittest.main()
