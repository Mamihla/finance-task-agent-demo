from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, timedelta
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import anyio
from exceptiongroup import ExceptionGroup

import finance.a_share_mcp.config as a_share_mcp_config_module
from finance.a_share_mcp.contracts import AShareMCPDependencies
from finance.a_share_mcp_client import (
    AShareMCPClient,
    AShareMCPConfig,
    MCP_STATUS_DISABLED,
    MCP_STATUS_NOT_CONFIGURED,
    MCP_STATUS_OK,
    MCP_STATUS_PARTIAL,
    MCP_STATUS_TEMPORARY_FAILURE,
    MCPToolCall,
    load_a_share_mcp_config,
    render_sell_side_mcp_report,
)
from finance.a_share_mcp.data_facts import (
    _build_financial_facts,
    _build_forecast_facts,
    _build_market_facts_from_snapshots,
)
from finance.a_share_mcp.data_metrics import _normalize_metric_numeric_value
from finance.a_share_mcp.data_professional import (
    _build_comparable_depth_meta,
    _derive_professional_analyst_data_packages,
)
from finance.a_share_mcp.data_snapshots import (
    _build_fundamental_snapshot,
    _build_market_and_valuation_snapshots,
    _normalize_kline_rows,
)
from finance.a_share_mcp.data_text import (
    _extract_text_excerpt,
    _parse_tool_table_rows,
    _strip_professional_public_qa_noise,
)
from finance.a_share_mcp.output_analyst import (
    _build_fallback_professional_analyst_output,
    _build_professional_analyst_fallback_result,
    _detect_trading_ma_position_contradictions,
    _normalize_professional_analyst_output,
    _professional_analyst_output_is_complete,
    _professional_analyst_output_is_usable,
)
from finance.a_share_mcp.output_chief import (
    _build_fallback_chief_report,
    _build_prompt_chaining_chief_report,
    _evaluate_professional_research_golden_case,
    _flatten_step3_sections_to_report_text,
    _validate_chief_report_output,
)
from finance.a_share_mcp.output_public_text import (
    _contains_forbidden_report_text,
    _contains_prohibited_advice,
    _normalize_report_summary,
)
from finance.a_share_mcp.output_quality import _tool_result_is_expected_no_data
from finance.a_share_mcp.prompts_analysts import _build_professional_analyst_prompt
from finance.a_share_mcp.prompts_chief import _build_chief_analyst_prompt
from finance.a_share_mcp.prompts_events import _build_event_notice_extraction_prompt
from finance.a_share_mcp.render_payload import _build_professional_render_payload
from finance.a_share_mcp.workflows import _collect_recent_announcement_event_facts


def build_config_for_tempdir(tempdir: str) -> AShareMCPConfig:
    server_root = Path(tempdir)
    (server_root / "mcp_server.py").write_text("print('stub')\n", encoding="utf-8")
    (server_root / "python.exe").write_text("", encoding="utf-8")
    return AShareMCPConfig(
        enabled=True,
        server_root=server_root,
        server_python=server_root / "python.exe",
        timeout_seconds=20.0,
        detail_timeout_seconds=45.0,
    )


def build_tool_result(tool_name: str, status: str, text: str = "", error_text: str = "") -> dict[str, object]:
    return {
        "status": status,
        "tool_results": {
            tool_name: {
                "tool_name": tool_name,
                "status": status,
                "text": text,
                "error_text": error_text,
            }
        },
        "error_text": error_text,
        "retry_count": 0,
    }


def build_markdown_table(rows: list[dict[str, object]]) -> str:
    if not rows:
        return ""
    headers = list(rows[0].keys())
    header_line = "| " + " | ".join(headers) + " |"
    divider_line = "|" + "|".join("---" for _ in headers) + "|"
    body_lines = [
        "| " + " | ".join(str(row.get(header, "")) for header in headers) + " |"
        for row in rows
    ]
    return "\n".join([header_line, divider_line, *body_lines])


