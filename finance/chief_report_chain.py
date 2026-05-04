from __future__ import annotations

import json
import re
import time
from functools import lru_cache
from typing import Any, Dict

from finance.finance_rag import call_finance_llm
from llm_config import (
    KIMI_BASE_URL,
    KIMI_MODEL_NAME,
    build_kimi_chat_completion_kwargs,
    classify_provider_error,
    compute_retry_delay_seconds,
    get_deepseek_request_timeout_seconds,
    get_kimi_api_key,
    get_kimi_request_timeout_seconds,
    get_kimi_retry_count,
    should_retry_provider_error,
)


EXPECTED_CONFLICT_KEYS = {"consensus", "conflicts", "dominant_direction", "chief_memo_highlights"}
EXPECTED_CONFLICT_CONSENSUS_KEYS = {"unanimous", "majority"}
EXPECTED_CONFLICT_ITEM_KEYS = {
    "id",
    "dimension_a",
    "signal_a",
    "evidence_a",
    "dimension_b",
    "signal_b",
    "evidence_b",
    "conflict_type",
    "underlying_mechanism",
    "judgment_gap",
    "required_resolution",
    "severity",
    "resolution_hint",
}
EXPECTED_RESOLUTION_KEYS = {
    "main_thesis",
    "main_thesis_rationale",
    "article_spine",
    "conflict_resolutions",
    "content_plan",
}
EXPECTED_RESOLUTION_ARTICLE_SPINE_KEYS = {
    "core_thesis",
    "core_conclusion",
    "key_evidence",
    "counter_evidence",
    "adjudication",
    "validation_window",
    "evidence_chain",
    "decisive_variables",
    "counter_arguments",
    "adjudication_logic",
    "valuation_implication",
    "validation_checks",
}
EXPECTED_RESOLUTION_EVIDENCE_CHAIN_KEYS = {"source", "evidence", "role_in_argument"}
EXPECTED_RESOLUTION_DECISIVE_VARIABLE_KEYS = {"variable", "why_it_matters", "section_key"}
EXPECTED_RESOLUTION_COUNTER_ARGUMENT_KEYS = {
    "source",
    "argument",
    "why_not_decisive",
    "final_report_treatment",
}
EXPECTED_RESOLUTION_ADJUDICATION_LOGIC_KEYS = {
    "evidence_weighting",
    "why_main_chain_wins",
    "how_to_write_counter_evidence",
}
EXPECTED_RESOLUTION_VALUATION_IMPLICATION_KEYS = {
    "implied_assumption",
    "current_evidence_gap",
    "if_unvalidated",
    "section_instruction",
}
EXPECTED_RESOLUTION_VALIDATION_CHECK_KEYS = {
    "window",
    "indicator",
    "confirm_if",
    "invalidate_if",
    "report_impact",
}
EXPECTED_RESOLUTION_CONFLICT_KEYS = {
    "conflict_id",
    "decision",
    "decision_type",
    "evidence_basis",
    "judgment",
    "conclusion",
    "confidence_boundary",
    "rationale",
    "new_conflicts_found",
    "report_structure",
}
EXPECTED_RESOLUTION_REPORT_STRUCTURE_KEYS = {"winner_content", "loser_content", "level"}
EXPECTED_RESOLUTION_CONTENT_PLAN_KEYS = {"headline", "section_order", "key_risk_notes"}
ALLOWED_RESOLUTION_DECISION_TYPES = {"采纳", "降级", "保留", "删除", "改写", "合并处理", "并行采纳"}
EXPECTED_DRAFTING_REQUIRED_KEYS = {
    "report_title",
    "final_report_markdown",
    "executive_bullets",
    "core_debate",
}
EXPECTED_DRAFTING_KEYS = {
    *EXPECTED_DRAFTING_REQUIRED_KEYS,
    "sections",
    "section_reasoning",
    "argument_quality_check",
    "analyst_headlines",
}
EXPECTED_DRAFTING_SECTION_KEYS = (
    "executive_conclusion",
    "expectation_gap",
    "earnings_analysis",
    "valuation_positioning",
    "trading_structure",
    "risks_and_validation",
)
DRAFTING_MIN_SECTION_BODY_CHARS = {
    "earnings_analysis": 80,
    "valuation_positioning": 80,
}
DRAFTING_REPORT_TITLE_FORBIDDEN_WORDS = ("双杀", "崩盘", "暴雷", "血亏", "陷阱")
DRAFTING_EXECUTIVE_BULLET_FORBIDDEN_PREFIXES = (
    "本文",
    "本报告",
    "覆盖",
    "分析",
    "关注",
    "包括",
    "主要讨论",
)
DRAFTING_EXECUTIVE_BULLET_SECTION_TERMS = (
    "executive_conclusion",
    "expectation_gap",
    "earnings_analysis",
    "valuation_positioning",
    "trading_structure",
    "risks_and_validation",
    "核心结论",
    "预期差",
    "事件分析",
    "盈利分析",
    "盈利质量",
    "估值定位",
    "估值校准",
    "交易结构",
    "交易验证",
    "风险验证",
    "风险与验证",
    "盈利",
    "估值",
    "交易",
    "风险",
    "验证",
)
DRAFTING_CORE_DEBATE_BULLISH_TERMS = ("多方", "正面", "支撑方", "乐观", "上行")
DRAFTING_CORE_DEBATE_BEARISH_TERMS = ("空方", "反方", "负面", "风险方", "悲观", "下行")
DRAFTING_CORE_DEBATE_ADJUDICATION_TERMS = ("裁决", "倾向", "采纳", "降级", "保留")
DRAFTING_CORE_DEBATE_VALIDATION_TERMS = ("验证", "窗口", "财报", "公告", "数据", "指标", "变量")
EXPECTED_DRAFTING_ANALYST_KEYS = (
    "fundamental",
    "valuation_peer",
    "expectation_event",
    "trading",
)
EXPECTED_DRAFTING_ANALYST_HEADLINE_KEYS = {"headline", "thesis"}
EXPECTED_DRAFTING_SECTION_REASONING_KEYS = {"evidence", "mechanism", "judgment", "impact", "conclusion"}
EXPECTED_DRAFTING_ARGUMENT_QUALITY_KEYS = {
    "calibration_note",
    "counter_evidence_boundary",
    "valuation_implication",
    "trading_confirmation_role",
}
RESOLUTION_ANALYST_OUTPUT_KEYS = (
    "analyst_role",
    "headline",
    "core_profile_sentence",
    "thesis",
    "body_paragraphs",
    "evidence_items",
    "risk_notes",
    "chief_analyst_memo",
)
CHIEF_CONFLICT_TIMEOUT_SECONDS = 90.0
CHIEF_RESOLUTION_TIMEOUT_SECONDS = 120.0
CHIEF_DRAFTING_TIMEOUT_SECONDS = 180.0
UNSUPPORTED_TRADING_CONFIRMATION_TEXT = "趋势延续仍需量能和前高突破确认"
UNSUPPORTED_TRADING_RISK_TEXT = "若量能无法放大且前高突破失败"
KIMI_JSON_REPAIR_PROMPT = """你刚才的输出不是合法 JSON，解析失败。

请在保持原有分析判断不变的前提下，严格按以下格式重新输出一次：
- 直接从 { 开始，以 } 结束
- 不要任何解释文字，不要 Markdown 代码块，不要 ```json 标记
- 所有字段和内容与你刚才的分析保持一致，只修复格式问题"""
WEAK_SECTION_REASONING_EVIDENCE = {"综合判断", "综合分析", "分析师判断", "结构化证据", "证据", "详见上文"}
FORWARD_OPERATING_DATA_LABEL = "前瞻经营数据"
FORWARD_OPERATING_DATA_ALLOWED_MARKERS = (
    "产销快报",
    "业绩预告",
    "月度经营数据",
    "月度数据",
    "销量",
    "产量",
    "交付",
    "订单",
    "价格信号",
    "产业链价格",
    "硅料价格",
    "产能利用率",
    "供给出清",
    "验证",
)
FORWARD_OPERATING_DATA_ABSENCE_MARKERS = ("缺乏", "尚未", "未能", "没有")
FORWARD_OPERATING_DATA_ABSENCE_CONTEXT_MARKERS = ("支撑", "确认", "形成", "提供")


