"""Public facade for A-share MCP research tools.

Implementation lives under ``finance.a_share_mcp`` focused modules. This file is
kept as the stable public import path for tools and existing integrations.
"""

from __future__ import annotations

from finance.a_share_mcp_contracts import (
    AShareMCPConfig,
    MCPToolCall,
    MCP_ANALYSIS_SOURCE,
    MCP_STATUS_DISABLED,
    MCP_STATUS_NOT_CONFIGURED,
    MCP_STATUS_OK,
    MCP_STATUS_PARTIAL,
    MCP_STATUS_TEMPORARY_FAILURE,
)
from finance.a_share_mcp.workflows import (
    AShareMCPClient,
    build_a_share_mcp_research_report,
    build_market_state_mcp_overlay,
    build_professional_research_report,
    get_a_share_mcp_client,
    load_a_share_mcp_config,
    render_sell_side_mcp_report,
)

__all__ = [
    "AShareMCPClient",
    "AShareMCPConfig",
    "MCPToolCall",
    "MCP_ANALYSIS_SOURCE",
    "MCP_STATUS_DISABLED",
    "MCP_STATUS_NOT_CONFIGURED",
    "MCP_STATUS_OK",
    "MCP_STATUS_PARTIAL",
    "MCP_STATUS_TEMPORARY_FAILURE",
    "build_a_share_mcp_research_report",
    "build_market_state_mcp_overlay",
    "build_professional_research_report",
    "get_a_share_mcp_client",
    "load_a_share_mcp_config",
    "render_sell_side_mcp_report",
]