def build_historical_k_data_text() -> str:
    rows: list[dict[str, object]] = []
    start_date = date(2026, 1, 1)
    for offset in range(65):
        close = 10.0 + offset
        volume = 1000 + offset * 10
        rows.append(
            {
                "date": (start_date + timedelta(days=offset)).isoformat(),
                "code": "sz.002594",
                "open": f"{close - 0.5:.2f}",
                "high": f"{close + 1.0:.2f}",
                "low": f"{close - 1.0:.2f}",
                "close": f"{close:.2f}",
                "volume": str(volume),
                "amount": f"{close * volume:.2f}",
                "turn": f"{1.0 + offset * 0.1:.2f}",
                "pctChg": "0.00" if offset == 0 else f"{(1.0 / (close - 1.0)) * 100:.4f}",
                "peTTM": f"{10.0 + offset:.2f}",
                "pbMRQ": f"{1.0 + offset * 0.05:.2f}",
            }
        )
    return build_markdown_table(rows)


def build_fina_indicator_text() -> str:
    return build_markdown_table(
        [
            {
                "code": "sz.002594",
                "year": "2025",
                "quarter": "1",
                "pubDate": "2025-04-20",
                "statDate": "2025-03-31",
                "profit_roeAvg": "18.10",
                "profit_netProfit": "1200000000",
                "cashflow_CFOToNP": "1.05",
                "cashflow_CFOToOR": "0.18",
                "profit_totalShare": "1200000000",
                "profit_liqaShare": "900000000",
            },
            {
                "code": "sz.002594",
                "year": "2025",
                "quarter": "2",
                "pubDate": "2025-08-20",
                "statDate": "2025-06-30",
                "profit_roeAvg": "19.20",
                "profit_netProfit": "1500000000",
                "cashflow_CFOToNP": "1.08",
                "cashflow_CFOToOR": "0.19",
                "profit_totalShare": "1200000000",
                "profit_liqaShare": "900000000",
            },
            {
                "code": "sz.002594",
                "year": "2025",
                "quarter": "3",
                "pubDate": "2025-10-28",
                "statDate": "2025-09-30",
                "profit_roeAvg": "20.40",
                "profit_netProfit": "1800000000",
                "cashflow_CFOToNP": "1.12",
                "cashflow_CFOToOR": "0.21",
                "profit_totalShare": "1200000000",
                "profit_liqaShare": "900000000",
            },
            {
                "code": "sz.002594",
                "year": "2025",
                "quarter": "4",
                "pubDate": "2026-03-25",
                "statDate": "2025-12-31",
                "profit_roeAvg": "21.60",
                "profit_netProfit": "2100000000",
                "cashflow_CFOToNP": "1.15",
                "cashflow_CFOToOR": "0.22",
                "profit_totalShare": "1200000000",
                "profit_liqaShare": "900000000",
            },
        ]
    )


def build_forecast_report_text() -> str:
    return build_markdown_table(
        [
            {
                "code": "sz.002594",
                "profitForcastExpPubDate": "2026-04-08",
                "profitForcastExpStatDate": "2026-03-31",
                "profitForcastType": "预增",
                "profitForcastAbstract": "预计一季度净利润同比保持高增长。",
                "profitForcastChgPctUp": "118.88",
                "profitForcastChgPctDwn": "86.04",
            }
        ]
    )


