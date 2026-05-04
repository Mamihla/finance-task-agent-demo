"""Chief report output builders and validators."""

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

def _chief_report_is_usable(chief_report: Dict[str, Any], analyst_data_packages: Dict[str, Dict[str, Any]]) -> bool:
    summary = _clean_text_block(str(chief_report.get("summary", "")).strip())
    section_map = {
        str(section.get("title", "")).strip(): _clean_text_block(str(section.get("body", "")).strip())
        for section in list(chief_report.get("sections") or [])
        if str(section.get("title", "")).strip()
    }
    if not summary or any(title not in section_map for title in PROFESSIONAL_RESEARCH_SECTION_TITLES):
        return False
    if _looks_like_process_style_summary(summary):
        return False

    all_text = "\n".join([summary, *section_map.values()])
    if _contains_prohibited_advice(all_text) or _contains_forbidden_report_text(all_text):
        return False
    if _text_contains_any(all_text, ["未通过质检", "低可信", "返修", "quality_gaps", "结构化跟踪为主"]):
        return False
    if _detect_professional_amount_unit_slips(all_text, analyst_data_packages):
        return False

    valuation_package = dict(analyst_data_packages.get("估值/同业分析师") or {})
    trading_package = dict(analyst_data_packages.get("交易面分析师") or {})
    event_package = dict(analyst_data_packages.get("预期差/事件分析师") or {})
    valuation_text = "\n".join(filter(None, [summary, section_map.get("估值与同业定位", "")]))
    trading_text = "\n".join(filter(None, [summary, section_map.get("交易结构验证", "")]))
    event_text = "\n".join(filter(None, [summary, section_map.get("预期差与事件催化", "")]))
    if _detect_professional_data_gap_claims(
        valuation_text,
        comparable_companies_available=_has_sufficient_comparable_depth(valuation_package),
    ):
        return False
    if _detect_professional_data_gap_claims(
        trading_text,
        trading_data_available=_has_meaningful_snapshot(dict(trading_package.get("market") or {}))
        or _has_meaningful_snapshot(dict(trading_package.get("technical") or {})),
    ):
        return False
    if _detect_professional_data_gap_claims(
        event_text,
        forecast_facts_available=bool(event_package.get("forecast_facts")),
    ):
        return False
    return True

def _normalize_chief_sections(sections: Any) -> List[Dict[str, Any]]:
    if not isinstance(sections, list):
        return []
    ordered_titles = [title for _, title in PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ORDER]
    section_map: Dict[str, str] = {}
    for item in sections:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        body = _clean_text_block(str(item.get("body", "")).strip())
        if title not in ordered_titles or not body or _contains_prohibited_advice(body):
            continue
        section_map[title] = body
    if any(title not in section_map for title in ordered_titles):
        return []
    return [
        _build_section(title, section_map[title], tool_name="professional_research_chief_writer")
        for title in ordered_titles
    ]

def _summarize_chief_report_text(report_text: str) -> str:
    cleaned = _clean_text_block(str(report_text or "").strip())
    if not cleaned:
        return ""
    first_line = next((line.strip() for line in cleaned.splitlines() if line.strip()), "")
    if not first_line:
        return ""
    if len(first_line) <= 120:
        return first_line
    return first_line[:117].rstrip() + "..."

def _sanitize_public_markdown_report(value: str) -> str:
    public_lines: List[str] = []
    for raw_line in str(value or "").strip().splitlines():
        if "待裁决事项" in raw_line:
            continue
        public_lines.append(_strip_professional_public_qa_noise(raw_line) if raw_line.strip() else "")
    return "\n".join(public_lines).strip()

def _normalize_chief_text_list(value: Any) -> List[str]:
    if not isinstance(value, list):
        return []
    return [_clean_text_block(str(item or "").strip()) for item in value if _clean_text_block(str(item or "").strip())]

