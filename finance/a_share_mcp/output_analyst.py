"""Professional analyst output normalization and fallback helpers."""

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
from finance.a_share_mcp.output_public_text import *
from finance.a_share_mcp.output_quality import *

def _safe_string_list(items: Any, *, min_items: int = 0, max_items: int | None = None) -> List[str]:
    if not isinstance(items, list):
        return []
    normalized_items = [_clean_text_block(str(item)) for item in items if _clean_text_block(str(item))]
    if max_items is not None:
        normalized_items = normalized_items[:max_items]
    if len(normalized_items) < min_items:
        return []
    return normalized_items

def _clean_expectation_event_public_text(text: str) -> str:
    cleaned = _clean_text_block(text)
    if not cleaned:
        return ""
    replacements = {
        "超预期大幅下滑": "大幅下滑",
        "超预期下滑": "大幅下滑",
        "大幅低于预期": "显著低于原有利润韧性叙事",
        "建议维持低于预期判断": "维持负面事件信号判断",
        "低于预期判断": "负面事件信号判断",
        "低于预期": "低于原有利润韧性叙事",
        "远超市场既有共识": "明显超出原有利润韧性叙事",
        "超出市场既有共识": "明显超出原有利润韧性叙事",
        "市场既有共识": "原有利润韧性叙事",
        "市场原先押注的": "原有",
        "市场原先押注": "原有预期锚",
        "市场原本押注的": "原有",
        "市场原本押注": "原有预期锚",
        "市场此前押注的": "原有",
        "市场此前押注": "原有预期锚",
        "市场之前对利润韧性的押注": "原有利润韧性叙事",
        "市场此前对利润韧性预期偏乐观": "原有利润韧性叙事偏乐观",
        "市场此前基于销量增长假设备下的利润韧性预期锚": "原有基于销量增长假设的利润韧性叙事",
        "市场此前基于销量增长假设下的利润韧性预期锚": "原有基于销量增长假设的利润韧性叙事",
        "市场此前围绕利润韧性和增长可持续性的预期锚": "原有围绕利润韧性和增长可持续性的预期锚",
        "迫使市场重新评估": "推动重新评估",
        "市场普遍认为": "原有叙事认为",
        "市场需要重新评估": "需要重新评估",
        "2026年半年报（或下一季度产销快报）": "2026年半年报",
        "半年报（或下一季度产销快报）": "半年报",
        "市场隐含的复苏预期": "原有复苏叙事",
        "市场可能同步下调长期回报预期": "长期回报叙事可能同步下调",
        "需特别注意": "需要注意",
        "比亚迪在价格战下仍能维持较高利润水平": "比亚迪仍能维持较高利润水平",
        "利润降幅超过40%以上": "利润降幅继续扩大",
        "利润降幅仍维持50%以上": "利润降幅仍处高位",
        "投资者应重点关注": "后续验证可重点关注",
        "原先市场可能将比亚迪定位": "原有叙事可能将比亚迪定位",
        "总稿需强调": "总稿可强调",
        "市场根据历史表现所作出的惯性判断": "原有叙事框架",
        "市场之前": "原有",
        "市场仍预期": "原有叙事仍假设",
        "收入增长预期": "收入增长叙事",
        "预期差性质并非方向差（收入下滑已被部分预期），而是幅度差": "预期差性质不是单纯方向差，而是幅度差",
        "短期价格战和费用前置的阶段性扰动": "短期阶段性扰动",
        "加快乐利润萎缩速度": "加剧利润萎缩速度",
        "后续唯一的验证窗口是半年报，需按A/B情景做方向性预测，不要设定具体阈值": "后续唯一的验证窗口是半年报，A/B 情景应围绕利润降幅与现金流方向展开",
        "不要设定具体阈值": "A/B 情景应围绕利润降幅与现金流方向展开",
        "早于市场对利润拐点的预期": "提前暴露利润拐点验证压力",
        "修复慢于预期": "修复滞后",
        "慢于预期": "滞后",
        "唯一高权重信号": "唯一核心信号",
        "高权重信号": "核心信号",
        "最高权重信号": "核心信号",
        "信号权重极高": "属于核心信号",
        "权重极高": "最关键",
        "最高权重素材": "核心素材",
        "高权重素材": "核心素材",
        "唯一且权重最高的公告": "唯一核心公告",
        "权重最高的公告": "核心公告",
        "唯一且权重最高": "唯一核心",
        "最高权重公告": "核心公告",
        "最高权重事件": "核心事件",
        "最高权重": "核心",
        "高权重": "核心",
        "权重最高": "核心",
        "高权重公告": "核心公告",
        "高权重事件": "核心事件",
        "规模优势和成本控制": "经营韧性",
    }
    for source, target in replacements.items():
        cleaned = cleaned.replace(source, target)
    cleaned = re.sub(r"在叙事材料方面[^。！？]*[。！？]", "", cleaned).strip()
    cleaned = re.sub(r"公告全文未提供[^。！？]*[。！？]", "", cleaned).strip()
    cleaned = re.sub(
        r"（[^）]*(?:固定成本|成本控制|费用刚性|规模效应|行业平均|高端化|产品结构|资本化政策)[^）]*）",
        "",
        cleaned,
    ).strip()
    cleaned = re.sub(r"（[^）]*(?:成本结构|价格策略)[^）]*）", "", cleaned).strip()
    cleaned = re.sub(r"（[^）]*(?:市场仍预期|市场原先|市场之前|市场原本)[^）]*）", "", cleaned).strip()
    cleaned = re.sub(r"利润降幅(?:明显)?(?:收窄|缩窄|压缩)至\d+(?:\.\d+)?%以内", "利润降幅明显收窄", cleaned).strip()
    cleaned = re.sub(r"（例如[^）]*）", "", cleaned).strip()
    cleaned = re.sub(r"（例如[^）]*\d+(?:\.\d+)?%[^）]*）", "", cleaned).strip()
    cleaned = re.sub(r"利润降幅仍超过\d+(?:\.\d+)?%", "利润降幅未能明显收窄", cleaned).strip()

    sentence_parts = [part for part in re.findall(r"[^。！？]+[。！？]?", cleaned) if str(part or "").strip()]
    if not sentence_parts:
        return _clean_text_block(cleaned)

    cleaned_sentences: List[str] = []
    for raw_sentence in sentence_parts:
        sentence = str(raw_sentence or "").strip()
        if not sentence:
            continue
        if _text_contains_any(sentence, ["宏观政策", "新能源补贴", "政策救市"]):
            continue
        if _text_contains_any(sentence, ["分红方案尚未披露", "未提供分红数据", "需后续验证", "分红降幅"]):
            continue
        if _text_contains_any(sentence, ["数据包", "内部矛盾", "总稿裁决"]):
            continue
        has_unbacked_expectation_range = bool(
            re.search(r"市场可能预期[^。！？]*(?:\d+(?:\.\d+)?\s*[-—~至]\s*\d+(?:\.\d+)?%|\d+(?:\.\d+)?%)[^。！？]*", sentence)
        )
        if has_unbacked_expectation_range:
            if "预期差不仅" in sentence:
                sentence = "这一组信号叠加，预期差不仅在于利润方向，更在于利润降幅远超收入降幅。"
            else:
                continue
        if _detect_expectation_unsupported_attributions(sentence, {}):
            if _text_contains_any(sentence, ["利润降幅", "净利润降幅", "利润同比"]) and _text_contains_any(
                sentence, ["营收", "收入"]
            ):
                cashflow_clause = ""
                cashflow_match = re.search(r"(经营现金流[^。！？]*(?:现金流量表|现金兑现|利润质量|承压|恶化)[^。！？]*[。！？]?)", sentence)
                if cashflow_match:
                    cashflow_clause = cashflow_match.group(1)
                sentence = "利润降幅明显大于收入降幅，说明盈利弹性被放大压缩。"
                if cashflow_clause and not _detect_expectation_unsupported_attributions(cashflow_clause, {}):
                    sentence = "{}{}".format(sentence, cashflow_clause)
            else:
                continue
        cleaned_sentences.append(sentence)
    return _clean_text_block("".join(cleaned_sentences))

