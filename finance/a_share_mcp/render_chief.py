"""Chief-card render helpers."""

from __future__ import annotations

from typing import Any, Dict, List

from finance.a_share_mcp.data_text import _strip_professional_public_qa_noise


def build_conflict_summary(chief_chain_debug: Dict[str, Any] | None = None) -> List[Dict[str, Any]]:
    chief_debug = dict(chief_chain_debug or {})
    step1_output = dict(chief_debug.get("step1_output") or {})
    conflicts = []
    for item in list(step1_output.get("conflicts") or []):
        if not isinstance(item, dict):
            continue
        conflict_id = str(item.get("conflict_id", item.get("id", ""))).strip()
        if not conflict_id:
            continue
        conflicts.append({
            "conflict_id": conflict_id,
            "title": str(item.get("title", "")).strip() or conflict_id,
            "description": str(item.get("description", item.get("judgment_gap", ""))).strip(),
            "severity": str(item.get("severity", "medium")).strip() or "medium",
            "impacted_section_keys": list(item.get("impacted_section_keys") or []),
        })
    return conflicts


def build_chief_sections(chief_report: Dict[str, Any]) -> tuple[List[Dict[str, Any]], str]:
    sections = []
    report_parts = []
    for index, section in enumerate(list(chief_report.get("sections") or []), start=1):
        if not isinstance(section, dict):
            continue
        title = str(section.get("title", "")).strip()
        body = _strip_professional_public_qa_noise(str(section.get("body", "")).strip())
        if not title or not body:
            continue
        section_payload = {
            "section_key": str(section.get("section_key", "")).strip() or "section_{}".format(index),
            "title": title,
            "body": body,
            "order": index,
            "conflict_ids": list(section.get("conflict_ids") or []),
            "source_analyst_roles": list(section.get("source_analyst_roles") or []),
        }
        sections.append(section_payload)
        report_parts.extend(["## {}".format(title), body])
    return sections, "\n\n".join(report_parts).strip()


__all__ = ["build_conflict_summary", "build_chief_sections"]
