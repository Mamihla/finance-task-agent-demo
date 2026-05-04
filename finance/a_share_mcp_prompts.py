"""Compatibility shim for A-share MCP prompt builders.

New code should import from ``finance.a_share_mcp.prompts_*`` modules.
"""

from __future__ import annotations

from finance.a_share_mcp.prompts_events import *
from finance.a_share_mcp.prompts_writer import *
from finance.a_share_mcp.prompts_analysts import *
from finance.a_share_mcp.prompts_chief import *

__all__ = [
    '_build_event_notice_extraction_prompt',
    '_build_sell_side_writer_prompt',
    '_build_professional_data_availability_constraints',
    '_build_professional_analyst_prompt',
    '_build_chief_data_availability_constraints',
    '_build_chief_direct_facts',
    '_build_chief_analyst_digest',
    '_build_chief_input_digest',
    '_build_chief_analyst_prompt',
]