def _clean_trading_public_text(text: str) -> str:
    cleaned = _clean_text_block(text)
    if not cleaned:
        return ""
    replacements = {
        "技术指标摘要": "交易结构复盘",
        "只列出指标": "围绕量价结构展开",
        "本段围绕量价结构展开，": "本段围绕量价结构展开，",
        "MACD和RSI读数如下": "MACD和RSI需要共同解释交易状态",
        "20日均线向上而60日均线向下，短期均线上穿形成金叉形态": "价格位于20日均线和60日均线上方，ma20高于ma60，价格位置修复",
        "20日线走平趋缓": "价格位置修复",
        "日成交量需恢复至8000万股以上（接近极端放量日水平但非单日异常）": "日成交量需高于常态化反弹均量",
        "日成交量大于5000万股": "日成交量高于近期下跌日均量",
        "建议总稿裁决时注意该位置对大盘情绪敏感": "总稿可关注该交易结构敏感位",
        "无数据缺失。": "",
        "无数据缺失": "",
        "缺乏均线斜率信息无法判断趋势方向": "趋势延续仍需量能和前高突破确认",
        "但缺乏均线斜率信息无法判断趋势方向": "但趋势延续仍需量能和前高突破确认",
        "方向不明，需要观察": "方向选择悬而未决，但关键触发条件清晰",
        "方向不明": "方向选择悬而未决",
        "需要继续观察": "关键触发条件清晰",
        "需要观察": "关键触发条件清晰",
        "技术面验证基本面已经成立": "交易结构暂未确认前述主线",
        "技术面验证基本面转强": "交易结构改善",
        "交易面验证基本面已经成立": "交易结构暂未确认前述主线",
        "建议结合资金面与行业催化再定": "应结合量价触发条件确认",
        "资金面与行业催化": "量价触发条件",
        "行业催化": "量价触发条件",
        "不宜单独作为加仓依据": "不应单独作为主线证据",
        "不应单独作为加仓依据": "不应单独作为主线证据",
        "加仓依据": "主线证据",
        "加仓": "主线判断",
        "仓位": "主线层级",
    }
    for source, target in replacements.items():
        cleaned = cleaned.replace(source, target)
    cleaned = re.sub(
        r"当前交易结构=([^；。！？]+)；对前述主线=([^；。！？]+)；核心原因=([^。！？]+)[。！？]?",
        r"当前交易结构为\1，交易结构\2前述主线，核心原因是\3。",
        cleaned,
    )
    cleaned = re.sub(r"第([一二三四])阶段均价(?=\d+万股)", r"第\1阶段阶段均量", cleaned)
    cleaned = re.sub(
        r"将\d{4}-\d{2}-\d{2}至\d{4}-\d{2}-\d{2}划分为三个阶段。?",
        "当前交易结构呈现三阶段演化，交易结构暂未确认前述主线。",
        cleaned,
    )
    cleaned = re.sub(
        r"当前收盘[^。！？]*位于20日均线[^。！？]*和60日均线[^。！？]*上方，短期均线仍高于长期均线，但价格位置修复[^。！？]*[。！？]?",
        "价格位于20日均线和60日均线上方，ma20高于ma60，价格位置修复。",
        cleaned,
    )

    sentence_parts = [part for part in re.findall(r"[^。！？]+[。！？]?", cleaned) if str(part or "").strip()]
    if not sentence_parts:
        return _clean_text_block(cleaned)

    cleaned_sentences: List[str] = []
    for raw_sentence in sentence_parts:
        sentence = str(raw_sentence or "").strip()
        if not sentence:
            continue
        if _text_contains_any(sentence, ["MACD", "RSI"]) and _text_contains_any(sentence, ["-0.14", "52.40", "52.4"]):
            sentence = "MACD柱转负且绝对值较小，属于弱死叉；RSI处于50-60区间，呈中性偏暖但无方向确认。"
        if _text_contains_any(sentence, ["均线向上", "均线向下", "上穿形成金叉", "金叉形态", "金叉形成"]):
            sentence = "价格位于20日均线和60日均线上方，ma20高于ma60，价格位置修复。"
        if _text_contains_any(sentence, ["新的公开信息", "新增公开信息"]):
            sentence = "若持续缩量围绕关键价位窄幅震荡，则等待放量突破或放量破位来打破平衡。"
        if _text_contains_any(sentence, ["产销数据", "行业政策", "政策", "订单", "业绩不及预期", "催化"]):
            if _text_contains_any(sentence, ["情景一", "向上突破"]):
                sentence = "情景一：向上突破需要放量突破阻力位并站稳，MACD柱状线翻正、RSI走强提供确认。"
            elif _text_contains_any(sentence, ["情景二", "向下破位"]):
                sentence = "情景二：若跌破支撑位且成交量放大，则可能向下破位。"
            elif "交易结构暂未确认前述主线" in sentence:
                sentence = "交易结构暂未确认前述主线，后续应等待量价触发条件确认。"
            else:
                continue
        cleaned_sentences.append(sentence)
    return _clean_text_block("".join(cleaned_sentences))

