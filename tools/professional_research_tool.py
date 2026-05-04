"""Backend wrapper for professional multi-analyst research."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from finance.a_share_mcp_client import (
    MCP_ANALYSIS_SOURCE,
    MCP_STATUS_DISABLED,
    MCP_STATUS_NOT_CONFIGURED,
    MCP_STATUS_PARTIAL,
    build_professional_research_report,
)
from finance.a_share_mcp.data_text import _strip_professional_public_qa_noise
from finance.a_share_mcp.output_chief import _build_professional_public_chief_report
from finance.stage2_config import STAGE1_STOCK_POOL
from tools.finance_tool_common import company_scope_error, find_company_mentions


OUT_OF_SCOPE_KEYWORDS = ["买入", "卖出", "持有", "目标价", "投资建议", "仓位"]
MARKET_WIDE_KEYWORDS = ["大盘", "指数", "全市场", "板块"]
TOOL_NAME = "professional_research"


def _build_empty_render_payload() -> Dict[str, Any]:
    return {
        "analyst_cards": [],
        "chief_report_card": {},
        "chief_report_block": {},
        "cards": [],
        "display_blocks": [],
    }


def _reverse_stock_pool() -> Dict[str, str]:
    return {company_name: stock_code for stock_code, company_name in STAGE1_STOCK_POOL.items()}


def _build_ineligible_payload(query: str, company_name: str, tool_status: str, message: str) -> str:
    return json.dumps(
        {
            "tool_name": TOOL_NAME,
            "success": False,
            "tool_status": tool_status,
            "planner_observation": message,
            "evidence_payload": {
                "tool_name": TOOL_NAME,
                "answer_text": message,
                "key_facts": [message],
                "citations": [],
            },
            "analysis_payload": {
                "company_name": company_name,
                "stock_code": "",
                "latest_trading_date": "",
                "analysis_timeframe": "",
                "analysis_source": MCP_ANALYSIS_SOURCE,
                "analysis_type": "professional_research",
                "chief_report": {"summary": "", "sections": []},
                "analyst_outputs": [],
                "render_payload": _build_empty_render_payload(),
            },
            "query": str(query or "").strip(),
        },
        ensure_ascii=False,
    )


def _build_answer_text(payload: Dict[str, Any]) -> str:
    chief_report = _build_professional_public_chief_report(
        dict(payload.get("chief_report") or {}),
        company_name=str(payload.get("company_name", "")).strip(),
    )
    lines: List[str] = []
    summary = str(chief_report.get("summary", "")).strip()
    if summary:
        lines.extend([summary, ""])
    for index, section in enumerate(chief_report.get("sections") or [], start=1):
        lines.extend(
            [
                "{}. {}".format(index, str(section.get("title", "")).strip()),
                str(section.get("body", "")).strip(),
                "",
            ]
        )
    lines.append("以上内容属于专业数据增强结果，不构成投资建议。")
    return "\n".join(line for line in lines if line is not None).strip()


def _sanitize_public_markdown_value(value: str) -> str:
    return "\n".join(
        _strip_professional_public_qa_noise(line) if line.strip() else ""
        for line in str(value or "").strip().splitlines()
    ).strip()


def _sanitize_public_render_value(value: Any, *, key_name: str = "", preserve_markdown: bool = False) -> Any:
    if isinstance(value, str):
        if key_name == "source_report_markdown":
            return value
        return _sanitize_public_markdown_value(value) if preserve_markdown else _strip_professional_public_qa_noise(value)
    if isinstance(value, list):
        return [_sanitize_public_render_value(item, key_name=key_name, preserve_markdown=preserve_markdown) for item in value]
    if isinstance(value, dict):
        return {
            key: _sanitize_public_render_value(
                item,
                key_name=key,
                preserve_markdown=key == "report_markdown",
            )
            for key, item in value.items()
            if key not in {"debug_payload", "prompt", "raw_llm_text", "raw_payload"}
        }
    return value


def _sanitize_public_analysis_payload(payload: Dict[str, Any], render_payload: Dict[str, Any]) -> Dict[str, Any]:
    debug_keys = {"professional_research_debug", "debug_payload", "prompt", "raw_llm_text", "raw_payload"}

    def sanitize_value(value: Any) -> Any:
        if isinstance(value, list):
            return [sanitize_value(item) for item in value]
        if isinstance(value, dict):
            return {key: sanitize_value(item) for key, item in value.items() if key not in debug_keys}
        return value

    analysis_payload = sanitize_value(dict(payload))
    analysis_payload["render_payload"] = sanitize_value(render_payload)
    return analysis_payload


def _build_public_render_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    company_name = str(payload.get("company_name", "")).strip()
    chief_report = _build_professional_public_chief_report(
        dict(payload.get("chief_report") or {}),
        company_name=company_name,
    )
    internal_render_payload = dict(payload.get("render_payload") or {})
    analyst_cards = _sanitize_public_render_value(list(internal_render_payload.get("analyst_cards") or []))
    chief_report_card = _sanitize_public_render_value(dict(internal_render_payload.get("chief_report_card") or {}))
    chief_report_block = _sanitize_public_render_value(dict(internal_render_payload.get("chief_report_block") or {}))
    conflict_adjudication_summary = []
    for item in list(internal_render_payload.get("conflict_adjudication_summary") or []):
        if not isinstance(item, dict):
            continue
        sanitized_item = dict(_sanitize_public_render_value(dict(item)) or {})
        conflict_item = {
            "conflict_id": str(sanitized_item.get("conflict_id", "")).strip(),
            "severity": str(sanitized_item.get("severity", "")).strip(),
            "adjudication_status": str(sanitized_item.get("adjudication_status", "")).strip(),
            "decision": _strip_professional_public_qa_noise(str(sanitized_item.get("decision", "")).strip()),
            "impacted_analyst_roles": [
                _strip_professional_public_qa_noise(str(role).strip())
                for role in list(sanitized_item.get("impacted_analyst_roles") or [])
                if _strip_professional_public_qa_noise(str(role).strip())
            ],
            "impacted_section_keys": [
                _strip_professional_public_qa_noise(str(section_key).strip())
                for section_key in list(sanitized_item.get("impacted_section_keys") or [])
                if _strip_professional_public_qa_noise(str(section_key).strip())
            ],
        }
        for optional_key in ("parties", "resolution", "impacted_sections"):
            if sanitized_item.get(optional_key):
                conflict_item[optional_key] = sanitized_item[optional_key]
        conflict_adjudication_summary.append(conflict_item)
    return {
        "analyst_cards": analyst_cards,
        "chief_report_card": chief_report_card,
        "chief_report_block": chief_report_block,
        "conflict_adjudication_summary": conflict_adjudication_summary,
        "cards": [
            {
                "type": "professional_research_summary",
                "title": "{} 专业研报分析".format(company_name),
                "summary": chief_report["summary"],
            },
            chief_report_card,
            *analyst_cards,
        ],
        "display_blocks": [chief_report_block],
    }


def _build_public_latency_breakdown(payload: Dict[str, Any]) -> Dict[str, Any]:
    debug_payload = dict(payload.get("professional_research_debug") or {})
    raw_breakdown = dict(debug_payload.get("latency_breakdown") or {})

    def numeric_seconds(section: Dict[str, Any], key: str) -> float:
        value = section.get(key, 0.0)
        return round(max(0.0, float(value if isinstance(value, (int, float)) else 0.0)), 3)

    data_collection = dict(raw_breakdown.get("data_collection") or {})
    analysts = dict(raw_breakdown.get("analysts") or {})
    chief = dict(raw_breakdown.get("chief") or {})
    return {
        "data_collection": {
            "target_seconds": numeric_seconds(data_collection, "target_seconds"),
            "event_seconds": numeric_seconds(data_collection, "event_seconds"),
            "peers_seconds": numeric_seconds(data_collection, "peers_seconds"),
        },
        "analysts": {
            "fundamental_seconds": numeric_seconds(analysts, "fundamental_seconds"),
            "valuation_seconds": numeric_seconds(analysts, "valuation_seconds"),
            "expectation_seconds": numeric_seconds(analysts, "expectation_seconds"),
            "trading_seconds": numeric_seconds(analysts, "trading_seconds"),
        },
        "chief": {
            "step1_seconds": numeric_seconds(chief, "step1_seconds"),
            "step2_seconds": numeric_seconds(chief, "step2_seconds"),
            "step2_repair_seconds": numeric_seconds(chief, "step2_repair_seconds"),
            "step3_seconds": numeric_seconds(chief, "step3_seconds"),
            "step3_repair_seconds": numeric_seconds(chief, "step3_repair_seconds"),
        },
        "render_seconds": numeric_seconds(raw_breakdown, "render_seconds"),
    }


def professional_research(query: str) -> str:
    if not isinstance(query, str):
        return _build_ineligible_payload("", "", "invalid_query", "专业研报分析失败，原因：查询内容必须是字符串。")

    cleaned_query = query.strip()
    if not cleaned_query:
        return _build_ineligible_payload("", "", "empty_query", "专业研报分析失败，原因：查询内容不能为空。")

    mentions = find_company_mentions(cleaned_query)
    company_name = mentions[0] if mentions else ""

    if any(keyword in cleaned_query for keyword in OUT_OF_SCOPE_KEYWORDS):
        return _build_ineligible_payload(
            cleaned_query,
            company_name,
            "out_of_scope",
            "专业研报分析仅提供研究型结论，不提供买卖建议、目标价或仓位建议。",
        )

    if len(mentions) > 1:
        return _build_ineligible_payload(
            cleaned_query,
            company_name,
            "company_scope_invalid",
            "专业研报分析当前仅支持股票池内单一公司，请在问题中明确一个公司。",
        )
    if any(keyword in cleaned_query for keyword in MARKET_WIDE_KEYWORDS) and not mentions:
        return _build_ineligible_payload(
            cleaned_query,
            "",
            "scope_not_supported",
            "专业研报分析当前仅支持股票池内单公司，不支持指数、板块或全市场扫描。",
        )

    scope_error = company_scope_error(cleaned_query)
    if scope_error:
        return _build_ineligible_payload(cleaned_query, company_name, "company_scope_invalid", scope_error)

    stock_code = _reverse_stock_pool().get(company_name, "")
    try:
        backend_payload = build_professional_research_report(company_name, stock_code)
    except Exception as exc:
        return _build_ineligible_payload(
            cleaned_query,
            company_name,
            "runtime_error",
            "专业研报分析当前暂时不可用：{}。".format(str(exc).strip() or "unknown_professional_research_error"),
        )

    tool_status = str(backend_payload.get("status", "")).strip() or "unknown"
    if tool_status not in {"ok", MCP_STATUS_PARTIAL}:
        if tool_status == MCP_STATUS_DISABLED:
            message = "A 股 MCP 增强当前未启用；请先在 .env 中开启 A_SHARE_MCP_ENABLED=1 后再试。"
        elif tool_status == MCP_STATUS_NOT_CONFIGURED:
            message = "A 股 MCP sidecar 尚未安装完成，请先准备 vendor/a-share-mcp 运行环境。"
        else:
            message = "专业研报分析当前暂时不可用：{}。".format(
                str(backend_payload.get("error_text", "")).strip() or "unknown_professional_research_error"
            )
        backend_analysis_payload = _sanitize_public_analysis_payload(backend_payload, _build_empty_render_payload())
        return json.dumps(
            {
                "tool_name": TOOL_NAME,
                "success": False,
                "tool_status": tool_status,
                "planner_observation": message,
                "evidence_payload": {
                    "tool_name": TOOL_NAME,
                    "answer_text": message,
                    "key_facts": [message],
                    "citations": [],
                },
                "analysis_payload": backend_analysis_payload,
                "query": cleaned_query,
            },
            ensure_ascii=False,
        )

    planner_observation = (
        "{} 已结合 {} 生成多分析师专业研报；最新交易日 {}，分析窗口 {}。".format(
            company_name,
            MCP_ANALYSIS_SOURCE,
            backend_payload.get("latest_trading_date") or "未返回",
            backend_payload.get("analysis_timeframe") or "未返回",
        )
    )
    public_render_payload = _build_public_render_payload(backend_payload)
    backend_analysis_payload = _sanitize_public_analysis_payload(backend_payload, public_render_payload)
    result = {
        "tool_name": TOOL_NAME,
        "success": True,
        "tool_status": tool_status,
        "latency_breakdown": _build_public_latency_breakdown(backend_payload),
        "planner_observation": planner_observation,
        "evidence_payload": {
            "tool_name": TOOL_NAME,
            "answer_text": _build_answer_text(backend_payload),
            "key_facts": [
                planner_observation,
                "数据来源：{}".format(MCP_ANALYSIS_SOURCE),
            ],
            "citations": [],
        },
        "analysis_payload": backend_analysis_payload,
        "query": cleaned_query,
    }
    return json.dumps(result, ensure_ascii=False)