def build_mock_step3_output() -> dict[str, object]:
    return {
        "report_title": "盈利兑现驱动龙头溢价再定价",
        "final_report_markdown": (
            "# 比亚迪：盈利收缩与验证压力\n\n"
            "## 摘要\n"
            "- 盈利与现金流信号共同转弱，估值溢价需要重新验证。\n"
            "- 交易结构尚未确认基本面反转，后续验证窗口集中在下一期财报。\n\n"
            "## 核心争议\n"
            "多方主张龙头溢价仍有质量支撑；空方主张盈利收缩和现金流弱化已经改变定价基础；"
            "裁决倾向先下修反转权重；验证窗口是下一期利润与经营现金流。\n\n"
            "## 一、核心判断：盈利收缩与验证压力\n"
            "比亚迪当前的关键矛盾不是静态估值是否便宜，而是盈利收缩、现金流弱化与估值溢价能否同时成立。"
            "已实现财务数据显示利润弹性承压，交易结构又没有给出强确认，因此主稿应把反转预期写成待验证假设。\n\n"
            "## 二、预期差：反转假设待验证\n"
            "预期差的关键不在于寻找单点催化，而在于当前估值是否仍隐含利润触底和经营改善。"
            "若后续数据只能证明压力延续，所谓反转预期就会从正向催化变成估值回落的来源。\n\n"
            "## 三、业绩与现金流：盈利质量承压\n"
            "营业表现和现金兑现之间的张力是本轮判断的核心。即使部分比率仍有支撑，若利润规模和经营现金流方向转弱，"
            "高杠杆对 ROE 的放大作用就会从优势变量变成风险变量。\n\n"
            "## 四、估值与同业：溢价仍需兑现\n"
            "估值章节不能只说历史分位偏低，而要同时说明相对同业的溢价和该溢价隐含的利润触底假设。"
            "若后续利润和现金流不能验证触底，当前估值就不是低位修复，而是下行周期中的溢价等待。\n\n"
            "## 五、交易结构：弱反弹尚未确认主线\n"
            "交易结构只能作为验证层，不能替代基本面判断。若反弹缺少量能配合，价格行为更像弱修复而不是趋势反转确认。\n\n"
            "## 六、风险与验证窗口\n"
            "后续最关键的验证点是下一期财报中的利润规模、经营现金流和销量节奏。若三者不能同步改善，"
            "总稿主线应继续偏向盈利承压和估值溢价收缩。"
        ),
        "executive_bullets": [
            "盈利质量与现金兑现同步改善，支撑龙头溢价继续存在。",
            "同业溢价需要后续利润兑现和交易结构共同验证。",
        ],
        "core_debate": "核心争议是盈利兑现能否继续支撑同业溢价。",
        "sections": {
            "executive_conclusion": "比亚迪当前更接近盈利兑现驱动的龙头重估，主线并非单纯情绪抬升。支撑这一判断的核心在于盈利质量、业绩预增与交易结构三条证据链同步改善。",
            "expectation_gap": "2026-04-08 披露的一季度业绩预增将市场关注点从静态估值切回盈利兑现。若后续公告继续验证高增长区间，当前预期差将从单点催化升级为连续兑现。",
            "earnings_analysis": "2025Q4 ROE 均值 21.60%、经营现金流/净利润 1.15 倍，说明盈利质量与现金兑现并未背离。相较只看单季利润增速，这组财务指标更能支撑景气兑现的持续性。",
            "valuation_positioning": "比亚迪当前 PE(TTM) 30.5 倍，高于宁德时代 24.6 倍与长城汽车 19.2 倍，说明市场已给出龙头溢价。关键不在绝对便宜，而在 21.6% ROE 与近 20 日 12.5% 涨幅能否继续消化这一估值分位。",
            "trading_structure": "近 20 日涨幅 12.5%、近 60 日涨幅 18.75%，20 日均线 221.5 元高于 60 日均线 208.3 元，显示趋势仍在验证主线。MACD 柱值 1.83、RSI14 为 63.5 且量比 1.02，说明资金并未脱离基本面形成失控拥挤。",
            "risks_and_validation": "若季度利润增速或现金流质量明显回落，高估值容忍度将同步下修。若量价结构转弱或 MACD、RSI 快速背离，交易验证层将失去对主线的确认。后续验证点集中在业绩公告兑现、可比溢价变化与换手是否维持可承受区间。",
        },
        "section_reasoning": {
            "executive_conclusion": {
                "evidence": ["基本面分析师 evidence_items: ROE 与现金流兑现同步改善。"],
                "judgment": "盈利兑现是主线证据。",
                "conclusion": "核心结论聚焦龙头溢价再定价。",
            },
            "expectation_gap": {
                "evidence": ["预期差/事件分析师 evidence_items: 一季度业绩预增披露。"],
                "judgment": "事件信号改变盈利兑现预期。",
                "conclusion": "预期差来自业绩兑现窗口。",
            },
            "earnings_analysis": {
                "evidence": ["基本面分析师 evidence_items: 2025Q4 ROE 21.60%。"],
                "judgment": "盈利质量支撑主线。",
                "conclusion": "盈利分析保留质量改善判断。",
            },
            "valuation_positioning": {
                "evidence": ["估值/同业分析师 evidence_items: PE(TTM) 30.5 倍。"],
                "judgment": "估值溢价需要盈利兑现消化。",
                "conclusion": "估值章节强调溢价合理性边界。",
            },
            "trading_structure": {
                "evidence": ["交易面分析师 evidence_items: 近20日涨幅 12.5%。"],
                "judgment": "交易结构提供验证但不替代基本面。",
                "conclusion": "交易章节作为验证层。",
            },
            "risks_and_validation": {
                "evidence": ["基本面分析师 risk_notes: 若现金流质量回落则需下修。"],
                "judgment": "风险取决于盈利兑现持续性。",
                "conclusion": "风险章节设置后续验证窗口。",
            },
        },
        "analyst_headlines": {
            "fundamental": {"headline": "基本面标题", "thesis": "基本面主张。"},
            "valuation_peer": {"headline": "估值标题", "thesis": "估值主张。"},
            "expectation_event": {"headline": "事件标题", "thesis": "事件主张。"},
            "trading": {"headline": "交易标题", "thesis": "交易主张。"},
        },
    }


