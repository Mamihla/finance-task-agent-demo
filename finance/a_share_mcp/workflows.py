"""Runtime and workflow implementation for the vendored A-share MCP sidecar."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import asynccontextmanager
import json
import os
import re
import time
from functools import lru_cache
from statistics import median
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
import requests
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Sequence

from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters

from finance.announcement_fetcher import extract_announcement_id, fetch_notice_detail, fetch_notice_list
from finance.finance_rag import call_finance_llm
from finance.chief_report_chain import ChiefReportChainError, run_chief_report_chain
from finance.a_share_mcp_transport import is_transport_cleanup_race, stdio_client_windows_safe
from finance.a_share_mcp.contracts import (
    AShareMCPDependencies,
    MCPToolCall,
    MCP_ANALYSIS_SOURCE,
    MCP_STATUS_OK,
    MCP_STATUS_PARTIAL,
    MCP_STATUS_TEMPORARY_FAILURE,
    PROFESSIONAL_RESEARCH_ANALYSIS_TYPE,
    PROFESSIONAL_RESEARCH_ANALYST_ORDER,
    PROFESSIONAL_RESEARCH_EVENT_DETAIL_CONCURRENCY,
    PROFESSIONAL_RESEARCH_EVENT_LIST_CONCURRENCY,
    PROFESSIONAL_RESEARCH_EVENT_LIST_SYMBOLS,
    PROFESSIONAL_RESEARCH_EVENT_LLM_CONCURRENCY,
    PROFESSIONAL_RESEARCH_LLM_TIMEOUT_SECONDS,
)
from finance.a_share_mcp.data_events import (
    _build_event_forecast_facts,
    _company_name_is_unknown,
    _normalize_event_fact_payload,
    _sort_announcement_records_desc,
)
from finance.a_share_mcp.data_facts import (
    _build_dimension_payload,
    _build_fallback_sell_side_sections,
    _build_financial_facts,
    _build_forecast_facts,
    _build_market_facts_from_snapshots,
    _build_overlay_response,
    _build_research_facts,
    _extract_technical_summary,
    _infer_summary_tone,
)
from finance.a_share_mcp.data_metrics import (
    _build_historical_window,
    _build_recent_trading_window,
    _compute_period_change,
    _parse_float,
    _parse_timeframe_bounds,
    _pick_first_present,
    _round_optional,
)
from finance.a_share_mcp.data_professional import (
    _build_comparable_depth_meta,
    _build_professional_valuation_derived_metrics,
    _classify_comparable_peer_type,
    _derive_professional_analyst_data_packages,
    _normalize_comparable_companies,
    _peer_snapshot_has_comparable_metrics,
    _resolve_controlled_professional_peer_candidates,
    _resolve_professional_company_name,
)
from finance.a_share_mcp.data_snapshots import (
    _build_balance_data_snapshot,
    _build_dupont_data_snapshot,
    _build_fundamental_snapshot,
    _build_growth_data_snapshot,
    _build_market_and_valuation_snapshots,
    _build_price_series,
    _build_profit_data_snapshot,
    _build_profit_growth_reference_snapshot,
    _build_profit_metrics_snapshot,
    _build_technical_snapshot,
    _merge_profit_data_snapshots,
    _normalize_kline_rows,
    _overlay_profit_metrics_on_fundamental_snapshot,
    _parse_year_and_quarter,
)
from finance.a_share_mcp.data_text import _extract_json_object, _parse_tool_table_rows
from finance.a_share_mcp.output_analyst import (
    _build_fallback_professional_analyst_output,
    _build_professional_analyst_debug_payload,
    _build_professional_analyst_fallback_result,
    _normalize_professional_analyst_output,
    _professional_analyst_output_is_usable,
)
from finance.a_share_mcp.output_chief import (
    _build_fallback_chief_report,
    _build_prompt_chaining_chief_report,
    _flatten_step3_sections_to_report_text,
    _validate_chief_report_output,
)
from finance.a_share_mcp.output_public_text import (
    _normalize_rendered_sections,
    _normalize_report_summary,
    _section_excerpt,
)
from finance.a_share_mcp.output_quality import _classify_runtime_exception, _failed_tool_result
from finance.a_share_mcp.prompts_analysts import _build_professional_analyst_prompt
from finance.a_share_mcp.prompts_chief import _build_chief_input_digest
from finance.a_share_mcp.prompts_events import _build_event_notice_extraction_prompt
from finance.a_share_mcp.prompts_writer import _build_sell_side_writer_prompt
from finance.a_share_mcp.render_payload import _build_professional_render_payload
from finance.a_share_mcp.config import _ensure_a_share_mcp_env_loaded, load_a_share_mcp_config
from finance.a_share_mcp.runtime import AShareMCPRuntimeClient, _build_default_dependencies




def _run_chief_report_chain(
    analyst_outputs: Dict[str, Dict[str, Any]],
    *,
    llm_client: Callable[..., Dict[str, Any]] | None = None,
    chief_chain_runner: Callable[[Dict[str, Dict[str, Any]]], Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    import finance.chief_report_chain as chief_report_chain_module

    resolved_llm_client = llm_client or call_finance_llm
    resolved_chief_chain_runner = chief_chain_runner or run_chief_report_chain
    original_call_finance_llm = chief_report_chain_module.call_finance_llm
    chief_report_chain_module.call_finance_llm = resolved_llm_client
    try:
        return resolved_chief_chain_runner(analyst_outputs)
    finally:
        chief_report_chain_module.call_finance_llm = original_call_finance_llm










def _call_professional_research_llm(
    prompt: str,
    *,
    llm_client: Callable[..., Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    resolved_llm_client = llm_client or call_finance_llm
    try:
        return resolved_llm_client(prompt, timeout_seconds=PROFESSIONAL_RESEARCH_LLM_TIMEOUT_SECONDS)
    except TypeError:
        return resolved_llm_client(prompt)


def _round_latency_seconds(seconds: float) -> float:
    return round(max(0.0, float(seconds or 0.0)), 3)


def _empty_professional_latency_breakdown() -> Dict[str, Any]:
    return {
        "data_collection": {
            "target_seconds": 0.0,
            "event_seconds": 0.0,
            "peers_seconds": 0.0,
        },
        "analysts": {
            "fundamental_seconds": 0.0,
            "valuation_seconds": 0.0,
            "expectation_seconds": 0.0,
            "trading_seconds": 0.0,
        },
        "chief": {
            "step1_seconds": 0.0,
            "step2_seconds": 0.0,
            "step2_repair_seconds": 0.0,
            "step3_seconds": 0.0,
            "step3_repair_seconds": 0.0,
        },
        "render_seconds": 0.0,
    }


def _professional_analyst_latency_key(analyst_role: str) -> str:
    mapping = {
        "基本面分析师": "fundamental_seconds",
        "估值/同业分析师": "valuation_seconds",
        "预期差/事件分析师": "expectation_seconds",
        "交易面分析师": "trading_seconds",
    }
    return mapping.get(str(analyst_role or "").strip(), "")


def _extract_professional_chief_latency_breakdown(chief_chain_debug: Dict[str, Any]) -> Dict[str, float]:
    chief_latency = dict(_empty_professional_latency_breakdown()["chief"])
    raw_breakdown = dict(chief_chain_debug.get("latency_breakdown") or {})
    if raw_breakdown:
        for key in chief_latency:
            chief_latency[key] = _round_latency_seconds(raw_breakdown.get(key, 0.0))
        return chief_latency

    trace_mapping = {
        "step1_trace": ("step1_seconds", ""),
        "step2_trace": ("step2_seconds", "step2_repair_seconds"),
        "step3_trace": ("step3_seconds", "step3_repair_seconds"),
    }
    for trace_key, (seconds_key, repair_key) in trace_mapping.items():
        trace = dict(chief_chain_debug.get(trace_key) or {})
        chief_latency[seconds_key] = _round_latency_seconds(trace.get("latency_seconds", 0.0))
        if repair_key:
            chief_latency[repair_key] = _round_latency_seconds(trace.get("repair_latency_seconds", 0.0))
    return chief_latency




def _fetch_notice_detail_with_fresh_session(
    announcement_id: str,
    detail_config: SimpleNamespace,
    *,
    notice_detail_fetcher: Callable[..., Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    resolved_notice_detail_fetcher = notice_detail_fetcher or fetch_notice_detail
    with requests.Session() as session:
        return resolved_notice_detail_fetcher(announcement_id, session, detail_config)


def _call_event_notice_extraction_llm(
    prompt: str,
    timeout_seconds: float,
    *,
    llm_client: Callable[..., Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    resolved_llm_client = llm_client or call_finance_llm
    try:
        return resolved_llm_client(prompt, timeout_seconds=timeout_seconds)
    except TypeError:
        return resolved_llm_client(prompt)


async def _collect_recent_announcement_event_facts(
    stock_code: str,
    latest_trading_date: str,
    *,
    request_timeout_seconds: float,
    dependencies: AShareMCPDependencies | None = None,
) -> Dict[str, Any]:
    resolved_dependencies = dependencies or _build_default_dependencies()
    normalized_code = str(stock_code or "").strip()
    stock_digits = normalized_code.split(".")[-1] if "." in normalized_code else normalized_code
    event_facts: List[Dict[str, Any]] = []
    event_risks: List[str] = []
    records: List[Dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()
    try:
        end_date = datetime.strptime(str(latest_trading_date or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return {"event_facts": [], "forecast_facts": [], "event_risks": []}

    start_date = end_date - timedelta(days=29)
    list_fetch_semaphore = asyncio.Semaphore(PROFESSIONAL_RESEARCH_EVENT_LIST_CONCURRENCY)

    async def fetch_notice_list_for_day(symbol: str, current_date_text: str) -> List[Dict[str, Any]]:
        async with list_fetch_semaphore:
            try:
                return await asyncio.to_thread(
                    resolved_dependencies.notice_list_fetcher,
                    symbol,
                    current_date_text,
                )
            except Exception:
                return []

    list_tasks: List[asyncio.Task[List[Dict[str, Any]]]] = []
    for offset in range((end_date - start_date).days + 1):
        current_date = end_date - timedelta(days=offset)
        current_date_text = current_date.strftime("%Y%m%d")
        for symbol in PROFESSIONAL_RESEARCH_EVENT_LIST_SYMBOLS:
            list_tasks.append(asyncio.create_task(fetch_notice_list_for_day(symbol, current_date_text)))

    day_record_batches = await asyncio.gather(*list_tasks) if list_tasks else []
    for day_records in day_record_batches:
        for record in day_records:
            if str(record.get("stock_code", "")).zfill(6) != stock_digits:
                continue
            dedupe_key = (
                str(record.get("announcement_date", "")).strip(),
                str(record.get("announcement_title", "")).strip(),
                str(record.get("detail_url", "")).strip(),
            )
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)
            records.append({**record, "announcement_id": extract_announcement_id(str(record.get("detail_url", "")).strip())})

    sorted_records = _sort_announcement_records_desc(records)
    if not sorted_records:
        return {"event_facts": [], "forecast_facts": [], "event_risks": []}

    detail_config = SimpleNamespace(request_timeout_seconds=max(float(request_timeout_seconds), 10.0))
    detail_fetch_semaphore = asyncio.Semaphore(PROFESSIONAL_RESEARCH_EVENT_DETAIL_CONCURRENCY)
    llm_semaphore = asyncio.Semaphore(PROFESSIONAL_RESEARCH_EVENT_LLM_CONCURRENCY)
    llm_timeout_seconds = max(float(request_timeout_seconds), PROFESSIONAL_RESEARCH_LLM_TIMEOUT_SECONDS)

    async def extract_event_fact(record: Dict[str, Any]) -> tuple[Dict[str, Any] | None, List[str]]:
        announcement_title = str(record.get("announcement_title", "")).strip() or "未命名公告"
        local_risks: List[str] = []
        try:
            async with detail_fetch_semaphore:
                detail_payload = await asyncio.to_thread(
                    _fetch_notice_detail_with_fresh_session,
                    str(record.get("announcement_id", "")).strip(),
                    detail_config,
                    notice_detail_fetcher=resolved_dependencies.notice_detail_fetcher,
                )
        except Exception:
            local_risks.append("公告《{}》正文获取失败，未纳入预期差判断。".format(announcement_title))
            return None, local_risks

        notice_content = str(detail_payload.get("notice_content", "")).strip()
        if not notice_content:
            local_risks.append("公告《{}》正文为空，未纳入预期差判断。".format(announcement_title))
            return None, local_risks

        prompt = _build_event_notice_extraction_prompt(
            announcement_title,
            str(record.get("announcement_date", "")).strip(),
            str(record.get("announcement_type_raw", "")).strip(),
            notice_content,
        )
        async with llm_semaphore:
            try:
                llm_result = await asyncio.to_thread(
                    _call_event_notice_extraction_llm,
                    prompt,
                    llm_timeout_seconds,
                    llm_client=resolved_dependencies.llm_client,
                )
            except Exception:
                local_risks.append("公告《{}》结构化提取失败，未纳入预期差判断。".format(announcement_title))
                return None, local_risks

        if not llm_result.get("success"):
            local_risks.append("公告《{}》结构化提取失败，未纳入预期差判断。".format(announcement_title))
            return None, local_risks

        llm_payload = _extract_json_object(str(llm_result.get("answer", "")))
        if not llm_payload:
            local_risks.append("公告《{}》结构化提取失败，未纳入预期差判断。".format(announcement_title))
            return None, local_risks

        return _normalize_event_fact_payload(record, detail_payload, llm_payload), local_risks

    extraction_results = await asyncio.gather(*(extract_event_fact(record) for record in sorted_records))
    for event_fact, local_risks in extraction_results:
        event_risks.extend(local_risks)
        if event_fact:
            event_facts.append(event_fact)

    if sorted_records and not event_facts:
        event_risks.append("近30天已发现公告，但结构化提取失败，未纳入预期差判断。")

    deduped_risks: List[str] = []
    seen_risks: set[str] = set()
    for item in event_risks:
        item_text = str(item or "").strip()
        if not item_text or item_text in seen_risks:
            continue
        seen_risks.add(item_text)
        deduped_risks.append(item_text)

    return {
        "event_facts": event_facts,
        "forecast_facts": _build_event_forecast_facts(event_facts),
        "event_risks": deduped_risks[:4],
    }




def render_sell_side_mcp_report(
    research_facts: Dict[str, List[str]],
    *,
    llm_client: Callable[..., Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    fallback_sections = _build_fallback_sell_side_sections(research_facts)
    fallback_summary = _infer_summary_tone(research_facts)
    prompt = _build_sell_side_writer_prompt(research_facts)
    resolved_llm_client = llm_client or call_finance_llm
    llm_result = resolved_llm_client(prompt)
    if not llm_result.get("success"):
        return {
            "summary": fallback_summary,
            "sections": fallback_sections,
            "writer_mode": "fallback",
        }

    payload = _extract_json_object(llm_result.get("answer", ""))
    summary = _normalize_report_summary(str(payload.get("summary", "")).strip(), fallback_summary)
    sections = _normalize_rendered_sections(payload.get("sections"))
    if not summary or not sections:
        return {
            "summary": fallback_summary,
            "sections": fallback_sections,
            "writer_mode": "fallback",
        }
    return {
        "summary": summary,
        "sections": sections,
        "writer_mode": "llm",
    }




class AShareMCPClient(AShareMCPRuntimeClient):
    """Synchronous wrapper around a stdio MCP sidecar."""











    def build_market_state_overlay(self, company_name: str, stock_code: str) -> Dict[str, Any]:
        base_result = self.call_tools(
            [
                MCPToolCall(name="normalize_stock_code", arguments={"code": stock_code}),
                MCPToolCall(name="get_latest_trading_date", arguments={}),
                MCPToolCall(name="get_market_analysis_timeframe", arguments={"period": "recent"}),
            ]
        )
        if base_result["status"] != MCP_STATUS_OK:
            return _build_overlay_response(
                status=base_result["status"],
                mcp_enhanced=False,
                error_text=base_result["error_text"],
            )

        tool_results = base_result["tool_results"]
        normalized_code_result = tool_results.get("normalize_stock_code") or {}
        latest_trading_date_result = tool_results.get("get_latest_trading_date") or {}
        analysis_timeframe_result = tool_results.get("get_market_analysis_timeframe") or {}
        if (
            normalized_code_result.get("status") != MCP_STATUS_OK
            or latest_trading_date_result.get("status") != MCP_STATUS_OK
            or analysis_timeframe_result.get("status") != MCP_STATUS_OK
        ):
            return _build_overlay_response(
                status=MCP_STATUS_TEMPORARY_FAILURE,
                mcp_enhanced=False,
                error_text=(
                    normalized_code_result.get("error_text")
                    or latest_trading_date_result.get("error_text")
                    or analysis_timeframe_result.get("error_text")
                    or "A-share MCP 基础工具调用失败。"
                ),
            )

        normalized_code = str(normalized_code_result.get("text", "")).strip()
        if not normalized_code:
            return _build_overlay_response(
                status=MCP_STATUS_TEMPORARY_FAILURE,
                mcp_enhanced=False,
                error_text="A-share MCP 基础工具返回空股票代码。",
                latest_trading_date=str(latest_trading_date_result.get("text", "")).strip(),
                analysis_timeframe=str(analysis_timeframe_result.get("text", "")).strip(),
            )
        latest_trading_date = str(latest_trading_date_result.get("text", "")).strip()
        analysis_timeframe = str(analysis_timeframe_result.get("text", "")).strip()
        history_start_date, history_end_date = _build_historical_window(latest_trading_date)
        timeframe_start_date, timeframe_end_date = _parse_timeframe_bounds(analysis_timeframe, latest_trading_date)

        market_result = self._call_isolated_tool(
            "get_historical_k_data",
            {
                "code": normalized_code,
                "start_date": history_start_date,
                "end_date": history_end_date,
                "frequency": "d",
                "adjust_flag": "2",
                "fields": [
                    "date",
                    "code",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                    "amount",
                    "turn",
                    "pctChg",
                    "peTTM",
                    "pbMRQ",
                ],
                "format": "json",
            },
            timeout_seconds=self.config.detail_timeout_seconds,
        )
        supplemental_analysis_result = self._call_isolated_tool(
            "get_stock_analysis",
            {"code": normalized_code, "analysis_type": "comprehensive"},
            timeout_seconds=self.config.detail_timeout_seconds,
        )
        financial_result = self._call_isolated_tool(
            "get_fina_indicator",
            {
                "code": normalized_code,
                "start_date": history_start_date,
                "end_date": history_end_date,
            },
            timeout_seconds=self.config.detail_timeout_seconds,
        )
        forecast_result = self._call_isolated_tool(
            "get_forecast_report",
            {
                "code": normalized_code,
                "start_date": history_start_date,
                "end_date": history_end_date,
            },
            timeout_seconds=self.config.detail_timeout_seconds,
        )
        missing_data: List[str] = []
        missing_tools: List[str] = []
        missing_data_by_dimension: Dict[str, List[str]] = {
            "market": [],
            "fundamental": [],
            "forecast": [],
            "supplemental_analysis": [],
        }
        dimension_status: Dict[str, str] = {
            "market": MCP_STATUS_PARTIAL,
            "fundamental": MCP_STATUS_PARTIAL,
            "forecast": MCP_STATUS_PARTIAL,
            "supplemental_analysis": MCP_STATUS_PARTIAL,
        }
        market_facts: List[str] = []
        financial_facts: List[str] = []
        forecast_facts: List[str] = []
        technical_snapshot: Dict[str, Any] = {}
        market_snapshot: Dict[str, Any] = {}
        valuation_snapshot: Dict[str, Any] = {}
        fundamental_snapshot: Dict[str, Any] = {"quarters": []}

        kline_rows = _normalize_kline_rows(_parse_tool_table_rows(str(market_result.get("text", ""))))
        if kline_rows:
            dimension_status["market"] = MCP_STATUS_OK
            technical_snapshot = _build_technical_snapshot(kline_rows)
        else:
            missing_data.append("MCP 原始行情数据暂未返回稳定结果。")
            missing_tools.append("get_historical_k_data")
            missing_data_by_dimension["market"].append("get_historical_k_data")

        financial_rows = _parse_tool_table_rows(str(financial_result.get("text", "")))
        if financial_result.get("status") == MCP_STATUS_OK:
            fundamental_snapshot = _build_fundamental_snapshot(financial_rows)
            financial_facts = _build_financial_facts(str(financial_result.get("text", "")))
        if fundamental_snapshot.get("quarters"):
            dimension_status["fundamental"] = MCP_STATUS_OK
        else:
            missing_data.append("MCP 财务指标汇总暂未返回稳定结果。")
            missing_tools.append("get_fina_indicator")
            missing_data_by_dimension["fundamental"].append("get_fina_indicator")

        if kline_rows:
            market_snapshot, valuation_snapshot = _build_market_and_valuation_snapshots(kline_rows, fundamental_snapshot)

        supplemental_summary = ""
        if supplemental_analysis_result.get("status") == MCP_STATUS_OK:
            supplemental_summary = _extract_technical_summary(str(supplemental_analysis_result.get("text", "")))
        if supplemental_summary:
            dimension_status["supplemental_analysis"] = MCP_STATUS_OK
        else:
            missing_data.append("MCP 技术分析补充暂未返回稳定结果。")
            missing_tools.append("get_stock_analysis")
            missing_data_by_dimension["supplemental_analysis"].append("get_stock_analysis")

        if market_snapshot or technical_snapshot:
            market_facts = _build_market_facts_from_snapshots(
                technical_snapshot,
                market_snapshot,
                valuation_snapshot,
                supplemental_summary,
            )

        if forecast_result.get("status") == MCP_STATUS_OK:
            forecast_facts = _build_forecast_facts(str(forecast_result.get("text", "")))
        if forecast_facts:
            dimension_status["forecast"] = MCP_STATUS_OK
        else:
            missing_data.append("MCP 业绩预告补充暂未返回稳定结果。")
            missing_tools.append("get_forecast_report")
            missing_data_by_dimension["forecast"].append("get_forecast_report")

        research_facts = _build_research_facts(
            company_name,
            normalized_code,
            latest_trading_date,
            analysis_timeframe,
            market_facts=market_facts,
            financial_facts=financial_facts,
            forecast_facts=forecast_facts,
            event_facts=[],
            missing_data=missing_data,
        )
        dimension_payloads = {
            "market": _build_dimension_payload(
                "get_historical_k_data",
                dimension_status["market"],
                error_text=market_result.get("error_text", ""),
                technical_snapshot=technical_snapshot,
                market_snapshot=market_snapshot,
                valuation_snapshot=valuation_snapshot,
            ),
            "fundamental": _build_dimension_payload(
                "get_fina_indicator",
                dimension_status["fundamental"],
                error_text=financial_result.get("error_text", ""),
                fundamental_snapshot=fundamental_snapshot,
            ),
            "forecast": _build_dimension_payload(
                "get_forecast_report",
                dimension_status["forecast"],
                error_text=forecast_result.get("error_text", ""),
                forecast_facts=forecast_facts,
            ),
            "supplemental_analysis": _build_dimension_payload(
                "get_stock_analysis",
                dimension_status["supplemental_analysis"],
                error_text=supplemental_analysis_result.get("error_text", ""),
                summary=supplemental_summary,
            ),
        }
        series_window = {
            "history_start_date": history_start_date,
            "history_end_date": history_end_date,
            "timeframe_start_date": timeframe_start_date,
            "timeframe_end_date": timeframe_end_date,
            "kline_points": len(kline_rows),
            "fundamental_quarters": len(fundamental_snapshot.get("quarters") or []),
        }
        if not financial_facts and not forecast_facts:
            return _build_overlay_response(
                status=MCP_STATUS_TEMPORARY_FAILURE,
                mcp_enhanced=False,
                company_name=company_name,
                stock_code=normalized_code,
                latest_trading_date=latest_trading_date,
                analysis_timeframe=analysis_timeframe,
                missing_data=missing_data,
                mcp_runtime_status=MCP_STATUS_TEMPORARY_FAILURE,
                mcp_missing_tools=sorted(set(missing_tools)),
                error_text=(
                    financial_result.get("error_text")
                    or forecast_result.get("error_text")
                    or market_result.get("error_text")
                    or supplemental_analysis_result.get("error_text")
                    or "MCP 增强结果当前不可用。"
                ),
                technical_snapshot=technical_snapshot,
                market_snapshot=market_snapshot,
                valuation_snapshot=valuation_snapshot,
                fundamental_snapshot=fundamental_snapshot,
                dimension_payloads=dimension_payloads,
                dimension_status=dimension_status,
                missing_data_by_dimension=missing_data_by_dimension,
                series_window=series_window,
            )
        rendered_report = render_sell_side_mcp_report(
            research_facts,
            llm_client=self.dependencies.llm_client,
        )
        sections = list(rendered_report.get("sections") or [])
        mcp_analysis_summary = str(rendered_report.get("summary", "")).strip() or _infer_summary_tone(research_facts)
        financial_excerpt = _section_excerpt(sections, "财务质量与盈利能力")
        forecast_excerpt = _section_excerpt(sections, "业绩预告与经营信号")
        overlay_status = MCP_STATUS_OK if not missing_tools else MCP_STATUS_PARTIAL

        return _build_overlay_response(
            status=overlay_status,
            mcp_enhanced=True,
            company_name=company_name,
            stock_code=normalized_code,
            enhancement_source=MCP_ANALYSIS_SOURCE,
            latest_trading_date=latest_trading_date,
            analysis_timeframe=analysis_timeframe,
            mcp_analysis_summary=mcp_analysis_summary,
            technical_excerpt=_section_excerpt(sections, "市场表现与交易特征"),
            financial_excerpt=financial_excerpt,
            forecast_excerpt=forecast_excerpt,
            sections=sections,
            research_facts=research_facts,
            writer_mode=str(rendered_report.get("writer_mode", "")).strip(),
            missing_data=missing_data,
            mcp_runtime_status=overlay_status,
            mcp_missing_tools=sorted(set(missing_tools)),
            technical_snapshot=technical_snapshot,
            market_snapshot=market_snapshot,
            valuation_snapshot=valuation_snapshot,
            fundamental_snapshot=fundamental_snapshot,
            dimension_payloads=dimension_payloads,
            dimension_status=dimension_status,
            missing_data_by_dimension=missing_data_by_dimension,
            series_window=series_window,
        )

    def build_single_company_research(self, company_name: str, stock_code: str, *, analysis_type: str = "comprehensive") -> Dict[str, Any]:
        overlay = self.build_market_state_overlay(company_name, stock_code)
        resolved_status = str(overlay.get("mcp_runtime_status", overlay.get("status", MCP_STATUS_OK))).strip() or MCP_STATUS_OK
        if resolved_status not in {MCP_STATUS_OK, MCP_STATUS_PARTIAL} or not overlay.get("mcp_enhanced"):
            return {
                "status": resolved_status,
                "company_name": company_name,
                "stock_code": "",
                "latest_trading_date": "",
                "analysis_timeframe": "",
                "analysis_source": MCP_ANALYSIS_SOURCE,
                "analysis_type": analysis_type,
                "sections": [],
                "mcp_runtime_status": overlay.get("mcp_runtime_status", resolved_status),
                "mcp_missing_tools": list(overlay.get("mcp_missing_tools") or []),
                "error_text": overlay.get("error_text", ""),
            }

        sections = list(overlay.get("sections") or [])

        return {
            "status": resolved_status,
            "company_name": company_name,
            "stock_code": overlay["stock_code"],
            "latest_trading_date": overlay["latest_trading_date"],
            "analysis_timeframe": overlay["analysis_timeframe"],
            "analysis_source": MCP_ANALYSIS_SOURCE,
            "analysis_type": analysis_type,
            "sections": sections,
            "mcp_runtime_status": overlay.get("mcp_runtime_status", resolved_status),
            "mcp_missing_tools": list(overlay.get("mcp_missing_tools") or []),
            "error_text": "",
        }

    def _build_failed_professional_research_context(
        self,
        company_name: str,
        *,
        status: str,
        error_text: str,
        stock_code: str = "",
        latest_trading_date: str = "",
        analysis_timeframe: str = "",
        mcp_missing_tools: Sequence[str] | None = None,
        retry_count: int = 0,
        error_kind: str = "",
    ) -> Dict[str, Any]:
        return {
            "status": status,
            "company_name": company_name,
            "stock_code": stock_code,
            "latest_trading_date": latest_trading_date,
            "analysis_timeframe": analysis_timeframe,
            "analysis_source": MCP_ANALYSIS_SOURCE,
            "analysis_type": PROFESSIONAL_RESEARCH_ANALYSIS_TYPE,
            "mcp_runtime_status": status,
            "mcp_missing_tools": list(mcp_missing_tools or []),
            "analyst_data_packages": {},
            "comparable_companies": [],
            "research_facts": {},
            "snapshots": {},
            "company_profile": {},
            "error_text": error_text,
            "professional_research_runtime": {
                "status": status,
                "error_text": error_text,
                "error_kind": error_kind,
                "retry_count": retry_count,
            },
        }

    def _build_professional_research_context(self, company_name: str, stock_code: str) -> Dict[str, Any]:
        runtime_status = self.get_runtime_status()
        if runtime_status["status"] != MCP_STATUS_OK:
            return self._build_failed_professional_research_context(
                company_name,
                status=runtime_status["status"],
                error_text=runtime_status["error_text"],
                error_kind=runtime_status["status"],
            )

        last_error_text = ""
        last_error_kind = ""
        for attempt_index in range(2):
            try:
                context_payload = asyncio.run(self._collect_professional_research_context_async(company_name, stock_code))
                runtime_payload = dict(context_payload.get("professional_research_runtime") or {})
                context_payload["professional_research_runtime"] = {
                    "status": str(runtime_payload.get("status", context_payload.get("status", MCP_STATUS_OK))).strip() or MCP_STATUS_OK,
                    "error_text": str(runtime_payload.get("error_text", "")).strip(),
                    "error_kind": str(runtime_payload.get("error_kind", "")).strip(),
                    "retry_count": attempt_index,
                }
                return context_payload
            except Exception as exc:
                error_meta = _classify_runtime_exception(exc)
                last_error_text = str(error_meta.get("error_text", "")).strip()
                last_error_kind = str(error_meta.get("error_kind", "")).strip()
                if error_meta.get("retryable") and attempt_index < 1:
                    continue
                return self._build_failed_professional_research_context(
                    company_name,
                    status=MCP_STATUS_TEMPORARY_FAILURE,
                    error_text=last_error_text or "unknown_mcp_error",
                    error_kind=last_error_kind,
                    retry_count=attempt_index,
                )

        return self._build_failed_professional_research_context(
            company_name,
            status=MCP_STATUS_TEMPORARY_FAILURE,
            error_text=last_error_text or "unknown_mcp_error",
            error_kind=last_error_kind,
            retry_count=1,
        )

    async def _collect_professional_research_context_async(self, company_name: str, stock_code: str) -> Dict[str, Any]:
        data_collection_latency = dict(_empty_professional_latency_breakdown()["data_collection"])
        target_started = time.perf_counter()
        async with self._open_mcp_session() as session:
            base_result = await self._call_tools_with_session(
                session,
                [
                    MCPToolCall(name="normalize_stock_code", arguments={"code": stock_code}),
                    MCPToolCall(name="get_latest_trading_date", arguments={}),
                    MCPToolCall(name="get_market_analysis_timeframe", arguments={"period": "recent"}),
                ],
                timeout_seconds=self.config.timeout_seconds,
            )

            normalized_code_result = base_result.get("normalize_stock_code") or {}
            latest_trading_date_result = base_result.get("get_latest_trading_date") or {}
            analysis_timeframe_result = base_result.get("get_market_analysis_timeframe") or {}
            if (
                normalized_code_result.get("status") != MCP_STATUS_OK
                or latest_trading_date_result.get("status") != MCP_STATUS_OK
                or analysis_timeframe_result.get("status") != MCP_STATUS_OK
            ):
                return self._build_failed_professional_research_context(
                    company_name,
                    status=MCP_STATUS_TEMPORARY_FAILURE,
                    error_text=(
                        str(normalized_code_result.get("error_text", "")).strip()
                        or str(latest_trading_date_result.get("error_text", "")).strip()
                        or str(analysis_timeframe_result.get("error_text", "")).strip()
                        or "A-share MCP 基础工具调用失败。"
                    ),
                    error_kind="base_tools_failed",
                )

            normalized_code = str(normalized_code_result.get("text", "")).strip()
            latest_trading_date = str(latest_trading_date_result.get("text", "")).strip()
            analysis_timeframe = str(analysis_timeframe_result.get("text", "")).strip()
            if not normalized_code:
                return self._build_failed_professional_research_context(
                    company_name,
                    status=MCP_STATUS_TEMPORARY_FAILURE,
                    error_text="A-share MCP 基础工具返回空股票代码。",
                    latest_trading_date=latest_trading_date,
                    analysis_timeframe=analysis_timeframe,
                    error_kind="normalized_code_missing",
                )

            history_start_date, history_end_date = _build_historical_window(latest_trading_date, lookback_days=240)
            market_history_start_date = "2023-01-01"
            peer_history_start_date, peer_history_end_date = _build_historical_window(latest_trading_date, lookback_days=160)
            peer_detail_timeout_seconds = max(self.config.detail_timeout_seconds, 90.0)
            detail_results = await self._call_tools_with_session(
                session,
                [
                    MCPToolCall(
                        name="get_historical_k_data",
                        arguments={
                            "code": normalized_code,
                            "start_date": market_history_start_date,
                            "end_date": history_end_date,
                            "frequency": "d",
                            "adjust_flag": "2",
                            "fields": ["date", "code", "open", "high", "low", "close", "volume", "amount", "turn", "pctChg", "peTTM", "pbMRQ"],
                            "format": "json",
                        },
                    ),
                    MCPToolCall(
                        name="get_fina_indicator",
                        arguments={"code": normalized_code, "start_date": history_start_date, "end_date": history_end_date},
                    ),
                    MCPToolCall(
                        name="get_forecast_report",
                        arguments={"code": normalized_code, "start_date": history_start_date, "end_date": history_end_date},
                    ),
                    MCPToolCall(
                        name="get_stock_basic_info",
                        arguments={"code": normalized_code, "fields": ["code", "code_name", "industry", "listingDate"], "format": "json"},
                    ),
                    MCPToolCall(
                        name="get_stock_industry",
                        arguments={"code": normalized_code, "date": latest_trading_date, "limit": 8, "format": "json"},
                    ),
                ],
                timeout_seconds=max(self.config.detail_timeout_seconds, 90.0),
            )
            market_result = detail_results.get("get_historical_k_data") or _failed_tool_result("get_historical_k_data", "missing_tool_result")
            financial_result = detail_results.get("get_fina_indicator") or _failed_tool_result("get_fina_indicator", "missing_tool_result")
            forecast_result = detail_results.get("get_forecast_report") or _failed_tool_result("get_forecast_report", "missing_tool_result")
            basic_info_result = detail_results.get("get_stock_basic_info") or _failed_tool_result("get_stock_basic_info", "missing_tool_result")
            industry_result = detail_results.get("get_stock_industry") or _failed_tool_result("get_stock_industry", "missing_tool_result")

            missing_data: List[str] = []
            missing_tools: List[str] = []
            technical_snapshot: Dict[str, Any] = {}
            market_snapshot: Dict[str, Any] = {}
            valuation_snapshot: Dict[str, Any] = {}
            fundamental_snapshot: Dict[str, Any] = {"quarters": []}
            fundamental_direct_data: Dict[str, Any] = {
                "profit_data": None,
                "profit_metrics": None,
                "dupont_data": None,
                "balance_data": None,
                "growth_data": None,
            }
            company_profile: Dict[str, Any] = {}

            kline_rows = _normalize_kline_rows(_parse_tool_table_rows(str(market_result.get("text", ""))))
            latest_valuation_kline_rows: List[Dict[str, Any]] = []
            latest_technical_kline_rows: List[Dict[str, Any]] = []
            if not kline_rows:
                missing_tools.append("get_historical_k_data")
                missing_data.append("MCP 原始行情数据暂未返回稳定结果。")

            financial_rows = _parse_tool_table_rows(str(financial_result.get("text", "")))
            if financial_rows:
                fundamental_snapshot = _build_fundamental_snapshot(financial_rows)
            else:
                missing_tools.append("get_fina_indicator")
                missing_data.append("MCP 财务指标汇总暂未返回稳定结果。")

            latest_period = str(fundamental_snapshot.get("latest_period", "")).strip()
            year_and_quarter = _parse_year_and_quarter(latest_period)
            latest_profit_reference: Dict[str, Any] | None = None
            prior_profit_reference: Dict[str, Any] | None = None
            if year_and_quarter is not None:
                latest_year, latest_quarter = year_and_quarter
                profit_snapshots: List[Dict[str, Any]] = []
                for quarter_payload in list(fundamental_snapshot.get("quarters") or []):
                    quarter_period = str(quarter_payload.get("period", "")).strip()
                    quarter_ref = _parse_year_and_quarter(quarter_period)
                    if quarter_ref is None:
                        continue
                    quarter_year, quarter_number = quarter_ref
                    profit_result = await self._call_tool_with_session(
                        session,
                        "get_profit_data",
                        {"code": normalized_code, "year": quarter_year, "quarter": quarter_number, "format": "json"},
                        timeout_seconds=max(self.config.detail_timeout_seconds, 90.0),
                    )
                    if profit_result.get("status") == MCP_STATUS_OK:
                        profit_snapshot = _build_profit_data_snapshot(
                            str(profit_result.get("text", "")),
                            quarter_period,
                        )
                        if profit_snapshot:
                            profit_snapshots.append(profit_snapshot)
                        if quarter_period == latest_period:
                            latest_profit_reference = _build_profit_growth_reference_snapshot(
                                str(profit_result.get("text", "")),
                                latest_period,
                            )
                            fundamental_direct_data["profit_metrics"] = _build_profit_metrics_snapshot(
                                str(profit_result.get("text", "")),
                                latest_period,
                            )
                if profit_snapshots:
                    fundamental_direct_data["profit_data"] = _merge_profit_data_snapshots(
                        profit_snapshots,
                        latest_period,
                    )
                if latest_quarter == 4:
                    previous_year = str(int(latest_year) - 1)
                    prior_period = "{}Q4".format(previous_year)
                    prior_profit_result = await self._call_tool_with_session(
                        session,
                        "get_profit_data",
                        {"code": normalized_code, "year": previous_year, "quarter": 4, "format": "json"},
                        timeout_seconds=max(self.config.detail_timeout_seconds, 90.0),
                    )
                    if prior_profit_result.get("status") == MCP_STATUS_OK:
                        prior_profit_reference = _build_profit_growth_reference_snapshot(
                            str(prior_profit_result.get("text", "")),
                            prior_period,
                        )
                dupont_result = await self._call_tool_with_session(
                    session,
                    "get_dupont_data",
                    {"code": normalized_code, "year": latest_year, "quarter": latest_quarter, "format": "json"},
                    timeout_seconds=max(self.config.detail_timeout_seconds, 90.0),
                )
                balance_result = await self._call_tool_with_session(
                    session,
                    "get_balance_data",
                    {"code": normalized_code, "year": latest_year, "quarter": latest_quarter, "format": "json"},
                    timeout_seconds=max(self.config.detail_timeout_seconds, 90.0),
                )
                if dupont_result.get("status") == MCP_STATUS_OK:
                    fundamental_direct_data["dupont_data"] = _build_dupont_data_snapshot(
                        str(dupont_result.get("text", "")),
                        latest_period,
                    )
                if balance_result.get("status") == MCP_STATUS_OK:
                    fundamental_direct_data["balance_data"] = _build_balance_data_snapshot(
                        str(balance_result.get("text", "")),
                        latest_period,
                    )
                fundamental_snapshot = _overlay_profit_metrics_on_fundamental_snapshot(
                    fundamental_snapshot,
                    dict(fundamental_direct_data.get("profit_metrics") or {}),
                )

            if kline_rows:
                latest_technical_start_date, latest_technical_end_date = _build_recent_trading_window(
                    latest_trading_date,
                    lookback_days=120,
                )
                latest_technical_result = await self._call_tool_with_session(
                    session,
                    "get_historical_k_data",
                    {
                        "code": normalized_code,
                        "start_date": latest_technical_start_date,
                        "end_date": latest_technical_end_date,
                        "frequency": "d",
                        "adjust_flag": "2",
                        "fields": ["date", "code", "close", "volume"],
                        "format": "json",
                    },
                    timeout_seconds=max(self.config.detail_timeout_seconds, 90.0),
                )
                latest_technical_kline_rows = _normalize_kline_rows(
                    _parse_tool_table_rows(str(latest_technical_result.get("text", "")))
                )
                technical_snapshot = _build_technical_snapshot(latest_technical_kline_rows or kline_rows)
                trading_price_series = _build_price_series(latest_technical_kline_rows or kline_rows, limit=20)

                latest_valuation_start_date, latest_valuation_end_date = _build_recent_trading_window(
                    latest_trading_date,
                    lookback_days=14,
                )
                latest_valuation_result = await self._call_tool_with_session(
                    session,
                    "get_historical_k_data",
                    {
                        "code": normalized_code,
                        "start_date": latest_valuation_start_date,
                        "end_date": latest_valuation_end_date,
                        "frequency": "d",
                        "adjust_flag": "2",
                        "fields": ["date", "code", "close", "volume", "amount", "turn", "pctChg", "peTTM", "pbMRQ"],
                        "format": "json",
                    },
                    timeout_seconds=max(self.config.detail_timeout_seconds, 90.0),
                )
                latest_valuation_kline_rows = _normalize_kline_rows(
                    _parse_tool_table_rows(str(latest_valuation_result.get("text", "")))
                )
                market_snapshot, valuation_snapshot = _build_market_and_valuation_snapshots(
                    kline_rows,
                    fundamental_snapshot,
                    latest_valuation_kline_rows,
                )
            if latest_profit_reference or prior_profit_reference:
                fundamental_direct_data["growth_data"] = _build_growth_data_snapshot(
                    latest_profit_reference,
                    prior_profit_reference,
                    valuation_snapshot.get("latest_pe_ttm"),
                )

            financial_facts = _build_financial_facts(str(financial_result.get("text", ""))) if financial_rows else []
            data_collection_latency["target_seconds"] = _round_latency_seconds(time.perf_counter() - target_started)
            event_started = time.perf_counter()
            event_summary = await _collect_recent_announcement_event_facts(
                normalized_code,
                latest_trading_date,
                request_timeout_seconds=max(self.config.detail_timeout_seconds, 45.0),
                dependencies=self.dependencies,
            )
            data_collection_latency["event_seconds"] = _round_latency_seconds(time.perf_counter() - event_started)
            event_facts = list(event_summary.get("event_facts") or [])
            forecast_facts = list(event_summary.get("forecast_facts") or [])
            missing_data.extend(str(item).strip() for item in list(event_summary.get("event_risks") or []) if str(item).strip())

            basic_info_rows = _parse_tool_table_rows(str(basic_info_result.get("text", "")))
            if basic_info_rows:
                row = basic_info_rows[0]
                company_profile = {
                    "code": str(_pick_first_present(row, ["code"]) or normalized_code).strip(),
                    "code_name": str(_pick_first_present(row, ["code_name", "codeName", "name"]) or company_name).strip(),
                    "industry": str(_pick_first_present(row, ["industry"]) or "").strip(),
                    "listing_date": str(_pick_first_present(row, ["listingDate", "listing_date"]) or "").strip(),
                }

            industry_rows = _parse_tool_table_rows(str(industry_result.get("text", "")))
            industry_name = str(company_profile.get("industry", "")).strip()
            if industry_rows:
                industry_row = industry_rows[0]
                industry_name = str(
                    _pick_first_present(industry_row, ["industry", "industry_name", "industryName"]) or industry_name
                ).strip()
                if not company_profile:
                    company_profile = {
                        "code": str(_pick_first_present(industry_row, ["code"]) or normalized_code).strip(),
                        "code_name": str(_pick_first_present(industry_row, ["code_name", "codeName", "name"]) or company_name).strip(),
                        "industry": industry_name,
                        "listing_date": "",
                    }
                else:
                    company_profile["industry"] = industry_name

            peers_started = time.perf_counter()
            comparable_companies: List[Dict[str, Any]] = []
            comparable_codes: set[str] = set()

            async def build_peer_snapshot(
                peer_code: str,
                peer_name: str,
                peer_industry: str,
                peer_type: str = "",
            ) -> Dict[str, Any]:
                peer_snapshot = {
                    "code": peer_code,
                    "name": peer_name,
                    "industry": peer_industry,
                    "peer_type": str(peer_type or "").strip(),
                    "pe_ttm": None,
                    "pb_mrq": None,
                    "roe_avg": None,
                    "change_20d": None,
                }
                peer_kline_result = await self._call_tool_with_session(
                    session,
                    "get_historical_k_data",
                    {
                        "code": peer_code,
                        "start_date": peer_history_start_date,
                        "end_date": peer_history_end_date,
                        "frequency": "d",
                        "adjust_flag": "2",
                        "fields": ["date", "close", "pctChg", "peTTM", "pbMRQ"],
                        "format": "json",
                    },
                    timeout_seconds=peer_detail_timeout_seconds,
                )
                peer_kline_rows = _normalize_kline_rows(_parse_tool_table_rows(str(peer_kline_result.get("text", ""))))
                if peer_kline_rows:
                    closes = [float(row["close"]) for row in peer_kline_rows if row.get("close") is not None]
                    peer_snapshot["pe_ttm"] = _parse_float(peer_kline_rows[-1].get("pe_ttm"))
                    peer_snapshot["pb_mrq"] = _parse_float(peer_kline_rows[-1].get("pb_mrq"))
                    peer_snapshot["change_20d"] = _round_optional(_compute_period_change(closes, 20), 4)

                peer_fina_result = await self._call_tool_with_session(
                    session,
                    "get_fina_indicator",
                    {"code": peer_code, "start_date": peer_history_start_date, "end_date": peer_history_end_date},
                    timeout_seconds=peer_detail_timeout_seconds,
                )
                peer_fina_snapshot = _build_fundamental_snapshot(_parse_tool_table_rows(str(peer_fina_result.get("text", ""))))
                latest_quarter = next(iter(peer_fina_snapshot.get("quarters") or []), {})
                latest_period = str(peer_fina_snapshot.get("latest_period", "")).strip() or str(latest_quarter.get("period", "")).strip()
                direct_profit_metrics = None
                peer_year_and_quarter = _parse_year_and_quarter(latest_period)
                if peer_year_and_quarter is not None:
                    peer_year, peer_quarter = peer_year_and_quarter
                    peer_profit_result = await self._call_tool_with_session(
                        session,
                        "get_profit_data",
                        {"code": peer_code, "year": peer_year, "quarter": peer_quarter, "format": "json"},
                        timeout_seconds=peer_detail_timeout_seconds,
                    )
                    if peer_profit_result.get("status") == MCP_STATUS_OK:
                        direct_profit_metrics = _build_profit_metrics_snapshot(
                            str(peer_profit_result.get("text", "")),
                            latest_period,
                        )
                peer_snapshot["roe_avg"] = (
                    _parse_float(direct_profit_metrics.get("roe_avg"))
                    if isinstance(direct_profit_metrics, dict) and direct_profit_metrics.get("roe_avg") is not None
                    else _parse_float(latest_quarter.get("roe_avg"))
                )
                peer_snapshot["peer_type"] = _classify_comparable_peer_type(peer_snapshot)
                return peer_snapshot

            async def append_peer_snapshot(
                peer_code: str,
                peer_name: str,
                peer_industry: str,
                *,
                peer_type: str = "",
                require_metrics: bool,
            ) -> None:
                normalized_peer_code = str(peer_code or "").strip()
                normalized_peer_name = str(peer_name or "").strip()
                if (
                    not normalized_peer_code
                    or not normalized_peer_name
                    or normalized_peer_code == normalized_code
                    or normalized_peer_code in comparable_codes
                    or len(comparable_companies) >= 5
                ):
                    return
                peer_snapshot = await build_peer_snapshot(
                    normalized_peer_code,
                    normalized_peer_name,
                    str(peer_industry or "").strip(),
                    peer_type=str(peer_type or "").strip(),
                )
                if require_metrics and not _peer_snapshot_has_comparable_metrics(peer_snapshot):
                    return
                comparable_companies.append(peer_snapshot)
                comparable_codes.add(normalized_peer_code)

            controlled_peers = _resolve_controlled_professional_peer_candidates(company_name, normalized_code, industry_name)
            if industry_name and controlled_peers:
                for peer in controlled_peers[:5]:
                    await append_peer_snapshot(
                        str(peer.get("code", "")).strip(),
                        str(peer.get("name", "")).strip(),
                        str(peer.get("industry", "")).strip() or industry_name,
                        peer_type=str(peer.get("peer_type", "")).strip(),
                        require_metrics=True,
                    )
            elif industry_name:
                members_result = await self._call_tool_with_session(
                    session,
                    "get_industry_members",
                    {"industry": industry_name, "date": latest_trading_date, "limit": 8, "format": "json"},
                    timeout_seconds=self.config.detail_timeout_seconds,
                )
                member_rows = _parse_tool_table_rows(str(members_result.get("text", "")))
                for row in member_rows:
                    await append_peer_snapshot(
                        str(_pick_first_present(row, ["code"]) or "").strip(),
                        str(_pick_first_present(row, ["code_name", "codeName", "name"]) or "").strip(),
                        str(_pick_first_present(row, ["industry", "industry_name", "industryName"]) or industry_name).strip(),
                        peer_type="",
                        require_metrics=False,
                    )

            comparable_meta = _build_comparable_depth_meta(comparable_companies[:5])
            comparable_companies = list(comparable_meta["comparable_companies"])
            data_collection_latency["peers_seconds"] = _round_latency_seconds(time.perf_counter() - peers_started)
            market_facts = (
                _build_market_facts_from_snapshots(technical_snapshot, market_snapshot, valuation_snapshot, "")
                if market_snapshot or technical_snapshot
                else []
            )
            research_facts = _build_research_facts(
                company_name,
                normalized_code,
                latest_trading_date,
                analysis_timeframe,
                market_facts=market_facts,
                financial_facts=financial_facts,
                forecast_facts=forecast_facts,
                event_facts=event_facts,
                missing_data=missing_data,
            )
            base_context = {
                "status": MCP_STATUS_PARTIAL if missing_tools or comparable_meta["comparable_depth_status"] != "ok" else MCP_STATUS_OK,
                "company_name": company_name,
                "stock_code": normalized_code,
                "latest_trading_date": latest_trading_date,
                "analysis_timeframe": analysis_timeframe,
                "analysis_source": MCP_ANALYSIS_SOURCE,
                "analysis_type": PROFESSIONAL_RESEARCH_ANALYSIS_TYPE,
                "mcp_runtime_status": MCP_STATUS_PARTIAL if missing_tools else MCP_STATUS_OK,
                "mcp_missing_tools": sorted(set(missing_tools)),
                "research_facts": research_facts,
                "snapshots": {
                    "technical": technical_snapshot,
                    "market": market_snapshot,
                    "valuation": valuation_snapshot,
                    "fundamental": fundamental_snapshot,
                    "price_series": trading_price_series,
                },
                "fundamental_direct_data": fundamental_direct_data,
                "company_profile": company_profile,
                "comparable_companies": comparable_companies,
                "error_text": "",
            }
            analyst_data_packages = _derive_professional_analyst_data_packages(base_context)
            if not any(list(dict(item).get("must_use_facts") or []) for item in analyst_data_packages.values()):
                return self._build_failed_professional_research_context(
                    company_name,
                    status=MCP_STATUS_TEMPORARY_FAILURE,
                    error_text="professional_research_briefing_unavailable",
                    stock_code=normalized_code,
                    latest_trading_date=latest_trading_date,
                    analysis_timeframe=analysis_timeframe,
                    mcp_missing_tools=sorted(set(missing_tools)),
                    error_kind="briefing_unavailable",
                )
            base_context["analyst_data_packages"] = analyst_data_packages
            base_context["professional_research_runtime"] = {
                "status": str(base_context.get("status", MCP_STATUS_OK)).strip() or MCP_STATUS_OK,
                "error_text": "",
                "error_kind": "",
                "retry_count": 0,
            }
            base_context["professional_research_latency"] = {
                "data_collection": data_collection_latency,
            }
            return base_context

    def _run_professional_analyst(self, analyst_role: str, data_package: Dict[str, Any]) -> Dict[str, Any]:
        analyst_started = time.perf_counter()
        prompt = _build_professional_analyst_prompt(analyst_role, data_package)
        llm_result = _call_professional_research_llm(prompt, llm_client=self.dependencies.llm_client)
        llm_success = bool(llm_result.get("success"))
        llm_error_text = str(llm_result.get("error_text", "")).strip()
        raw_llm_text = str(llm_result.get("answer", "")).strip()
        raw_payload = _extract_json_object(raw_llm_text)
        normalized_output = _normalize_professional_analyst_output(raw_payload, analyst_role)
        usable = llm_success and _professional_analyst_output_is_usable(analyst_role, normalized_output, data_package)
        debug_payload = _build_professional_analyst_debug_payload(
            analyst_role,
            data_package,
            writer_mode="llm" if usable else "fallback",
            prompt=prompt,
            raw_llm_text=raw_llm_text,
            raw_payload=raw_payload,
            normalized_output=normalized_output,
            llm_success=llm_success,
            llm_error_text=llm_error_text,
            usable=usable,
        )
        debug_payload["latency_seconds"] = _round_latency_seconds(time.perf_counter() - analyst_started)
        if usable:
            return {
                **normalized_output,
                "writer_mode": "llm",
                "debug_payload": debug_payload,
            }
        fallback_output = _build_fallback_professional_analyst_output(analyst_role, data_package)
        return {
            **fallback_output,
            "writer_mode": "fallback",
            "debug_payload": debug_payload,
        }

    def build_professional_research_report(self, company_name: str, stock_code: str) -> Dict[str, Any]:
        context_payload = self._build_professional_research_context(company_name, stock_code)
        resolved_status = str(context_payload.get("status", MCP_STATUS_OK)).strip() or MCP_STATUS_OK
        latency_breakdown = _empty_professional_latency_breakdown()
        context_latency = dict(context_payload.get("professional_research_latency") or {})
        context_data_latency = dict(context_latency.get("data_collection") or {})
        for key in latency_breakdown["data_collection"]:
            latency_breakdown["data_collection"][key] = _round_latency_seconds(context_data_latency.get(key, 0.0))
        empty_payload = {
            "status": resolved_status,
            "company_name": company_name,
            "stock_code": str(context_payload.get("stock_code", "")).strip(),
            "latest_trading_date": str(context_payload.get("latest_trading_date", "")).strip(),
            "analysis_timeframe": str(context_payload.get("analysis_timeframe", "")).strip(),
            "analysis_source": str(context_payload.get("analysis_source", MCP_ANALYSIS_SOURCE)).strip() or MCP_ANALYSIS_SOURCE,
            "analysis_type": PROFESSIONAL_RESEARCH_ANALYSIS_TYPE,
            "chief_report": {
                "summary": "",
                "sections": [],
                "report_text": "",
                "writer_mode": "fallback",
                "generation_mode": "fallback_template",
            },
            "analyst_outputs": [],
            "analyst_data_packages": dict(context_payload.get("analyst_data_packages") or {}),
            "comparable_companies": _normalize_comparable_companies(list(context_payload.get("comparable_companies") or [])),
            "render_payload": {
                "analyst_cards": [],
                "chief_report_card": {
                    "type": "chief_report_card",
                    "title": "{}研报总览".format(company_name or "公司"),
                    "company_name": company_name,
                    "signal_direction": "mixed",
                    "signal_label": "分化",
                    "summary": "",
                    "key_numbers_strip": [],
                },
                "chief_report_block": {"type": "chief_report", "title": "总稿", "sections": [], "report_text": ""},
                "conflict_adjudication_summary": [],
                "cards": [],
                "display_blocks": [],
            },
            "mcp_runtime_status": str(context_payload.get("mcp_runtime_status", resolved_status)).strip() or resolved_status,
            "mcp_missing_tools": list(context_payload.get("mcp_missing_tools") or []),
            "error_text": str(context_payload.get("error_text", "")).strip(),
            "professional_research_debug": {
                "context_payload": dict(context_payload),
                "analyst_runs": [],
                "chief_input_digest": {},
                "chief_raw_llm_text": "",
                "chief_chain": {},
                "chief_report": {
                    "summary": "",
                    "sections": [],
                    "report_text": "",
                    "writer_mode": "fallback",
                    "generation_mode": "fallback_template",
                },
                "tool_status": resolved_status,
                "runtime_status": dict(context_payload.get("professional_research_runtime") or {}),
                "error_text": str(context_payload.get("error_text", "")).strip(),
                "latency_breakdown": latency_breakdown,
            },
        }
        if resolved_status not in {MCP_STATUS_OK, MCP_STATUS_PARTIAL}:
            return empty_payload

        analyst_outputs_by_role: Dict[str, Dict[str, Any]] = {}
        analyst_data_packages = _derive_professional_analyst_data_packages(context_payload)
        resolved_company_name = _resolve_professional_company_name(company_name, context_payload, analyst_data_packages)
        context_payload = {**dict(context_payload), "company_name": resolved_company_name}
        analyst_data_packages = {
            analyst_role: {**dict(package), "company_name": resolved_company_name}
            for analyst_role, package in analyst_data_packages.items()
        }
        valuation_package_for_name = dict(analyst_data_packages.get("估值/同业分析师") or {})
        comparison_table_for_name = [dict(item) for item in list(valuation_package_for_name.get("comparison_table") or [])]
        if comparison_table_for_name and _company_name_is_unknown(str(comparison_table_for_name[0].get("name", "")).strip()):
            comparison_table_for_name[0]["name"] = resolved_company_name
            analyst_data_packages["估值/同业分析师"] = {
                **valuation_package_for_name,
                "comparison_table": comparison_table_for_name,
                "derived_valuation": _build_professional_valuation_derived_metrics(
                    {**valuation_package_for_name, "comparison_table": comparison_table_for_name}
                ),
            }
        with ThreadPoolExecutor(max_workers=4) as executor:
            future_map = {}
            future_started_at = {}
            for _, analyst_role in PROFESSIONAL_RESEARCH_ANALYST_ORDER:
                future = executor.submit(
                    self._run_professional_analyst,
                    analyst_role,
                    dict(analyst_data_packages.get(analyst_role) or {}),
                )
                future_map[future] = analyst_role
                future_started_at[future] = time.perf_counter()
            for future in as_completed(future_map):
                analyst_role = future_map[future]
                analyst_latency_key = _professional_analyst_latency_key(analyst_role)
                try:
                    analyst_outputs_by_role[analyst_role] = future.result()
                    debug_payload = dict(analyst_outputs_by_role[analyst_role].get("debug_payload") or {})
                    measured_latency = debug_payload.get("latency_seconds")
                except Exception as exc:
                    measured_latency = time.perf_counter() - future_started_at.get(future, time.perf_counter())
                    analyst_outputs_by_role[analyst_role] = _build_professional_analyst_fallback_result(
                        analyst_role,
                        dict(analyst_data_packages.get(analyst_role) or {}),
                        llm_error_text=str(exc).strip() or repr(exc),
                    )
                if analyst_latency_key:
                    latency_breakdown["analysts"][analyst_latency_key] = _round_latency_seconds(measured_latency or 0.0)

        analyst_outputs = []
        for _, analyst_role in PROFESSIONAL_RESEARCH_ANALYST_ORDER:
            if analyst_role in analyst_outputs_by_role:
                analyst_outputs.append(analyst_outputs_by_role[analyst_role])
                continue
            analyst_data_package = dict(analyst_data_packages.get(analyst_role) or {})
            analyst_outputs.append(
                _build_professional_analyst_fallback_result(
                    analyst_role,
                    analyst_data_package,
                    llm_error_text="analyst output missing from parallel execution",
                )
            )
        analyst_debug_runs = [
            {
                "analyst_role": str(item.get("analyst_role", "")).strip(),
                **dict(item.get("debug_payload") or {}),
            }
            for item in analyst_outputs
        ]
        public_analyst_outputs = []
        for item in analyst_outputs:
            cleaned_item = dict(item)
            cleaned_item.pop("debug_payload", None)
            public_analyst_outputs.append(cleaned_item)
        analyst_outputs = public_analyst_outputs
        analyst_generation_degraded = any(str(item.get("writer_mode", "")).strip() != "llm" for item in analyst_outputs)
        chief_fallback = _build_fallback_chief_report(context_payload, analyst_outputs)
        chief_report = chief_fallback
        chief_input_digest = _build_chief_input_digest(analyst_outputs, analyst_data_packages)
        chief_raw_llm_text = ""
        chief_chain_debug: Dict[str, Any] = {}
        chief_validation: Dict[str, Any] = {}
        chief_chain_input = {
            str(item.get("analyst_role", "")).strip(): dict(item)
            for item in analyst_outputs
            if str(item.get("analyst_role", "")).strip()
        }
        try:
            chief_chain_debug = _run_chief_report_chain(
                chief_chain_input,
                llm_client=self.dependencies.llm_client,
                chief_chain_runner=self.dependencies.chief_chain_runner,
            )
            latency_breakdown["chief"] = _extract_professional_chief_latency_breakdown(chief_chain_debug)
            step3_output = dict(chief_chain_debug.get("step3_output") or {})
            chief_raw_llm_text = _flatten_step3_sections_to_report_text(step3_output)
            if chief_raw_llm_text:
                chief_candidate = _build_prompt_chaining_chief_report(
                    chief_raw_llm_text,
                    fallback_chief_report=chief_fallback,
                    step3_output=step3_output,
                )
                chief_validation = _validate_chief_report_output(chief_candidate, analyst_data_packages)
                chief_chain_debug = {
                    **chief_chain_debug,
                    "chief_validation": dict(chief_validation),
                }
                chief_report = chief_candidate
        except ChiefReportChainError as exc:
            chief_chain_debug = {
                "step_name": exc.step_name,
                "error_text": str(exc).strip(),
                "latency_breakdown": dict(getattr(exc, "latency_breakdown", {}) or {}),
            }
            latency_breakdown["chief"] = _extract_professional_chief_latency_breakdown(chief_chain_debug)
        except Exception as exc:  # pragma: no cover - defensive guard
            chief_chain_debug = {
                "step_name": "unknown",
                "error_text": str(exc).strip() or repr(exc),
            }

        chief_generation_degraded = str(chief_report.get("writer_mode", "")).strip() != "llm"
        final_status = (
            MCP_STATUS_PARTIAL
            if analyst_generation_degraded or resolved_status == MCP_STATUS_PARTIAL or chief_generation_degraded
            else MCP_STATUS_OK
        )
        render_started = time.perf_counter()
        render_payload = _build_professional_render_payload(
            resolved_company_name,
            analyst_outputs,
            analyst_data_packages,
            chief_report,
            chief_chain_debug=chief_chain_debug,
        )
        latency_breakdown["render_seconds"] = _round_latency_seconds(time.perf_counter() - render_started)
        result = {
            "status": final_status,
            "company_name": resolved_company_name,
            "stock_code": str(context_payload.get("stock_code", "")).strip(),
            "latest_trading_date": str(context_payload.get("latest_trading_date", "")).strip(),
            "analysis_timeframe": str(context_payload.get("analysis_timeframe", "")).strip(),
            "analysis_source": MCP_ANALYSIS_SOURCE,
            "analysis_type": PROFESSIONAL_RESEARCH_ANALYSIS_TYPE,
            "chief_report": chief_report,
            "analyst_outputs": analyst_outputs,
            "analyst_data_packages": analyst_data_packages,
            "comparable_companies": list((analyst_data_packages.get("估值/同业分析师") or {}).get("comparable_companies") or []),
            "render_payload": render_payload,
            "mcp_runtime_status": str(context_payload.get("mcp_runtime_status", resolved_status)).strip() or resolved_status,
            "mcp_missing_tools": list(context_payload.get("mcp_missing_tools") or []),
            "error_text": str(context_payload.get("error_text", "")).strip(),
            "degraded_analyst_roles": [
                str(item.get("analyst_role", "")).strip()
                for item in analyst_outputs
                if str(item.get("writer_mode", "")).strip() != "llm"
            ],
            "professional_research_debug": {
                "context_payload": dict(context_payload),
                "analyst_runs": analyst_debug_runs,
                "chief_input_digest": chief_input_digest,
                "chief_raw_llm_text": chief_raw_llm_text,
                "chief_chain": chief_chain_debug,
                "chief_validation": dict(chief_validation),
                "chief_report": dict(chief_report),
                "tool_status": final_status,
                "runtime_status": dict(context_payload.get("professional_research_runtime") or {}),
                "error_text": str(context_payload.get("error_text", "")).strip(),
                "latency_breakdown": latency_breakdown,
            },
        }
        return result


def get_a_share_mcp_client() -> AShareMCPClient:
    return AShareMCPClient()


def build_market_state_mcp_overlay(company_name: str, stock_code: str) -> Dict[str, Any]:
    return get_a_share_mcp_client().build_market_state_overlay(company_name, stock_code)


def build_a_share_mcp_research_report(company_name: str, stock_code: str, *, analysis_type: str = "comprehensive") -> Dict[str, Any]:
    return get_a_share_mcp_client().build_single_company_research(
        company_name,
        stock_code,
        analysis_type=analysis_type,
    )


def build_professional_research_report(company_name: str, stock_code: str) -> Dict[str, Any]:
    return get_a_share_mcp_client().build_professional_research_report(company_name, stock_code)