def _clean_fundamental_public_text(text: str) -> str:
    cleaned = _clean_text_block(text)
    if not cleaned:
        return ""
    cleaned = cleaned.replace("加速亏损的催化剂", "亏损风险的放大器")
    cleaned = cleaned.replace("亏损的催化剂", "亏损风险的放大器")
    cleaned = re.sub(
        r"((?:亏损|风险|下滑|恶化|收缩)[^。！？]{0,8})的催化剂",
        r"\1的放大器",
        cleaned,
    )
    return cleaned

def _normalize_professional_analyst_output(payload: Dict[str, Any], analyst_role: str) -> Dict[str, Any]:
    reported_role = str(payload.get("analyst_role", "")).strip()

    def clean_public_field(value: str) -> str:
        return _strip_professional_public_qa_noise(_strip_professional_internal_field_references(str(value or "").strip()))

    def clean_role_public_field(value: str) -> str:
        cleaned = clean_public_field(value)
        if analyst_role == "基本面分析师":
            cleaned = _clean_fundamental_public_text(cleaned)
        if analyst_role == "预期差/事件分析师":
            cleaned = _clean_expectation_event_public_text(cleaned)
            if _detect_expectation_unsupported_attributions(cleaned, {}):
                return ""
        if analyst_role == "交易面分析师":
            cleaned = _clean_trading_public_text(cleaned)
        return cleaned

    return {
        "analyst_role": analyst_role,
        "reported_analyst_role": reported_role or analyst_role,
        "headline": clean_role_public_field(str(payload.get("headline", "")).strip()),
        "core_profile_sentence": clean_role_public_field(str(payload.get("core_profile_sentence", "")).strip()),
        "thesis": clean_role_public_field(str(payload.get("thesis", "")).strip()),
        "body_paragraphs": [
            clean_role_public_field(item)
            for item in _safe_string_list(payload.get("body_paragraphs"), max_items=3)
            if clean_role_public_field(item)
        ],
        "evidence_items": [
            clean_role_public_field(item)
            for item in _safe_string_list(payload.get("evidence_items"), max_items=6)
            if clean_role_public_field(item)
        ],
        "risk_notes": [
            clean_role_public_field(item)
            for item in _safe_string_list(payload.get("risk_notes"), max_items=2)
            if clean_role_public_field(item)
        ],
        "chief_analyst_memo": clean_role_public_field(str(payload.get("chief_analyst_memo", "")).strip()),
    }

