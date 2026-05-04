"""LLM integration points for A-share MCP research."""

from __future__ import annotations

from finance.a_share_mcp.workflows import (
    _call_event_notice_extraction_llm,
    _call_professional_research_llm,
    _run_chief_report_chain,
)

__all__ = [
    "_call_event_notice_extraction_llm",
    "_call_professional_research_llm",
    "_run_chief_report_chain",
]

