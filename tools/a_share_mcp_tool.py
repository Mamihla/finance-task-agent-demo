"""High-level A-share MCP research tool."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from finance.a_share_mcp_client import (
    MCP_ANALYSIS_SOURCE,
    MCP_STATUS_DISABLED,
    MCP_STATUS_NOT_CONFIGURED,
    MCP_STATUS_PARTIAL,
    build_a_share_mcp_research_report,
)
from finance.stage2_config import STAGE1_STOCK_POOL
from tools.finance_tool_common import company_scope_error, find_company_mentions


OUT_OF_SCOPE_KEYWORDS = ["买入", "卖出", "持有", "目标价", "投资建议", "估值", "仓位"]
MARKET_WIDE_KEYWORDS = ["大盘", "指数", "全市场", "板块", "行业"]


def _reverse_stock_pool() -> Dict[str, str]:
    return {company_name: stock_code for stock_code, company_name in STAGE1_STOCK_POOL.items()}


def _build_ineligible_payload(query: str, company_name: str, tool_status: str, message: str) -> str:
    return json.dumps(
        {
            "tool_name": "a_share_mcp_research",
            "success": False,
            "tool_status": tool_status,
            "planner_observation": message,
            "evidence_payload": {
                "tool_name": "a_share_mcp_research",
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
                "analysis_type": "comprehensive",
                "sections": [],
            },
            "query": str(query or "").strip(),
        },
        ensure_ascii=False,
    )


def _parse_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _format_number(value: float | None, *, digits: int = 2, suffix: str = "") -> str:
    if value is None:
        return "未返回"
    return "{value:.{digits}f}{suffix}".format(value=value, digits=digits, suffix=suffix)


def _format_percent(value: float | None, *, digits: int = 2) -> str:
    return _format_number(value, digits=digits, suffix="%")


def _format_billions(value: float | None) -> str:
    if value is None:
        return "未返回"
    return "{:.2f} 亿元".format(value / 100000000.0)


def _latest_fundamental_quarter(payload: Dict[str, Any]) -> Dict[str, Any]:
    quarters = list((payload.get("fundamental_snapshot") or {}).get("quarters") or [])
    return quarters[0] if quarters else {}


def _section_body_map(payload: Dict[str, Any]) -> List[Dict[str, str]]:
    sections = {str(item.get("title", "")).strip(): str(item.get("body", "")).strip() for item in payload.get("sections") or []}
    technical_snapshot = dict(payload.get("technical_snapshot") or {})
    market_snapshot = dict(payload.get("market_snapshot") or {})
    valuation_snapshot = dict(payload.get("valuation_snapshot") or {})
    fundamental_snapshot = dict(payload.get("fundamental_snapshot") or {})
    series_window = dict(payload.get("series_window") or {})
    latest_trading_date = str(payload.get("latest_trading_date", "")).strip() or str(market_snapshot.get("latest_trade_date", "")).strip()
    latest_period = str(fundamental_snapshot.get("latest_period", "")).strip() or str(_latest_fundamental_quarter(payload).get("period", "")).strip()

    latest_close = _parse_float(technical_snapshot.get("latest_close"))
    ma20 = _parse_float(technical_snapshot.get("ma20"))
    ma60 = _parse_float(technical_snapshot.get("ma60"))
    macd_hist = _parse_float(technical_snapshot.get("macd_hist"))
    rsi14 = _parse_float(technical_snapshot.get("rsi14"))

    change_20d = _parse_float(market_snapshot.get("change_20d"))
    change_60d = _parse_float(market_snapshot.get("change_60d"))
    volume_ratio = _parse_float(market_snapshot.get("volume_ratio"))
    turnover_avg_20d = _parse_float(market_snapshot.get("turnover_avg_20d"))
    total_market_cap = _parse_float(market_snapshot.get("total_market_cap"))
    float_market_cap = _parse_float(market_snapshot.get("float_market_cap"))

    latest_pe_ttm = _parse_float(valuation_snapshot.get("latest_pe_ttm"))
    latest_pb_mrq = _parse_float(valuation_snapshot.get("latest_pb_mrq"))
    pe_position = _parse_float(valuation_snapshot.get("pe_ttm_60d_position"))
    pb_position = _parse_float(valuation_snapshot.get("pb_mrq_60d_position"))

    latest_quarter = _latest_fundamental_quarter(payload)
    roe_avg = _parse_float(latest_quarter.get("roe_avg"))
    net_profit = _parse_float(latest_quarter.get("net_profit"))
    cfo_to_np = _parse_float(latest_quarter.get("cfo_to_np"))
    cfo_to_or = _parse_float(latest_quarter.get("cfo_to_or"))

    technical_view = "短线趋势偏强"
    if latest_close is not None and ma20 is not None and ma60 is not None:
        if latest_close < ma20 < ma60:
            technical_view = "短线趋势偏弱"
        elif latest_close > ma20 > ma60:
            technical_view = "短线趋势仍偏强"
        else:
            technical_view = "均线关系仍偏震荡"
    technical_body = (
        "截至{date}，股价运行在 {close} 元附近，MA20/MA60 分别为 {ma20} / {ma60} 元，"
        "结合 MACD 柱值 {macd_hist} 与 RSI14 {rsi14}，技术面判断为{technical_view}。"
    ).format(
        date=latest_trading_date or "最新交易日",
        close=_format_number(latest_close),
        ma20=_format_number(ma20),
        ma60=_format_number(ma60),
        macd_hist=_format_number(macd_hist),
        rsi14=_format_number(rsi14, digits=1),
        technical_view=technical_view,
    )

    market_body = (
        "市场表现上，近 20 / 60 个交易日涨跌幅分别为 {change_20d} / {change_60d}，"
        "量比约 {volume_ratio}，近 20 日平均换手率约 {turnover_avg_20d}，说明交易热度仍在跟踪窗口内。"
    ).format(
        change_20d=_format_percent(change_20d),
        change_60d=_format_percent(change_60d),
        volume_ratio=_format_number(volume_ratio),
        turnover_avg_20d=_format_percent(turnover_avg_20d),
    )
    if sections.get("市场表现与交易特征"):
        market_body += " {}".format(sections["市场表现与交易特征"])

    valuation_body = (
        "估值层面，PE(TTM) / PB(MRQ) 分别为 {pe_ttm} / {pb_mrq}，对应近 60 日分位约 {pe_position} / {pb_position}；"
        "按最新收盘价推导，总市值 / 流通市值约为 {total_market_cap} / {float_market_cap}。"
    ).format(
        pe_ttm=_format_number(latest_pe_ttm),
        pb_mrq=_format_number(latest_pb_mrq),
        pe_position=_format_percent(pe_position * 100.0 if pe_position is not None else None),
        pb_position=_format_percent(pb_position * 100.0 if pb_position is not None else None),
        total_market_cap=_format_billions(total_market_cap),
        float_market_cap=_format_billions(float_market_cap),
    )

    fundamental_body = (
        "基本面观察以 {latest_period} 为最新披露期，ROE 均值 {roe_avg}，归母净利润 {net_profit}，"
        "经营现金流/净利润 {cfo_to_np}，经营现金流/营收 {cfo_to_or}。"
    ).format(
        latest_period=latest_period or "最新披露期",
        roe_avg=_format_percent(roe_avg),
        net_profit=_format_number(net_profit),
        cfo_to_np=_format_number(cfo_to_np, suffix="倍"),
        cfo_to_or=_format_percent(cfo_to_or),
    )
    if sections.get("核心结论"):
        fundamental_body = "{} {}".format(sections["核心结论"], fundamental_body).strip()
    if sections.get("财务质量与盈利能力"):
        fundamental_body += " {}".format(sections["财务质量与盈利能力"])
    if sections.get("业绩预告与经营信号"):
        fundamental_body += " {}".format(sections["业绩预告与经营信号"])

    risk_notes: List[str] = []
    if str(payload.get("analysis_timeframe", "")).strip():
        risk_notes.append("本轮分析窗口为 {}。".format(str(payload.get("analysis_timeframe", "")).strip()))
    if series_window:
        risk_notes.append(
            "结构化样本覆盖 {} 至 {}，行情点位 {} 个、财务季度 {} 个。".format(
                str(series_window.get("history_start_date", "")).strip() or "未返回",
                str(series_window.get("history_end_date", "")).strip() or "未返回",
                str(series_window.get("kline_points", "")).strip() or "未返回",
                str(series_window.get("fundamental_quarters", "")).strip() or "未返回",
            )
        )
    missing_tools = list(payload.get("mcp_missing_tools") or [])
    if missing_tools:
        risk_notes.append("当前缺失的 MCP 工具包括 {}，因此结论仍有待后续补数验证。".format("、".join(missing_tools)))
    if sections.get("风险提示与信息边界"):
        risk_notes.append(sections["风险提示与信息边界"])
    if not risk_notes:
        risk_notes.append("当前增强结果基于可获得的行情、估值与财务快照，后续披露更新后结论可能调整。")

    return [
        {"title": "技术面", "body": technical_body},
        {"title": "市场表现", "body": market_body},
        {"title": "估值", "body": valuation_body},
        {"title": "基本面", "body": fundamental_body},
        {"title": "风险与数据边界", "body": " ".join(risk_notes).strip()},
    ]


def _build_answer_text(payload: Dict[str, Any]) -> str:
    lines: List[str] = []
    for index, section in enumerate(_section_body_map(payload), start=1):
        lines.extend(
            [
                "{}. {}".format(index, section["title"]),
                section["body"],
                "",
            ]
        )
    lines.append("以上内容属于专业数据增强结果，不构成投资建议。")
    return "\n".join(lines).strip()


def a_share_mcp_research(query: str) -> str:
    if not isinstance(query, str):
        return _build_ineligible_payload("", "", "invalid_query", "A 股 MCP 研究失败，原因：查询内容必须是字符串。")

    cleaned_query = query.strip()
    if not cleaned_query:
        return _build_ineligible_payload("", "", "empty_query", "A 股 MCP 研究失败，原因：查询内容不能为空。")

    if any(keyword in cleaned_query for keyword in OUT_OF_SCOPE_KEYWORDS):
        return _build_ineligible_payload(
            cleaned_query,
            "",
            "out_of_scope",
            "A 股 MCP 研究仅提供研究型数据分析，不提供买卖建议、目标价或估值结论。",
        )

    mentions = find_company_mentions(cleaned_query)
    if len(mentions) > 1:
        return _build_ineligible_payload(
            cleaned_query,
            "",
            "company_scope_invalid",
            "A 股 MCP 研究当前仅支持股票池内单一公司，请在问题中明确一个公司。",
        )
    if any(keyword in cleaned_query for keyword in MARKET_WIDE_KEYWORDS) and not mentions:
        return _build_ineligible_payload(
            cleaned_query,
            "",
            "scope_not_supported",
            "A 股 MCP 研究当前仅支持股票池内单公司，不支持指数、板块或全市场扫描。",
        )

    scope_error = company_scope_error(cleaned_query)
    if scope_error:
        return _build_ineligible_payload(cleaned_query, "", "company_scope_invalid", scope_error)

    company_name = mentions[0]
    stock_code = _reverse_stock_pool().get(company_name, "")
    try:
        research_payload = build_a_share_mcp_research_report(company_name, stock_code, analysis_type="comprehensive")
    except Exception as exc:
        return _build_ineligible_payload(
            cleaned_query,
            company_name,
            "runtime_error",
            "A 股 MCP 数据增强当前暂时不可用：{}。".format(str(exc).strip() or "unknown_mcp_runtime_error"),
        )
    tool_status = str(research_payload.get("status", "")).strip() or "unknown"
    if tool_status not in {"ok", MCP_STATUS_PARTIAL}:
        if tool_status == MCP_STATUS_DISABLED:
            message = "A 股 MCP 增强当前未启用；请先在 .env 中开启 A_SHARE_MCP_ENABLED=1 后再试。"
        elif tool_status == MCP_STATUS_NOT_CONFIGURED:
            message = (
                "A 股 MCP sidecar 尚未安装完成；请先准备 Python 3.12，并执行 "
                "install-a-share-mcp.ps1 安装 vendor/a-share-mcp/.venv。"
            )
        else:
            message = "A 股 MCP 数据增强当前暂时不可用：{}。".format(
                str(research_payload.get("error_text", "")).strip() or "unknown_mcp_error"
            )
        return _build_ineligible_payload(cleaned_query, company_name, tool_status, message)

    planner_observation = (
        "{} 已结合 {} 完成专业 A 股研究；最新交易日 {}，分析窗口 {}。".format(
            company_name,
            MCP_ANALYSIS_SOURCE,
            research_payload.get("latest_trading_date") or "未返回",
            research_payload.get("analysis_timeframe") or "未返回",
        )
    )
    answer_text = _build_answer_text(research_payload)
    result = {
        "tool_name": "a_share_mcp_research",
        "success": True,
        "tool_status": tool_status,
        "planner_observation": planner_observation,
        "evidence_payload": {
            "tool_name": "a_share_mcp_research",
            "answer_text": answer_text,
            "key_facts": [
                planner_observation,
                "数据来源：{}".format(MCP_ANALYSIS_SOURCE),
            ],
            "citations": [],
        },
        "analysis_payload": {
            "company_name": company_name,
            "stock_code": str(research_payload.get("stock_code", "")).strip(),
            "latest_trading_date": str(research_payload.get("latest_trading_date", "")).strip(),
            "analysis_timeframe": str(research_payload.get("analysis_timeframe", "")).strip(),
            "analysis_source": MCP_ANALYSIS_SOURCE,
            "analysis_type": str(research_payload.get("analysis_type", "comprehensive")).strip() or "comprehensive",
            "sections": list(research_payload.get("sections") or []),
            "snapshots": {
                "technical": dict(research_payload.get("technical_snapshot") or {}),
                "market": dict(research_payload.get("market_snapshot") or {}),
                "valuation": dict(research_payload.get("valuation_snapshot") or {}),
                "fundamental": dict(research_payload.get("fundamental_snapshot") or {}),
            },
            "series_window": dict(research_payload.get("series_window") or {}),
            "mcp_runtime_status": str(research_payload.get("mcp_runtime_status", tool_status)).strip(),
            "mcp_missing_tools": list(research_payload.get("mcp_missing_tools") or []),
        },
        "query": cleaned_query,
    }
    return json.dumps(result, ensure_ascii=False)