def _extract_step3_front_matter(
    report_text: str,
    step3_output: Dict[str, Any] | None,
) -> Dict[str, Any]:
    output = dict(step3_output or {})
    report_title = _clean_text_block(str(output.get("report_title", "")).strip())
    executive_bullets = _normalize_chief_text_list(output.get("executive_bullets"))
    core_debate = _clean_text_block(str(output.get("core_debate", "")).strip())
    if report_title and executive_bullets and core_debate:
        return {
            "report_title": report_title,
            "executive_bullets": executive_bullets,
            "core_debate": core_debate,
        }

    lines = [str(line or "").strip() for line in str(report_text or "").splitlines()]
    parsed_bullets: List[str] = []
    in_summary = False
    for line in lines:
        if not line:
            in_summary = False
            continue
        if not report_title and line.startswith("标题："):
            report_title = _clean_text_block(line.removeprefix("标题：").strip())
            continue
        if line == "摘要：":
            in_summary = True
            continue
        if in_summary and line.startswith("- "):
            parsed_bullet = _clean_text_block(line.removeprefix("- ").strip())
            if parsed_bullet:
                parsed_bullets.append(parsed_bullet)
            continue
        if not core_debate and line.startswith("核心争议："):
            core_debate = _clean_text_block(line.removeprefix("核心争议：").strip())

    return {
        "report_title": report_title,
        "executive_bullets": executive_bullets or parsed_bullets,
        "core_debate": core_debate,
    }

def _flatten_step3_sections_to_report_text(sections: Dict[str, Any]) -> str:
    step3_output = dict(sections or {})
    final_report_markdown = _clean_text_block(str(step3_output.get("final_report_markdown", "")).strip())
    if final_report_markdown:
        return final_report_markdown
    if isinstance(step3_output.get("sections"), dict):
        normalized_sections = dict(step3_output.get("sections") or {})
    else:
        normalized_sections = step3_output
    paragraphs: List[str] = []
    if isinstance(step3_output.get("sections"), dict):
        report_title = _strip_professional_public_qa_noise(str(step3_output.get("report_title", "")).strip())
        executive_bullets = [
            _strip_professional_public_qa_noise(str(item).strip())
            for item in list(step3_output.get("executive_bullets") or [])
            if _strip_professional_public_qa_noise(str(item).strip())
        ]
        core_debate = _strip_professional_public_qa_noise(str(step3_output.get("core_debate", "")).strip())
        if report_title:
            paragraphs.append("标题：{}".format(report_title))
        if executive_bullets:
            paragraphs.append("摘要：\n{}".format("\n".join("- {}".format(item) for item in executive_bullets)))
        if core_debate:
            paragraphs.append("核心争议：{}".format(core_debate))
    for section_key, section_title in PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ORDER:
        body = _clean_text_block(str(normalized_sections.get(section_key, "")).strip())
        if body:
            paragraphs.append("{}：{}".format(section_title, body))
    return "\n\n".join(paragraphs)

def _canonical_markdown_chief_section_title(raw_title: str) -> str:
    title = str(raw_title or "").strip().lstrip("#").strip()
    title = re.sub(r"^[一二三四五六七八九十\d]+[、.．]\s*", "", title).strip()
    title = re.split(r"[：:]", title, maxsplit=1)[0].strip()
    if not title or title in {"摘要", "核心争议"}:
        return ""
    if "核心争议" in title:
        return ""
    if "核心判断" in title or "核心结论" in title:
        return "核心结论"
    if "预期差" in title or "反转假设" in title or "事件" in title:
        return "预期差"
    if "业绩" in title or "现金流" in title or "盈利" in title or "基本面" in title or "经营质量" in title:
        return "盈利分析"
    if "估值" in title or "同业" in title:
        return "估值定位"
    if "交易" in title or "量价" in title or "技术" in title:
        return "交易结构"
    if "风险" in title or "验证窗口" in title or "验证点" in title or "后续观察" in title:
        return "风险与验证点"

    for section_key, section_title in PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ORDER:
        candidates = [section_title, *PROFESSIONAL_RESEARCH_SCHEMA_SECTION_SOURCE_TITLES.get(section_key, [])]
        if any(candidate and (candidate in title or title in candidate) for candidate in candidates):
            return section_title
    return ""

