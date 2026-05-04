from __future__ import annotations

from pathlib import Path

from finance.a_share_mcp_client import (
    AShareMCPClient,
    AShareMCPConfig,
    MCPToolCall,
    MCP_STATUS_DISABLED,
    MCP_STATUS_NOT_CONFIGURED,
    MCP_STATUS_OK,
    MCP_STATUS_PARTIAL,
    MCP_STATUS_TEMPORARY_FAILURE,
    build_a_share_mcp_research_report,
    build_market_state_mcp_overlay,
    build_professional_research_report,
    get_a_share_mcp_client,
    load_a_share_mcp_config,
    render_sell_side_mcp_report,
)
from finance.a_share_mcp.data_professional import _derive_professional_analyst_data_packages
from finance.a_share_mcp.output_analyst import _normalize_professional_analyst_output
from finance.a_share_mcp.output_chief import _validate_chief_report_output
from finance.a_share_mcp.prompts_analysts import _build_professional_analyst_prompt
from finance.a_share_mcp.render_payload import _build_professional_render_payload


def test_facade_keeps_public_api_importable() -> None:
    assert AShareMCPClient is not None
    assert AShareMCPConfig is not None
    assert MCPToolCall is not None
    assert MCP_STATUS_DISABLED == "disabled"
    assert MCP_STATUS_NOT_CONFIGURED == "not_configured"
    assert MCP_STATUS_OK == "ok"
    assert MCP_STATUS_PARTIAL == "partial"
    assert MCP_STATUS_TEMPORARY_FAILURE == "temporary_failure"
    assert callable(get_a_share_mcp_client)
    assert callable(load_a_share_mcp_config)
    assert callable(build_market_state_mcp_overlay)
    assert callable(build_a_share_mcp_research_report)
    assert callable(build_professional_research_report)
    assert callable(render_sell_side_mcp_report)


def test_new_package_exposes_private_helper_targets() -> None:
    assert callable(_build_professional_analyst_prompt)
    assert callable(_derive_professional_analyst_data_packages)
    assert callable(_normalize_professional_analyst_output)
    assert callable(_validate_chief_report_output)
    assert callable(_build_professional_render_payload)


def test_client_facade_is_thin_and_does_not_reexport_private_helpers() -> None:
    client_path = Path(__file__).resolve().parents[1] / "finance" / "a_share_mcp_client.py"
    source = client_path.read_text(encoding="utf-8")
    assert "import *" not in source
    assert len(source.splitlines()) < 250
    for private_name in [
        "_build_professional_analyst_prompt",
        "_build_chief_analyst_prompt",
        "_build_fundamental_snapshot",
        "_derive_professional_analyst_data_packages",
        "_normalize_professional_analyst_output",
        "_validate_chief_report_output",
        "_build_professional_render_payload",
        "_strip_professional_public_qa_noise",
    ]:
        assert private_name not in source