def build_mock_step1_output(
    *,
    dominant_direction: str = "mixed",
    conflicts: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "consensus": {
            "unanimous": [],
            "majority": [],
        },
        "conflicts": conflicts or [],
        "dominant_direction": dominant_direction,
    }


def build_mock_step2_output(
    *,
    main_thesis: str = "main",
    conflict_resolutions: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "main_thesis": main_thesis,
        "main_thesis_rationale": "rationale",
        "conflict_resolutions": conflict_resolutions or [],
        "content_plan": {
            "headline": "headline",
            "section_order": ["核心结论", "预期差", "盈利分析", "估值定位", "交易结构", "风险与验证点"],
            "key_risk_notes": ["risk-1"],
        },
    }


def build_step3_output_from_chief_sections(sections: list[dict[str, object]]) -> dict[str, object]:
    title_to_key = {
        "核心结论": "executive_conclusion",
        "预期差": "expectation_gap",
        "盈利分析": "earnings_analysis",
        "估值定位": "valuation_positioning",
        "交易结构": "trading_structure",
        "风险与验证点": "risks_and_validation",
    }
    mapped_sections = {section_key: "" for section_key in title_to_key.values()}
    for item in sections:
        title = str(item.get("title", "")).strip()
        section_key = title_to_key.get(title)
        if not section_key:
            continue
        mapped_sections[section_key] = str(item.get("body", "")).strip()
    analyst_headlines = {
        key: dict(value)
        for key, value in dict(build_mock_step3_output().get("analyst_headlines") or {}).items()
    }
    return {
        "report_title": "盈利兑现驱动龙头溢价再定价",
        "executive_bullets": [
            "盈利质量与现金兑现同步改善，支撑龙头溢价继续存在。",
            "同业溢价需要后续利润兑现和交易结构共同验证。",
        ],
        "core_debate": "核心争议是盈利兑现能否继续支撑同业溢价。",
        "sections": mapped_sections,
        "section_reasoning": dict(build_mock_step3_output().get("section_reasoning") or {}),
        "analyst_headlines": analyst_headlines,
    }


def build_mock_step3_report_text() -> str:
    return _flatten_step3_sections_to_report_text(build_mock_step3_output())


