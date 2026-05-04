"""Runtime MCP client for the vendored A-share MCP sidecar."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import os
from datetime import timedelta
from typing import Any, Callable, Dict, Sequence

from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters

from finance.announcement_fetcher import fetch_notice_detail, fetch_notice_list
from finance.chief_report_chain import run_chief_report_chain
from finance.finance_rag import call_finance_llm
import finance.a_share_mcp.config as config_module
from finance.a_share_mcp.config import load_a_share_mcp_config
from finance.a_share_mcp.contracts import *
from finance.a_share_mcp.data_text import _clean_text_block
from finance.a_share_mcp.output_quality import _classify_runtime_exception, _failed_tool_result
from finance.a_share_mcp_transport import stdio_client_windows_safe


def _build_default_dependencies() -> AShareMCPDependencies:
    return AShareMCPDependencies(
        llm_client=lambda *args, **kwargs: call_finance_llm(*args, **kwargs),
        chief_chain_runner=lambda analyst_outputs: run_chief_report_chain(analyst_outputs),
        notice_list_fetcher=lambda *args, **kwargs: fetch_notice_list(*args, **kwargs),
        notice_detail_fetcher=lambda *args, **kwargs: fetch_notice_detail(*args, **kwargs),
        env_loader=lambda *args, **kwargs: config_module.load_dotenv(*args, **kwargs),
    )


class AShareMCPRuntimeClient:
    """Synchronous wrapper around a stdio MCP sidecar."""

    def __init__(
        self,
        config: AShareMCPConfig | None = None,
        dependencies: AShareMCPDependencies | None = None,
    ) -> None:
        self.dependencies = dependencies or _build_default_dependencies()
        self.config = config or load_a_share_mcp_config(dependencies=self.dependencies)

    def get_runtime_status(self) -> Dict[str, Any]:
        if not self.config.enabled:
            return {
                "status": MCP_STATUS_DISABLED,
                "error_text": "",
            }

        server_root = self.config.server_root
        server_python = self.config.server_python
        server_entry = server_root / "mcp_server.py"

        if not server_root.exists() or not server_entry.exists():
            return {
                "status": MCP_STATUS_NOT_CONFIGURED,
                "error_text": "A-share MCP server snapshot 未就绪，请确认 vendor/a-share-mcp 已存在。",
            }
        if not server_python.exists():
            return {
                "status": MCP_STATUS_NOT_CONFIGURED,
                "error_text": (
                    "A-share MCP Python 3.12 sidecar 未安装，请先执行 install-a-share-mcp.ps1。"
                ),
            }
        return {
            "status": MCP_STATUS_OK,
            "error_text": "",
        }

    def _build_server_parameters(self) -> StdioServerParameters:
        return StdioServerParameters(
            command=str(self.config.server_python),
            args=["mcp_server.py"],
            cwd=self.config.server_root,
            env=dict(os.environ),
            encoding="utf-8",
        )

    @asynccontextmanager
    async def _open_mcp_session(self):
        server_params = self._build_server_parameters()
        async with stdio_client_windows_safe(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session

    async def _call_tools_with_session(
        self,
        session: ClientSession,
        tool_calls: Sequence[MCPToolCall],
        *,
        timeout_seconds: float | None = None,
    ) -> Dict[str, Dict[str, Any]]:
        results: Dict[str, Dict[str, Any]] = {}
        effective_timeout = float(timeout_seconds or self.config.timeout_seconds)
        timeout_delta = timedelta(seconds=effective_timeout)
        for tool_call in tool_calls:
            call_result = await session.call_tool(
                tool_call.name,
                arguments=dict(tool_call.arguments),
                read_timeout_seconds=timeout_delta,
            )
            results[tool_call.name] = self._normalize_call_tool_result(tool_call.name, call_result)
        return results

    async def _call_tool_with_session(
        self,
        session: ClientSession,
        tool_name: str,
        arguments: Dict[str, Any],
        *,
        timeout_seconds: float,
    ) -> Dict[str, Any]:
        tool_results = await self._call_tools_with_session(
            session,
            [MCPToolCall(name=tool_name, arguments=arguments)],
            timeout_seconds=timeout_seconds,
        )
        tool_result = dict(tool_results.get(tool_name) or {})
        if not tool_result:
            tool_result = _failed_tool_result(tool_name, "missing_tool_result")
        return tool_result

    def call_tools(self, tool_calls: Sequence[MCPToolCall], *, timeout_seconds: float | None = None) -> Dict[str, Any]:
        runtime_status = self.get_runtime_status()
        if runtime_status["status"] != MCP_STATUS_OK:
            return {
                "status": runtime_status["status"],
                "tool_results": {},
                "error_text": runtime_status["error_text"],
                "error_kind": runtime_status["status"],
                "retry_count": 0,
            }

        last_error: BaseException | None = None
        last_error_text = ""
        last_error_kind = "unknown_mcp_error"
        last_attempt_index = 0
        max_retry_count = 1
        for attempt_index in range(max_retry_count + 1):
            last_attempt_index = attempt_index
            try:
                tool_results = asyncio.run(self._call_tools_async(tool_calls, timeout_seconds=timeout_seconds))
                return {
                    "status": MCP_STATUS_OK,
                    "tool_results": tool_results,
                    "error_text": "",
                    "error_kind": "",
                    "retry_count": attempt_index,
                }
            except Exception as exc:  # pragma: no cover - retry behavior is unit-tested via mocks
                last_error = exc
                error_meta = _classify_runtime_exception(exc)
                last_error_kind = str(error_meta["error_kind"])
                last_error_text = str(error_meta["error_text"])
                if error_meta["retryable"] and attempt_index < max_retry_count:
                    continue
                break

        return {
            "status": MCP_STATUS_TEMPORARY_FAILURE,
            "tool_results": {},
            "error_text": last_error_text or str(last_error or "unknown_mcp_error"),
            "error_kind": last_error_kind,
            "retry_count": last_attempt_index,
        }

    async def _call_tools_async(
        self,
        tool_calls: Sequence[MCPToolCall],
        timeout_seconds: float | None = None,
    ) -> Dict[str, Dict[str, Any]]:
        async with self._open_mcp_session() as session:
            return await self._call_tools_with_session(session, tool_calls, timeout_seconds=timeout_seconds)

    def _call_isolated_tool(self, tool_name: str, arguments: Dict[str, Any], *, timeout_seconds: float) -> Dict[str, Any]:
        call_result = self.call_tools(
            [MCPToolCall(name=tool_name, arguments=arguments)],
            timeout_seconds=timeout_seconds,
        )
        if call_result["status"] != MCP_STATUS_OK:
            tool_result = _failed_tool_result(tool_name, call_result.get("error_text", "unknown_mcp_error"))
            tool_result["runtime_status"] = call_result["status"]
            tool_result["error_kind"] = call_result.get("error_kind", "")
            return tool_result

        tool_result = dict(call_result["tool_results"].get(tool_name) or {})
        if not tool_result:
            tool_result = _failed_tool_result(tool_name, "missing_tool_result")
        tool_result["runtime_status"] = call_result["status"]
        tool_result["error_kind"] = call_result.get("error_kind", "")
        return tool_result

    def _normalize_call_tool_result(self, tool_name: str, call_result: Any) -> Dict[str, Any]:
        text_parts: List[str] = []
        for item in getattr(call_result, "content", []) or []:
            item_text = getattr(item, "text", "")
            if item_text:
                text_parts.append(str(item_text))
        structured_content = getattr(call_result, "structuredContent", None)
        if not text_parts and structured_content:
            try:
                text_parts.append(json.dumps(structured_content, ensure_ascii=False))
            except TypeError:
                text_parts.append(str(structured_content))

        text = _clean_text_block("\n".join(part for part in text_parts if str(part).strip()))
        is_error = bool(getattr(call_result, "isError", False)) or text.startswith("Error:")
        return {
            "tool_name": tool_name,
            "status": MCP_STATUS_TEMPORARY_FAILURE if is_error else MCP_STATUS_OK,
            "text": text,
            "error_text": text if is_error else "",
        }


__all__ = ["AShareMCPRuntimeClient", "_build_default_dependencies"]