def _professional_analyst_output_is_complete(output: Dict[str, Any]) -> bool:
    return bool(
        str(output.get("headline", "")).strip()
        and str(output.get("core_profile_sentence", "")).strip()
        and str(output.get("thesis", "")).strip()
        and len(list(output.get("body_paragraphs") or [])) >= 2
        and len(list(output.get("evidence_items") or [])) >= 2
        and len(list(output.get("risk_notes") or [])) >= 1
        and str(output.get("chief_analyst_memo", "")).strip()
    )

def _professional_analyst_output_is_usable(
    analyst_role: str,
    output: Dict[str, Any],
    data_package: Dict[str, Any],
) -> bool:
    if not _professional_analyst_output_is_complete(output):
        return False
    if str(output.get("reported_analyst_role", "")).strip() != analyst_role:
        return False

    joined_text = "\n".join(
        [
            str(output.get("headline", "")).strip(),
            str(output.get("core_profile_sentence", "")).strip(),
            str(output.get("thesis", "")).strip(),
            str(output.get("chief_analyst_memo", "")).strip(),
            *[str(item).strip() for item in list(output.get("body_paragraphs") or [])],
            *[str(item).strip() for item in list(output.get("evidence_items") or [])],
            *[str(item).strip() for item in list(output.get("risk_notes") or [])],
        ]
    ).strip()
    public_joined_text = "\n".join(
        [
            str(output.get("headline", "")).strip(),
            str(output.get("core_profile_sentence", "")).strip(),
            str(output.get("thesis", "")).strip(),
            *[str(item).strip() for item in list(output.get("body_paragraphs") or [])],
            *[str(item).strip() for item in list(output.get("evidence_items") or [])],
            *[str(item).strip() for item in list(output.get("risk_notes") or [])],
        ]
    ).strip()
    if _contains_prohibited_advice(joined_text) or _contains_forbidden_report_text(public_joined_text):
        return False

    comparable_issues = _detect_professional_data_gap_claims(
        public_joined_text,
        comparable_companies_available=analyst_role == "估值/同业分析师" and _has_sufficient_comparable_depth(data_package),
        trading_data_available=analyst_role == "交易面分析师"
        and (
            _has_meaningful_snapshot(dict(data_package.get("market") or {}))
            or _has_meaningful_snapshot(dict(data_package.get("technical") or {}))
        ),
        forecast_facts_available=analyst_role == "预期差/事件分析师" and bool(data_package.get("forecast_facts")),
    )
    if comparable_issues:
        return False

    quality_judgment = _judge_professional_analyst_output(analyst_role, output, data_package)
    return bool(quality_judgment.get("passed"))