def build_profit_data_text(*, year: int = 2025, quarter: int = 4) -> str:
    rows_by_period = {
        (2025, 1): {
            "code": "sz.002594",
            "year": "2025",
            "quarter": "1",
            "pubDate": "2025-04-20",
            "statDate": "2025-03-31",
            "roeAvg": 0.04374,
            "netProfit": 9443140000.0,
            "MBRevenue": 170360000000.0,
            "profit_npMargin": 0.018112,
            "profit_gpMargin": 0.161224,
        },
        (2025, 2): {
            "code": "sz.002594",
            "year": "2025",
            "quarter": "2",
            "pubDate": "2025-08-20",
            "statDate": "2025-06-30",
            "roeAvg": 0.074317,
            "netProfit": 16038900000.0,
            "MBRevenue": 301127000000.0,
            "profit_npMargin": 0.027334,
            "profit_gpMargin": 0.169551,
        },
        (2025, 3): {
            "code": "sz.002594",
            "year": "2025",
            "quarter": "3",
            "pubDate": "2025-10-28",
            "statDate": "2025-09-30",
            "roeAvg": 0.108333,
            "netProfit": 24231700000.0,
            "MBRevenue": 520481000000.0,
            "profit_npMargin": 0.034611,
            "profit_gpMargin": 0.173982,
        },
        (2025, 4): {
            "code": "sz.002594",
            "year": "2025",
            "quarter": "4",
            "pubDate": "2026-03-25",
            "statDate": "2025-12-31",
            "roeAvg": 0.15118,
            "netProfit": 33760758000.0,
            "MBRevenue": 803965000000.0,
            "profit_npMargin": 0.041993,
            "profit_gpMargin": 0.177445,
        },
        (2024, 4): {
            "code": "sz.002594",
            "year": "2024",
            "quarter": "4",
            "pubDate": "2025-03-25",
            "statDate": "2024-12-31",
            "roeAvg": 0.248437,
            "netProfit": 41587940000.0,
            "MBRevenue": 777102455000.0,
            "profit_npMargin": 0.053517,
            "profit_gpMargin": 0.194383,
        },
    }
    return build_json_payload([rows_by_period[(year, quarter)]])


def build_peer_profit_data_text(
    code: str,
    *,
    year: str = "2025",
    quarter: int = 4,
    roe_avg: float = 0.118232,
    net_profit: float = 1234567890.0,
) -> str:
    return build_json_payload(
        [
            {
                "code": code,
                "year": str(year),
                "quarter": str(quarter),
                "pubDate": "2026-03-25",
                "statDate": "2025-12-31",
                "roeAvg": roe_avg,
                "netProfit": net_profit,
            }
        ]
    )


def build_peer_fina_indicator_text(
    code: str,
    *,
    year: str = "2025",
    quarter: int = 4,
    roe_avg: float = 9.99,
    net_profit: float = 987654321.0,
) -> str:
    return build_markdown_table(
        [
            {
                "code": code,
                "year": str(year),
                "quarter": str(quarter),
                "pubDate": "2026-03-25",
                "statDate": "2025-12-31",
                "profit_roeAvg": str(roe_avg),
                "profit_netProfit": str(net_profit),
                "cashflow_CFOToNP": "1.05",
                "cashflow_CFOToOR": "0.18",
                "profit_totalShare": "1200000000",
                "profit_liqaShare": "900000000",
            }
        ]
    )


def build_dupont_data_text() -> str:
    return build_json_payload(
        [
            {
                "code": "sz.002594",
                "year": "2025",
                "quarter": "4",
                "pubDate": "2026-03-25",
                "statDate": "2025-12-31",
                "dupontAssetStoEquity": 3.86324,
                "dupontAssetTurn": 0.964515,
                "dupontNitogr": 0.041993,
            }
        ]
    )


def build_balance_data_text() -> str:
    return build_json_payload(
        [
            {
                "code": "sz.002594",
                "year": "2025",
                "quarter": "4",
                "pubDate": "2026-03-25",
                "statDate": "2025-12-31",
                "balance_liabilityToAsset": 74.6,
                "balance_currentRatio": 0.792969,
                "balance_quickRatio": 0.497484,
                "balance_cashRatio": 0.277419,
            }
        ]
    )


def build_json_payload(rows: list[dict[str, object]]) -> str:
    return json.dumps({"data": rows, "meta": {"columns": list(rows[0].keys()) if rows else []}}, ensure_ascii=False)


