"""Compatibility shim for professional research render payloads.

New code should import from ``finance.a_share_mcp.render_payload``.
"""

from __future__ import annotations

from finance.a_share_mcp.render_payload import _build_professional_render_payload

__all__ = ["_build_professional_render_payload"]