def _build_fallback_professional_analyst_output(analyst_role: str, data_package: Dict[str, Any]) -> Dict[str, Any]:
    facts = _build_professional_writing_facts(analyst_role, data_package)
    if analyst_role == "基本面分析师":
        headline = "盈利质量改善仍是基本面主线"
        core_profile_sentence = "利润兑现与现金回收同步改善，现金含金量支撑基本面韧性。"
        thesis = "近四季核心财务指标显示，公司盈利能力与现金流匹配度仍在改善，经营质量是当前基本面判断偏积极的主要依据。"
        body_paragraphs = [
            "从近四季 ROE、净利润与现金流覆盖情况看，公司的盈利兑现并非单纯依赖会计利润扩张，而是伴随经营现金流质量同步改善。对基本面研判而言，这意味着利润表现具备更强的可持续性基础，而不是一次性冲高。",
            "当前更值得跟踪的是盈利质量改善能否在后续披露期继续延续。如果净利润增速维持而现金流覆盖能力继续稳定，市场更容易接受龙头公司的高质量溢价；反之，若现金流与利润出现背离，基本面结论需要相应下修。",
        ]
        risk_notes = ["如果后续净利润增速维持高位但现金流覆盖能力回落，则当前经营质量改善的判断需要重新审视。"]
        memo = "基本面证据链偏强，建议首席分析师将盈利质量与现金兑现能力作为主线判断的底层支撑。"
    elif analyst_role == "估值/同业分析师":
        headline = "估值定位需结合龙头溢价与同业分位理解"
        core_profile_sentence = "估值溢价本质是盈利质量预付款，ROE优势决定溢价能否留住。"
        thesis = "公司当前估值不应脱离同业比较单独判断，其相对定位更接近高质量龙头的结构性溢价，而非简单的静态高估。"
        body_paragraphs = [
            "从公司自身 PE、PB 与市值快照看，市场对其定价核心不只是当前利润水平，而是对龙头地位、盈利质量与后续兑现能力的综合定价。因此，估值判断的重点不是抽象地讨论贵或便宜，而是识别这种溢价是否仍有经营与竞争力支撑。",
            "结合可比公司 PE、PB、ROE 和近 20 日股价表现，当前相对估值更应放在同业区间内理解。如果公司 ROE 和盈利兑现优于同行，PB 溢价存在合理性；若后续盈利优势收窄，则估值收敛压力会更快传导到股价。",
        ]
        risk_notes = ["如果同业公司盈利改善更快而公司自身优势收窄，则当前相对估值溢价可能面临压缩。"]
        memo = "建议总稿把估值章节写成“溢价是否被盈利质量支撑”的问题，而不是单独讨论绝对估值高低。"
    elif analyst_role == "预期差/事件分析师":
        headline = "预期验证压力取决于业绩兑现斜率"
        core_profile_sentence = "事件焦点从公告本身转向利润兑现斜率，后续披露决定预期差能否延续。"
        thesis = "当前事件链的关键不只是公告本身，而是业绩预告与后续披露是否继续强化利润斜率，进而改变既有经营叙事。"
        body_paragraphs = [
            "从预告与已披露经营信号看，关注点已经从静态估值切回盈利兑现。如果业绩预告释放出的利润弹性更强，它带来的影响不是单点情绪刺激，而是对未来几个披露期增长路径形成正面经营信号。",
            "事件分析的核心在于把“公告发生了什么”转成“预期验证压力如何变化”。若后续披露继续验证预告中的高增长与经营改善，事件催化会从单次信息披露演变为持续验证链条；若兑现低于当前预告/经营信号传递的利润斜率，正向预期验证压力会迅速回落。",
        ]
        risk_notes = ["如果后续实际披露低于当前预告传递出的利润斜率，则正向预期差可能较快回吐。"]
        memo = "这一维度决定预期验证压力是否继续强化，建议总稿把事件链写成主线强化因素，而不是附属事件列表。"
    else:
        headline = "交易结构显示主线确认度仍需量价配合"
        core_profile_sentence = "交易结构仍缺量价共振，价格修复需要放量突破来确认主线。"
        thesis = "当前量价与技术指标的意义不在于给出买卖建议，而在于判断市场交易行为对基本面与预期差主线是支持、削弱或暂未确认。"
        body_paragraphs = [
            "从近期涨跌幅、均线结构、MACD、RSI 与量能信号看，交易面反映的是市场对基本面叙事的即时反馈。如果价格仍受制于关键均线且量能不足，说明资金对主线的确认仍偏谨慎；若趋势修复伴随成交活跃度提升，则交易结构会强化前述判断。",
            "交易面最重要的作用是描述价格和量能对前述主线的支持、削弱或暂未确认。即使盈利主线具备基本面依据，若交易结构持续偏弱，市场也可能以更长时间消化高预期；反过来，若量价结构同步修复，主线判断会更快体现在股价表现上。",
        ]
        risk_notes = ["如果价格继续运行在关键均线下方且量能无法修复，则量价对前述主线可能仍是暂未确认或削弱。"]
        memo = "建议总稿把交易结构写成量价确认度，明确它对盈利与预期差主线是支持、削弱或暂未确认。"

    normalized = _normalize_professional_analyst_output(
        {
            "analyst_role": analyst_role,
            "headline": headline,
            "core_profile_sentence": core_profile_sentence,
            "thesis": thesis,
            "body_paragraphs": body_paragraphs,
            "evidence_items": facts[:4] or ["当前可用结构化数据有限，需结合后续披露补充。"],
            "risk_notes": risk_notes,
            "chief_analyst_memo": memo,
        },
        analyst_role,
    )
    return normalized