def build_professional_research_context() -> dict[str, object]:
    return {
        "status": MCP_STATUS_OK,
        "company_name": "比亚迪",
        "stock_code": "sz.002594",
        "latest_trading_date": "2026-04-13",
        "analysis_timeframe": "2026-03-01 至 2026-04-13",
        "analysis_source": "a-share-mcp / Baostock",
        "analysis_type": "professional_research",
        "mcp_runtime_status": MCP_STATUS_OK,
        "mcp_missing_tools": [],
        "research_facts": {
            "overview_facts": ["公司：比亚迪", "股票代码：sz.002594", "最新交易日：2026-04-13"],
            "market_facts": ["近 20 日涨幅保持正向，量比略高于常态。"],
            "financial_facts": ["最新披露期（2025Q4）ROE 均值 21.60%，经营现金流/净利润 1.15 倍。"],
            "event_facts": [
                {
                    "announcement_title": "比亚迪:2026年3月产销快报",
                    "announcement_date": "2026-04-02",
                    "announcement_type_raw": "月度经营情况",
                    "detail_url": "https://example.com/AN202604020001.html",
                    "announcement_type": "月度经营情况",
                    "key_metrics": ["累计新能源汽车销量 300,222 辆，同比下降 20.0%。"],
                    "expectation_signal": "符合预期",
                    "signal_reason": "销量延续既有节奏，未见显著超预期变化。",
                    "key_events": ["出口销量 120,083 辆。"],
                }
            ],
            "forecast_facts": ["2026-04-08 披露业绩预增，利润同比增速区间维持高增长。"],
            "risk_facts": ["当前分析基于 A 股 MCP / Baostock 与公告链路可得数据。"],
        },
        "snapshots": {
            "technical": {
                "latest_close": 230.2,
                "ma20": 221.5,
                "ma60": 208.3,
                "macd_hist": 1.83,
                "rsi14": 63.5,
            },
            "market": {
                "latest_trade_date": "2026-04-13",
                "change_20d": 12.5,
                "change_60d": 18.75,
                "volume_ratio": 1.02,
                "turnover_avg_20d": 5.4,
                "total_market_cap": 88800000000.0,
                "float_market_cap": 66600000000.0,
            },
            "valuation": {
                "latest_pe_ttm": 30.5,
                "latest_pb_mrq": 2.4,
                "pe_ttm_60d_position": 0.82,
                "pb_mrq_60d_position": 0.76,
                "pe_ttm_1y_position": 0.74,
                "pe_ttm_3y_position": 0.68,
                "pb_mrq_1y_position": 0.71,
                "pb_mrq_3y_position": 0.64,
                "pe_ttm_3y_high": 35.8,
                "pe_ttm_3y_low": 14.2,
                "pe_ttm_3y_median": 24.6,
            },
            "fundamental": {
                "latest_period": "2025Q4",
                "quarters": [
                    {
                        "period": "2025Q4",
                        "roe_avg": 21.6,
                        "net_profit": 2100000000.0,
                        "cfo_to_np": 1.15,
                        "cfo_to_or": 22.0,
                    }
                ],
            },
        },
        "company_profile": {
            "code": "sz.002594",
            "code_name": "比亚迪",
            "industry": "新能源整车",
            "listing_date": "2011-06-30",
        },
        "fundamental_direct_data": {
            "profit_data": {
                "period": "2025Q4",
                "revenue": 803965000000.0,
                "np_margin": 4.1993,
                "gp_margin": 17.7445,
                "quarters": [
                    {
                        "period": "2025Q4",
                        "revenue": 803965000000.0,
                        "np_margin": 4.1993,
                        "gp_margin": 17.7445,
                        "operating_cashflow": 338000000000.0,
                    },
                    {
                        "period": "2025Q3",
                        "revenue": 520481000000.0,
                        "np_margin": 3.4611,
                        "gp_margin": 17.3982,
                    },
                    {
                        "period": "2025Q2",
                        "revenue": 301127000000.0,
                        "np_margin": 2.7334,
                        "gp_margin": 16.9551,
                    },
                    {
                        "period": "2025Q1",
                        "revenue": 170360000000.0,
                        "np_margin": 1.8112,
                        "gp_margin": 16.1224,
                    },
                    {
                        "period": "2024Q4",
                        "revenue": 777102455000.0,
                        "np_margin": 5.3517,
                        "gp_margin": 19.4383,
                        "operating_cashflow": 295000000000.0,
                    },
                ],
            },
            "dupont_data": {
                "period": "2025Q4",
                "asset_to_equity": 3.86324,
                "asset_turn": 0.964515,
                "np_to_gr": 4.1993,
            },
            "balance_data": {
                "period": "2025Q4",
                "liability_to_asset": 74.6,
                "current_ratio": 0.792969,
                "quick_ratio": 0.497484,
                "cash_ratio": 0.277419,
            },
            "growth_data": {
                "revenue_yoy": 0.0346,
                "net_profit_yoy": -0.1882,
                "note": "基于全年累计口径，2025Q4 vs 2024Q4",
                "implied_market_view": "PE 30x 配合净利润同比 -18.82%，市场定价隐含利润反转预期",
            },
        },
        "comparable_companies": [
            {
                "code": "sz.300750",
                "name": "宁德时代",
                "industry": "新能源整车",
                "pe_ttm": 24.6,
                "pb_mrq": 4.3,
                "roe_avg": 18.4,
                "change_20d": 8.1,
            },
            {
                "code": "sh.601633",
                "name": "长城汽车",
                "industry": "新能源整车",
                "pe_ttm": 19.2,
                "pb_mrq": 2.2,
                "roe_avg": 13.8,
                "change_20d": 5.4,
            },
            {
                "code": "sh.600104",
                "name": "上汽集团",
                "industry": "新能源整车",
                "pe_ttm": 15.8,
                "pb_mrq": 1.1,
                "roe_avg": 9.7,
                "change_20d": 2.6,
            },
        ],
    }


