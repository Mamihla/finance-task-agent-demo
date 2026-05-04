"""Windows-safe stdio transport wrapper for the vendored A-share MCP sidecar."""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager, suppress
from typing import Any, Iterator, TextIO

import anyio
import anyio.lowlevel
import mcp.types as types
from anyio.streams.memory import MemoryObjectReceiveStream, MemoryObjectSendStream
from anyio.streams.text import TextReceiveStream
from mcp.client import stdio as upstream_stdio
from mcp.shared.message import SessionMessage


StdioServerParameters = upstream_stdio.StdioServerParameters

_TEARDOWN_TRANSPORT_EXCEPTIONS = (
    anyio.BrokenResourceError,
    anyio.ClosedResourceError,
    BrokenPipeError,
)


def _iter_exception_leaves(exc: BaseException) -> Iterator[BaseException]:
    nested = getattr(exc, "exceptions", None)
    if nested:
        for item in nested:
            if isinstance(item, BaseException):
                yield from _iter_exception_leaves(item)
        return
    yield exc


def is_transport_cleanup_race(exc: BaseException) -> bool:
    leaves = [item for item in _iter_exception_leaves(exc) if isinstance(item, BaseException)]
    if not leaves:
        return False
    return all(isinstance(item, _TEARDOWN_TRANSPORT_EXCEPTIONS) for item in leaves)


@asynccontextmanager
async def stdio_client_windows_safe(server: StdioServerParameters, errlog: TextIO = sys.stderr):
    """Wrap the upstream stdio client and ignore teardown-only pipe races on Windows."""

    read_stream: MemoryObjectReceiveStream[SessionMessage | Exception]
    read_stream_writer: MemoryObjectSendStream[SessionMessage | Exception]
    write_stream: MemoryObjectSendStream[SessionMessage]
    write_stream_reader: MemoryObjectReceiveStream[SessionMessage]

    read_stream_writer, read_stream = anyio.create_memory_object_stream(0)
    write_stream, write_stream_reader = anyio.create_memory_object_stream(0)
    teardown_started = False

    try:
        command = upstream_stdio._get_executable_command(server.command)
        process = await upstream_stdio._create_platform_compatible_process(
            command=command,
            args=server.args,
            env=(
                {**upstream_stdio.get_default_environment(), **server.env}
                if server.env is not None
                else upstream_stdio.get_default_environment()
            ),
            errlog=errlog,
            cwd=server.cwd,
        )
    except OSError:
        await read_stream.aclose()
        await write_stream.aclose()
        await read_stream_writer.aclose()
        await write_stream_reader.aclose()
        raise

    async def _safe_send_to_reader(message: SessionMessage | Exception) -> bool:
        try:
            await read_stream_writer.send(message)
        except _TEARDOWN_TRANSPORT_EXCEPTIONS:
            if teardown_started:
                await anyio.lowlevel.checkpoint()
                return False
            raise
        return True

    async def stdout_reader() -> None:
        assert process.stdout, "Opened process is missing stdout"

        try:
            async with read_stream_writer:
                buffer = ""
                async for chunk in TextReceiveStream(
                    process.stdout,
                    encoding=server.encoding,
                    errors=server.encoding_error_handler,
                ):
                    lines = (buffer + chunk).split("\n")
                    buffer = lines.pop()

                    for line in lines:
                        try:
                            message = types.JSONRPCMessage.model_validate_json(line)
                        except Exception as exc:  # pragma: no cover - mirrors upstream parser behavior
                            upstream_stdio.logger.exception("Failed to parse JSONRPC message from server")
                            if not await _safe_send_to_reader(exc):
                                return
                            continue

                        session_message = SessionMessage(message)
                        if not await _safe_send_to_reader(session_message):
                            return
        except _TEARDOWN_TRANSPORT_EXCEPTIONS:
            if teardown_started:
                await anyio.lowlevel.checkpoint()
                return
            raise

    async def stdin_writer() -> None:
        assert process.stdin, "Opened process is missing stdin"

        try:
            async with write_stream_reader:
                async for session_message in write_stream_reader:
                    payload = session_message.message.model_dump_json(by_alias=True, exclude_none=True)
                    try:
                        await process.stdin.send(
                            (payload + "\n").encode(
                                encoding=server.encoding,
                                errors=server.encoding_error_handler,
                            )
                        )
                    except _TEARDOWN_TRANSPORT_EXCEPTIONS:
                        if teardown_started:
                            await anyio.lowlevel.checkpoint()
                            return
                        raise
        except _TEARDOWN_TRANSPORT_EXCEPTIONS:
            if teardown_started:
                await anyio.lowlevel.checkpoint()
                return
            raise

    try:
        try:
            async with anyio.create_task_group() as task_group, process:
                task_group.start_soon(stdout_reader)
                task_group.start_soon(stdin_writer)
                try:
                    yield read_stream, write_stream
                finally:
                    teardown_started = True
                    if process.stdin:
                        with suppress(Exception):
                            await process.stdin.aclose()

                    try:
                        with anyio.fail_after(upstream_stdio.PROCESS_TERMINATION_TIMEOUT):
                            await process.wait()
                    except TimeoutError:
                        await upstream_stdio._terminate_process_tree(process)
                    except ProcessLookupError:  # pragma: no cover - already exited
                        pass

                    with suppress(Exception):
                        await write_stream.aclose()
                    with suppress(Exception):
                        await write_stream_reader.aclose()
                    await anyio.lowlevel.checkpoint()
        except BaseException as exc:
            if teardown_started and is_transport_cleanup_race(exc):
                return
            raise
    finally:
        for stream in (read_stream, write_stream, read_stream_writer, write_stream_reader):
            with suppress(Exception):
                await stream.aclose()

