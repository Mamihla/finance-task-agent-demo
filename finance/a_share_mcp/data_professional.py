"""Professional analyst briefing package helpers."""

from __future__ import annotations

import re
from statistics import median
from typing import Any, Dict, List, Sequence

from finance.a_share_mcp.contracts import *
from finance.a_share_mcp.data_text import _clean_text_block
from finance.a_share_mcp.data_metrics import *
from finance.a_share_mcp.data_snapshots import (
    _build_professional_valuation_package_snapshot,
    _build_trading_market_snapshot,
    _build_valuation_market_profile,
    _build_valuation_profit_reference,
)
from finance.a_share_mcp.data_events import (
    _build_core_event_must_use_facts,
    _company_name_is_unknown,
    _extract_company_name_from_event_title,
)

def _normalize_professional_peer_fallback_key(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip().lower()

def _resolve_controlled_professional_peer_candidates(
    company_name: str,
    stock_code: str,
    industry_name: str,
) -> List[Dict[str, str]]:
    normalized_company_name = _normalize_professional_peer_fallback_key(company_name)
    normalized_stock_code = _normalize_professional_peer_fallback_key(stock_code)
    normalized_industry_name = _normalize_professional_peer_fallback_key(industry_name)
    normalized_stock_code = normalized_stock_code.removeprefix("sh.").removeprefix("sz.")
    industry_aliases = {"c36汽车制造业", "汽车制造业", "c36"}
    if (
        normalized_company_name == "比亚迪"
        or normalized_stock_code == "002594"
        or normalized_industry_name in industry_aliases
    ):
        return list(PROFESSIONAL_RESEARCH_CONTROLLED_PEER_CANDIDATES)
    return []

def _peer_snapshot_has_comparable_metrics(peer_snapshot: Dict[str, Any]) -> bool:
    return any(
        peer_snapshot.get(field_name) is not None
        for field_name in ("pe_ttm", "pb_mrq", "roe_avg", "change_20d")
    )

def _classify_comparable_peer_type(peer_snapshot: Dict[str, Any]) -> str:
    existing_peer_type = str(peer_snapshot.get("peer_type", "")).strip()
    pe_ttm = _parse_float(peer_snapshot.get("pe_ttm"))
    roe_avg = _parse_float(peer_snapshot.get("roe_avg"))
    if (pe_ttm is not None and pe_ttm < 0) or (roe_avg is not None and roe_avg < 0):
        return "excluded_loss"
    return existing_peer_type

def _value_has_content(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return any(_value_has_content(item) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_value_has_content(item) for item in value)
    return True

def _has_meaningful_snapshot(payload: Dict[str, Any]) -> bool:
    return isinstance(payload, dict) and any(_value_has_content(value) for value in payload.values())

def _has_sufficient_comparable_depth(data_package: Dict[str, Any]) -> bool:
    comparable_depth_status = str(data_package.get("comparable_depth_status", "")).strip().lower()
    if comparable_depth_status:
        return comparable_depth_status == "ok"
    return len(list(data_package.get("comparable_companies") or [])) >= 2

def _build_professional_writing_facts(analyst_role: str, data_package: Dict[str, Any]) -> List[str]:
    facts: List[str] = []
    if analyst_role == "基本面分析师":
        facts.extend(str(item).strip() for item in list(data_package.get("financial_facts") or [])[:4] if str(item).strip())
        return facts[:4]

    if analyst_role == "估值/同业分析师":
        valuation_snapshot = dict(data_package.get("valuation") or {})
        market_profile = dict(data_package.get("market_profile") or {})
        derived_valuation = dict(data_package.get("derived_valuation") or {})
        profit_reference = dict(data_package.get("profit_reference") or {})
        company_facts: List[str] = []
        if _value_has_content(valuation_snapshot):
            company_facts.append(
                "公司自身估值快照：PE(TTM) {}，PB(MRQ) {}。".format(
                    _format_professional_metric(valuation_snapshot.get("latest_pe_ttm"), suffix="x"),
                    _format_professional_metric(valuation_snapshot.get("latest_pb_mrq"), suffix="x"),
                )
            )
        if _value_has_content(market_profile):
            company_facts.append(
                "公司市值快照：总市值 {}，流通市值 {}。".format(
                    _format_billions_amount(_parse_float(market_profile.get("total_market_cap"))),
                    _format_billions_amount(_parse_float(market_profile.get("float_market_cap"))),
                )
            )
        if _value_has_content(derived_valuation):
            derived_parts = [
                "同业PE中位数 {}x，公司PE相对溢价 {}%".format(
                    _format_professional_metric(derived_valuation.get("peer_pe_median"), digits=2),
                    _format_professional_metric(derived_valuation.get("pe_premium_pct"), digits=2),
                ),
                "同业PB中位数 {}x，公司PB相对溢价 {}%".format(
                    _format_professional_metric(derived_valuation.get("peer_pb_median"), digits=2),
                    _format_professional_metric(derived_valuation.get("pb_premium_pct"), digits=2),
                ),
            ]
            implied_net_profit_yuan = _parse_float(derived_valuation.get("implied_net_profit_yuan"))
            if implied_net_profit_yuan is not None:
                derived_parts.append("PE反推隐含净利润约 {}".format(_format_yuan_as_yi_amount(implied_net_profit_yuan)))
            company_facts.append("系统派生估值校验：{}。".format("；".join(derived_parts)))
        if _value_has_content(profit_reference):
            company_facts.append(
                "最新利润参照：{}归母净利润约 {}，简单年化约 {}。".format(
                    str(profit_reference.get("latest_period", "")).strip() or "最新披露期",
                    _format_yuan_as_yi_amount(_parse_float(profit_reference.get("latest_net_profit_yuan"))),
                    (
                        "{}亿元".format(
                            _format_professional_metric(profit_reference.get("annualized_net_profit_yi"), digits=2)
                        )
                        if _parse_float(profit_reference.get("annualized_net_profit_yi")) is not None
                        else "未返回"
                    ),
                )
            )
        peer_facts = []
        for peer in list(data_package.get("comparable_companies") or [])[:4]:
            peer_name = str(peer.get("name", "")).strip()
            if not peer_name:
                continue
            peer_facts.append(
                "{}：PE {}，PB {}，ROE {}，近20日涨跌幅 {}。".format(
                    peer_name,
                    _format_professional_metric(peer.get("pe_ttm"), suffix="x"),
                    _format_professional_metric(peer.get("pb_mrq"), suffix="x"),
                    _format_professional_metric(peer.get("roe_avg"), suffix="%"),
                    _format_professional_metric(peer.get("change_20d"), suffix="%"),
                )
            )
        return [*company_facts, *peer_facts][:6]

    if analyst_role == "预期差/事件分析师":
        event_facts = list(data_package.get("event_facts") or [])
        signal_snapshot = dict(data_package.get("signal_snapshot") or {})
        forecast_count = int(signal_snapshot.get("forecast_count") or 0)
        core_event_facts = _build_core_event_must_use_facts(event_facts)
        if core_event_facts:
            facts.extend(core_event_facts)
            return facts[:4]
        if forecast_count <= 0:
            facts.append("本窗口未出现新的业绩预告或重大事件，预期整体维持不变，更接近符合预期而非新增预期差。")
        facts.extend(
            _normalize_yuan_amounts_to_yi(str(item).strip())
            for item in list(data_package.get("forecast_facts") or [])[:3]
            if str(item).strip()
        )
        facts.extend(
            _normalize_yuan_amounts_to_yi(str(item).strip())
            for item in list(data_package.get("event_risks") or [])[:2]
            if str(item).strip()
        )
        return facts[:5]

    if analyst_role == "交易面分析师":
        market_snapshot = dict(data_package.get("market") or {})
        technical_snapshot = dict(data_package.get("technical") or {})
        if _value_has_content(market_snapshot):
            facts.append(
                "交易快照：近20日涨跌幅 {}，近60日涨跌幅 {}，量比 {}，近20日平均换手率 {}。".format(
                    _format_professional_metric(market_snapshot.get("change_20d"), suffix="%"),
                    _format_professional_metric(market_snapshot.get("change_60d"), suffix="%"),
                    _format_professional_metric(market_snapshot.get("volume_ratio"), digits=2),
                    _format_professional_metric(market_snapshot.get("turnover_avg_20d"), suffix="%"),
                )
            )
        if _value_has_content(technical_snapshot):
            facts.append(
                "技术快照：20日均线 {}，60日均线 {}，MACD 柱 {}，RSI14 {}。".format(
                    _format_professional_metric(technical_snapshot.get("ma20")),
                    _format_professional_metric(technical_snapshot.get("ma60")),
                    _format_professional_metric(technical_snapshot.get("macd_hist")),
                    _format_professional_metric(technical_snapshot.get("rsi14")),
                )
            )
        facts.extend(str(item).strip() for item in list(data_package.get("market_facts") or [])[:2] if str(item).strip())
        return facts[:4]

    return facts

def _normalize_comparable_companies(peers: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    normalized_peers: List[Dict[str, Any]] = []
    for peer in peers:
        if not isinstance(peer, dict):
            continue
        peer_code = str(peer.get("code", "")).strip()
        peer_name = str(peer.get("name", "")).strip()
        if not peer_code or not peer_name:
            continue
        normalized_peer = {
            "code": peer_code,
            "name": peer_name,
            "industry": str(peer.get("industry", "")).strip(),
            "peer_type": str(peer.get("peer_type", "")).strip(),
            "pe_ttm": _parse_float(peer.get("pe_ttm")),
            "pb_mrq": _parse_float(peer.get("pb_mrq")),
            "roe_avg": _parse_float(peer.get("roe_avg")),
            "change_20d": _parse_float(peer.get("change_20d")),
        }
        normalized_peer["peer_type"] = _classify_comparable_peer_type(normalized_peer)
        normalized_peers.append(normalized_peer)
        if len(normalized_peers) >= 5:
            break
    return normalized_peers

def _build_comparable_depth_meta(peers: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    normalized_peers = _normalize_comparable_companies(peers)
    valuation_comparable_companies = [
        dict(peer)
        for peer in normalized_peers
        if str(peer.get("peer_type", "")).strip() != "excluded_loss"
    ]
    if len(valuation_comparable_companies) >= 2:
        return {
            "comparable_companies": normalized_peers,
            "valuation_comparable_companies": valuation_comparable_companies,
            "comparable_depth_status": "ok",
            "comparable_depth_gap": "",
        }
    return {
        "comparable_companies": normalized_peers,
        "valuation_comparable_companies": valuation_comparable_companies,
        "comparable_depth_status": "insufficient",
        "comparable_depth_gap": "同业比较样本不足 2 家，当前只能提供有限对照快照。",
    }

def _build_professional_time_window(context_payload: Dict[str, Any]) -> str:
    latest_trading_date = str(context_payload.get("latest_trading_date", "")).strip()
    analysis_timeframe = str(context_payload.get("analysis_timeframe", "")).strip()
    if analysis_timeframe and latest_trading_date:
        return "{}（最新交易日 {}）".format(analysis_timeframe, latest_trading_date)
    return analysis_timeframe or latest_trading_date or "未返回"

def _resolve_professional_company_name(
    company_name: str,
    context_payload: Dict[str, Any],
    analyst_data_packages: Dict[str, Dict[str, Any]] | None = None,
) -> str:
    for candidate in [
        company_name,
        str(dict(context_payload.get("company_profile") or {}).get("code_name", "")).strip(),
        str(context_payload.get("company_name", "")).strip(),
    ]:
        if not _company_name_is_unknown(candidate):
            return str(candidate).strip()

    packages = dict(analyst_data_packages or context_payload.get("analyst_data_packages") or {})
    event_package = dict(packages.get("预期差/事件分析师") or {})
    for item in list(event_package.get("event_facts") or []):
        if not isinstance(item, dict):
            continue
        resolved = _extract_company_name_from_event_title(str(item.get("announcement_title", "")).strip())
        if resolved:
            return resolved
    return str(company_name or context_payload.get("company_name", "") or "公司").strip() or "公司"

def _build_professional_company_comparison_row(
    context_payload: Dict[str, Any],
    snapshots: Dict[str, Any],
) -> Dict[str, Any]:
    market_snapshot = dict(snapshots.get("market") or {})
    valuation_snapshot = dict(snapshots.get("valuation") or {})
    fundamental_snapshot = dict(snapshots.get("fundamental") or {})
    latest_quarter = next(iter(fundamental_snapshot.get("quarters") or []), {})
    return {
        "code": str(context_payload.get("stock_code", "")).strip(),
        "name": str(context_payload.get("company_name", "")).strip(),
        "industry": str(dict(context_payload.get("company_profile") or {}).get("industry", "")).strip(),
        "pe_ttm": _parse_float(valuation_snapshot.get("latest_pe_ttm")),
        "pb_mrq": _parse_float(valuation_snapshot.get("latest_pb_mrq")),
        "roe_avg": _parse_float(latest_quarter.get("roe_avg")),
        "change_20d": _parse_float(market_snapshot.get("change_20d")),
    }

def _build_professional_comparison_table(
    context_payload: Dict[str, Any],
    snapshots: Dict[str, Any],
    peers: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    comparison_table = [
        _build_professional_company_comparison_row(context_payload, snapshots),
        *_normalize_comparable_companies(peers),
    ]
    deduped: List[Dict[str, Any]] = []
    seen_codes: set[str] = set()
    for row in comparison_table:
        code = str(row.get("code", "")).strip()
        name = str(row.get("name", "")).strip()
        if not code or not name or code in seen_codes:
            continue
        deduped.append(row)
        seen_codes.add(code)
    return deduped[:6]

def _build_professional_valuation_derived_metrics(data_package: Dict[str, Any]) -> Dict[str, Any]:
    valuation_snapshot = dict(data_package.get("valuation") or {})
    market_profile = dict(data_package.get("market_profile") or {})
    comparison_table = list(data_package.get("comparison_table") or [])
    company_row = dict(comparison_table[0]) if comparison_table and isinstance(comparison_table[0], dict) else {}
    peers = [
        dict(peer)
        for peer in list(data_package.get("valuation_comparable_companies") or data_package.get("comparable_companies") or [])
        if isinstance(peer, dict)
    ]

    latest_pe = _positive_float(valuation_snapshot.get("latest_pe_ttm"))
    latest_pb = _positive_float(valuation_snapshot.get("latest_pb_mrq"))
    peer_pe_values = [value for value in (_positive_float(peer.get("pe_ttm")) for peer in peers) if value is not None]
    peer_pb_values = [value for value in (_positive_float(peer.get("pb_mrq")) for peer in peers) if value is not None]
    peer_pe_median = float(median(peer_pe_values)) if peer_pe_values else None
    peer_pb_median = float(median(peer_pb_values)) if peer_pb_values else None
    total_market_cap = _positive_float(market_profile.get("total_market_cap"))
    implied_net_profit_yuan = (
        total_market_cap / latest_pe if total_market_cap is not None and latest_pe is not None else None
    )

    company_roe = _positive_float(company_row.get("roe_avg"))
    company_pb_to_roe = latest_pb / company_roe if latest_pb is not None and company_roe is not None else None
    peer_pb_to_roe: List[Dict[str, Any]] = []
    for peer in peers:
        peer_pb = _positive_float(peer.get("pb_mrq"))
        peer_roe = _positive_float(peer.get("roe_avg"))
        if peer_pb is None or peer_roe is None:
            continue
        peer_pb_to_roe.append(
            {
                "name": str(peer.get("name", "")).strip(),
                "pb_to_roe": _round_optional(peer_pb / peer_roe, 4),
            }
        )

    return {
        "peer_count": len(peers),
        "peer_pe_median": _round_optional(peer_pe_median, 4),
        "peer_pb_median": _round_optional(peer_pb_median, 4),
        "pe_premium_pct": _round_optional(((latest_pe / peer_pe_median) - 1.0) * 100.0, 2)
        if latest_pe is not None and peer_pe_median not in (None, 0)
        else None,
        "pb_premium_pct": _round_optional(((latest_pb / peer_pb_median) - 1.0) * 100.0, 2)
        if latest_pb is not None and peer_pb_median not in (None, 0)
        else None,
        "implied_net_profit_yuan": _round_optional(implied_net_profit_yuan, 4),
        "implied_net_profit_yi": _round_optional(implied_net_profit_yuan / 100000000.0, 4)
        if implied_net_profit_yuan is not None
        else None,
        "company_pb_to_roe": _round_optional(company_pb_to_roe, 4),
        "peer_pb_to_roe": peer_pb_to_roe,
        "calculation_rule": "PE/PB中位数、溢价率和隐含净利润由系统按同一数据包预先计算，公开报告不得另造一套口径。",
    }

def _build_professional_signal_snapshot(
    analyst_role: str,
    context_payload: Dict[str, Any],
    snapshots: Dict[str, Any],
) -> Dict[str, Any]:
    market_snapshot = dict(snapshots.get("market") or {})
    technical_snapshot = dict(snapshots.get("technical") or {})
    valuation_snapshot = dict(snapshots.get("valuation") or {})
    fundamental_snapshot = dict(snapshots.get("fundamental") or {})
    latest_quarter = next(iter(fundamental_snapshot.get("quarters") or []), {})
    fundamental_direct_data = dict(context_payload.get("fundamental_direct_data") or {})
    profit_metrics = dict(fundamental_direct_data.get("profit_metrics") or {})
    if analyst_role == "基本面分析师":
        return {
            "latest_period": str(fundamental_snapshot.get("latest_period", "")).strip() or str(latest_quarter.get("period", "")).strip(),
            "roe_avg": _parse_float(profit_metrics.get("roe_avg")) if profit_metrics.get("roe_avg") is not None else _parse_float(latest_quarter.get("roe_avg")),
            "net_profit": _parse_float(profit_metrics.get("net_profit")) if profit_metrics.get("net_profit") is not None else _parse_float(latest_quarter.get("net_profit")),
            "cfo_to_np": _parse_float(latest_quarter.get("cfo_to_np")),
            "cfo_to_or": _parse_float(latest_quarter.get("cfo_to_or")),
        }
    if analyst_role == "估值/同业分析师":
        return {
            "latest_trade_date": str(market_snapshot.get("latest_trade_date", "")).strip(),
            "pe_ttm": _parse_float(valuation_snapshot.get("latest_pe_ttm")),
            "pb_mrq": _parse_float(valuation_snapshot.get("latest_pb_mrq")),
            "total_market_cap": _parse_float(market_snapshot.get("total_market_cap")),
            "float_market_cap": _parse_float(market_snapshot.get("float_market_cap")),
            "change_20d": _parse_float(market_snapshot.get("change_20d")),
        }
    if analyst_role == "预期差/事件分析师":
        research_facts = dict(context_payload.get("research_facts") or {})
        event_facts = list(research_facts.get("event_facts") or [])
        forecast_facts = list(research_facts.get("forecast_facts") or [])
        return {
            "latest_trading_date": str(context_payload.get("latest_trading_date", "")).strip(),
            "analysis_timeframe": str(context_payload.get("analysis_timeframe", "")).strip(),
            "forecast_count": len(event_facts) if event_facts else len(forecast_facts),
            "risk_count": len(list(research_facts.get("risk_facts") or [])),
        }
    return {
        "latest_trade_date": str(market_snapshot.get("latest_trade_date", "")).strip(),
        "latest_close": _parse_float(market_snapshot.get("latest_close")),
        "change_20d": _parse_float(market_snapshot.get("change_20d")),
        "change_60d": _parse_float(market_snapshot.get("change_60d")),
        "volume_ratio": _parse_float(market_snapshot.get("volume_ratio")),
        "turnover_avg_20d": _parse_float(market_snapshot.get("turnover_avg_20d")),
        "ma20": _parse_float(technical_snapshot.get("ma20")),
        "ma60": _parse_float(technical_snapshot.get("ma60")),
        "macd_hist": _parse_float(technical_snapshot.get("macd_hist")),
        "rsi14": _parse_float(technical_snapshot.get("rsi14")),
    }

def _build_professional_briefing_contract(
    analyst_role: str,
    data_package: Dict[str, Any],
    context_payload: Dict[str, Any],
    snapshots: Dict[str, Any],
    comparable_meta: Dict[str, Any],
) -> Dict[str, Any]:
    contract = {
        "role_objective": "",
        "must_answer": [],
        "forbidden_claims": [
            "不得越界替其他分析师下结论。",
            "不得把流程说明、资料有限、继续跟踪当成主结论。",
        ],
        "time_window": _build_professional_time_window(context_payload),
        "signal_snapshot": _build_professional_signal_snapshot(analyst_role, context_payload, snapshots),
    }
    if analyst_role == "基本面分析师":
        contract["role_objective"] = "从少数关键财务信号中提炼经营画像，判断盈利质量、ROE驱动、现金含金量和杠杆可持续性；不要平均罗列指标。"
        contract["must_answer"] = [
            "本期最核心的基本面主线是什么？请用一句经营画像概括。",
            "哪一个指标最能支撑该主线？它对应的业务含义是什么？",
            "ROE 主要由利润率、资产周转还是杠杆驱动？杜邦结果如何验证这一点？",
            "现金流质量与利润率趋势如何共同解释盈利质量？",
            "杠杆和流动性是支撑项、风险项还是需要观察的条件项？",
        ]
    elif analyst_role == "估值/同业分析师":
        contract["role_objective"] = "把估值写成一个待验证的定价假设：判断公司是历史低分位下的估值底、盈利下修后的估值陷阱，还是被同业溢价和利润修复预期共同支撑的中间状态。"
        contract["must_answer"] = [
            "当前最核心的估值矛盾是什么：历史低分位是否等于便宜，还是盈利下修后的估值陷阱？",
            "纵向历史分位需要怎样校准？历史高景气估值中枢和当前盈利变化分别如何影响“便宜”判断？",
            "横向同业对比中，PE 溢价和 PB 溢价分别在定价什么？利润规模、ROE、品牌/龙头地位还是成长预期？",
            "PB-ROE 框架下，当前 PB 定价是否被 ROE 水平支撑？若 ROE 下修，PB 是否会双重压缩？",
            "隐含净利润与当前利润/年化利润相比，说明市场是在确认现有盈利，还是提前定价利润修复？",
            "后续最关键的一个验证变量是什么？它如何区分估值底和估值陷阱？",
        ]
        contract["comparison_table"] = _build_professional_comparison_table(
            context_payload,
            snapshots,
            list(comparable_meta.get("comparable_companies") or []),
        )
        contract["derived_valuation"] = _build_professional_valuation_derived_metrics(
            {**data_package, **contract}
        )
    elif analyst_role == "预期差/事件分析师":
        contract["role_objective"] = "识别公告或经营事件打破了哪一个预期锚，并判断预期差性质、信号传导链、对冲因素和后续验证窗口；只有提供明确一致预期基准时，才表述为相对市场预期。"
        contract["must_answer"] = [
            "当前被打破或被验证的预期锚是什么？销量增长、利润韧性、现金流质量、股东回报还是战略叙事？",
            "预期差性质是方向差、幅度差、时间点差还是叙事差？为什么？",
            "最高权重事件是什么？它如何改变经营叙事或预期验证压力？",
            "多条事件是否形成递进链？若只有一条公告，请构建公告内部链条。",
            "是否存在对冲因素？它们是中长期竞争力还是短期利润修复证据？",
            "最关键验证窗口是什么？A/B 两种情景如何改变市场对当前信号的解读？",
        ]
    else:
        contract["role_objective"] = "判断价格和量能是否支持、削弱或暂未确认前述主线，并说明当前交易结构的确认度。"
        contract["must_answer"] = [
            "价格和量能是否支持、削弱或暂未确认前述主线？",
            "当前更接近支持、分化还是拖累？",
        ]
    enriched_package = {**data_package, **contract}
    enriched_package["must_use_facts"] = _build_professional_writing_facts(analyst_role, enriched_package)[:6]
    return enriched_package

def _derive_professional_analyst_data_packages(context_payload: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    existing_packages = dict(context_payload.get("analyst_data_packages") or {})

    research_facts = dict(context_payload.get("research_facts") or {})
    snapshots = dict(context_payload.get("snapshots") or {})
    fundamental_direct_data = dict(context_payload.get("fundamental_direct_data") or {})
    valuation_market_profile = _build_valuation_market_profile(dict(snapshots.get("market") or {}))
    valuation_profit_reference = _build_valuation_profit_reference(snapshots)
    trading_market_snapshot = _build_trading_market_snapshot(dict(snapshots.get("market") or {}))
    trading_price_series = list(snapshots.get("price_series") or [])
    overview_package = {
        "company_name": str(context_payload.get("company_name", "")).strip(),
        "stock_code": str(context_payload.get("stock_code", "")).strip(),
        "latest_trading_date": str(context_payload.get("latest_trading_date", "")).strip(),
        "analysis_timeframe": str(context_payload.get("analysis_timeframe", "")).strip(),
        "analysis_source": str(context_payload.get("analysis_source", MCP_ANALYSIS_SOURCE)).strip() or MCP_ANALYSIS_SOURCE,
        "company_profile": dict(context_payload.get("company_profile") or {}),
    }
    comparable_meta = _build_comparable_depth_meta(
        list(
            (existing_packages.get("估值/同业分析师") or {}).get("comparable_companies")
            or context_payload.get("comparable_companies")
            or []
        )
    )
    if existing_packages:
        packages = dict(existing_packages)
        packages["估值/同业分析师"] = {
            **dict(existing_packages.get("估值/同业分析师") or {}),
            "market_profile": valuation_market_profile,
            "valuation": _build_professional_valuation_package_snapshot(
                dict((existing_packages.get("估值/同业分析师") or {}).get("valuation") or snapshots.get("valuation") or {})
            ),
            "growth_data": dict(fundamental_direct_data.get("growth_data") or {}) or None,
            "profit_reference": valuation_profit_reference,
            **comparable_meta,
        }
        packages["预期差/事件分析师"] = {
            **dict(existing_packages.get("预期差/事件分析师") or {}),
            "event_facts": list((existing_packages.get("预期差/事件分析师") or {}).get("event_facts") or research_facts.get("event_facts") or []),
            "forecast_facts": list((existing_packages.get("预期差/事件分析师") or {}).get("forecast_facts") or research_facts.get("forecast_facts") or []),
            "event_risks": list((existing_packages.get("预期差/事件分析师") or {}).get("event_risks") or research_facts.get("risk_facts") or []),
        }
        packages["交易面分析师"] = {
            **dict(existing_packages.get("交易面分析师") or {}),
            "technical": dict((existing_packages.get("交易面分析师") or {}).get("technical") or snapshots.get("technical") or {}),
            "market": trading_market_snapshot,
            "price_series": list((existing_packages.get("交易面分析师") or {}).get("price_series") or trading_price_series),
            "market_facts": list((existing_packages.get("交易面分析师") or {}).get("market_facts") or research_facts.get("market_facts") or []),
        }
    else:
        packages = {
        "基本面分析师": {
            **overview_package,
            "financial_facts": list(research_facts.get("financial_facts") or []),
            "fundamental": dict(snapshots.get("fundamental") or {}),
            "profit_data": dict(fundamental_direct_data.get("profit_data") or {}) or None,
            "dupont_data": dict(fundamental_direct_data.get("dupont_data") or {}) or None,
            "balance_data": dict(fundamental_direct_data.get("balance_data") or {}) or None,
        },
        "估值/同业分析师": {
            **overview_package,
            "market_profile": valuation_market_profile,
            "valuation": _build_professional_valuation_package_snapshot(dict(snapshots.get("valuation") or {})),
            "growth_data": dict(fundamental_direct_data.get("growth_data") or {}) or None,
            "profit_reference": valuation_profit_reference,
            **comparable_meta,
        },
        "预期差/事件分析师": {
            **overview_package,
            "event_facts": list(research_facts.get("event_facts") or []),
            "forecast_facts": list(research_facts.get("forecast_facts") or []),
            "event_risks": list(research_facts.get("risk_facts") or []),
        },
        "交易面分析师": {
            **overview_package,
            "market_facts": list(research_facts.get("market_facts") or []),
            "technical": dict(snapshots.get("technical") or {}),
            "market": trading_market_snapshot,
            "price_series": trading_price_series,
        },
    }
    return {
        analyst_role: _build_professional_briefing_contract(
            analyst_role,
            dict(package),
            context_payload,
            snapshots,
            comparable_meta,
        )
        for analyst_role, package in packages.items()
    }

__all__ = [
    '_normalize_professional_peer_fallback_key',
    '_resolve_controlled_professional_peer_candidates',
    '_peer_snapshot_has_comparable_metrics',
    '_classify_comparable_peer_type',
    '_value_has_content',
    '_has_meaningful_snapshot',
    '_has_sufficient_comparable_depth',
    '_build_professional_writing_facts',
    '_normalize_comparable_companies',
    '_build_comparable_depth_meta',
    '_build_professional_time_window',
    '_resolve_professional_company_name',
    '_build_professional_company_comparison_row',
    '_build_professional_comparison_table',
    '_build_professional_valuation_derived_metrics',
    '_build_professional_signal_snapshot',
    '_build_professional_briefing_contract',
    '_derive_professional_analyst_data_packages'
]