def build_professional_research_overlay() -> dict[str, object]:
    context = build_professional_research_context()
    snapshots = context["snapshots"]
    return {
        "status": MCP_STATUS_OK,
        "mcp_enhanced": True,
        "company_name": context["company_name"],
        "stock_code": context["stock_code"],
        "latest_trading_date": context["latest_trading_date"],
        "analysis_timeframe": context["analysis_timeframe"],
        "mcp_runtime_status": context["mcp_runtime_status"],
        "mcp_missing_tools": context["mcp_missing_tools"],
        "research_facts": context["research_facts"],
        "technical_snapshot": snapshots["technical"],
        "market_snapshot": snapshots["market"],
        "valuation_snapshot": snapshots["valuation"],
        "fundamental_snapshot": snapshots["fundamental"],
    }


def build_analyst_writer_answer(
    analyst_role: str,
    *,
    core_profile_sentence: str | None = None,
    thesis: str | None = None,
    body_paragraphs: list[str] | None = None,
    evidence_items: list[str] | None = None,
    risk_notes: list[str] | None = None,
    chief_analyst_memo: str | None = None,
) -> str:
    return json.dumps(
        {
            "analyst_role": analyst_role,
            "headline": "{}结论维持重点跟踪".format(analyst_role),
            "core_profile_sentence": core_profile_sentence
            or "{}核心变化通过机制传导，形成可被总稿引用的判断。".format(analyst_role),
            "thesis": thesis or "{}判断明确，当前仍需结合后续验证。".format(analyst_role),
            "body_paragraphs": body_paragraphs
            or [
                "{}从自身维度看，当前证据仍支持阶段性积极判断。".format(analyst_role),
                "{}需要继续关注后续披露与交易验证，避免外推过度。".format(analyst_role),
            ],
            "evidence_items": evidence_items
            or [
                "证据 1：最新指标保持改善。",
                "证据 2：当前窗口内关键数据未出现反向破坏。",
                "证据 3：已有披露与当前维度判断方向一致。",
            ],
            "risk_notes": risk_notes or ["若后续披露低于当前样本趋势，则本维度判断可能走弱。"],
            "chief_analyst_memo": chief_analyst_memo or "{}提醒首席分析师关注样本窗口长度与验证节奏。".format(analyst_role),
        },
        ensure_ascii=False,
    )


