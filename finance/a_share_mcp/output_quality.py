"""Professional research quality gates."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Sequence

from finance.a_share_mcp.contracts import *
from finance.a_share_mcp.data_text import *
from finance.a_share_mcp.data_metrics import *
from finance.a_share_mcp.data_snapshots import *
from finance.a_share_mcp.data_events import *
from finance.a_share_mcp.data_facts import *
from finance.a_share_mcp.data_professional import *
from finance.a_share_mcp_transport import is_transport_cleanup_race

def _iter_exception_leaves(exc: BaseException) -> List[BaseException]:
    nested = getattr(exc, "exceptions", None)
    if nested:
        leaves: List[BaseException] = []
        for item in nested:
            if isinstance(item, BaseException):
                leaves.extend(_iter_exception_leaves(item))
        return leaves
    return [exc]

def _classify_runtime_exception(exc: BaseException) -> Dict[str, Any]:
    if is_transport_cleanup_race(exc):
        return {
            "error_kind": "transport_cleanup_race",
            "error_text": "transport_cleanup_race",
            "retryable": True,
        }

    leaves = _iter_exception_leaves(exc)
    messages = [_collapse_text(str(item)) for item in leaves if _collapse_text(str(item))]
    primary_message = messages[0] if messages else _collapse_text(str(exc)) or "unknown_mcp_error"
    lower_text = " | ".join(messages).lower() or primary_message.lower()

    if "timed out while waiting for response" in lower_text or any(
        isinstance(item, TimeoutError) for item in leaves
    ):
        return {
            "error_kind": "tool_timeout",
            "error_text": "tool_timeout: {}".format(primary_message),
            "retryable": False,
        }

    if "broken pipe" in lower_text or "event loop is closed" in lower_text or isinstance(exc, OSError):
        return {
            "error_kind": "server_process_failure",
            "error_text": "server_process_failure: {}".format(primary_message),
            "retryable": True,
        }

    return {
        "error_kind": "unknown_mcp_error",
        "error_text": primary_message,
        "retryable": False,
    }

def _failed_tool_result(tool_name: str, error_text: str) -> Dict[str, Any]:
    return {
        "tool_name": tool_name,
        "status": MCP_STATUS_TEMPORARY_FAILURE,
        "text": "",
        "error_text": str(error_text or "unknown_mcp_error").strip(),
    }

def _tool_result_is_expected_no_data(tool_result: Dict[str, Any]) -> bool:
    normalized_status = str(tool_result.get("status", "")).strip().lower()
    if normalized_status == MCP_STATUS_OK:
        return False
    error_text = _collapse_text(str(tool_result.get("error_text", ""))).lower()
    text = _collapse_text(str(tool_result.get("text", ""))).lower()
    no_data_markers = [
        "no data found",
        "empty result set",
        "暂无数据",
        "未找到数据",
        "没有找到数据",
        "未返回数据",
        "无匹配数据",
    ]
    return any(marker in error_text or marker in text for marker in no_data_markers)

def _pick_role_boundary_issues(analyst_role: str, text: str) -> List[str]:
    issues: List[str] = []
    for token in PROFESSIONAL_RESEARCH_BOUNDARY_TOKENS.get(analyst_role, []):
        if token and token in text:
            issues.append("出现越界维度信息：{}。".format(token))
            break
    return issues

def _detect_professional_data_gap_claims(
    text: str,
    *,
    comparable_companies_available: bool = False,
    trading_data_available: bool = False,
    forecast_facts_available: bool = False,
) -> List[str]:
    joined_text = _clean_text_block(text)
    if not joined_text:
        return []

    issues: List[str] = []
    comparable_markers = [
        "同业比较无法进行",
        "估值与同业比较无法有效进行",
        "可比样本不足",
        "缺少可比公司",
        "无法开展同业比较",
    ]
    trading_markers = [
        "交易结构无法有效进行",
        "市场表现无法评估",
        "无法评估市场表现",
        "交易面无法有效进行",
        "缺少交易数据",
        "缺少技术数据",
    ]
    forecast_markers = [
        "缺少预期差信号",
        "缺乏预期差信号",
        "预期差信号不足",
        "缺少事件催化",
        "无法判断预期差",
    ]
    if comparable_companies_available and any(marker in joined_text for marker in comparable_markers):
        issues.append("已提供 comparable_companies，仍误报同业比较缺口。")
    if trading_data_available and any(marker in joined_text for marker in trading_markers):
        issues.append("已提供 market/technical 数据，仍误报交易或市场表现缺口。")
    if forecast_facts_available and any(marker in joined_text for marker in forecast_markers):
        issues.append("已提供 forecast_facts，仍误报预期差或事件催化缺口。")
    return issues

def _detect_trading_ma_position_contradictions(text: str, data_package: Dict[str, Any]) -> List[str]:
    joined_text = _clean_text_block(text).lower()
    if not joined_text:
        return []

    technical = dict(data_package.get("technical") or {})
    market = dict(data_package.get("market") or {})
    latest_close = _parse_float(technical.get("latest_close"))
    if latest_close is None:
        latest_close = _parse_float(market.get("latest_close"))
    ma20 = _parse_float(technical.get("ma20"))
    ma60 = _parse_float(technical.get("ma60"))

    issues: List[str] = []
    if latest_close is not None and ma20 is not None:
        if latest_close > ma20 and any(marker in joined_text for marker in ["20日均线下方", "低于20日均线", "低于ma20"]):
            issues.append("最新收盘价高于 ma20，但文本写成低于 20 日均线。")
        if latest_close < ma20 and any(marker in joined_text for marker in ["20日均线上方", "高于20日均线", "高于ma20"]):
            issues.append("最新收盘价低于 ma20，但文本写成高于 20 日均线。")
    if latest_close is not None and ma60 is not None:
        if latest_close > ma60 and any(marker in joined_text for marker in ["60日均线下方", "低于60日均线", "低于ma60"]):
            issues.append("最新收盘价高于 ma60，但文本写成低于 60 日均线。")
        if latest_close < ma60 and any(marker in joined_text for marker in ["60日均线上方", "高于60日均线", "高于ma60"]):
            issues.append("最新收盘价低于 ma60，但文本写成高于 60 日均线。")
    return issues

def _detect_expectation_unsupported_attributions(text: str, data_package: Dict[str, Any]) -> List[str]:
    joined_text = _clean_text_block(text)
    if not joined_text:
        return []
    try:
        package_text = json.dumps(data_package or {}, ensure_ascii=False, default=str)
    except TypeError:
        package_text = str(data_package or "")

    issues: List[str] = []
    for marker in PROFESSIONAL_RESEARCH_EXPECTATION_UNSUPPORTED_ATTRIBUTION_MARKERS:
        if marker in joined_text and marker not in package_text:
            issues.append("预期差分析师将未由输入支持的归因写成事实：{}。".format(marker))
            break
    return issues

def _text_contains_any(text: str, markers: Sequence[str]) -> bool:
    normalized = _clean_text_block(text)
    return any(marker in normalized for marker in markers if marker)

def _count_text_markers(text: str, markers: Sequence[str]) -> int:
    normalized = _clean_text_block(text)
    return sum(1 for marker in markers if marker and marker in normalized)

def _looks_like_process_style_summary(text: str) -> bool:
    normalized = _collapse_text(text)
    if not normalized:
        return False
    if _text_contains_any(normalized, PROFESSIONAL_RESEARCH_PROCESS_STYLE_MARKERS):
        return True
    return _text_contains_any(normalized, PROFESSIONAL_RESEARCH_WEAK_MAIN_CLAUSE_MARKERS) and not _text_contains_any(
        normalized,
        ["业绩", "盈利", "估值", "交易结构", "龙头", "预增", "现金流", "ROE"],
    )

def _section_has_substantive_analysis(
    title: str,
    body: str,
    analyst_data_packages: Dict[str, Dict[str, Any]],
) -> bool:
    normalized = _collapse_text(body)
    if not normalized:
        return False
    if title == "核心结论":
        return not _looks_like_process_style_summary(normalized) and _text_contains_any(
            normalized,
            ["业绩", "盈利", "估值", "交易结构", "龙头", "景气", "兑现", "催化"],
        )
    if title == "预期差":
        return _text_contains_any(normalized, ["预增", "业绩预告", "催化", "预期差", "202"]) and _text_contains_any(
            normalized,
            ["意味着", "反映", "触发", "带来", "验证", "升级", "切回", "隐含", "假设", "挑战", "缺口", "压力"],
        )
    if title == "盈利分析":
        return _text_contains_any(normalized, ["ROE", "现金流", "净利润", "盈利", "经营质量"]) and _text_contains_any(
            normalized,
            ["意味着", "说明", "反映", "支撑", "证明", "确认", "量化", "恶化", "收缩", "下降"],
        )
    if title == "估值定位":
        valuation_package = dict(analyst_data_packages.get("估值/同业分析师") or {})
        peer_names = [
            str(peer.get("name", "")).strip()
            for peer in list(valuation_package.get("comparable_companies") or [])
            if str(peer.get("name", "")).strip()
        ]
        return (
            (_text_contains_any(normalized, peer_names) or _text_contains_any(normalized, ["PE", "PB", "ROE"]))
            and _text_contains_any(normalized, ["高于", "低于", "相较", "溢价", "折价", "领先", "分位"])
        )
    if title == "交易结构":
        return _count_text_markers(
            normalized,
            ["涨幅", "涨跌幅", "均线", "MACD", "RSI", "量比", "换手", "量能", "成交", "ma20", "ma60", "支撑", "阻力", "动量"],
        ) >= 2
    if title == "风险与验证点":
        return _text_contains_any(normalized, ["风险", "验证", "若", "如果", "一旦", "关注", "跟踪", "触发"])
    return True

def _collect_chief_style_issues(
    summary: str,
    section_map: Dict[str, str],
    analyst_data_packages: Dict[str, Dict[str, Any]],
) -> tuple[List[str], List[str]]:
    issues: List[str] = []
    rewrite_actions: List[str] = []

    if _looks_like_process_style_summary(summary):
        issues.append("摘要仍是流程型或跟踪型表述，未先给出正式主线判断。")
        rewrite_actions.append("summary 不能写成流程说明，必须先写主线判断，再交代证据链和结论含义。")

    for title in PROFESSIONAL_RESEARCH_SECTION_TITLES:
        body = _clean_text_block(section_map.get(title, ""))
        if not body:
            continue
        if title != "风险与验证点" and _text_contains_any(body, PROFESSIONAL_RESEARCH_PROCESS_STYLE_MARKERS):
            issues.append("{}章节仍带流程总结措辞。".format(title))
            rewrite_actions.append("{}章节不要写“综合分析师判断/已整理完成”等流程说明。".format(title))
        if title != "风险与验证点" and not _section_has_substantive_analysis(title, body, analyst_data_packages):
            issues.append("{}章节缺少判断、证据与含义的实质分析。".format(title))
            if title == "估值定位":
                rewrite_actions.append("估值定位必须结合可比公司、PE/PB/ROE 或溢价关系做出定位，不得只写模板句。")
            elif title == "预期差":
                rewrite_actions.append("预期差必须解释业绩预告如何改变预期，不得只写继续关注公告。")
            elif title == "交易结构":
                rewrite_actions.append("交易结构必须引用涨跌幅、均线、MACD、RSI、量比、换手率等真实信号，判断对主线是支持、削弱或暂未确认。")
            else:
                rewrite_actions.append("{}章节必须写成“判断 + 证据 + 含义”，不能停留在结论复述。".format(title))

    return issues, rewrite_actions

def _detect_professional_amount_unit_slips(
    text: str,
    analyst_data_packages: Dict[str, Dict[str, Any]],
) -> List[str]:
    normalized_text = _clean_text_block(text)
    if not normalized_text:
        return []

    event_package = dict(analyst_data_packages.get("预期差/事件分析师") or {})
    raw_event_texts: List[str] = []
    for item in list(event_package.get("event_facts") or []):
        if not isinstance(item, dict):
            continue
        raw_event_texts.extend(str(metric or "") for metric in list(item.get("key_metrics") or []))
        raw_event_texts.append(str(item.get("signal_reason", "") or ""))

    issues: List[str] = []
    for raw_text in raw_event_texts:
        for match in re.finditer(r"(?P<amount>(?:\d{1,3}(?:,\d{3})+|\d{9,})(?:\.\d+)?)元", str(raw_text or "")):
            amount_yuan = _parse_float(match.group("amount").replace(",", ""))
            if amount_yuan is None:
                continue
            expected_yi = amount_yuan / 100000000.0
            if expected_yi < 10:
                continue
            wrong_yi = expected_yi / 10.0
            wrong_variants = {
                "{:.2f}亿元".format(wrong_yi).rstrip("0").rstrip(".").replace(".亿元", "亿元"),
                "{:.1f}亿元".format(wrong_yi).rstrip("0").rstrip(".").replace(".亿元", "亿元"),
            }
            expected_variants = {
                "{:.2f}亿元".format(expected_yi).rstrip("0").rstrip(".").replace(".亿元", "亿元"),
                "{:.1f}亿元".format(expected_yi).rstrip("0").rstrip(".").replace(".亿元", "亿元"),
            }
            if any(variant in normalized_text for variant in wrong_variants) and not any(
                variant in normalized_text for variant in expected_variants
            ):
                issues.append(
                    "金额单位疑似错换：{} 应约为 {}，总稿出现了接近十分之一的亿元数。".format(
                        match.group(0),
                        _format_yuan_as_yi_amount(amount_yuan),
                    )
                )
    return issues

__all__ = [
    '_iter_exception_leaves',
    '_classify_runtime_exception',
    '_failed_tool_result',
    '_tool_result_is_expected_no_data',
    '_pick_role_boundary_issues',
    '_detect_professional_data_gap_claims',
    '_detect_trading_ma_position_contradictions',
    '_detect_expectation_unsupported_attributions',
    '_text_contains_any',
    '_count_text_markers',
    '_looks_like_process_style_summary',
    '_section_has_substantive_analysis',
    '_collect_chief_style_issues',
    '_detect_professional_amount_unit_slips',
]
