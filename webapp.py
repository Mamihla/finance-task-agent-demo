"""FastAPI entrypoint for the React frontend and minimal chat API."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agent import Agent
from chat_presenter import (
    build_assistant_message_payload,
    build_preview_blocks,
    build_trace_panel_payload,
    build_user_message_payload,
    derive_current_phase,
)
from finance.company_timeline import build_company_timeline_payload
from product_profile import (
    CHAT_INPUT_PLACEHOLDER,
    DEMO_NOTICE,
    DEMO_QUESTIONS,
    KNOWN_LIMITS,
    PAGE_TITLE,
    SUPPORTED_COMPANIES,
    SUPPORTED_TYPES,
)

REVEAL_CHUNK_MIN_CHARS = 4
REVEAL_CHUNK_MAX_CHARS = 12
REVEAL_DELAY_SECONDS = 0.008
REVEAL_BREAK_CHARS = set("，。！？；：、,.!?;:")


def should_warmup_finance_resources() -> bool:
    raw_value = os.getenv("FINANCE_WARMUP_ON_STARTUP", "").strip().lower()
    if not raw_value:
        return True
    return raw_value not in {"0", "false", "no", "off"}


def warmup_finance_resources() -> Dict[str, Any]:
    from finance.knowledge_base_builder import ensure_kb_dirs, warmup_finance_kb

    started_at = time.perf_counter()
    summary = warmup_finance_kb(ensure_kb_dirs())
    summary["warmup_latency_seconds"] = round(time.perf_counter() - started_at, 3)
    return summary


class MessageCreateRequest(BaseModel):
    content: str


@dataclass
class ChatEvent:
    event_id: int
    event: str
    data: Dict[str, Any]


@dataclass
class ChatJob:
    job_id: str
    session_id: str
    user_message_id: int
    assistant_message_id: int
    content: str
    status: str = "queued"
    error_text: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    assistant_message: Optional[Dict[str, Any]] = None
    stream_phase: str = "queued"
    partial_answer_text: str = ""
    stream_started_at: Optional[float] = None
    reveal_latency: float = 0.0
    trace_snapshot: List[Dict[str, Any]] = field(default_factory=list)
    events: List[ChatEvent] = field(default_factory=list)
    next_event_id: int = 1
    event_condition: threading.Condition = field(default_factory=threading.Condition)


@dataclass
class ChatSession:
    session_id: str
    agent: Agent
    messages: List[Dict[str, Any]] = field(default_factory=list)
    jobs: Dict[str, ChatJob] = field(default_factory=dict)
    next_message_id: int = 1
    active_job_id: Optional[str] = None
    lock: threading.Lock = field(default_factory=threading.Lock)


class ChatService:
    def __init__(self, agent_factory: Callable[[], Agent] = Agent) -> None:
        self.agent_factory = agent_factory
        self.sessions: Dict[str, ChatSession] = {}
        self.lock = threading.Lock()

    def create_session(self) -> ChatSession:
        session_id = uuid.uuid4().hex
        session = ChatSession(session_id=session_id, agent=self.agent_factory())
        with self.lock:
            self.sessions[session_id] = session
        return session

    def get_session(self, session_id: str) -> ChatSession:
        session = self.sessions.get(session_id)
        if session is None:
            raise KeyError(session_id)
        return session

    def build_session_payload(self, session: ChatSession) -> Dict[str, Any]:
        return {
            "session_id": session.session_id,
            "messages": list(session.messages),
            "active_job_id": session.active_job_id,
        }

    def _resolve_job_trace(self, session: ChatSession, job: ChatJob) -> List[Dict[str, Any]]:
        if job.trace_snapshot:
            return list(job.trace_snapshot)
        return list(getattr(session.agent, "last_run_trace", []))

    def _derive_stream_phase(self, trace: List[Dict[str, Any]], job: ChatJob) -> str:
        if job.status == "succeeded":
            return "succeeded"
        if job.status == "failed":
            return "failed"
        if job.stream_phase == "answering":
            return "answering"
        if any(item.get("type") == "tool_call" for item in trace):
            return "tool_call"
        return "thinking" if job.status == "running" else "queued"

    def _derive_current_phase_text(self, trace: List[Dict[str, Any]], job: ChatJob) -> str:
        if job.status == "failed":
            return "当前阶段失败"
        if job.status == "succeeded":
            return "处理完成"
        if job.stream_phase == "answering":
            return "正在生成答案"
        return derive_current_phase(trace, is_completed=False, has_error=False)

    def _build_job_payload(self, session: ChatSession, job: ChatJob) -> Dict[str, Any]:
        trace = self._resolve_job_trace(session, job)
        tool_count = sum(1 for item in trace if item.get("type") == "tool_call")
        started_at = job.started_at or job.created_at
        finished_at = job.finished_at or time.time()
        elapsed_seconds = max(0.0, finished_at - started_at)
        stream_phase = self._derive_stream_phase(trace, job)
        trace_summary = build_trace_panel_payload(
            {
                "trace": trace,
                "tool_count": tool_count,
            },
            is_running=job.status in {"queued", "running"},
        )
        preview_blocks = build_preview_blocks(job.partial_answer_text)

        return {
            "job_id": job.job_id,
            "session_id": session.session_id,
            "assistant_message_id": job.assistant_message_id,
            "status": job.status,
            "error_text": job.error_text,
            "elapsed_seconds": round(elapsed_seconds, 3),
            "current_phase": self._derive_current_phase_text(trace, job),
            "trace_summary_rows": trace_summary["rows"],
            "trace_summary": trace_summary,
            "assistant_message": job.assistant_message,
            "stream_phase": stream_phase,
            "partial_answer_text": job.partial_answer_text,
            "preview_blocks": preview_blocks,
            "streaming": job.status in {"queued", "running"},
            "reveal_latency": round(float(job.reveal_latency or 0.0), 3),
        }

    def _split_trace_for_reveal(self, trace: List[Dict[str, Any]]) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        completed_trace = list(trace)
        if completed_trace and completed_trace[-1].get("type") == "final_answer":
            return completed_trace[:-1], completed_trace
        return completed_trace, completed_trace

    def _iter_reveal_chunks(self, answer_text: str) -> List[str]:
        text = str(answer_text or "")
        if not text:
            return []

        chunks: List[str] = []
        index = 0
        text_length = len(text)
        while index < text_length:
            if text[index] == "\n":
                newline_end = index
                while newline_end < text_length and text[newline_end] == "\n":
                    newline_end += 1
                chunks.append(text[index:newline_end])
                index = newline_end
                continue

            window_end = min(text_length, index + REVEAL_CHUNK_MAX_CHARS)
            window = text[index:window_end]
            newline_index = window.find("\n")
            if newline_index > 0:
                chunks.append(window[:newline_index])
                index += newline_index
                continue

            cut = 0
            for candidate in range(len(window), 0, -1):
                if candidate < REVEAL_CHUNK_MIN_CHARS:
                    break
                if window[candidate - 1] in REVEAL_BREAK_CHARS:
                    cut = candidate
                    break

            if cut == 0:
                for candidate in range(len(window), 0, -1):
                    if candidate < REVEAL_CHUNK_MIN_CHARS:
                        break
                    if window[candidate - 1].isspace():
                        cut = candidate
                        break

            if cut == 0:
                cut = len(window)

            chunks.append(window[:cut])
            index += cut

        return chunks

    def _reveal_delay_seconds(self, chunk_count: int) -> float:
        if chunk_count >= 80:
            return 0.0
        if chunk_count >= 40:
            return REVEAL_DELAY_SECONDS / 2
        return REVEAL_DELAY_SECONDS

    def _reveal_assistant_answer(
        self,
        session: ChatSession,
        job: ChatJob,
        answer_text: str,
        reveal_trace: List[Dict[str, Any]],
    ) -> float:
        reveal_started_at = time.perf_counter()
        with session.lock:
            job.trace_snapshot = list(reveal_trace)
            job.partial_answer_text = ""
            if job.stream_started_at is None:
                job.stream_started_at = time.time()

        self._publish_event(
            job,
            "answer_start",
            {
                "job_id": job.job_id,
                "session_id": session.session_id,
                "assistant_message_id": job.assistant_message_id,
            },
        )
        self._publish_job_status(session, job)

        full_text = ""
        chunks = self._iter_reveal_chunks(answer_text)
        reveal_delay_seconds = self._reveal_delay_seconds(len(chunks))
        if not chunks:
            with session.lock:
                job.stream_phase = "answering"
            self._publish_job_status(session, job)
        for index, chunk in enumerate(chunks):
            full_text += chunk
            with session.lock:
                job.stream_phase = "answering"
                job.partial_answer_text = full_text

            self._publish_event(
                job,
                "answer_delta",
                {
                    "job_id": job.job_id,
                    "session_id": session.session_id,
                    "assistant_message_id": job.assistant_message_id,
                    "delta": chunk,
                    "full_text": full_text,
                },
            )
            self._publish_job_status(session, job)

            if index < len(chunks) - 1 and reveal_delay_seconds > 0:
                time.sleep(reveal_delay_seconds)
        return round(time.perf_counter() - reveal_started_at, 3)

    def _publish_event(self, job: ChatJob, event: str, data: Dict[str, Any]) -> None:
        with job.event_condition:
            event_record = ChatEvent(
                event_id=job.next_event_id,
                event=event,
                data=data,
            )
            job.next_event_id += 1
            job.events.append(event_record)
            if len(job.events) > 256:
                job.events = job.events[-256:]
            job.event_condition.notify_all()

    def _publish_job_status(self, session: ChatSession, job: ChatJob) -> None:
        self._publish_event(job, "job_status", self._build_job_payload(session, job))

    def wait_for_events(
        self,
        session_id: str,
        job_id: str,
        after_event_id: int,
        timeout: float = 0.5,
    ) -> List[ChatEvent]:
        session = self.get_session(session_id)
        job = session.jobs.get(job_id)
        if job is None:
            raise KeyError(job_id)

        deadline = time.time() + timeout
        with job.event_condition:
            while True:
                ready_events = [event for event in job.events if event.event_id > after_event_id]
                if ready_events:
                    return ready_events
                if job.status in {"succeeded", "failed"}:
                    return []

                remaining = deadline - time.time()
                if remaining <= 0:
                    return []
                job.event_condition.wait(remaining)

    def submit_message(self, session_id: str, content: str) -> Dict[str, Any]:
        session = self.get_session(session_id)
        cleaned_content = str(content or "").strip()
        if not cleaned_content:
            raise ValueError("content must not be empty")

        with session.lock:
            if session.active_job_id:
                raise RuntimeError("session already has a running job")

            user_message_id = session.next_message_id
            session.next_message_id += 1
            assistant_message_id = session.next_message_id
            session.next_message_id += 1

            user_message = build_user_message_payload(
                message_id=user_message_id,
                content=cleaned_content,
            )
            session.messages.append(user_message)

            job = ChatJob(
                job_id=uuid.uuid4().hex,
                session_id=session_id,
                user_message_id=user_message_id,
                assistant_message_id=assistant_message_id,
                content=cleaned_content,
            )
            session.jobs[job.job_id] = job
            session.active_job_id = job.job_id

        self._publish_job_status(session, job)
        worker = threading.Thread(target=self._run_job, args=(session, job), daemon=True)
        worker.start()

        return {
            "session_id": session.session_id,
            "job_id": job.job_id,
            "user_message_id": user_message_id,
            "assistant_message_id": assistant_message_id,
            "user_message": user_message,
        }

    def _run_job(self, session: ChatSession, job: ChatJob) -> None:
        with session.lock:
            job.status = "running"
            job.started_at = time.time()
            job.stream_phase = "thinking"

        self._publish_job_status(session, job)

        def handle_agent_event(event: Dict[str, Any]) -> None:
            event_type = str(event.get("type", "")).strip()
            if event_type == "status":
                trace = list(event.get("trace") or [])
                with session.lock:
                    job.trace_snapshot = trace
                    if job.status in {"queued", "running"} and job.stream_phase != "answering":
                        job.stream_phase = self._derive_stream_phase(trace, job)
                self._publish_job_status(session, job)

        try:
            answer = session.agent.run(job.content, event_callback=handle_agent_event)
            assistant_message = build_assistant_message_payload(
                session.agent,
                message_id=job.assistant_message_id,
                answer=answer,
            )
            completed_trace = list(getattr(session.agent, "last_run_trace", []))
            reveal_trace, final_trace = self._split_trace_for_reveal(completed_trace)
            with session.lock:
                job.trace_snapshot = list(reveal_trace)
                job.assistant_message = None
                job.partial_answer_text = ""
                job.error_text = None

            reveal_latency = self._reveal_assistant_answer(
                session,
                job,
                str(assistant_message.get("content", "")),
                reveal_trace,
            )
            assistant_message.setdefault("metadata", {})
            assistant_message["metadata"]["reveal_latency"] = reveal_latency

            with session.lock:
                job.trace_snapshot = list(final_trace)
                job.assistant_message = assistant_message
                job.partial_answer_text = str(assistant_message.get("content", ""))
                job.status = "succeeded"
                job.stream_phase = "succeeded"
                job.reveal_latency = reveal_latency
                session.messages.append(assistant_message)
        except Exception as exc:
            error_text = str(exc)
            assistant_message = build_assistant_message_payload(
                session.agent,
                message_id=job.assistant_message_id,
                error_text=error_text,
            )
            with session.lock:
                job.trace_snapshot = list(getattr(session.agent, "last_run_trace", []))
                job.error_text = error_text
                job.assistant_message = assistant_message
                job.partial_answer_text = str(assistant_message.get("content", ""))
                job.status = "failed"
                job.stream_phase = "failed"
                session.messages.append(assistant_message)
            self._publish_event(
                job,
                "job_error",
                {
                    "job_id": job.job_id,
                    "session_id": session.session_id,
                    "error_text": error_text,
                    "assistant_message": assistant_message,
                },
            )
        finally:
            with session.lock:
                job.finished_at = time.time()
                if session.active_job_id == job.job_id:
                    session.active_job_id = None

            if job.status == "succeeded":
                self._publish_event(
                    job,
                    "answer_complete",
                    {
                        "job_id": job.job_id,
                        "session_id": session.session_id,
                        "assistant_message": job.assistant_message,
                    },
                )
            else:
                self._publish_job_status(session, job)

            with job.event_condition:
                job.event_condition.notify_all()

    def get_job(self, session_id: str, job_id: str) -> Dict[str, Any]:
        session = self.get_session(session_id)
        job = session.jobs.get(job_id)
        if job is None:
            raise KeyError(job_id)
        return self._build_job_payload(session, job)


def format_sse_message(event: ChatEvent) -> str:
    payload = json.dumps(event.data, ensure_ascii=False)
    return f"id: {event.event_id}\nevent: {event.event}\ndata: {payload}\n\n"


def create_app(
    agent_factory: Callable[[], Agent] = Agent,
    static_dir: Optional[Path] = None,
    enable_finance_warmup: Optional[bool] = None,
    timeline_data_root: Optional[Path] = None,
) -> FastAPI:
    app = FastAPI(title="Finance Agent React API")
    app.state.chat_service = ChatService(agent_factory=agent_factory)
    app.state.static_dir = Path(static_dir or Path(__file__).resolve().parent / "web" / "dist")
    app.state.timeline_data_root = Path(timeline_data_root).resolve() if timeline_data_root is not None else None
    finance_warmup_enabled = should_warmup_finance_resources() if enable_finance_warmup is None else bool(enable_finance_warmup)
    app.state.finance_warmup = {
        "enabled": finance_warmup_enabled,
        "status": "disabled",
    }

    @app.on_event("startup")
    def on_startup() -> None:
        if not finance_warmup_enabled:
            app.state.finance_warmup = {
                "enabled": False,
                "status": "disabled",
            }
            return

        try:
            summary = warmup_finance_resources()
        except Exception as exc:
            app.state.finance_warmup = {
                "enabled": True,
                "status": "failed",
                "error": str(exc),
            }
            return

        app.state.finance_warmup = {
            "enabled": True,
            "status": "completed",
            **summary,
        }

    @app.get("/api/meta")
    def get_meta() -> Dict[str, Any]:
        return {
            "page_title": PAGE_TITLE,
            "demo_notice": DEMO_NOTICE,
            "chat_input_placeholder": CHAT_INPUT_PLACEHOLDER,
            "supported_companies": SUPPORTED_COMPANIES,
            "supported_types": SUPPORTED_TYPES,
            "known_limits": KNOWN_LIMITS,
            "demo_questions": DEMO_QUESTIONS,
            "finance_warmup": dict(getattr(app.state, "finance_warmup", {})),
            "embedding_runtime_local_only": True,
        }

    @app.get("/api/company-timeline")
    def get_company_timeline(company_name: str, request: Request) -> Dict[str, Any]:
        if company_name not in SUPPORTED_COMPANIES:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="company not found")

        data_root = getattr(request.app.state, "timeline_data_root", None)
        return build_company_timeline_payload(company_name, data_root=data_root)

    @app.post("/api/sessions", status_code=status.HTTP_201_CREATED)
    def create_session(request: Request) -> Dict[str, Any]:
        service: ChatService = request.app.state.chat_service
        session = service.create_session()
        return service.build_session_payload(session)

    @app.get("/api/sessions/{session_id}")
    def get_session(session_id: str, request: Request) -> Dict[str, Any]:
        service: ChatService = request.app.state.chat_service
        try:
            session = service.get_session(session_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="session not found") from exc
        return service.build_session_payload(session)

    @app.post("/api/sessions/{session_id}/messages", status_code=status.HTTP_202_ACCEPTED)
    def create_message(session_id: str, payload: MessageCreateRequest, request: Request) -> Dict[str, Any]:
        service: ChatService = request.app.state.chat_service
        try:
            return service.submit_message(session_id, payload.content)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="session not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @app.get("/api/sessions/{session_id}/jobs/{job_id}")
    def get_job(session_id: str, job_id: str, request: Request) -> Dict[str, Any]:
        service: ChatService = request.app.state.chat_service
        try:
            return service.get_job(session_id, job_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from exc

    @app.get("/api/sessions/{session_id}/jobs/{job_id}/events")
    async def get_job_events(session_id: str, job_id: str, request: Request) -> StreamingResponse:
        service: ChatService = request.app.state.chat_service
        try:
            service.get_job(session_id, job_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from exc

        header_value = request.headers.get("last-event-id")
        query_value = request.query_params.get("lastEventId")
        raw_event_id = query_value or header_value or "0"
        after_event_id = int(raw_event_id) if str(raw_event_id).isdigit() else 0

        async def event_stream():
            cursor = after_event_id
            while True:
                if await request.is_disconnected():
                    break

                try:
                    events = await asyncio.to_thread(
                        service.wait_for_events,
                        session_id,
                        job_id,
                        cursor,
                        0.5,
                    )
                except KeyError:
                    break

                for event in events:
                    cursor = event.event_id
                    yield format_sse_message(event)

                try:
                    job_payload = service.get_job(session_id, job_id)
                except KeyError:
                    break

                if job_payload["status"] in {"succeeded", "failed"} and not events:
                    break

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    static_path: Path = app.state.static_dir
    assets_dir = static_path / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend(full_path: str) -> Any:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")

        index_path = static_path / "index.html"
        candidate_path = static_path / full_path if full_path else index_path

        if candidate_path.exists() and candidate_path.is_file():
            return FileResponse(candidate_path)
        if index_path.exists():
            return FileResponse(index_path)

        return HTMLResponse(
            "<h1>React frontend not built yet</h1><p>Run <code>npm install</code> and <code>npm run build</code> in <code>web/</code>.</p>",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run("webapp:app", host="127.0.0.1", port=8000, reload=False)
