"""Compatibility shim for A-share MCP output contracts.

New code should import from ``finance.a_share_mcp.output_*`` modules.
"""

from __future__ import annotations

from finance.a_share_mcp.output_public_text import *
from finance.a_share_mcp.output_quality import *
from finance.a_share_mcp.output_analyst import *
from finance.a_share_mcp.output_chief import *

__all__ = [
    '_contains_forbidden_report_text',
    '_section_body_has_bullets',
    '_normalize_report_summary',
    '_normalize_rendered_sections',
    '_section_excerpt',
    '_contains_prohibited_advice',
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
    '_safe_string_list',
    '_clean_expectation_event_public_text',
    '_clean_trading_public_text',
    '_normalize_professional_analyst_output',
    '_professional_analyst_output_is_complete',
    '_professional_analyst_output_is_usable',
    '_build_fallback_professional_analyst_output',
    '_judge_professional_analyst_output',
    '_build_professional_analyst_debug_payload',
    '_build_professional_analyst_fallback_result',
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