def _extract_markdown_chief_sections(report_text: str) -> Dict[str, str]:
    section_bodies: Dict[str, str] = {}
    current_title = ""
    current_lines: List[str] = []

    def flush_current() -> None:
        nonlocal current_lines, current_title
        if current_title:
            body = _clean_text_block("\n".join(current_lines).strip())
            if body:
                section_bodies[current_title] = body
        current_title = ""
        current_lines = []

    for line in str(report_text or "").splitlines():
        stripped = line.strip()
        if re.match(r"^#{2,6}\s*", stripped):
            flush_current()
            current_title = _canonical_markdown_chief_section_title(stripped)
            continue
        if current_title:
            current_lines.append(line)
    flush_current()
    return section_bodies

def _build_prompt_chaining_chief_report(
    report_text: str,
    *,
    fallback_chief_report: Dict[str, Any],
    step3_output: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    cleaned_text = _clean_text_block(str(report_text or "").strip())
    if not cleaned_text:
        return dict(fallback_chief_report)
    front_matter = _extract_step3_front_matter(cleaned_text, step3_output)
    sections: List[Dict[str, Any]] = []
    section_bodies: Dict[str, str] = _extract_markdown_chief_sections(cleaned_text)
    for paragraph in cleaned_text.split("\n\n"):
        normalized_paragraph = _clean_text_block(paragraph)
        if not normalized_paragraph:
            continue
        for _, section_title in PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ORDER:
            prefix = "{}：".format(section_title)
            if normalized_paragraph.startswith(prefix):
                body = _clean_text_block(normalized_paragraph.removeprefix(prefix).strip())
                if body:
                    section_bodies[section_title] = body
                break
    for section_title in [title for _, title in PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ORDER]:
        body = section_bodies.get(section_title, "")
        if body:
            sections.append(
                _build_section(
                    section_title,
                    body,
                    tool_name="professional_research_chief_chain",
                )
            )
    executive_bullets = list(front_matter.get("executive_bullets") or [])
    summary = (
        executive_bullets[0]
        if executive_bullets
        else _summarize_chief_report_text(cleaned_text)
        or _clean_text_block(str(fallback_chief_report.get("summary", "")).strip())
    )
    source_report_markdown = str((step3_output or {}).get("final_report_markdown", ""))
    chief_report = {
        "summary": summary,
        "sections": sections,
        "report_text": cleaned_text,
        "report_markdown": cleaned_text,
        "writer_mode": "llm",
        "generation_mode": "prompt_chaining",
        "report_title": str(front_matter.get("report_title", "")).strip(),
        "executive_bullets": executive_bullets,
        "core_debate": str(front_matter.get("core_debate", "")).strip(),
    }
    if source_report_markdown.strip():
        chief_report["source_report_markdown"] = source_report_markdown
    return chief_report

def _build_professional_public_chief_report(chief_report: Dict[str, Any], *, company_name: str = "") -> Dict[str, Any]:
    raw_report_text = str((chief_report or {}).get("report_text", "")).strip()
    public_report_text = (
        _sanitize_public_markdown_report(raw_report_text)
        if raw_report_text.lstrip().startswith("#")
        else _strip_professional_public_qa_noise(raw_report_text)
    )
    public_report_markdown = _sanitize_public_markdown_report(str((chief_report or {}).get("report_markdown", "")).strip())
    public_source_report_markdown = str((chief_report or {}).get("source_report_markdown", ""))
    public_summary = _strip_professional_public_qa_noise(str((chief_report or {}).get("summary", "")).strip())
    public_report_title = _strip_professional_public_qa_noise(str((chief_report or {}).get("report_title", "")).strip())
    public_executive_bullets = [
        _strip_professional_public_qa_noise(str(item).strip())
        for item in list((chief_report or {}).get("executive_bullets") or [])
        if _strip_professional_public_qa_noise(str(item).strip())
    ]
    public_core_debate = _strip_professional_public_qa_noise(str((chief_report or {}).get("core_debate", "")).strip())
    if not public_summary and public_executive_bullets:
        public_summary = public_executive_bullets[0]
    if not public_summary:
        public_summary = _summarize_chief_report_text(public_report_text)
    if not public_summary:
        public_summary = "{}公开版研报摘要已生成，重点覆盖同业比较、预期差和核心驱动拆解。".format(company_name or "该公司")

    section_map = {
        str(section.get("title", "")).strip(): _strip_professional_public_qa_noise(str(section.get("body", "")).strip())
        for section in list((chief_report or {}).get("sections") or [])
        if str(section.get("title", "")).strip()
    }
    public_sections: List[Dict[str, Any]] = []
    for _, section_title in PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ORDER:
        body = ""
        for candidate_title in PROFESSIONAL_RESEARCH_SCHEMA_SECTION_SOURCE_TITLES.get(
            next(
                section_key
                for section_key, current_title in PROFESSIONAL_RESEARCH_SCHEMA_SECTION_ORDER
                if current_title == section_title
            ),
            [],
        ):
            candidate_body = _clean_text_block(section_map.get(candidate_title, ""))
            if candidate_body:
                body = candidate_body
                break
        if body:
            public_sections.append({"title": section_title, "body": body})
    if public_sections and not public_report_text:
        section_report_text = "\n\n".join(
            "{}：{}".format(str(section.get("title", "")).strip(), str(section.get("body", "")).strip())
            for section in public_sections
            if str(section.get("title", "")).strip() and str(section.get("body", "")).strip()
        )
        front_matter_paragraphs: List[str] = []
        if public_report_title:
            front_matter_paragraphs.append("标题：{}".format(public_report_title))
        if public_executive_bullets:
            front_matter_paragraphs.append(
                "摘要：\n{}".format("\n".join("- {}".format(item) for item in public_executive_bullets))
            )
        if public_core_debate:
            front_matter_paragraphs.append("核心争议：{}".format(public_core_debate))
        public_report_text = "\n\n".join([*front_matter_paragraphs, section_report_text])
    if not public_report_markdown:
        public_report_markdown = public_report_text

    public_report = {
        "summary": public_summary,
        "sections": public_sections,
        "report_text": public_report_text,
        "report_markdown": public_report_markdown,
    }
    if public_source_report_markdown.strip():
        public_report["source_report_markdown"] = public_source_report_markdown
    if public_report_title:
        public_report["report_title"] = public_report_title
    if public_executive_bullets:
        public_report["executive_bullets"] = public_executive_bullets
    if public_core_debate:
        public_report["core_debate"] = public_core_debate
    return public_report

def _build_fallback_chief_report(
    context_payload: Dict[str, Any],
    analyst_outputs: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    analyst_map = {str(item.get("analyst_role", "")).strip(): item for item in analyst_outputs}
    analyst_data_packages = _derive_professional_analyst_data_packages(context_payload)
    fundamental_package = dict(analyst_data_packages.get("基本面分析师") or {})
    valuation_package = dict(analyst_data_packages.get("估值/同业分析师") or {})
    event_package = dict(analyst_data_packages.get("预期差/事件分析师") or {})
    trading_package = dict(analyst_data_packages.get("交易面分析师") or {})
    company_name = str(context_payload.get("company_name", "")).strip() or "目标公司"

    def analyst_thesis(role: str, fallback: str) -> str:
        payload = analyst_map.get(role) or {}
        thesis = _clean_text_block(str(payload.get("thesis", "")).strip())
        signal_markers = {
            "基本面分析师": ["ROE", "现金流", "净利润", "盈利", "经营质量"],
            "估值/同业分析师": ["PE", "PB", "ROE", "估值", "同业", "溢价"],
            "预期差/事件分析师": ["预告", "预期差", "催化", "利润", "披露"],
            "交易面分析师": ["均线", "MACD", "RSI", "量能", "换手", "涨跌幅", "交易结构"],
        }
        if not thesis:
            return fallback
        if (
            len(thesis) < 24
            or _text_contains_any(thesis, PROFESSIONAL_RESEARCH_WEAK_MAIN_CLAUSE_MARKERS)
            or (
                not any(marker in thesis for marker in signal_markers.get(role, []))
                and not any(ch.isdigit() for ch in thesis)
            )
        ):
            return fallback
        return thesis

    def clean_public_text(value: Any) -> str:
        return _strip_professional_public_qa_noise(_clean_text_block(str(value or "").strip()))

    def clean_public_items(value: Any) -> List[str]:
        return [
            clean_public_text(item)
            for item in list(value or [])
            if clean_public_text(item)
        ]

    def analyst_source_section(title: str, role: str) -> str:
        payload = analyst_map.get(role) or {}
        paragraphs = []
        thesis = clean_public_text(payload.get("thesis"))
        if thesis:
            paragraphs.append(thesis)
        paragraphs.extend(clean_public_items(payload.get("body_paragraphs")))
        evidence_items = clean_public_items(payload.get("evidence_items"))
        risk_notes = clean_public_items(payload.get("risk_notes"))
        lines = ["## {}".format(title), ""]
        lines.extend(paragraphs or [clean_public_text(sections_by_title.get(title, ""))])
        if evidence_items:
            lines.extend(["", "**关键证据：**"])
            lines.extend("- {}".format(item) for item in evidence_items[:6])
        if risk_notes:
            lines.extend(["", "**验证与风险：**"])
            lines.extend("- {}".format(item) for item in risk_notes[:4])
        return "\n".join(line for line in lines if line is not None).strip()

    comparable_companies = list(valuation_package.get("comparable_companies") or [])
    peer_names = "、".join(
        str(peer.get("name", "")).strip() for peer in comparable_companies[:3] if str(peer.get("name", "")).strip()
    )
    valuation_snapshot = dict(valuation_package.get("valuation") or {})
    event_facts = list(event_package.get("forecast_facts") or [])
    trading_market = dict(trading_package.get("market") or {})
    trading_technical = dict(trading_package.get("technical") or {})
    fundamental_quarter = next(iter(dict(fundamental_package.get("fundamental") or {}).get("quarters") or []), {})
    summary = "{}当前应先围绕盈利质量、现金流兑现、估值隐含假设和交易验证重新校准主线，不能把龙头溢价直接写成已经成立的反转结论。".format(
        company_name
    )

    sections = [
        _build_section(
            "核心结论",
            "{}当前的主线不是流程性跟踪，也不是简单的龙头重估，而是盈利质量、现金流与估值溢价之间的再校准。正式终稿应先回答利润和现金兑现是否足以支撑当前定价，再讨论交易结构是否确认这一判断。".format(
                company_name
            ),
            tool_name="professional_research_chief_fallback",
        ),
        _build_section(
            "预期差",
            analyst_thesis(
                "预期差/事件分析师",
                "{}的预期差不应只写成事件催化，而要写清当前定价隐含的经营假设与已披露数据之间的差距。若后续公告不能继续验证利润和现金流改善，反转预期会从正面催化转为估值压力。".format(
                    company_name
                )
                if event_facts
                else "{}当前缺少关键事件催化数据，只能把预期差判断降级处理。".format(company_name),
            ),
            tool_name="professional_research_chief_fallback",
        ),
        _build_section(
            "盈利分析",
            analyst_thesis(
                "基本面分析师",
                "基本面端最重要的事实是最新披露期 ROE {:.2f}% 与经营现金流/净利润 {:.2f} 倍的组合。正式研判需要同时看利润规模和现金兑现方向；若绝对现金流或利润规模转弱，高 ROE 的杠杆放大效应会从优势变量转为风险变量。".format(
                    _parse_float(fundamental_quarter.get("roe_avg")) or 0.0,
                    _parse_float(fundamental_quarter.get("cfo_to_np")) or 0.0,
                ),
            ),
            tool_name="professional_research_chief_fallback",
        ),
        _build_section(
            "估值定位",
            analyst_thesis(
                "估值/同业分析师",
                "{}当前 PE(TTM) {} 倍、PB(MRQ) {} 倍，相较{}的估值溢价需要被盈利兑现持续解释。估值判断的重点不是机械判断贵或便宜，而是确认当前定价隐含的利润触底假设是否仍能成立。".format(
                    company_name,
                    _format_professional_metric(valuation_snapshot.get("latest_pe_ttm"), digits=1),
                    _format_professional_metric(valuation_snapshot.get("latest_pb_mrq"), digits=1),
                    peer_names or "同业公司",
                ),
            ),
            tool_name="professional_research_chief_fallback",
        ),
        _build_section(
            "交易结构",
            analyst_thesis(
                "交易面分析师",
                "近20日/60日涨跌幅分别为{}和{}，20日/60日均线分别为{}和{}，说明量价对主线是支持、削弱或暂未确认，而非脱离经营面的纯情绪拉升。".format(
                    _format_professional_metric(trading_market.get("change_20d"), suffix="%", digits=1),
                    _format_professional_metric(trading_market.get("change_60d"), suffix="%", digits=1),
                    _format_professional_metric(trading_technical.get("ma20"), digits=1),
                    _format_professional_metric(trading_technical.get("ma60"), digits=1),
                ),
            ),
            tool_name="professional_research_chief_fallback",
        ),
        _build_section(
            "风险与验证点",
            "后续观察的重点不是泛泛跟踪，而是验证利润规模、经营现金流、估值溢价和交易量能是否同向改善。若利润与现金流不能同步修复，或相对同业溢价继续收缩，主线判断应从反转预期下修为盈利承压下的估值再校准。",
            tool_name="professional_research_chief_fallback",
        ),
    ]
    sections_by_title = {
        str(section.get("title", "")).strip(): str(section.get("body", "")).strip()
        for section in sections
        if str(section.get("title", "")).strip()
    }
    report_text = "\n\n".join(
        [summary]
        + [
            "{}：{}".format(str(section.get("title", "")).strip(), str(section.get("body", "")).strip())
            for section in sections
            if str(section.get("title", "")).strip() and str(section.get("body", "")).strip()
        ]
    ).strip()
    fallback_report_markdown = "\n\n".join(
        item
        for item in [
            "# {}专业研报".format(company_name),
            "## 主线判断\n\n{}".format(summary),
            analyst_source_section("预期差：收入、利润与现金流的递进验证", "预期差/事件分析师"),
            analyst_source_section("盈利质量与现金流：高杠杆的风险放大", "基本面分析师"),
            analyst_source_section("估值定位：低分位与同业溢价的再校准", "估值/同业分析师"),
            analyst_source_section("交易结构：量价是否确认基本面主线", "交易面分析师"),
            "## 风险与验证点\n\n{}".format(
                "\n".join(
                    "- {}".format(item)
                    for item in clean_public_items(
                        [
                            *list((analyst_map.get("基本面分析师") or {}).get("risk_notes") or []),
                            *list((analyst_map.get("估值/同业分析师") or {}).get("risk_notes") or []),
                            *list((analyst_map.get("预期差/事件分析师") or {}).get("risk_notes") or []),
                            *list((analyst_map.get("交易面分析师") or {}).get("risk_notes") or []),
                        ]
                    )[:10]
                )
                or "后续重点验证利润规模、经营现金流、估值溢价和交易量能是否同向改善。"
            ),
        ]
        if clean_public_text(item)
    ).strip()
    return {
        "summary": summary,
        "sections": sections,
        "report_text": report_text,
        "report_markdown": report_text,
        "fallback_report_markdown": fallback_report_markdown,
        "writer_mode": "fallback",
        "generation_mode": "fallback_template",
    }

def _evaluate_professional_research_golden_case(result: Dict[str, Any]) -> Dict[str, Any]:
    analyst_outputs = list(result.get("analyst_outputs") or [])
    chief_report = dict(result.get("chief_report") or {})
    analyst_packages = dict(result.get("analyst_data_packages") or {})
    valuation_package = dict(analyst_packages.get("估值/同业分析师") or {})

    failed_roles = [
        str(item.get("analyst_role", "")).strip() or "未知分析师"
        for item in analyst_outputs
        if str(item.get("writer_mode", "")).strip() != "llm"
    ]
    reasons: List[str] = []
    if failed_roles:
        reasons.append("任一分析师 fallback 即判定不通过：{}。".format("、".join(failed_roles)))

    if str(chief_report.get("writer_mode", "")).strip() != "llm":
        reasons.append("chief_report.writer_mode 必须为 llm。")

    if str(valuation_package.get("comparable_depth_status", "")).strip() != "ok":
        reasons.append("comparable_depth_status 必须为 ok。")

    report_text = _clean_text_block(str(chief_report.get("report_text", "")).strip())
    if str(chief_report.get("generation_mode", "")).strip() == "prompt_chaining":
        if not report_text:
            reasons.append("prompt_chaining chief_report.report_text 不能为空。")
        if _contains_forbidden_report_text(report_text):
            reasons.append("prompt_chaining chief_report.report_text 含有公开版禁用文本。")

    summary = _clean_text_block(str(chief_report.get("summary", "")).strip())
    if not summary and report_text:
        summary = _summarize_chief_report_text(report_text)
    section_map = {
        str(section.get("title", "")).strip(): _clean_text_block(str(section.get("body", "")).strip())
        for section in list(chief_report.get("sections") or [])
        if str(section.get("title", "")).strip()
    }
    style_issues, _ = _collect_chief_style_issues(summary, section_map, analyst_packages)
    if style_issues:
        reasons.extend(style_issues)

    return {
        "passed": not reasons,
        "reasons": reasons,
        "failed_analysts": failed_roles,
        "chief_writer_mode": str(chief_report.get("writer_mode", "")).strip(),
        "comparable_depth_status": str(valuation_package.get("comparable_depth_status", "")).strip(),
    }

def _validate_chief_report_output(
    chief_report: Dict[str, Any],
    analyst_data_packages: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    section_map = {
        str(section.get("title", "")).strip(): _clean_text_block(str(section.get("body", "")).strip())
        for section in list(chief_report.get("sections") or [])
        if str(section.get("title", "")).strip()
    }
    issues: List[str] = []
    rewrite_actions: List[str] = []

    expected_titles = list(PROFESSIONAL_RESEARCH_SECTION_TITLES)
    if any(title not in section_map for title in expected_titles):
        issues.append("章节数量不完整。")
        rewrite_actions.append("总稿必须完整包含六个固定章节。")

    if any(not _clean_text_block(section_map.get(title, "")) for title in expected_titles):
        issues.append("章节内容不能为空。")
        rewrite_actions.append("六个固定章节的 body 必须全部非空。")

    summary = _clean_text_block(str(chief_report.get("summary", "")).strip())

    all_text = "\n".join([summary, *section_map.values()])
    amount_issues = _detect_professional_amount_unit_slips(all_text, analyst_data_packages)
    if amount_issues:
        issues.extend(amount_issues)
        rewrite_actions.append("将公告中的元金额统一除以 100,000,000 后再写成亿元，重算年化利润和隐含利润比例。")

    if _contains_forbidden_report_text(all_text):
        issues.append("总稿含有内部字段名、数据包口吻或表格噪声。")
        rewrite_actions.append("去除 growth_data、数据包未提供、roe_avg 等工程口吻，改写成正式研报表达。")

    return {
        "passed": not issues,
        "fatal_issues": issues,
        "rewrite_actions": rewrite_actions,
    }

__all__ = [
    '_chief_report_is_usable',
    '_normalize_chief_sections',
    '_summarize_chief_report_text',
    '_flatten_step3_sections_to_report_text',
    '_build_prompt_chaining_chief_report',
    '_build_professional_public_chief_report',
    '_build_fallback_chief_report',
    '_evaluate_professional_research_golden_case',
    '_validate_chief_report_output',
]
