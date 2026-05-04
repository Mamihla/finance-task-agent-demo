"""Chief report prompt builders."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from finance.a_share_mcp.contracts import *
from finance.a_share_mcp.data_professional import (
    _build_professional_writing_facts,
    _has_meaningful_snapshot,
    _has_sufficient_comparable_depth,
)
from finance.a_share_mcp.prompts_analysts import _build_professional_data_availability_constraints

def _build_chief_data_availability_constraints(analyst_data_packages: Dict[str, Dict[str, Any]]) -> List[str]:
    constraints: List[str] = []
    valuation_package = dict(analyst_data_packages.get("估值/同业分析师") or {})
    trading_package = dict(analyst_data_packages.get("交易面分析师") or {})
    event_package = dict(analyst_data_packages.get("预期差/事件分析师") or {})

    comparable_companies = list(valuation_package.get("comparable_companies") or [])
    if _has_sufficient_comparable_depth(valuation_package) and comparable_companies:
        peer_names = "、".join(
            str(peer.get("name", "")).strip()
            for peer in comparable_companies[:4]
            if str(peer.get("name", "")).strip()
        )
        constraints.append(
            "估值/同业数据已可用（{} 家可比公司：{}），禁止写“同业比较无法进行”“可比样本不足”。".format(
                len(comparable_companies),
                peer_names or "见数据包",
            )
        )

    if _has_meaningful_snapshot(dict(trading_package.get("market") or {})) or _has_meaningful_snapshot(
        dict(trading_package.get("technical") or {})
    ):
        constraints.append("交易面数据已可用，禁止写“市场表现无法评估”“交易结构无法有效进行”。")

    if list(event_package.get("forecast_facts") or []):
        constraints.append("预期差/事件数据已可用，禁止写“缺少预期差信号”“缺少事件催化”。")

    return constraints

def _build_chief_direct_facts(analyst_data_packages: Dict[str, Dict[str, Any]]) -> List[str]:
    facts: List[str] = []
    fundamental_package = dict(analyst_data_packages.get("基本面分析师") or {})
    valuation_package = dict(analyst_data_packages.get("估值/同业分析师") or {})
    trading_package = dict(analyst_data_packages.get("交易面分析师") or {})
    event_package = dict(analyst_data_packages.get("预期差/事件分析师") or {})

    facts.extend(_build_professional_writing_facts("基本面分析师", fundamental_package)[:2])
    facts.extend(_build_professional_writing_facts("估值/同业分析师", valuation_package)[:3])
    facts.extend(_build_professional_writing_facts("交易面分析师", trading_package)[:2])
    facts.extend(_build_professional_writing_facts("预期差/事件分析师", event_package)[:2])
    return facts[:8]

def _build_chief_analyst_digest(
    analyst_outputs: Sequence[Dict[str, Any]],
    analyst_data_packages: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    digest: List[Dict[str, Any]] = []
    for _, analyst_role in PROFESSIONAL_RESEARCH_ANALYST_ORDER:
        output = next(
            (item for item in analyst_outputs if str(item.get("analyst_role", "")).strip() == analyst_role),
            {},
        )
        data_package = dict(analyst_data_packages.get(analyst_role) or {})
        digest.append(
            {
                "analyst_role": analyst_role,
                "headline": str(output.get("headline", "")).strip(),
                "thesis": str(output.get("thesis", "")).strip(),
                "key_evidence": list(output.get("evidence_items") or [])[:3] or _build_professional_writing_facts(analyst_role, data_package)[:3],
                "risk_notes": list(output.get("risk_notes") or [])[:2],
                "chief_analyst_memo": str(output.get("chief_analyst_memo", "")).strip(),
                "must_use_facts": list(data_package.get("must_use_facts") or [])[:4],
            }
        )
    return digest

def _build_chief_input_digest(
    analyst_outputs: Sequence[Dict[str, Any]],
    analyst_data_packages: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    return {
        "role_materials": _build_chief_analyst_digest(analyst_outputs, analyst_data_packages),
        "comparison_table": list(
            dict(analyst_data_packages.get("估值/同业分析师") or {}).get("comparison_table") or []
        )[:4],
        "expectation_signal_snapshot": dict(
            dict(analyst_data_packages.get("预期差/事件分析师") or {}).get("signal_snapshot") or {}
        ),
        "trading_signal_snapshot": dict(
            dict(analyst_data_packages.get("交易面分析师") or {}).get("signal_snapshot") or {}
        ),
    }

def _build_chief_analyst_prompt(
    context_payload: Dict[str, Any],
    analyst_outputs: Sequence[Dict[str, Any]],
    analyst_data_packages: Dict[str, Dict[str, Any]],
) -> str:
    chief_materials = _build_chief_input_digest(analyst_outputs, analyst_data_packages)
    availability_constraints = _build_chief_data_availability_constraints(analyst_data_packages)
    availability_block = "无额外约束。"
    if availability_constraints:
        availability_block = "\n- " + "\n- ".join(availability_constraints)
    direct_facts = _build_chief_direct_facts(analyst_data_packages)
    direct_facts_block = "请综合四位分析师提交内容与 context_payload。"
    if direct_facts:
        direct_facts_block = "\n- " + "\n- ".join(direct_facts)
    return (
        "你是首席分析师，需要将四位分维度分析师的结果整合成正式成品研报。\n"
        "要求：\n"
        "1. 你必须裁决冲突，不能简单拼接四段内容，也不能逐章复读分析师 thesis。\n"
        "2. 只能使用输入材料，不得补充外部信息。\n"
        "3. 严格返回 JSON，不要使用 Markdown 代码块。\n"
        "4. schema 为 {{\"summary\": str, \"sections\": [{{\"title\": str, \"body\": str}}, ...]}}。\n"
        "5. sections 必须且只能按顺序包含：{}。\n\n"
        "成稿风格要求：\n"
        "- summary 必须先给主线判断，再写证据链，不得写成流程说明、整理说明或“继续跟踪价值”。\n"
        "- 除“风险与后续观察”外，每章都要写成“判断 + 证据 + 含义”，不能只给一句模板化结论。\n"
          "- 估值与同业定位必须做相对定位；预期差与事件催化必须解释事件如何改变经营叙事或预期验证压力；交易结构必须用真实量价/技术信号判断对主线的支持、削弱或暂未确认。\n"
          "- 若本窗口没有新增预告或重大事件，预期差与事件催化章节必须明确写“预期维持不变/整体符合预期”，并解释为何市场仍围绕既有主线定价；不得写“无法判断”。\n"
          "- 金额单位必须统一：输入若是“元”，写成“亿元”时必须除以 100,000,000；例如 4,084,551,000元 约为 40.85亿元，不能写成 4.08亿元。\n"
          "- 没有明确一致预期基准时，不得写“市场一致预期”；PE 反推只能写成估值反推隐含利润或当前定价隐含假设。\n"
          "- 只有在该章关键数据确实缺失时，才允许把“资料有限/数据缺口/仍待观察”作为主句式。\n"
        "- 禁止输出质检、返修、低可信、流程跟踪等内部措辞。\n\n"
        "当前数据存在性约束：{}\n\n"
        "可直接引用事实：{}\n\n"
        "context_payload:\n{}\n\n"
        "chief_materials:\n{}\n\n"
        "请直接产出正式总稿。"
    ).format(
        "、".join(PROFESSIONAL_RESEARCH_SECTION_TITLES),
        availability_block,
        direct_facts_block,
        json.dumps(
            {
                "company_name": context_payload.get("company_name", ""),
                "stock_code": context_payload.get("stock_code", ""),
                "latest_trading_date": context_payload.get("latest_trading_date", ""),
                "analysis_timeframe": context_payload.get("analysis_timeframe", ""),
                "analysis_source": context_payload.get("analysis_source", MCP_ANALYSIS_SOURCE),
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        json.dumps(chief_materials, ensure_ascii=False, separators=(",", ":")),
    )

__all__ = [
    '_build_chief_data_availability_constraints',
    '_build_chief_direct_facts',
    '_build_chief_analyst_digest',
    '_build_chief_input_digest',
    '_build_chief_analyst_prompt',
]