def _round_latency_seconds(seconds: float) -> float:
    return round(max(0.0, float(seconds or 0.0)), 3)


class ChiefReportChainError(RuntimeError):
    def __init__(
        self,
        step_name: str,
        message: str,
        *,
        latency_breakdown: Dict[str, Any] | None = None,
    ) -> None:
        self.step_name = str(step_name or "").strip() or "unknown"
        self.latency_breakdown = dict(latency_breakdown or {})
        super().__init__("{} failed: {}".format(self.step_name, message))


@lru_cache(maxsize=1)
def _get_kimi_chief_client() -> Any:
    from dotenv import load_dotenv
    from openai import OpenAI

    load_dotenv()
    return OpenAI(
        api_key=get_kimi_api_key(),
        base_url=KIMI_BASE_URL,
        timeout=get_kimi_request_timeout_seconds(),
        max_retries=0,
    )


def _extract_json_object(text: str) -> Dict[str, Any]:
    payload_text = str(text or "").strip()
    if payload_text.startswith("```"):
        payload_text = payload_text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    start_index = payload_text.find("{")
    end_index = payload_text.rfind("}")
    if start_index < 0 or end_index <= start_index:
        return {}
    try:
        parsed = json.loads(payload_text[start_index : end_index + 1])
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _print_step_payload(step_name: str, phase: str, payload: Any) -> None:
    try:
        rendered = json.dumps(payload, ensure_ascii=False, default=str)
    except TypeError:
        rendered = str(payload)
    print("[chief_chain][{}][{}] {}".format(step_name, phase, rendered))