def build_process_style_chief_writer_answer(*, quality_gap_note: str = "") -> str:
    sections = [
        {"title": "核心结论", "body": "综合四位分析师判断，公司当前仍偏积极，但结论依赖后续验证。"},
        {"title": "预期差", "body": "事件分析强调业绩预告与后续公告仍是主催化来源。"},
        {"title": "盈利分析", "body": "基本面分析显示盈利质量与现金流匹配度仍具支撑。"},
        {"title": "估值定位", "body": "估值/同业比较显示公司仍处可比框架内，需要继续跟踪分位变化。"},
        {"title": "交易结构", "body": "交易面验证说明短期热度尚可，但仍需量价结构继续确认。"},
        {
            "title": "风险与验证点",
            "body": "后续需继续跟踪订单、盈利兑现与交易热度变化。{}".format(
                " " + quality_gap_note if quality_gap_note else ""
            ).strip(),
        },
    ]
    return json.dumps(
        {
            "summary": "专业研报综合判断认为，公司当前具备继续跟踪价值，但不构成投资建议。",
            "sections": sections,
        },
        ensure_ascii=False,
    )


def build_chief_writer_answer(*, quality_gap_note: str = "") -> str:
    sections = [
        {
            "title": "核心结论",
            "body": "比亚迪当前处在景气与交易共振阶段，研报主线应定性为业绩兑现推动估值再定价，而不是单纯事件驱动的情绪抬升。支撑这一判断的核心在于盈利质量、业绩预告和交易结构三条证据链同时朝同一方向收敛。",
        },
        {
            "title": "预期差",
            "body": "预期差主要来自 2026-04-08 披露的一季度业绩预增，这一节点把市场关注点从静态估值切回盈利兑现斜率。若后续公告继续验证高增长区间，催化将从单一预告升级为连续兑现，届时市场更容易接受当前估值分位；若兑现弱于预告，预期差反而会迅速收敛。",
        },
        {
            "title": "盈利分析",
            "body": "基本面端最强的支撑来自 2025Q4 ROE 均值 21.60% 与经营现金流/净利润 1.15 倍的组合，这意味着盈利能力和现金兑现并未背离。对正式研判而言，这类财务质量改善比单季利润增速更重要，因为它决定了后续景气兑现是否具备持续性。",
        },
        {
            "title": "估值定位",
            "body": "估值层面，比亚迪当前 PE(TTM) 30.5 倍，高于长城汽车与上汽集团，也高于宁德时代的 24.6 倍，说明市场已经给出龙头溢价定价。问题不在于估值绝对便宜，而在于这一溢价是否仍能被 21.6% 的 ROE 水平、12.5% 的近 20 日涨幅和行业龙头地位继续消化，因此同业定位应理解为高质量龙头溢价，而非无差别高估。",
        },
        {
            "title": "交易结构",
            "body": "交易面并未出现脱离基本面的单边拥挤。近 20 日涨幅 12.5%、近 60 日涨幅 18.75%，配合 20 日均线 221.5 元高于 60 日均线 208.3 元、MACD 柱值 1.83 与 RSI14 63.5，说明资金仍在趋势上行阶段验证基本面逻辑而非提前透支全部预期；量比 1.02 和近 20 日换手 5.4% 也意味着筹码交换处于可承受区间。",
        },
        {
            "title": "风险与验证点",
            "body": "后续观察的重点不是泛泛跟踪，而是验证高估值能否继续被盈利兑现覆盖。若季度利润增速、现金流质量或交易热度中任一项明显回落，当前龙头溢价将面临压缩。{}".format(
                " " + quality_gap_note if quality_gap_note else ""
            ).strip(),
        },
    ]
    return json.dumps(
        {
            "summary": "比亚迪当前最明确的结论是：盈利兑现正在支撑龙头溢价，正式研判应维持偏积极定性，但判断基础是业绩与交易结构同步验证，而不是流程性“继续观察”。",
            "sections": sections,
        },
        ensure_ascii=False,
    )

__all__ = [name for name in globals() if not name.startswith("__")]