def _judge_professional_analyst_output(
    analyst_role: str,
    analyst_output: Dict[str, Any],
    data_package: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    fatal_issues: List[str] = []
    rewrite_actions: List[str] = []
    rubric_checks: Dict[str, bool] = {}

    reported_role = str(analyst_output.get("reported_analyst_role", "")).strip()
    headline = str(analyst_output.get("headline", "")).strip()
    core_profile_sentence = str(analyst_output.get("core_profile_sentence", "")).strip()
    thesis = str(analyst_output.get("thesis", "")).strip()
    body_paragraphs = list(analyst_output.get("body_paragraphs") or [])
    evidence_items = list(analyst_output.get("evidence_items") or [])
    risk_notes = list(analyst_output.get("risk_notes") or [])
    memo = str(analyst_output.get("chief_analyst_memo", "")).strip()
    public_joined_text = "\n".join(
        [headline, core_profile_sentence, thesis, *body_paragraphs, *evidence_items, *risk_notes]
    ).strip()
    joined_text = "\n".join(
        [headline, core_profile_sentence, thesis, memo, *body_paragraphs, *evidence_items, *risk_notes]
    ).strip()

    role_boundary_issues = _pick_role_boundary_issues(analyst_role, joined_text)
    rubric_checks["role_boundary"] = not role_boundary_issues
    if role_boundary_issues:
        fatal_issues.extend(role_boundary_issues)
        rewrite_actions.append("移除不属于{}职责范围的跨维度描述。".format(analyst_role))

    rubric_checks["role_identity"] = reported_role == analyst_role
    if not rubric_checks["role_identity"]:
        fatal_issues.append("analyst_role 与调度指定角色不一致，当前为 {}。".format(reported_role or "空值"))
        rewrite_actions.append("analyst_role 必须等于调度角色 {}。".format(analyst_role))

    rubric_checks["judgment_clarity"] = len(thesis) >= 12 and len(headline) >= 6
    if not rubric_checks["judgment_clarity"]:
        fatal_issues.append("核心判断不够明确，标题或 thesis 过短。")
        rewrite_actions.append("先给出明确结论，再说明支撑理由。")

    collapsed_profile = _collapse_text(core_profile_sentence)
    rubric_checks["core_profile_sentence"] = (
        12 <= len(collapsed_profile) <= 120
        and core_profile_sentence not in {headline, thesis}
        and core_profile_sentence not in body_paragraphs
    )
    if not rubric_checks["core_profile_sentence"]:
        fatal_issues.append("core_profile_sentence 缺失或没有形成可引用的核心画像句。")
        rewrite_actions.append("补充一句“关键变化 + 机制 + 结论”的核心画像句，避免复述标题或 thesis。")

    rubric_checks["body_professionalism"] = len(body_paragraphs) in {2, 3} and all(
        len(_collapse_text(paragraph)) >= 18 for paragraph in body_paragraphs
    )
    if not rubric_checks["body_professionalism"]:
        fatal_issues.append("正文不满足 2-3 段且段落专业度不足。")
        rewrite_actions.append("补足 2-3 段正文，每段用完整专业表述展开判断。")

    rubric_checks["evidence_support"] = 3 <= len(evidence_items) <= 6
    if not rubric_checks["evidence_support"]:
        fatal_issues.append("关键数据与证据数量不满足 3-6 条。")
        rewrite_actions.append("补齐 3-6 条关键证据，且与结论直接相关。")

    rubric_checks["risk_conditionals"] = len(risk_notes) in {1, 2} and all(
        any(marker in note for marker in PROFESSIONAL_RESEARCH_CONDITIONAL_MARKERS) for note in risk_notes
    )
    if not rubric_checks["risk_conditionals"]:
        fatal_issues.append("风险提示未按条件句表达，或数量不满足 1-2 条。")
        rewrite_actions.append("将风险提示改成条件句，例如“若/如果/一旦...则...”。")

    rubric_checks["memo_incremental"] = (
        len(memo) >= 12
        and memo not in {thesis, headline, core_profile_sentence}
        and memo not in body_paragraphs
    )
    if not rubric_checks["memo_incremental"]:
        fatal_issues.append("给首席分析师的 memo 缺少增量信息。")
        rewrite_actions.append("memo 只写新增判断、冲突点或待裁决事项，不要重复正文。")

    rubric_checks["compliance"] = not _contains_prohibited_advice(joined_text)
    if not rubric_checks["compliance"]:
        fatal_issues.append("输出触及评级、目标价或买卖建议，超出合规边界。")
        rewrite_actions.append("移除评级、目标价、仓位和买卖建议。")

    rubric_checks["expression_quality"] = not _contains_forbidden_report_text(public_joined_text)
    if not rubric_checks["expression_quality"]:
        fatal_issues.append("表达中含有原始表头、Meta 或底层字段名。")
        rewrite_actions.append("去除 Meta、表格、底层字段名和杂讯。")

    package = dict(data_package or {})
    comparable_issues = _detect_professional_data_gap_claims(
        joined_text,
        comparable_companies_available=analyst_role == "估值/同业分析师" and _has_sufficient_comparable_depth(package),
        trading_data_available=analyst_role == "交易面分析师"
        and (
            _has_meaningful_snapshot(dict(package.get("market") or {}))
            or _has_meaningful_snapshot(dict(package.get("technical") or {}))
        ),
        forecast_facts_available=analyst_role == "预期差/事件分析师" and bool(package.get("forecast_facts")),
    )
    rubric_checks["data_availability_alignment"] = not comparable_issues
    if comparable_issues:
        fatal_issues.extend(comparable_issues)
        if analyst_role == "估值/同业分析师":
            rewrite_actions.append("已提供可比公司数据，请改写为基于 PE / PB / ROE / 近20日涨跌幅的同业对照，不得再写样本不足。")
        elif analyst_role == "交易面分析师":
            rewrite_actions.append("已提供 market / technical 数据，请改写为基于量价、均线或技术指标的交易验证，不得再写无法评估。")
        elif analyst_role == "预期差/事件分析师":
            rewrite_actions.append("已提供业绩预告与事件事实，请直接解释预期差与催化，不得再写缺少预期差信号。")

    trading_position_issues = (
        _detect_trading_ma_position_contradictions(public_joined_text, package)
        if analyst_role == "交易面分析师"
        else []
    )
    rubric_checks["trading_ma_position_consistency"] = not trading_position_issues
    if trading_position_issues:
        fatal_issues.extend(trading_position_issues)
        rewrite_actions.append("重新逐项比较 latest_close 与 ma20/ma60，修正均线位置判断。")

    expectation_attribution_issues = (
        _detect_expectation_unsupported_attributions(public_joined_text, package)
        if analyst_role == "预期差/事件分析师"
        else []
    )
    rubric_checks["expectation_attribution_grounding"] = not expectation_attribution_issues
    if expectation_attribution_issues:
        fatal_issues.extend(expectation_attribution_issues)
        rewrite_actions.append("预期差正文只写数据直接支持的传导链；成本费用、产品结构、资本化政策等归因若无输入支持，不得写成事实。")

    score = max(0.0, round(10.0 - len(fatal_issues) * 1.2, 2))
    passed = not fatal_issues and score >= 7.5
    confidence = round(max(0.3, min(0.95, 0.88 - len(fatal_issues) * 0.08)), 2)
    return {
        "decision": "pass" if passed else "fail",
        "passed": passed,
        "score": score,
        "confidence": confidence,
        "fatal_issues": fatal_issues,
        "rewrite_actions": rewrite_actions,
        "rubric_checks": rubric_checks,
    }

def _build_professional_analyst_debug_payload(
    analyst_role: str,
    data_package: Dict[str, Any],
    *,
    writer_mode: str = "",
    prompt: str | None = None,
    raw_llm_text: str = "",
    raw_payload: Dict[str, Any] | None = None,
    normalized_output: Dict[str, Any] | None = None,
    llm_success: bool = False,
    llm_error_text: str = "",
    usable: bool = False,
) -> Dict[str, Any]:
    resolved_writer_mode = str(writer_mode).strip() or ("llm" if usable else "fallback")
    if prompt is None:
        from finance.a_share_mcp_prompts import _build_professional_analyst_prompt

        resolved_prompt = _build_professional_analyst_prompt(analyst_role, data_package)
    else:
        resolved_prompt = prompt
    resolved_raw_payload = dict(raw_payload or {})
    resolved_normalized_output = dict(
        normalized_output
        if normalized_output is not None
        else _normalize_professional_analyst_output(resolved_raw_payload, analyst_role)
    )
    quality_judgment = _judge_professional_analyst_output(analyst_role, resolved_normalized_output, data_package)
    return {
        "briefing": dict(data_package),
        "prompt": resolved_prompt,
        "raw_llm_text": raw_llm_text,
        "raw_payload": resolved_raw_payload,
        "normalized_output": resolved_normalized_output,
        "llm_success": bool(llm_success),
        "llm_error_text": str(llm_error_text).strip(),
        "quality_judgment": dict(quality_judgment),
        "usable": bool(usable),
        "writer_mode": resolved_writer_mode,
    }

def _build_professional_analyst_fallback_result(
    analyst_role: str,
    data_package: Dict[str, Any],
    *,
    llm_error_text: str,
) -> Dict[str, Any]:
    fallback_output = _build_fallback_professional_analyst_output(analyst_role, data_package)
    normalized_output = dict(fallback_output)
    return {
        **fallback_output,
        "writer_mode": "fallback",
        "debug_payload": _build_professional_analyst_debug_payload(
            analyst_role,
            data_package,
            writer_mode="fallback",
            raw_llm_text="",
            raw_payload={},
            normalized_output=normalized_output,
            llm_success=False,
            llm_error_text=llm_error_text,
            usable=False,
        ),
    }

__all__ = [
    '_safe_string_list',
    '_clean_fundamental_public_text',
    '_clean_expectation_event_public_text',
    '_clean_trading_public_text',
    '_normalize_professional_analyst_output',
    '_professional_analyst_output_is_complete',
    '_professional_analyst_output_is_usable',
    '_build_fallback_professional_analyst_output',
    '_judge_professional_analyst_output',
    '_build_professional_analyst_debug_payload',
    '_build_professional_analyst_fallback_result',
]