def _require_expected_keys(step_name: str, payload: Dict[str, Any], expected_keys: set[str]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ChiefReportChainError(step_name, "expected JSON object")
    missing_keys = [key for key in expected_keys if key not in payload]
    if missing_keys:
        raise ChiefReportChainError(step_name, "missing keys: {}".format(", ".join(sorted(missing_keys))))
    return payload


def _require_non_empty_text(step_name: str, value: Any, *, field_name: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ChiefReportChainError(step_name, "{} must be a non-empty string".format(field_name))
    return text


def _require_non_empty_text_list(step_name: str, value: Any, *, field_name: str) -> list[str]:
    if not isinstance(value, list):
        raise ChiefReportChainError(step_name, "{} must be a JSON array".format(field_name))
    items = [str(item or "").strip() for item in value if str(item or "").strip()]
    if not items:
        raise ChiefReportChainError(step_name, "{} must contain at least one non-empty string".format(field_name))
    return items


def _require_minimum_object_list(
    step_name: str,
    value: Any,
    *,
    field_name: str,
    expected_keys: set[str],
    min_items: int,
) -> list[Dict[str, Any]]:
    if not isinstance(value, list):
        raise ChiefReportChainError(step_name, "{} must be a JSON array".format(field_name))
    if len(value) < min_items:
        raise ChiefReportChainError(
            step_name,
            "{} must contain at least {} items".format(field_name, min_items),
        )
    normalized_items: list[Dict[str, Any]] = []
    for index, item in enumerate(value):
        item_field_name = "{}[{}]".format(field_name, index)
        if not isinstance(item, dict):
            raise ChiefReportChainError(step_name, "{} must be a JSON object".format(item_field_name))
        _require_expected_keys(step_name, item, expected_keys)
        for key in expected_keys:
            _require_non_empty_text(step_name, item.get(key), field_name="{}.{}".format(item_field_name, key))
        normalized_items.append(item)
    return normalized_items


def _require_grounded_evidence_list(step_name: str, value: Any, *, field_name: str) -> list[str]:
    items = _require_non_empty_text_list(step_name, value, field_name=field_name)
    weak_items = [item for item in items if item in WEAK_SECTION_REASONING_EVIDENCE]
    if weak_items:
        raise ChiefReportChainError(
            step_name,
            "{} contains ungrounded evidence: {}".format(field_name, ", ".join(weak_items)),
        )
    return items


def _find_unsupported_forward_operating_data_labels(text: str) -> list[str]:
    sentence_parts = [part for part in re.findall(r"[^。！？\n]+[。！？]?", str(text or "")) if part.strip()]
    issues: list[str] = []
    for sentence in sentence_parts:
        if FORWARD_OPERATING_DATA_LABEL not in sentence:
            continue
        if any(marker in sentence for marker in FORWARD_OPERATING_DATA_ALLOWED_MARKERS):
            continue
        if any(marker in sentence for marker in FORWARD_OPERATING_DATA_ABSENCE_MARKERS) and any(
            marker in sentence for marker in FORWARD_OPERATING_DATA_ABSENCE_CONTEXT_MARKERS
        ):
            continue
        issues.append(sentence.strip())
    return issues


def _is_directory_style_executive_bullet(text: str) -> bool:
    normalized_text = re.sub(r"\s+", "", str(text or "").strip())
    if not normalized_text:
        return False
    if any(normalized_text.startswith(prefix) for prefix in DRAFTING_EXECUTIVE_BULLET_FORBIDDEN_PREFIXES):
        return True

    remainder = normalized_text
    matched_terms = 0
    for term in sorted(DRAFTING_EXECUTIVE_BULLET_SECTION_TERMS, key=len, reverse=True):
        if term in remainder:
            matched_terms += remainder.count(term)
            remainder = remainder.replace(term, "")
    remainder = re.sub(r"[、，,。；;：:/（）()和与及]+", "", remainder)
    return matched_terms >= 2 and not remainder


def _require_structured_core_debate(step_name: str, value: Any) -> str:
    core_debate = _require_non_empty_text(step_name, value, field_name="core_debate")
    normalized_text = re.sub(r"\s+", "", core_debate)
    has_bullish_side = any(term in normalized_text for term in DRAFTING_CORE_DEBATE_BULLISH_TERMS)
    has_bearish_side = any(term in normalized_text for term in DRAFTING_CORE_DEBATE_BEARISH_TERMS)
    has_adjudication = any(term in normalized_text for term in DRAFTING_CORE_DEBATE_ADJUDICATION_TERMS)
    if not (has_bullish_side and has_bearish_side and has_adjudication):
        raise ChiefReportChainError(
            step_name,
            "core_debate must present bullish and bearish evidence with adjudication tendency",
        )
    has_validation = any(term in normalized_text for term in DRAFTING_CORE_DEBATE_VALIDATION_TERMS)
    if not has_validation:
        raise ChiefReportChainError(
            step_name,
            "core_debate must include a validation window or validation variable",
        )
    return core_debate


def _require_conflict_payload(step_name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    normalized_payload = _require_expected_keys(step_name, payload, EXPECTED_CONFLICT_KEYS)
    consensus = normalized_payload.get("consensus")
    if not isinstance(consensus, dict):
        raise ChiefReportChainError(step_name, "consensus must be a JSON object")
    _require_expected_keys(step_name, consensus, EXPECTED_CONFLICT_CONSENSUS_KEYS)
    for field_name in EXPECTED_CONFLICT_CONSENSUS_KEYS:
        field_value = consensus.get(field_name)
        if not isinstance(field_value, list):
            raise ChiefReportChainError(step_name, "consensus.{} must be a JSON array".format(field_name))
    conflicts = normalized_payload.get("conflicts")
    if not isinstance(conflicts, list):
        raise ChiefReportChainError(step_name, "conflicts must be a JSON array")
    seen_conflict_ids: set[str] = set()
    for index, item in enumerate(conflicts):
        if not isinstance(item, dict):
            raise ChiefReportChainError(step_name, "conflicts[{}] must be a JSON object".format(index))
        _require_expected_keys(step_name, item, EXPECTED_CONFLICT_ITEM_KEYS)
        conflict_id = _require_non_empty_text(step_name, item.get("id"), field_name="conflicts[{}].id".format(index))
        if conflict_id in seen_conflict_ids:
            raise ChiefReportChainError(step_name, "duplicate conflict id: {}".format(conflict_id))
        seen_conflict_ids.add(conflict_id)
        _require_non_empty_text_list(step_name, item.get("evidence_a"), field_name="conflicts[{}].evidence_a".format(index))
        _require_non_empty_text_list(step_name, item.get("evidence_b"), field_name="conflicts[{}].evidence_b".format(index))
        _require_non_empty_text(step_name, item.get("judgment_gap"), field_name="conflicts[{}].judgment_gap".format(index))
        _require_non_empty_text(
            step_name,
            item.get("required_resolution"),
            field_name="conflicts[{}].required_resolution".format(index),
        )
    chief_memo_highlights = normalized_payload.get("chief_memo_highlights")
    if not isinstance(chief_memo_highlights, list):
        raise ChiefReportChainError(step_name, "chief_memo_highlights must be a JSON array")
    _require_non_empty_text(step_name, normalized_payload.get("dominant_direction"), field_name="dominant_direction")
    return normalized_payload


def _require_resolution_payload(
    step_name: str,
    payload: Dict[str, Any],
    *,
    expected_conflict_ids: set[str] | None = None,
) -> Dict[str, Any]:
    normalized_payload = _require_expected_keys(step_name, payload, EXPECTED_RESOLUTION_KEYS)
    _require_non_empty_text(step_name, normalized_payload.get("main_thesis"), field_name="main_thesis")
    _require_non_empty_text(
        step_name,
        normalized_payload.get("main_thesis_rationale"),
        field_name="main_thesis_rationale",
    )

    article_spine = normalized_payload.get("article_spine")
    if not isinstance(article_spine, dict):
        raise ChiefReportChainError(step_name, "article_spine must be a JSON object")
    missing_article_spine_keys = [
        "article_spine.{}".format(key) for key in EXPECTED_RESOLUTION_ARTICLE_SPINE_KEYS if key not in article_spine
    ]
    if missing_article_spine_keys:
        raise ChiefReportChainError(
            step_name,
            "missing keys: {}".format(", ".join(sorted(missing_article_spine_keys))),
        )
    core_thesis = _require_non_empty_text(step_name, article_spine.get("core_thesis"), field_name="article_spine.core_thesis")
    if "？" in core_thesis or "?" in core_thesis:
        raise ChiefReportChainError(step_name, "article_spine.core_thesis must be a judgment sentence")
    _require_non_empty_text(step_name, article_spine.get("core_conclusion"), field_name="article_spine.core_conclusion")
    _require_non_empty_text_list(step_name, article_spine.get("key_evidence"), field_name="article_spine.key_evidence")
    _require_non_empty_text_list(
        step_name,
        article_spine.get("counter_evidence"),
        field_name="article_spine.counter_evidence",
    )
    _require_non_empty_text(step_name, article_spine.get("adjudication"), field_name="article_spine.adjudication")
    _require_non_empty_text(
        step_name,
        article_spine.get("validation_window"),
        field_name="article_spine.validation_window",
    )
    _require_minimum_object_list(
        step_name,
        article_spine.get("evidence_chain"),
        field_name="article_spine.evidence_chain",
        expected_keys=EXPECTED_RESOLUTION_EVIDENCE_CHAIN_KEYS,
        min_items=3,
    )
    decisive_variables = _require_minimum_object_list(
        step_name,
        article_spine.get("decisive_variables"),
        field_name="article_spine.decisive_variables",
        expected_keys=EXPECTED_RESOLUTION_DECISIVE_VARIABLE_KEYS,
        min_items=2,
    )
    invalid_section_keys = sorted(
        {
            str(item.get("section_key") or "").strip()
            for item in decisive_variables
            if str(item.get("section_key") or "").strip() not in EXPECTED_DRAFTING_SECTION_KEYS
        }
    )
    if invalid_section_keys:
        raise ChiefReportChainError(
            step_name,
            "article_spine.decisive_variables.section_key must be one of {}; got {}".format(
                ", ".join(EXPECTED_DRAFTING_SECTION_KEYS),
                ", ".join(invalid_section_keys),
            ),
        )
    _require_minimum_object_list(
        step_name,
        article_spine.get("counter_arguments"),
        field_name="article_spine.counter_arguments",
        expected_keys=EXPECTED_RESOLUTION_COUNTER_ARGUMENT_KEYS,
        min_items=2,
    )
    adjudication_logic = article_spine.get("adjudication_logic")
    if not isinstance(adjudication_logic, dict):
        raise ChiefReportChainError(step_name, "article_spine.adjudication_logic must be a JSON object")
    missing_adjudication_logic_keys = [
        "article_spine.adjudication_logic.{}".format(key)
        for key in EXPECTED_RESOLUTION_ADJUDICATION_LOGIC_KEYS
        if key not in adjudication_logic
    ]
    if missing_adjudication_logic_keys:
        raise ChiefReportChainError(
            step_name,
            "missing keys: {}".format(", ".join(sorted(missing_adjudication_logic_keys))),
        )
    for key in EXPECTED_RESOLUTION_ADJUDICATION_LOGIC_KEYS:
        _require_non_empty_text(
            step_name,
            adjudication_logic.get(key),
            field_name="article_spine.adjudication_logic.{}".format(key),
        )
    valuation_implication = article_spine.get("valuation_implication")
    if not isinstance(valuation_implication, dict):
        raise ChiefReportChainError(step_name, "article_spine.valuation_implication must be a JSON object")
    missing_valuation_implication_keys = [
        "article_spine.valuation_implication.{}".format(key)
        for key in EXPECTED_RESOLUTION_VALUATION_IMPLICATION_KEYS
        if key not in valuation_implication
    ]
    if missing_valuation_implication_keys:
        raise ChiefReportChainError(
            step_name,
            "missing keys: {}".format(", ".join(sorted(missing_valuation_implication_keys))),
        )
    for key in EXPECTED_RESOLUTION_VALUATION_IMPLICATION_KEYS:
        _require_non_empty_text(
            step_name,
            valuation_implication.get(key),
            field_name="article_spine.valuation_implication.{}".format(key),
        )
    _require_minimum_object_list(
        step_name,
        article_spine.get("validation_checks"),
        field_name="article_spine.validation_checks",
        expected_keys=EXPECTED_RESOLUTION_VALIDATION_CHECK_KEYS,
        min_items=3,
    )

    conflict_resolutions = normalized_payload.get("conflict_resolutions")
    if not isinstance(conflict_resolutions, list):
        raise ChiefReportChainError(step_name, "conflict_resolutions must be a JSON array")
    resolved_conflict_ids: set[str] = set()
    for index, item in enumerate(conflict_resolutions):
        if not isinstance(item, dict):
            raise ChiefReportChainError(
                step_name,
                "conflict_resolutions[{}] must be a JSON object".format(index),
            )
        _require_expected_keys(step_name, item, EXPECTED_RESOLUTION_CONFLICT_KEYS)
        conflict_id = _require_non_empty_text(
            step_name,
            item.get("conflict_id"),
            field_name="conflict_resolutions[{}].conflict_id".format(index),
        )
        if conflict_id in resolved_conflict_ids:
            raise ChiefReportChainError(step_name, "duplicate conflict resolution id: {}".format(conflict_id))
        resolved_conflict_ids.add(conflict_id)
        decision_type = _require_non_empty_text(
            step_name,
            item.get("decision_type"),
            field_name="conflict_resolutions[{}].decision_type".format(index),
        )
        if decision_type not in ALLOWED_RESOLUTION_DECISION_TYPES:
            raise ChiefReportChainError(
                step_name,
                "conflict_resolutions[{}].decision_type got '{}', must be one of: {}".format(
                    index,
                    decision_type,
                    ", ".join(sorted(ALLOWED_RESOLUTION_DECISION_TYPES)),
                ),
            )
        _require_non_empty_text_list(
            step_name,
            item.get("evidence_basis"),
            field_name="conflict_resolutions[{}].evidence_basis".format(index),
        )
        _require_non_empty_text(step_name, item.get("judgment"), field_name="conflict_resolutions[{}].judgment".format(index))
        _require_non_empty_text(step_name, item.get("conclusion"), field_name="conflict_resolutions[{}].conclusion".format(index))
        _require_non_empty_text(
            step_name,
            item.get("confidence_boundary"),
            field_name="conflict_resolutions[{}].confidence_boundary".format(index),
        )
        report_structure = item.get("report_structure")
        if not isinstance(report_structure, dict):
            raise ChiefReportChainError(
                step_name,
                "conflict_resolutions[{}].report_structure must be a JSON object".format(index),
            )
        _require_expected_keys(step_name, report_structure, EXPECTED_RESOLUTION_REPORT_STRUCTURE_KEYS)

    if expected_conflict_ids is not None:
        missing_conflict_ids = sorted(expected_conflict_ids - resolved_conflict_ids)
        if missing_conflict_ids:
            raise ChiefReportChainError(
                step_name,
                "missing conflict resolutions: {}".format(", ".join(missing_conflict_ids)),
            )
        unknown_conflict_ids = sorted(resolved_conflict_ids - expected_conflict_ids)
        if unknown_conflict_ids:
            raise ChiefReportChainError(
                step_name,
                "unknown conflict resolutions: {}".format(", ".join(unknown_conflict_ids)),
            )

    content_plan = normalized_payload.get("content_plan")
    if not isinstance(content_plan, dict):
        raise ChiefReportChainError(step_name, "content_plan must be a JSON object")
    _require_expected_keys(step_name, content_plan, EXPECTED_RESOLUTION_CONTENT_PLAN_KEYS)
    if not isinstance(content_plan.get("section_order"), list):
        raise ChiefReportChainError(step_name, "content_plan.section_order must be a JSON array")
    if not isinstance(content_plan.get("key_risk_notes"), list):
        raise ChiefReportChainError(step_name, "content_plan.key_risk_notes must be a JSON array")

    return normalized_payload


def _require_drafting_payload(step_name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    normalized_payload = _require_expected_keys(step_name, payload, EXPECTED_DRAFTING_REQUIRED_KEYS)
    report_title = _require_non_empty_text(step_name, normalized_payload.get("report_title"), field_name="report_title")
    raw_final_report_markdown = normalized_payload.get("final_report_markdown")
    final_report_markdown = raw_final_report_markdown if isinstance(raw_final_report_markdown, str) else str(raw_final_report_markdown or "")
    if not final_report_markdown.strip():
        raise ChiefReportChainError(step_name, "final_report_markdown must be a non-empty string")
    executive_bullets = _require_non_empty_text_list(
        step_name,
        normalized_payload.get("executive_bullets"),
        field_name="executive_bullets",
    )
    core_debate = _require_non_empty_text(step_name, normalized_payload.get("core_debate"), field_name="core_debate")

    sections = normalized_payload.get("sections") or {}
    if not isinstance(sections, dict):
        raise ChiefReportChainError(step_name, "sections must be a JSON object")
    normalized_sections = {
        key: str(sections.get(key, "") or "").strip()
        for key in EXPECTED_DRAFTING_SECTION_KEYS
        if str(sections.get(key, "") or "").strip()
    }

    section_reasoning = normalized_payload.get("section_reasoning") or {}
    if not isinstance(section_reasoning, dict):
        section_reasoning = {}
    normalized_section_reasoning: Dict[str, Dict[str, Any]] = {}
    for section_key in [key for key in EXPECTED_DRAFTING_SECTION_KEYS if key in section_reasoning]:
        item = section_reasoning.get(section_key)
        if not isinstance(item, dict):
            continue
        normalized_section_reasoning[section_key] = {
            "evidence": [str(evidence).strip() for evidence in list(item.get("evidence") or []) if str(evidence).strip()],
            "mechanism": str(item.get("mechanism", "") or "").strip(),
            "judgment": str(item.get("judgment", "") or "").strip(),
            "impact": str(item.get("impact", "") or "").strip(),
            "conclusion": str(item.get("conclusion", "") or "").strip(),
        }

    argument_quality_check = normalized_payload.get("argument_quality_check") or {}
    if not isinstance(argument_quality_check, dict):
        argument_quality_check = {}
    normalized_argument_quality_check = {
        key: str(argument_quality_check.get(key, "") or "").strip()
        for key in EXPECTED_DRAFTING_ARGUMENT_QUALITY_KEYS
        if str(argument_quality_check.get(key, "") or "").strip()
    }

    analyst_headlines = normalized_payload.get("analyst_headlines") or {}
    if not isinstance(analyst_headlines, dict):
        analyst_headlines = {}

    normalized_headlines: Dict[str, Dict[str, str]] = {}
    for analyst_key in [key for key in EXPECTED_DRAFTING_ANALYST_KEYS if key in analyst_headlines]:
        item = analyst_headlines.get(analyst_key)
        if not isinstance(item, dict):
            continue
        normalized_headlines[analyst_key] = {
            "headline": str(item.get("headline", "") or "").strip(),
            "thesis": str(item.get("thesis", "") or "").strip(),
        }

    return {
        "report_title": report_title,
        "final_report_markdown": final_report_markdown,
        "executive_bullets": executive_bullets,
        "core_debate": core_debate,
        "sections": normalized_sections,
        "section_reasoning": normalized_section_reasoning,
        "argument_quality_check": normalized_argument_quality_check,
        "analyst_headlines": normalized_headlines,
    }


def _build_conflict_input(analyst_outputs: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    summary_input: Dict[str, Dict[str, str]] = {}
    for analyst_role, payload in dict(analyst_outputs or {}).items():
        item = dict(payload or {})
        summary_input[str(analyst_role)] = {
            "headline": _sanitize_chief_chain_value(analyst_role, str(item.get("headline", "")).strip()),
            "core_profile_sentence": _sanitize_chief_chain_value(
                analyst_role,
                str(item.get("core_profile_sentence", "")).strip(),
            ),
            "thesis": _sanitize_chief_chain_value(analyst_role, str(item.get("thesis", "")).strip()),
            "body_paragraphs": [
                _sanitize_chief_chain_value(analyst_role, str(paragraph).strip())
                for paragraph in list(item.get("body_paragraphs") or [])
                if str(paragraph).strip()
            ],
            "evidence_items": [
                _sanitize_chief_chain_value(analyst_role, str(evidence).strip())
                for evidence in list(item.get("evidence_items") or [])
                if str(evidence).strip()
            ],
            "risk_notes": [
                _sanitize_chief_chain_value(analyst_role, str(risk).strip())
                for risk in list(item.get("risk_notes") or [])
                if str(risk).strip()
            ],
            "chief_analyst_memo": _sanitize_chief_chain_value(
                analyst_role,
                str(item.get("chief_analyst_memo", "")).strip(),
            ),
        }
    return summary_input


def _sanitize_chief_chain_value(analyst_role: Any, value: Any) -> Any:
    if "交易" not in str(analyst_role or ""):
        return value
    if isinstance(value, str):
        return _sanitize_unsupported_trading_slope_claims(value)
    if isinstance(value, list):
        return [_sanitize_chief_chain_value(analyst_role, item) for item in value]
    if isinstance(value, dict):
        return {key: _sanitize_chief_chain_value(analyst_role, item) for key, item in value.items()}
    return value


def _sanitize_unsupported_trading_slope_claims(text: str) -> str:
    sanitized_text = str(text or "")
    replacements = (
        (r"若\s*(?:MA|ma)(?:20|60)斜率[^，。；;]*", UNSUPPORTED_TRADING_RISK_TEXT),
        (r"(?:MA|ma)(?:20|60)斜率[^，。；;]*", UNSUPPORTED_TRADING_CONFIRMATION_TEXT),
        (r"中期均线斜率[^，。；;]*", UNSUPPORTED_TRADING_CONFIRMATION_TEXT),
        (r"缺乏均线斜率信息无法判断趋势方向", UNSUPPORTED_TRADING_CONFIRMATION_TEXT),
    )
    for pattern, replacement in replacements:
        sanitized_text = re.sub(pattern, replacement, sanitized_text)
    return sanitized_text.strip()


def _filter_resolution_analyst_outputs(analyst_outputs: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    filtered_outputs: Dict[str, Dict[str, Any]] = {}
    for analyst_role, payload in dict(analyst_outputs or {}).items():
        item = dict(payload or {})
        filtered_outputs[str(analyst_role)] = {
            key: _sanitize_chief_chain_value(analyst_role, item.get(key))
            for key in RESOLUTION_ANALYST_OUTPUT_KEYS
            if key in item
        }
    return filtered_outputs


def _build_conflict_prompt(conflict_input: Dict[str, Any]) -> str:
    return """你是专业研报的冲突识别分析师。
给定四位分析师针对同一家上市公司的核心结论，
你需要为总稿裁决人提供结构化的冲突分析报告。

分析原则：
1. 先识别共识再识别冲突——共识是总稿的"安全地带"，不需要裁决
2. 区分"视角差异"（两人评价的不是同一个问题）和"事实张力"（同一个数据得出相反结论）
   视角差异可以并存；事实张力必须裁决
3. 每个冲突必须说明底层机制，而不只是描述"A说好B说坏"
4. 每个冲突必须给出具体的裁决建议，告诉总稿下一步该怎么处理
5. 冲突严重程度：
   high = 主线级冲突，两个结论不能同时为真，必须选边
   medium = 可以并存但需要说明优先级
   low = 视角差异，可以各自保留
6. 对每个冲突，必须拆出双方的核心结论、锚定指标、评价维度和比较基准
7. 不得把视角差异误判为事实错误；也不得用视角差异掩盖同一指标的事实张力
8. 凡涉及比率改善，必须同时检查分子、分母的绝对值变化
9. 对“分化”类结论，必须拆成至少两个条件情景下的定向解释
10. 分析师正文、证据和风险提示都属于输入证据，不得只依据 headline/thesis 做冲突识别
11. resolution_hint 只能基于输入已有证据给出终稿处理建议；不得要求新增资金流向、卖方预测、具体产品或车型资料，也不得引入输入未提供的政策、订单或外部催化
12. 没有明确公告日期或披露时点时，不得推断事件披露前后与交易日的因果关系；交易面只能写价格、成交量和技术指标本身
13. 每个冲突必须分别给出 evidence_a/evidence_b，且 evidence 只能来自输入中的正文、证据项、风险提示或 memo
14. judgment_gap 必须说明双方判断差异的缺口；required_resolution 必须说明 Step 2 需要裁决的具体问题
15. 只保留会改变总稿主线、章节层级或风险边界的冲突；弱措辞差异、风格差异和不会影响结论权重的噪声不要写入 conflicts
16. 每个 high/medium 冲突都必须能回答“如果裁决方向不同，终稿哪一句核心判断会改变”；回答不了则降级为 consensus 或 chief_memo_highlights

严格返回 JSON，不要任何解释文字，不要 Markdown 代码块：
{
  "consensus": {
    "unanimous": ["所有四位分析师都认可的信号"],
    "majority": ["三位及以上认可的信号，注明是哪三位"]
  },
注意：consensus 字段非常重要，不得为空。即使分析师没有明确用相同措辞表达，只要多人的结论指向同一方向，就应归入 unanimous 或 majority。必须主动从四份输入中归纳共识，不得只因为措辞不同就判断为无共识。
  "conflicts": [
    {
      "id": "C1",
      "dimension_a": "分析师名称",
      "signal_a": "该分析师的核心信号",
      "evidence_a": ["支撑 signal_a 的输入证据，注明来自哪位分析师和原始字段"],
      "dimension_b": "分析师名称",
      "signal_b": "该分析师的核心信号",
      "evidence_b": ["支撑 signal_b 的输入证据，注明来自哪位分析师和原始字段"],
      "conflict_type": "视角差异/事实张力",
      "underlying_mechanism": "冲突的底层机制——为什么两个结论都能自洽或者为什么不能同时为真",
      "judgment_gap": "双方判断之间尚未闭合的证据缺口或推理差异",
      "required_resolution": "总裁决人下一步必须解决的具体判断问题",
      "severity": "high/medium/low",
      "resolution_hint": "具体的裁决建议，告诉总稿下一步该做什么"
    }
  ],
  "dominant_direction": "偏多/偏空/中性/高度分化",
  "chief_memo_highlights": [
    "从各分析师chief_analyst_memo中提炼的最需要裁决的待裁决事项"
  ]
}

以下是一个高质量冲突识别的示例，代表所需的分析深度：

输入示例：
分析师A说："CFO/NP比率持续提升，盈利质量改善"
分析师B说："经营现金流同比大幅下滑，业绩低于预期"

低质量输出（避免）：
{"conflict_type": "视角差异", "underlying_mechanism": "两位分析师关注的指标不同"}

高质量输出（目标）：
{
  "conflict_type": "事实张力",
  "underlying_mechanism": "CFO/NP比率改善可以与CFO绝对值下降并存——当净利润下降速度快于现金流下降速度时，比率上升但绝对规模收缩。分析师A依赖的'改善'，部分是利润下行速度更快所制造的统计效果，而非现金生成能力真正增强",
  "judgment_gap": "比率改善是否代表真实现金生成能力增强，取决于 CFO 绝对值是否同步改善",
  "required_resolution": "确认终稿应采用比率层面的质量改善，还是以现金流绝对规模收缩压低该结论权重",
  "severity": "high",
  "resolution_hint": "若输入已提供CFO绝对值同比变动，则以绝对规模优先裁决；若输入没有提供，则将'盈利质量改善'降级为带边界的比率层面判断，并在 required_resolution/confidence_boundary 中说明证据未闭合，不能假设补数"
}

四份分析师输出如下：
[INPUT]
""" + json.dumps(conflict_input, ensure_ascii=False)


def _get_conflict_detection_timeout_seconds() -> float:
    return max(float(get_deepseek_request_timeout_seconds()), CHIEF_CONFLICT_TIMEOUT_SECONDS)


def _get_resolution_timeout_seconds() -> float:
    return max(float(get_kimi_request_timeout_seconds()), CHIEF_RESOLUTION_TIMEOUT_SECONDS)


def _get_drafting_timeout_seconds() -> float:
    return max(float(get_kimi_request_timeout_seconds()), CHIEF_DRAFTING_TIMEOUT_SECONDS)


def _build_resolution_prompt(resolution_input: Dict[str, Any]) -> str:
    return """你是研报总裁决人。你已收到冲突识别分析师的冲突摘要和四份分析师的完整报告。
你的任务是对每个冲突做出明确站队，确定总稿主线和各结论的处理层级。

裁决优先级规则（按权重从高到低）：
1. 前瞻经营数据（产销快报、业绩预告、月度经营数据，以及输入中明确提供的订单数据）> 最新已披露财务数据（季报、年报、利润表、现金流量表）> 更早历史财务数据
2. 绝对规模数据（利润/现金流绝对值同比）> 比率数据（CFO/NP、ROE等比率的环比变动）
3. 完整多维数据链 > 单一指标
4. 同方向多位分析师共识 > 单一分析师判断
5. 证据层级命名必须准确：季度报告、年报等已披露财务数据只能称为已实现财务数据；只有产销快报、业绩预告、月度经营数据，以及输入中明确提供的订单数据等才可称为前瞻经营数据

裁决要求：
- 必须先给出总稿主线定调，并说明权重最高的单一证据
- 对每个 high severity 冲突必须选边，不得两边都说、不得模糊处理
- 每个冲突必须输出明确裁决，decision_type 只能从以下枚举中选择：采纳、降级、保留、删除、改写、合并处理、并行采纳
- 裁决时必须检查各分析师使用的数据口径是否一致，若存在口径差异须先统一再裁决
- 若发现口径差异，先指出可能来源，再确认不受口径影响的硬事实
- 若裁决过程中发现 Step 1 未识别的新冲突或数据矛盾，必须补充说明
- 每个裁决必须给出"总稿处理方式"，包括具体的内容层级和措辞指引
- 每项裁决后必须给出可直接执行的总稿处理方式
- 允许保留反方证据，但必须说明其在终稿中的层级，不得默认与主线同权
- 只有当两组证据并不互斥、且能形成“主线证据 + 验证边界/风险补充”时，才允许使用“并行采纳”；并行采纳仍必须在 report_structure 中写清主次层级，不得把两边默认同权
- 裁决结论之间存在依赖关系时，必须将前序裁决的结论应用于后续裁决。例如：若某项数据被前序裁决判定为不可靠或存在口径问题，则依赖该数据的后续裁决必须相应调整权重。
- 必须覆盖 conflict_summary.conflicts 中的每一个 conflict_id，不得漏裁；若某冲突被合并处理，也要在 decision 中说明合并到哪个裁决
- 当 conflict_summary.conflicts 为空时，conflict_resolutions 必须返回空数组 []，不得用“无”、"none"、null 或其他占位 conflict_id
- 每个 conflict_resolution 必须用 decision_type/evidence_basis/judgment/conclusion/confidence_boundary 形成结构化收口
- evidence_basis 只能引用 Step 1 的 evidence_a/evidence_b、四份分析师输入证据和已披露的结构化事实；不得补充输入外信息
- 裁决不是汇总分歧，而是把分歧压缩成文章主轴：必须说明哪条证据链进入 headline/核心结论，哪条证据链降为边界、风险或补充
- main_thesis 必须写成“关键证据链 + 经营/估值含义”的判断句，不得写成“仍需观察/综合来看/整体偏谨慎”等空泛摘要
- article_spine 必须把裁决压缩为主编大纲，顺序固定为：核心主线判断 -> 核心结论 -> 证据链 -> 关键变量 -> 反方论点 -> 裁决逻辑 -> 估值隐含假设 -> 验证检查 -> 反方证据写法 -> 验证窗口
- article_spine 旧字段兼容顺序仍须保留为：核心结论 -> 关键证据 -> 反方证据 -> 裁决 -> 验证窗口
- article_spine.core_thesis 必须是一句话主线判断句，直接给出“证据链推导出的经营/估值含义”，不得写成问题、观察项或空泛摘要
- article_spine.evidence_chain 至少 3 条，每条证据必须说明它在主线中的角色；每条必须包含 source、evidence、role_in_argument
- article_spine.decisive_variables 至少 2 条，每条必须包含 variable、why_it_matters、section_key；section_key 必须对应终稿章节 key
- article_spine.counter_arguments 至少 2 条，每条必须包含 source、argument、why_not_decisive、final_report_treatment；反方证据必须说明为什么不足以推翻主线，不能只列成风险
- article_spine.adjudication_logic 必须包含 evidence_weighting、why_main_chain_wins、how_to_write_counter_evidence，用来指导 Step 3 如何解释主线胜出和反方证据写法
- article_spine.valuation_implication 必须包含 implied_assumption、current_evidence_gap、if_unvalidated、section_instruction，用来把主线裁决翻译成估值隐含假设、当前证据缺口、未验证时的主线降级方式和 Step 3 章节写法
- article_spine.validation_checks 至少 3 条，每条必须包含 window、indicator、confirm_if、invalidate_if、report_impact；验证窗口必须能区分主线确认与主线证伪，不能只写“持续跟踪”
- article_spine.key_evidence 与 article_spine.counter_evidence 只能引用 Step 1 的证据、四份分析师 evidence_items 或 core_profile_sentence，不得补充输入外信息
- 裁决理由里引用季报、年报或利润/现金流数据时，必须写成“已实现财务数据/最新披露财务数据”，不得写成“前瞻经营数据”
- 若 conflict_summary 中出现输入未提供的具体产品、车型、资金流向或卖方预测，视为无依据提示，不得写入裁决正文；只能改写为“后续验证转化路径/资金认同度”
- 没有明确公告日期或披露时点时，不得把量价波动解释为披露前后反应；不得使用“业绩披露前”“业绩披露后”“披露窗口期”等时间因果措辞

内容层级定义：
- 主线（headline/摘要）：总稿的核心判断，最多一句话
- 第二层级（正文主体）：支撑主线的核心证据
- 第三层级（结构性补充）：有价值但不改变主线的信息
- 风险提示：与主线方向相反的信号，作为风险保留
- 放弃：与主线冲突且缺乏数据支撑的结论

严格返回 JSON，不要任何解释文字，不要 Markdown 代码块：
{
  "main_thesis": "总稿的主线判断，一句话，明确方向",
  "main_thesis_rationale": "选择这个主线的理由，引用最高权重的数据",
  "article_spine": {
    "core_thesis": "一句话主线判断句，写清证据链推导出的经营/估值含义",
    "core_conclusion": "文章主轴的一句话核心结论",
    "key_evidence": ["进入终稿主线的关键证据，注明来源"],
    "counter_evidence": ["需要保留为边界或风险的反方证据，注明来源"],
    "adjudication": "裁决如何处理关键证据与反方证据",
    "validation_window": "后续验证窗口，必须是具体披露、公告、财报或可观察指标",
    "evidence_chain": [
      {
        "source": "证据来源，必须来自 Step 1 或四份分析师输入",
        "evidence": "具体证据内容",
        "role_in_argument": "这条证据在主线中的论证角色"
      },
      {
        "source": "证据来源，必须来自 Step 1 或四份分析师输入",
        "evidence": "具体证据内容",
        "role_in_argument": "这条证据在主线中的论证角色"
      },
      {
        "source": "证据来源，必须来自 Step 1 或四份分析师输入",
        "evidence": "具体证据内容",
        "role_in_argument": "这条证据在主线中的论证角色"
      }
    ],
    "decisive_variables": [
      {
        "variable": "决定主线是否成立的关键变量",
        "why_it_matters": "该变量为什么影响主线判断",
        "section_key": "executive_conclusion/expectation_gap/earnings_analysis/valuation_positioning/trading_structure/risks_and_validation"
      },
      {
        "variable": "决定主线是否成立的关键变量",
        "why_it_matters": "该变量为什么影响主线判断",
        "section_key": "executive_conclusion/expectation_gap/earnings_analysis/valuation_positioning/trading_structure/risks_and_validation"
      }
    ],
    "counter_arguments": [
      {
        "source": "反方证据来源，必须来自 Step 1 或四份分析师输入",
        "argument": "反方论点本身",
        "why_not_decisive": "为什么该反方证据不足以推翻主线",
        "final_report_treatment": "终稿如何处理：风险提示、边界条件、验证条件或第三层级补充"
      },
      {
        "source": "反方证据来源，必须来自 Step 1 或四份分析师输入",
        "argument": "反方论点本身",
        "why_not_decisive": "为什么该反方证据不足以推翻主线",
        "final_report_treatment": "终稿如何处理：风险提示、边界条件、验证条件或第三层级补充"
      }
    ],
    "adjudication_logic": {
      "evidence_weighting": "主线证据和反方证据的权重排序",
      "why_main_chain_wins": "为什么主线证据链胜出",
      "how_to_write_counter_evidence": "Step 3 写反方证据的方式，必须说明为什么不足以推翻主线"
    },
    "valuation_implication": {
      "implied_assumption": "当前估值或定价隐含的关键经营假设",
      "current_evidence_gap": "现有证据链尚未闭合的缺口，必须来自输入中的证据边界",
      "if_unvalidated": "若验证窗口未能确认主线，估值含义和文章主线应如何降级或修正",
      "section_instruction": "指导 Step 3 在 valuation_positioning 与 risks_and_validation 中如何落笔"
    },
    "validation_checks": [
      {
        "window": "具体验证窗口：披露、公告、财报、经营数据或可观察事件",
        "indicator": "要验证的具体指标",
        "confirm_if": "出现什么条件时确认主线",
        "invalidate_if": "出现什么条件时证伪主线",
        "report_impact": "该验证结果会如何改变终稿主线、章节层级或风险边界"
      },
      {
        "window": "具体验证窗口：披露、公告、财报、经营数据或可观察事件",
        "indicator": "要验证的具体指标",
        "confirm_if": "出现什么条件时确认主线",
        "invalidate_if": "出现什么条件时证伪主线",
        "report_impact": "该验证结果会如何改变终稿主线、章节层级或风险边界"
      },
      {
        "window": "具体验证窗口：披露、公告、财报、经营数据或可观察事件",
        "indicator": "要验证的具体指标",
        "confirm_if": "出现什么条件时确认主线",
        "invalidate_if": "出现什么条件时证伪主线",
        "report_impact": "该验证结果会如何改变终稿主线、章节层级或风险边界"
      }
    ]
  },
  "conflict_resolutions": [
    {
      "conflict_id": "C1",
      "decision": "站哪位分析师",
      "decision_type": "采纳/降级/保留/删除/改写/合并处理/并行采纳",
      "evidence_basis": ["用于裁决的结构化证据，注明证据来源和权重"],
      "judgment": "基于证据权重和优先级规则形成的判断过程",
      "conclusion": "裁决后的可公开结论，不含内部元语言",
      "confidence_boundary": "该裁决成立的边界条件和需要后续验证的条件",
      "rationale": "裁决理由，必须引用具体数据和优先级规则",
      "new_conflicts_found": "裁决过程中发现的新冲突或数据矛盾，没有则填null",
      "report_structure": {
        "winner_content": "被采纳的结论如何在总稿中表述",
        "loser_content": "被降级的结论降到哪个层级，如何保留",
        "level": "主线/第二层级/第三层级/风险提示/放弃"
      }
    }
  ],
  "content_plan": {
    "headline": "总稿标题",
    "section_order": ["各章节的建议顺序"],
    "key_risk_notes": ["必须保留的风险提示"]
  }
}

以下是高质量裁决的示例，代表所需的分析深度：

【示例：裁决时发现新的数据矛盾】
"在裁决[分析师A]和[分析师B]的冲突时，发现两者引用的[指标X]数据存在口径差异：[分析师A]使用的是[口径A]，[分析师B]使用的是[口径B]。两种口径在[特定条件]下可以同时成立，但这意味着[分析师A]的'改善'结论实际上依赖的是[条件描述]，而非[分析师A]所声称的原因。在统一口径后，裁决站[分析师B]。"

【示例：结论降级的具体处理】
"被降级的[分析师A]结论保留为第三层级，措辞从'[原始结论]'调整为'[限定后的表述]'，并加注'[限定说明]'。"

输入数据如下：
[INPUT]
""" + json.dumps(resolution_input, ensure_ascii=False)


def _build_compact_drafting_prompt(drafting_input: Dict[str, Any]) -> str:
    return """你是专业研报主笔。你的目标不是摘要拼接，而是写出一份可以直接阅读的综合研究报告。

核心要求：
1. final_report_markdown 是主输出，必须是一篇完整研报，不是摘要拼接，也不是把分析师观点逐段转述。
2. 不要套固定目录。请根据输入中的 article_spine、main_thesis、conflict_resolutions 和四位分析师材料，自行组织最适合这家公司和本次矛盾的标题、章节和段落顺序。
3. 写作要像正式研究报告：先提出有判断力的核心结论，再展开证据链、机制解释、反方证据、估值含义和验证窗口。章节可以多也可以少，但每节都要服务于主线。
4. 不要为了短而短。允许保留有助于理解主线、机制、分歧和边界的细节；也可以用模型自身的商业与投研常识解释机制，但关键数字和事实必须来自输入。
5. 公开终稿不得出现“裁决采纳”“裁决修正”“数据包”“字段缺失”“根据输入 JSON”等内部元语言。
6. 输出语言要有研究判断，不要写成工作流总结、列表化备忘录或 UI 卡片文案。

参考范式：
“三组数据构成方向一致的递进链条：已实现业绩确认盈利收缩，前瞻经营信号预警增长失速，资本配置反映管理层对现金流前景的谨慎判断。当前估值虽处低分位，但相对同业仍有溢价，其定价隐含的利润触底反转预期正在被最新经营数据挑战。”

严格返回 JSON，不要解释文字，不要 Markdown 代码块：
{
  "report_title": "有判断力的研报标题",
  "final_report_markdown": "# 有判断力的研报标题\\n\\n完整中文研究报告正文。自行决定章节结构和段落顺序，不要套固定目录。正文需要展开主线、证据链、机制解释、反方证据、估值含义和验证窗口。",
  "executive_bullets": ["摘要要点1", "摘要要点2"],
  "core_debate": "核心争议、双方证据、你的判断倾向和验证窗口"
}

裁决决策和分析师内容如下：
[INPUT]
""" + json.dumps(drafting_input, ensure_ascii=False)


def _build_drafting_prompt(drafting_input: Dict[str, Any]) -> str:
    return _build_compact_drafting_prompt(drafting_input)

def _call_kimi_chief_llm_messages(
    messages: list[dict[str, Any]],
    *,
    timeout_seconds: float | None = None,
    thinking_enabled: bool = False,
) -> Dict[str, Any]:
    client = _get_kimi_chief_client()
    request_timeout_seconds = float(timeout_seconds if timeout_seconds is not None else get_kimi_request_timeout_seconds())
    retry_limit = get_kimi_retry_count()
    last_error_kind = "unknown_error"
    last_error_text = ""

    for attempt_index in range(retry_limit + 1):
        try:
            response = client.chat.completions.create(
                **build_kimi_chat_completion_kwargs(
                    messages,
                    thinking_enabled=thinking_enabled,
                ),
                timeout=request_timeout_seconds,
            )
            content = response.choices[0].message.content or ""
            return {
                "success": True,
                "answer": str(content).strip(),
                "error_text": "",
                "model": KIMI_MODEL_NAME,
            }
        except Exception as exc:  # pragma: no cover - exercised via mocks in unit tests
            last_error_kind = classify_provider_error(exc)
            last_error_text = str(exc).strip() or repr(exc)
            if attempt_index >= retry_limit or not should_retry_provider_error(last_error_kind):
                break
            time.sleep(compute_retry_delay_seconds(attempt_index))

    return {
        "success": False,
        "answer": "",
        "error_text": last_error_text or "Kimi chief request failed",
        "error_kind": last_error_kind,
        "model": KIMI_MODEL_NAME,
    }


def _call_kimi_chief_llm(
    prompt: str,
    *,
    timeout_seconds: float | None = None,
    thinking_enabled: bool = False,
) -> Dict[str, Any]:
    return _call_kimi_chief_llm_messages(
        [{"role": "user", "content": prompt}],
        timeout_seconds=timeout_seconds,
        thinking_enabled=thinking_enabled,
    )


def _extract_kimi_json_with_repair(
    step_log_name: str,
    prompt: str,
    result: Dict[str, Any],
    *,
    timeout_seconds: float | None = None,
    thinking_enabled: bool = False,
) -> tuple[Dict[str, Any], Dict[str, Any], float]:
    raw_answer = str(result.get("answer", "")).strip()
    payload = _extract_json_object(raw_answer)
    if payload:
        return payload, result, 0.0

    print("[chief_chain][{}] malformed JSON, sending repair prompt...".format(step_log_name))
    repair_started = time.perf_counter()
    repair_result = _call_kimi_chief_llm_messages(
        [
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": raw_answer},
            {"role": "user", "content": KIMI_JSON_REPAIR_PROMPT},
        ],
        timeout_seconds=timeout_seconds,
        thinking_enabled=thinking_enabled,
    )
    repair_latency_seconds = _round_latency_seconds(time.perf_counter() - repair_started)
    repaired_answer = str(repair_result.get("answer", "")).strip()
    return _extract_json_object(repaired_answer), repair_result, repair_latency_seconds


def _build_chief_step_trace(
    step_name: str,
    *,
    prompt: str,
    result: Dict[str, Any],
    parsed_payload: Dict[str, Any],
    timeout_seconds: float,
    thinking_enabled: bool,
    final_result: Dict[str, Any] | None = None,
    repair_attempted: bool = False,
    latency_seconds: float = 0.0,
    repair_latency_seconds: float = 0.0,
) -> Dict[str, Any]:
    resolved_final_result = dict(final_result or result)
    trace = {
        "step_name": step_name,
        "prompt": str(prompt or ""),
        "raw_llm_text": str(result.get("answer", "")).strip(),
        "parsed_payload": dict(parsed_payload or {}),
        "llm_success": bool(result.get("success")),
        "llm_error_text": str(result.get("error_text", "")).strip(),
        "error_kind": str(result.get("error_kind", "")).strip(),
        "model": str(result.get("model", "")).strip(),
        "timeout_seconds": float(timeout_seconds),
        "thinking_enabled": bool(thinking_enabled),
        "repair_attempted": bool(repair_attempted),
        "latency_seconds": _round_latency_seconds(latency_seconds),
        "repair_latency_seconds": _round_latency_seconds(repair_latency_seconds),
    }
    if repair_attempted:
        trace.update(
            {
                "repair_raw_llm_text": str(resolved_final_result.get("answer", "")).strip(),
                "repair_llm_success": bool(resolved_final_result.get("success")),
                "repair_error_text": str(resolved_final_result.get("error_text", "")).strip(),
                "repair_error_kind": str(resolved_final_result.get("error_kind", "")).strip(),
                "repair_model": str(resolved_final_result.get("model", "")).strip(),
            }
        )
    return trace


def _run_conflict_detection_step(analyst_outputs: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    step_name = "conflict_detection"
    step_input = _build_conflict_input(analyst_outputs)
    _print_step_payload(step_name, "input", step_input)
    prompt = _build_conflict_prompt(step_input)
    timeout_seconds = _get_conflict_detection_timeout_seconds()
    step_started = time.perf_counter()
    result = call_finance_llm(prompt, timeout_seconds=timeout_seconds)
    if not bool(result.get("success")):
        error_text = str(result.get("error_text", "")).strip() or "DeepSeek conflict detection request failed"
        print("[chief_chain][{}][error] {}".format(step_name, error_text))
        raise ChiefReportChainError(step_name, error_text)
    payload = _require_conflict_payload(step_name, _extract_json_object(str(result.get("answer", ""))))
    _print_step_payload(step_name, "output", payload)
    return {
        "input": step_input,
        "output": payload,
        "trace": _build_chief_step_trace(
            step_name,
            prompt=prompt,
            result=result,
            parsed_payload=payload,
            timeout_seconds=timeout_seconds,
            thinking_enabled=False,
            latency_seconds=time.perf_counter() - step_started,
        ),
    }


def _run_resolution_step(
    conflict_output: Dict[str, Any],
    analyst_outputs: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    step_name = "resolution"
    filtered_analyst_outputs = _filter_resolution_analyst_outputs(analyst_outputs)
    step_input = {
        "conflict_summary": conflict_output,
        "analyst_outputs": filtered_analyst_outputs,
    }
    _print_step_payload(step_name, "input", step_input)
    prompt = _build_resolution_prompt(step_input)
    timeout_seconds = _get_resolution_timeout_seconds()
    step_started = time.perf_counter()
    result = _call_kimi_chief_llm(
        prompt,
        timeout_seconds=timeout_seconds,
        thinking_enabled=False,
    )
    if not bool(result.get("success")):
        error_text = str(result.get("error_text", "")).strip() or "Kimi resolution request failed"
        print("[chief_chain][{}][error] {}".format(step_name, error_text))
        raise ChiefReportChainError(step_name, error_text)
    parsed_payload, final_result, repair_latency_seconds = _extract_kimi_json_with_repair(
        "step2",
        prompt,
        result,
        timeout_seconds=timeout_seconds,
        thinking_enabled=False,
    )
    if not bool(final_result.get("success")):
        error_text = str(final_result.get("error_text", "")).strip() or "Kimi resolution repair request failed"
        print("[chief_chain][{}][error] {}".format(step_name, error_text))
        raise ChiefReportChainError(step_name, error_text)
    expected_conflict_ids = {
        str(item.get("id", "")).strip()
        for item in list(conflict_output.get("conflicts") or [])
        if isinstance(item, dict) and str(item.get("id", "")).strip()
    }
    payload = _require_resolution_payload(
        step_name,
        parsed_payload,
        expected_conflict_ids=expected_conflict_ids,
    )
    _print_step_payload(step_name, "output", payload)
    repair_attempted = final_result is not result
    return {
        "input": step_input,
        "output": payload,
        "trace": _build_chief_step_trace(
            step_name,
            prompt=prompt,
            result=result,
            final_result=final_result,
            parsed_payload=payload,
            timeout_seconds=timeout_seconds,
            thinking_enabled=False,
            repair_attempted=repair_attempted,
            latency_seconds=time.perf_counter() - step_started,
            repair_latency_seconds=repair_latency_seconds,
        ),
    }


def _run_drafting_step(
    resolution_output: Dict[str, Any],
    analyst_outputs: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    step_name = "drafting"
    filtered_analyst_outputs = _filter_resolution_analyst_outputs(analyst_outputs)
    filtered_analyst_outputs_chars = len(json.dumps(filtered_analyst_outputs, ensure_ascii=False))
    step_input = {
        "resolution": resolution_output,
        "analyst_outputs": filtered_analyst_outputs,
    }
    _print_step_payload(step_name, "input", step_input)
    print("[chief_chain][{}][analyst_outputs_chars] {}".format(step_name, filtered_analyst_outputs_chars))
    prompt = _build_drafting_prompt(step_input)
    timeout_seconds = _get_drafting_timeout_seconds()
    step_started = time.perf_counter()
    result = _call_kimi_chief_llm(
        prompt,
        timeout_seconds=timeout_seconds,
        thinking_enabled=False,
    )
    if not bool(result.get("success")):
        error_text = str(result.get("error_text", "")).strip() or "Kimi drafting request failed"
        print("[chief_chain][{}][error] {}".format(step_name, error_text))
        raise ChiefReportChainError(step_name, error_text)
    parsed_payload, final_result, repair_latency_seconds = _extract_kimi_json_with_repair(
        "step3",
        prompt,
        result,
        timeout_seconds=timeout_seconds,
        thinking_enabled=False,
    )
    if not bool(final_result.get("success")):
        error_text = str(final_result.get("error_text", "")).strip() or "Kimi drafting repair request failed"
        print("[chief_chain][{}][error] {}".format(step_name, error_text))
        raise ChiefReportChainError(step_name, error_text)
    try:
        payload = _require_drafting_payload(
            step_name,
            parsed_payload,
        )
    except ChiefReportChainError as exc:
        print("[chief_chain][{}][error] {}".format(step_name, str(exc).strip()))
        raise
    _print_step_payload(step_name, "output", payload)
    repair_attempted = final_result is not result
    return {
        "input": step_input,
        "output": payload,
        "trace": _build_chief_step_trace(
            step_name,
            prompt=prompt,
            result=result,
            final_result=final_result,
            parsed_payload=payload,
            timeout_seconds=timeout_seconds,
            thinking_enabled=False,
            repair_attempted=repair_attempted,
            latency_seconds=time.perf_counter() - step_started,
            repair_latency_seconds=repair_latency_seconds,
        ),
    }


def run_chief_report_chain(analyst_outputs: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(analyst_outputs, dict) or not analyst_outputs:
        raise ChiefReportChainError("input", "analyst_outputs must be a non-empty dict")

    latency_breakdown = {
        "step1_seconds": 0.0,
        "step2_seconds": 0.0,
        "step2_repair_seconds": 0.0,
        "step3_seconds": 0.0,
        "step3_repair_seconds": 0.0,
    }

    step1_started = time.perf_counter()
    try:
        step1 = _run_conflict_detection_step(analyst_outputs)
    except ChiefReportChainError as exc:
        latency_breakdown["step1_seconds"] = _round_latency_seconds(time.perf_counter() - step1_started)
        exc.latency_breakdown = dict(latency_breakdown)
        raise
    latency_breakdown["step1_seconds"] = _round_latency_seconds(step1["trace"].get("latency_seconds", 0.0))

    step2_started = time.perf_counter()
    try:
        step2 = _run_resolution_step(step1["output"], analyst_outputs)
    except ChiefReportChainError as exc:
        latency_breakdown["step2_seconds"] = _round_latency_seconds(time.perf_counter() - step2_started)
        exc.latency_breakdown = dict(latency_breakdown)
        raise
    latency_breakdown["step2_seconds"] = _round_latency_seconds(step2["trace"].get("latency_seconds", 0.0))
    latency_breakdown["step2_repair_seconds"] = _round_latency_seconds(step2["trace"].get("repair_latency_seconds", 0.0))

    step3_started = time.perf_counter()
    try:
        step3 = _run_drafting_step(step2["output"], analyst_outputs)
    except ChiefReportChainError as exc:
        latency_breakdown["step3_seconds"] = _round_latency_seconds(time.perf_counter() - step3_started)
        exc.latency_breakdown = dict(latency_breakdown)
        raise
    latency_breakdown["step3_seconds"] = _round_latency_seconds(step3["trace"].get("latency_seconds", 0.0))
    latency_breakdown["step3_repair_seconds"] = _round_latency_seconds(step3["trace"].get("repair_latency_seconds", 0.0))

    return {
        "step1_input": step1["input"],
        "step1_output": step1["output"],
        "step2_input": step2["input"],
        "step2_output": step2["output"],
        "step3_input": step3["input"],
        "step3_output": step3["output"],
        "step1_trace": step1["trace"],
        "step2_trace": step2["trace"],
        "step3_trace": step3["trace"],
        "latency_breakdown": latency_breakdown,
    }


def generate_chief_report(analyst_outputs: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    return dict(run_chief_report_chain(analyst_outputs).get("step3_output") or {})
