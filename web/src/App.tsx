import {
  type CSSProperties,
  type MouseEvent as ReactMouseEvent,
  FormEvent,
  startTransition,
  useEffect,
  useRef,
  useState,
} from "react";

import {
  Activity,
  SendHorizonal,
} from "lucide-react";

import {
  buildApiUrl,
  createSession,
  fetchCompanyTimeline,
  fetchJobStatus,
  fetchMeta,
  fetchSession,
  submitMessage,
} from "./api";
import { AssistantMessage } from "./components/AssistantMessage";
import { CompanyTimeline } from "./components/CompanyTimeline";
import { DemoShowcase } from "./components/DemoShowcase";
import { EvidenceTracePanel } from "./components/EvidenceTracePanel";
import { StreamingAssistantMessage } from "./components/StreamingAssistantMessage";
import { buildProfessionalResearchPrompt } from "./professionalResearchPrompt";
import type {
  AnswerBlock,
  AnswerCompleteEventPayload,
  AnswerDeltaEventPayload,
  AnswerStartEventPayload,
  ChatMessage,
  CompanyTimelineResponse,
  JobErrorEventPayload,
  JobStatusEventPayload,
  JobStatusResponse,
  MetaResponse,
  SelectedReference,
  SessionResponse,
  StreamingAssistantDraft,
  TimelineItem,
} from "./types";

const SESSION_STORAGE_KEY = "finance-agent-react-session-id";
const AUTO_SCROLL_THRESHOLD_PX = 96;
const DESKTOP_LAYOUT_BREAKPOINT_PX = 1200;
const DEFAULT_SIDEBAR_WIDTH_PX = 320;
const MIN_SIDEBAR_WIDTH_PX = 280;
const MAX_SIDEBAR_WIDTH_PX = 520;
const DEFAULT_DRAWER_WIDTH_PX = 360;
const MIN_DRAWER_WIDTH_PX = 320;
const MAX_DRAWER_WIDTH_PX = 720;
const MIN_CHAT_PANEL_WIDTH_PX = 640;
const SIDEBAR_RESIZE_HANDLE_WIDTH_PX = 14;
const RESIZE_HANDLE_WIDTH_PX = 14;
const MIN_CHAT_STAGE_WIDTH_PX = MIN_CHAT_PANEL_WIDTH_PX + MIN_DRAWER_WIDTH_PX + RESIZE_HANDLE_WIDTH_PX;

const INITIAL_JOB_STATE: JobStatusResponse = {
  job_id: "",
  session_id: "",
  assistant_message_id: 0,
  status: "queued",
  error_text: null,
  elapsed_seconds: 0,
  current_phase: "正在分析问题",
  trace_summary_rows: ["Step 0 · 进行中 · 正在分析问题"],
  trace_summary: {
    summary_text: "本轮正在准备执行步骤。",
    rows: ["Step 0 · 进行中 · 正在分析问题"],
    tool_count: 0,
  },
  assistant_message: null,
  stream_phase: "thinking",
  partial_answer_text: "",
  preview_blocks: [],
  streaming: true,
};

interface DrawerResizeState {
  startX: number;
  startWidth: number;
  stageWidth: number;
}

interface SidebarResizeState {
  startX: number;
  startWidth: number;
  shellWidth: number;
}

function getErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "请求失败，请稍后重试。";
}

function upsertMessage(messages: ChatMessage[], nextMessage: ChatMessage): ChatMessage[] {
  const nextMessages = messages.filter((message) => message.message_id !== nextMessage.message_id);
  return [...nextMessages, nextMessage].sort((left, right) => left.message_id - right.message_id);
}

function buildStreamingDraft(job: JobStatusResponse | null): StreamingAssistantDraft | null {
  if (!job || !["queued", "running"].includes(job.status)) {
    return null;
  }

  return {
    messageId: job.assistant_message_id,
    content: job.partial_answer_text,
    previewBlocks: job.preview_blocks,
    streamPhase: job.stream_phase,
    started: job.stream_phase === "answering" || Boolean(job.partial_answer_text),
    currentPhase: job.current_phase,
    elapsedSeconds: job.elapsed_seconds,
    traceSummary: job.trace_summary,
    errorText: job.error_text,
  };
}

function isNearBottom(element: HTMLElement, thresholdPx: number = AUTO_SCROLL_THRESHOLD_PX): boolean {
  return element.scrollHeight - element.scrollTop - element.clientHeight <= thresholdPx;
}

function messageHasProfessionalResearchTerminal(message: ChatMessage): boolean {
  return (
    message.role === "assistant" &&
    Boolean(
      message.answer_blocks?.some((block) => block.block_type === "professional_research_chief_card"),
    )
  );
}

function getLatestProfessionalResearchMessageId(messages: ChatMessage[]): number | null {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const message = messages[index];
    if (messageHasProfessionalResearchTerminal(message)) {
      return message.message_id;
    }
  }
  return null;
}

function buildMarketStatePrompt(companyName: string) {
  return `帮我看下${companyName}当前市场状况，从基本面、公告和技术面综合研判。`;
}

export default function App() {
  const [meta, setMeta] = useState<MetaResponse | null>(null);
  const [selectedCompany, setSelectedCompany] = useState("");
  const [timeline, setTimeline] = useState<CompanyTimelineResponse | null>(null);
  const [timelineLoading, setTimelineLoading] = useState(false);
  const [timelineError, setTimelineError] = useState("");
  const [expandedTimelineItemId, setExpandedTimelineItemId] = useState("");
  const [sidebarWidth, setSidebarWidth] = useState(DEFAULT_SIDEBAR_WIDTH_PX);
  const [sessionId, setSessionId] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [currentJob, setCurrentJob] = useState<JobStatusResponse | null>(null);
  const [streamingDraft, setStreamingDraft] = useState<StreamingAssistantDraft | null>(null);
  const [selectedReference, setSelectedReference] = useState<SelectedReference | null>(null);
  const [evidenceTraceOpen, setEvidenceTraceOpen] = useState(false);
  const [drawerWidth, setDrawerWidth] = useState(DEFAULT_DRAWER_WIDTH_PX);
  const [isResizing, setIsResizing] = useState(false);
  const [pageError, setPageError] = useState("");
  const [loading, setLoading] = useState(true);
  const [pollingFallbackJobId, setPollingFallbackJobId] = useState("");
  const eventSourceRef = useRef<EventSource | null>(null);
  const eventSourceJobIdRef = useRef("");
  const currentJobRef = useRef<JobStatusResponse | null>(null);
  const appShellRef = useRef<HTMLDivElement | null>(null);
  const chatStageRef = useRef<HTMLElement | null>(null);
  const messageListRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const drawerResizeStateRef = useRef<DrawerResizeState | null>(null);
  const sidebarResizeStateRef = useRef<SidebarResizeState | null>(null);
  const shouldAutoScrollRef = useRef(true);
  const forceScrollOnNextPaintRef = useRef(false);
  const professionalResearchFocusMessageIdRef = useRef<number | null>(null);

  useEffect(() => {
    currentJobRef.current = currentJob;
  }, [currentJob]);

  useEffect(() => {
    function handleWindowResize() {
      const shellWidth = appShellRef.current?.clientWidth ?? 0;
      const stageWidth = chatStageRef.current?.clientWidth ?? 0;
      if (window.innerWidth <= DESKTOP_LAYOUT_BREAKPOINT_PX) {
        return;
      }

      if (shellWidth > 0) {
        setSidebarWidth((previousWidth) => clampSidebarWidth(previousWidth, shellWidth));
      }
      if (stageWidth > 0) {
        setDrawerWidth((previousWidth) => clampDrawerWidth(previousWidth, stageWidth));
      }
    }

    window.addEventListener("resize", handleWindowResize);
    return () => {
      window.removeEventListener("resize", handleWindowResize);
      stopResizingPanels(false);
    };
  }, []);

  function scrollMessageListToBottom(force: boolean = false) {
    const container = messageListRef.current;
    if (!container) {
      return;
    }

    if (!force && !shouldAutoScrollRef.current) {
      return;
    }

    if (typeof container.scrollTo === "function") {
      container.scrollTo({
        top: container.scrollHeight,
        behavior: "auto",
      });
    } else {
      container.scrollTop = container.scrollHeight;
    }
    shouldAutoScrollRef.current = true;
  }

  function scrollMessageListToProfessionalResearch(messageId: number): boolean {
    const container = messageListRef.current;
    if (!container) {
      return false;
    }

    const terminal = container.querySelector(
      `[data-message-id="${messageId}"] [data-testid="research-report-layout"], ` +
        `[data-message-id="${messageId}"] [data-testid="professional-research-terminal"]`,
    );
    if (!(terminal instanceof HTMLElement)) {
      return false;
    }

    const containerRect = container.getBoundingClientRect();
    const terminalRect = terminal.getBoundingClientRect();
    const nextTop = Math.max(0, container.scrollTop + terminalRect.top - containerRect.top);

    if (typeof container.scrollTo === "function") {
      container.scrollTo({
        top: nextTop,
        behavior: "auto",
      });
    } else {
      container.scrollTop = nextTop;
    }
    shouldAutoScrollRef.current = false;
    return true;
  }

  function handleMessageListScroll() {
    const container = messageListRef.current;
    if (!container) {
      return;
    }

    shouldAutoScrollRef.current = isNearBottom(container);
  }

  function closeEventStream() {
    eventSourceRef.current?.close();
    eventSourceRef.current = null;
    eventSourceJobIdRef.current = "";
  }

  function getMaxDrawerWidth(stageWidth: number) {
    const maxFromStage = stageWidth - MIN_CHAT_PANEL_WIDTH_PX - RESIZE_HANDLE_WIDTH_PX;
    const maxFromViewport = Math.floor(window.innerWidth * 0.45);
    return Math.min(MAX_DRAWER_WIDTH_PX, maxFromViewport, maxFromStage);
  }

  function getMaxSidebarWidth(shellWidth: number) {
    const maxFromShell = shellWidth - MIN_CHAT_STAGE_WIDTH_PX - SIDEBAR_RESIZE_HANDLE_WIDTH_PX;
    const maxFromViewport = Math.floor(window.innerWidth * 0.45);
    return Math.min(MAX_SIDEBAR_WIDTH_PX, maxFromViewport, maxFromShell);
  }

  function clampDrawerWidth(nextWidth: number, stageWidth: number) {
    const nextMaxWidth = Math.max(MIN_DRAWER_WIDTH_PX, getMaxDrawerWidth(stageWidth));
    return Math.min(Math.max(nextWidth, MIN_DRAWER_WIDTH_PX), nextMaxWidth);
  }

  function clampSidebarWidth(nextWidth: number, shellWidth: number) {
    const nextMaxWidth = Math.max(MIN_SIDEBAR_WIDTH_PX, getMaxSidebarWidth(shellWidth));
    return Math.min(Math.max(nextWidth, MIN_SIDEBAR_WIDTH_PX), nextMaxWidth);
  }

  function stopResizingPanels(shouldUpdateState: boolean = true) {
    drawerResizeStateRef.current = null;
    sidebarResizeStateRef.current = null;
    window.removeEventListener("mousemove", handleDrawerResizeMouseMove);
    window.removeEventListener("mousemove", handleSidebarResizeMouseMove);
    window.removeEventListener("mouseup", handleResizeMouseUp);
    document.body.classList.remove("is-resizing-panels");
    if (shouldUpdateState) {
      setIsResizing(false);
    }
  }

  function handleResizeMouseUp() {
    stopResizingPanels();
  }

  function handleDrawerResizeMouseMove(event: MouseEvent) {
    const resizeState = drawerResizeStateRef.current;
    if (!resizeState) {
      return;
    }

    const delta = resizeState.startX - event.clientX;
    const nextWidth = clampDrawerWidth(resizeState.startWidth + delta, resizeState.stageWidth);
    setDrawerWidth(nextWidth);
  }

  function handleSidebarResizeMouseMove(event: MouseEvent) {
    const resizeState = sidebarResizeStateRef.current;
    if (!resizeState) {
      return;
    }

    const delta = event.clientX - resizeState.startX;
    const nextSidebarWidth = clampSidebarWidth(resizeState.startWidth + delta, resizeState.shellWidth);
    const nextChatStageWidth = Math.max(
      0,
      resizeState.shellWidth - nextSidebarWidth - SIDEBAR_RESIZE_HANDLE_WIDTH_PX,
    );

    setSidebarWidth(nextSidebarWidth);
    if (nextChatStageWidth > 0) {
      setDrawerWidth((previousWidth) => clampDrawerWidth(previousWidth, nextChatStageWidth));
    }
  }

  function handleDrawerResizeMouseDown(event: ReactMouseEvent<HTMLDivElement>) {
    if (!evidenceTraceOpen) {
      return;
    }

    if (window.innerWidth <= DESKTOP_LAYOUT_BREAKPOINT_PX) {
      return;
    }

    const stageWidth = chatStageRef.current?.clientWidth ?? 0;
    if (stageWidth <= MIN_CHAT_PANEL_WIDTH_PX + MIN_DRAWER_WIDTH_PX + RESIZE_HANDLE_WIDTH_PX) {
      return;
    }

    drawerResizeStateRef.current = {
      startX: event.clientX,
      startWidth: drawerWidth,
      stageWidth,
    };
    window.removeEventListener("mousemove", handleDrawerResizeMouseMove);
    window.removeEventListener("mouseup", handleResizeMouseUp);
    window.addEventListener("mousemove", handleDrawerResizeMouseMove);
    window.addEventListener("mouseup", handleResizeMouseUp);
    document.body.classList.add("is-resizing-panels");
    setIsResizing(true);
    event.preventDefault();
  }

  function handleSidebarResizeMouseDown(event: ReactMouseEvent<HTMLDivElement>) {
    if (window.innerWidth <= DESKTOP_LAYOUT_BREAKPOINT_PX) {
      return;
    }

    const shellWidth = appShellRef.current?.clientWidth ?? 0;
    if (shellWidth <= MIN_SIDEBAR_WIDTH_PX + SIDEBAR_RESIZE_HANDLE_WIDTH_PX + MIN_CHAT_STAGE_WIDTH_PX) {
      return;
    }

    sidebarResizeStateRef.current = {
      startX: event.clientX,
      startWidth: sidebarWidth,
      shellWidth,
    };
    window.removeEventListener("mousemove", handleSidebarResizeMouseMove);
    window.removeEventListener("mouseup", handleResizeMouseUp);
    window.addEventListener("mousemove", handleSidebarResizeMouseMove);
    window.addEventListener("mouseup", handleResizeMouseUp);
    document.body.classList.add("is-resizing-panels");
    setIsResizing(true);
    event.preventDefault();
  }

  function applyRunningJob(nextJob: JobStatusResponse) {
    startTransition(() => {
      setCurrentJob(nextJob);
      setStreamingDraft(buildStreamingDraft(nextJob));
    });
  }

  function finishJob(nextJob: JobStatusResponse, assistantMessage?: ChatMessage | null) {
    closeEventStream();
    startTransition(() => {
      const finalMessage = assistantMessage ?? nextJob.assistant_message;
      if (finalMessage) {
        if (messageHasProfessionalResearchTerminal(finalMessage)) {
          professionalResearchFocusMessageIdRef.current = finalMessage.message_id;
        }
        setMessages((previousMessages) => upsertMessage(previousMessages, finalMessage));
      }
      setCurrentJob(null);
      setStreamingDraft(null);
      setPollingFallbackJobId("");
    });
  }

  function openJobEventStream(nextSessionId: string, job: JobStatusResponse) {
    if (typeof window === "undefined" || typeof window.EventSource === "undefined") {
      setPollingFallbackJobId(job.job_id);
      return;
    }

    closeEventStream();
    setPollingFallbackJobId("");

    const source = new window.EventSource(
      buildApiUrl(`/api/sessions/${nextSessionId}/jobs/${job.job_id}/events`),
    );
    eventSourceRef.current = source;
    eventSourceJobIdRef.current = job.job_id;

    source.addEventListener("job_status", (event) => {
      const payload = JSON.parse((event as MessageEvent).data) as JobStatusEventPayload;
      if (payload.job_id !== eventSourceJobIdRef.current) {
        return;
      }

      if (payload.status === "succeeded" || payload.status === "failed") {
        finishJob(payload);
        return;
      }

      applyRunningJob(payload);
    });

    source.addEventListener("answer_start", (event) => {
      const payload = JSON.parse((event as MessageEvent).data) as AnswerStartEventPayload;
      if (payload.job_id !== eventSourceJobIdRef.current) {
        return;
      }

      startTransition(() => {
        setStreamingDraft((previousDraft) => ({
          messageId: payload.assistant_message_id,
          content: previousDraft?.content ?? "",
          previewBlocks: previousDraft?.previewBlocks ?? [],
          streamPhase: "answering",
          started: true,
          currentPhase: "正在生成答案",
          elapsedSeconds: currentJobRef.current?.elapsed_seconds ?? previousDraft?.elapsedSeconds ?? 0,
          traceSummary:
            currentJobRef.current?.trace_summary ?? previousDraft?.traceSummary ?? INITIAL_JOB_STATE.trace_summary,
          errorText: null,
        }));
        setCurrentJob((previousJob) =>
          previousJob
            ? {
                ...previousJob,
                stream_phase: "answering",
                current_phase: "正在生成答案",
              }
            : previousJob,
        );
      });
    });

    source.addEventListener("answer_delta", (event) => {
      const payload = JSON.parse((event as MessageEvent).data) as AnswerDeltaEventPayload;
      if (payload.job_id !== eventSourceJobIdRef.current) {
        return;
      }

      startTransition(() => {
        setCurrentJob((previousJob) =>
          previousJob
            ? {
                ...previousJob,
                partial_answer_text: payload.full_text,
                stream_phase: "answering",
                current_phase: "正在生成答案",
              }
            : previousJob,
        );
        setStreamingDraft((previousDraft) => ({
          messageId: payload.assistant_message_id,
          content: payload.full_text,
          previewBlocks: previousDraft?.previewBlocks ?? [],
          streamPhase: "answering",
          started: true,
          currentPhase: "正在生成答案",
          elapsedSeconds: currentJobRef.current?.elapsed_seconds ?? previousDraft?.elapsedSeconds ?? 0,
          traceSummary:
            currentJobRef.current?.trace_summary ?? previousDraft?.traceSummary ?? INITIAL_JOB_STATE.trace_summary,
          errorText: null,
        }));
      });
    });

    source.addEventListener("answer_complete", (event) => {
      const payload = JSON.parse((event as MessageEvent).data) as AnswerCompleteEventPayload;
      if (payload.job_id !== eventSourceJobIdRef.current) {
        return;
      }

      finishJob(
        {
          ...(currentJobRef.current ?? INITIAL_JOB_STATE),
          job_id: payload.job_id,
          session_id: payload.session_id,
          status: "succeeded",
          assistant_message: payload.assistant_message,
          stream_phase: "succeeded",
          streaming: false,
        },
        payload.assistant_message,
      );
    });

    source.addEventListener("job_error", (event) => {
      const payload = JSON.parse((event as MessageEvent).data) as JobErrorEventPayload;
      if (payload.job_id !== eventSourceJobIdRef.current) {
        return;
      }

      closeEventStream();
      startTransition(() => {
        if (payload.assistant_message) {
          setMessages((previousMessages) => upsertMessage(previousMessages, payload.assistant_message!));
        }
        setPageError(payload.error_text);
        setCurrentJob(null);
        setStreamingDraft(null);
        setPollingFallbackJobId("");
      });
    });

    source.onerror = () => {
      if (eventSourceJobIdRef.current !== job.job_id) {
        return;
      }

      closeEventStream();
      setPollingFallbackJobId(job.job_id);
    };
  }

  useEffect(() => {
    const professionalResearchFocusMessageId = professionalResearchFocusMessageIdRef.current;
    if (
      professionalResearchFocusMessageId !== null &&
      scrollMessageListToProfessionalResearch(professionalResearchFocusMessageId)
    ) {
      professionalResearchFocusMessageIdRef.current = null;
      forceScrollOnNextPaintRef.current = false;
      return;
    }

    const forceScroll = forceScrollOnNextPaintRef.current;
    if (!forceScroll && !shouldAutoScrollRef.current) {
      return;
    }

    scrollMessageListToBottom(forceScroll);
    forceScrollOnNextPaintRef.current = false;
  }, [messages, streamingDraft?.content, streamingDraft?.previewBlocks.length]);

  useEffect(() => {
    let cancelled = false;

    async function bootstrap() {
      setLoading(true);
      setPageError("");
      try {
        const nextMeta = await fetchMeta();
        const storedSessionId = window.localStorage.getItem(SESSION_STORAGE_KEY);
        let nextSession: SessionResponse | null = null;

        if (storedSessionId) {
          try {
            nextSession = await fetchSession(storedSessionId);
          } catch (error) {
            void error;
            window.localStorage.removeItem(SESSION_STORAGE_KEY);
          }
        }

        if (!nextSession) {
          nextSession = await createSession();
          window.localStorage.setItem(SESSION_STORAGE_KEY, nextSession.session_id);
        }

        let resumedJob: JobStatusResponse | null = null;
        if (nextSession.active_job_id) {
          try {
            resumedJob = await fetchJobStatus(nextSession.session_id, nextSession.active_job_id);
          } catch (error) {
            void error;
          }
        }

        if (cancelled) {
          return;
        }

        const activeJob = resumedJob && ["queued", "running"].includes(resumedJob.status) ? resumedJob : null;
        if (!activeJob) {
          professionalResearchFocusMessageIdRef.current = getLatestProfessionalResearchMessageId(nextSession.messages);
        }
        startTransition(() => {
          setMeta(nextMeta);
          setSelectedCompany(nextMeta.supported_companies[0] ?? "");
          setSessionId(nextSession!.session_id);
          setMessages(nextSession!.messages);
          setCurrentJob(activeJob);
          setStreamingDraft(buildStreamingDraft(activeJob));
        });

        if (activeJob) {
          openJobEventStream(nextSession.session_id, activeJob);
        }
      } catch (error) {
        if (!cancelled) {
          setPageError(getErrorMessage(error));
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    void bootstrap();

    return () => {
      cancelled = true;
      closeEventStream();
    };
  }, []);

  useEffect(() => {
    if (!sessionId || !currentJob || !["queued", "running"].includes(currentJob.status)) {
      return;
    }

    if (pollingFallbackJobId !== currentJob.job_id) {
      return;
    }

    let cancelled = false;
    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const nextStatus = await fetchJobStatus(sessionId, currentJob.job_id);
          if (cancelled) {
            return;
          }

          if (nextStatus.status === "succeeded" || nextStatus.status === "failed") {
            finishJob(nextStatus);
            return;
          }

          applyRunningJob(nextStatus);
        } catch (error) {
          if (!cancelled) {
            setPageError(getErrorMessage(error));
            setCurrentJob(null);
            setStreamingDraft(null);
          }
        }
      })();
    }, 700);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [currentJob, pollingFallbackJobId, sessionId]);

  useEffect(() => {
    if (!selectedCompany) {
      setTimeline(null);
      setTimelineLoading(false);
      setTimelineError("");
      setExpandedTimelineItemId("");
      return;
    }

    let cancelled = false;
    setTimelineLoading(true);
    setTimelineError("");
    setTimeline(null);
    setExpandedTimelineItemId("");

    void (async () => {
      try {
        const nextTimeline = await fetchCompanyTimeline(selectedCompany);
        if (!cancelled) {
          setTimeline(nextTimeline);
        }
      } catch (error) {
        if (!cancelled) {
          setTimeline(null);
          setTimelineError(getErrorMessage(error));
        }
      } finally {
        if (!cancelled) {
          setTimelineLoading(false);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [selectedCompany]);

  async function submitContent(content: string, options?: { clearDraft?: boolean; restoreDraftOnError?: string }) {
    const cleanedContent = content.trim();
    if (!cleanedContent || !sessionId || currentJob) {
      return;
    }

    setPageError("");
    if (options?.clearDraft) {
      setDraft("");
    }

    try {
      const response = await submitMessage(sessionId, cleanedContent);
      const pendingJob: JobStatusResponse = {
        ...INITIAL_JOB_STATE,
        job_id: response.job_id,
        session_id: response.session_id,
        assistant_message_id: response.assistant_message_id,
      };
      forceScrollOnNextPaintRef.current = true;

      startTransition(() => {
        setMessages((previousMessages) => upsertMessage(previousMessages, response.user_message));
        setCurrentJob(pendingJob);
        setStreamingDraft(buildStreamingDraft(pendingJob));
        setSelectedReference(null);
      });

      openJobEventStream(sessionId, pendingJob);
    } catch (error) {
      if (options?.clearDraft) {
        setDraft(options.restoreDraftOnError ?? cleanedContent);
      }
      setPageError(getErrorMessage(error));
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleanedDraft = draft.trim();
    if (!cleanedDraft) {
      return;
    }

    await submitContent(cleanedDraft, {
      clearDraft: true,
      restoreDraftOnError: cleanedDraft,
    });
  }

  async function handleRunMarketState() {
    if (!selectedCompany) {
      return;
    }

    await submitContent(buildMarketStatePrompt(selectedCompany));
  }

  async function handleRunProfessionalResearch() {
    if (!selectedCompany || currentJob) {
      return;
    }

    await submitContent(buildProfessionalResearchPrompt(selectedCompany));
  }

  function handleSelectReference(messageId: number, block: AnswerBlock) {
    setSelectedReference({ messageId, block });
    setEvidenceTraceOpen(true);
  }

  function handleTimelineCompanyChange(companyName: string) {
    setSelectedCompany(companyName);
  }

  function handleTimelineItemToggle(announcementId: string) {
    setExpandedTimelineItemId((previousId) => (previousId === announcementId ? "" : announcementId));
  }

  function buildTimelineFollowupPrompt(item: TimelineItem) {
    const companyName = selectedCompany || timeline?.company_name || "该公司";
    return `请结合《${item.announcement_title}》解读${companyName}最近这则公告的核心内容，并引用原文说明。`;
  }

  function handleTimelineFollowup(item: TimelineItem) {
    const nextPrompt = buildTimelineFollowupPrompt(item);
    setDraft((previousDraft) => {
      if (!previousDraft.trim()) {
        return nextPrompt;
      }
      return `${previousDraft.trimEnd()}\n\n${nextPrompt}`;
    });
    composerRef.current?.focus();
  }

  const isBusy = Boolean(currentJob);
  const marketStatePrompt = selectedCompany ? buildMarketStatePrompt(selectedCompany) : "";
  const showDemoShowcase = !loading && messages.length === 0 && !streamingDraft;
  const professionalResearchDisabled = !selectedCompany || isBusy || loading;
  const appShellStyle = {
    "--sidebar-width": `${sidebarWidth}px`,
    "--sidebar-resize-handle-width": `${SIDEBAR_RESIZE_HANDLE_WIDTH_PX}px`,
  } as CSSProperties;
  const chatStageStyle = {
    "--drawer-width": `${drawerWidth}px`,
    "--resize-handle-width": `${RESIZE_HANDLE_WIDTH_PX}px`,
  } as CSSProperties;

  return (
    <div ref={appShellRef} className="app-shell" data-testid="app-shell" style={appShellStyle}>
      <aside className="info-sidebar">
        <div className="brand-card">
          <p className="eyebrow">Finance Agent Workbench</p>
          <h1>{meta?.page_title ?? "金融公告任务型 Agent"}</h1>
          <p>{meta?.demo_notice ?? "正在加载产品信息..."}</p>
        </div>

        <CompanyTimeline
          companies={meta?.supported_companies ?? []}
          selectedCompany={selectedCompany}
          marketStateDisabled={!selectedCompany || isBusy || loading}
          professionalResearchDisabled={professionalResearchDisabled}
          timeline={timeline}
          timelineLoading={timelineLoading}
          timelineError={timelineError}
          expandedTimelineItemId={expandedTimelineItemId}
          onCompanyChange={handleTimelineCompanyChange}
          onRunMarketState={handleRunMarketState}
          onRunProfessionalResearch={handleRunProfessionalResearch}
          onToggleItem={handleTimelineItemToggle}
          onFollowup={handleTimelineFollowup}
        />
      </aside>

      <div
        className="sidebar-resize-handle"
        data-testid="sidebar-resize-handle"
        onMouseDown={handleSidebarResizeMouseDown}
      />

      <main
        ref={chatStageRef}
        className={`chat-stage ${evidenceTraceOpen ? "evidence-trace-expanded" : "evidence-trace-collapsed"} ${isResizing ? "is-resizing" : ""}`}
        data-testid="chat-stage"
        style={chatStageStyle}
      >
        <section className="chat-panel">
          <header className="chat-panel-header">
            <div>
              <p className="eyebrow">实时公告与财务研究终端</p>
              <h2>任务型金融 Agent 控制台</h2>
            </div>
            <div className="chat-panel-actions">
              <button
                type="button"
                className="evidence-trace-toggle"
                aria-expanded={evidenceTraceOpen}
                onClick={() => setEvidenceTraceOpen((previousOpen) => !previousOpen)}
              >
                <Activity size={16} aria-hidden="true" />
                证据与轨迹
              </button>
              {sessionId ? <span className="session-chip">会话 {sessionId.slice(0, 8)}</span> : null}
            </div>
          </header>

          {pageError ? <div className="status-banner error">{pageError}</div> : null}
          {loading ? <div className="status-banner">正在初始化会话...</div> : null}

          <div
            ref={messageListRef}
            className="message-list"
            data-testid="message-list"
            onScroll={handleMessageListScroll}
          >
            {showDemoShowcase ? (
              <DemoShowcase
                companyName={selectedCompany}
                prompt={marketStatePrompt}
                disabled={!selectedCompany || isBusy || loading}
                onRun={handleRunMarketState}
              />
            ) : null}

            {messages.map((message) =>
              message.role === "assistant" ? (
                <AssistantMessage
                  key={message.message_id}
                  message={message}
                  selectedReference={selectedReference}
                  onSelectReference={(block) => handleSelectReference(message.message_id, block)}
                />
              ) : (
                <article key={message.message_id} className="message-bubble user-bubble">
                  <div className="message-header">
                    <span className="message-role">你</span>
                  </div>
                  <p>{message.content}</p>
                </article>
              ),
            )}

            {streamingDraft ? <StreamingAssistantMessage draft={streamingDraft} /> : null}
          </div>

          <form className="composer" onSubmit={handleSubmit}>
            <textarea
              ref={composerRef}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder={meta?.chat_input_placeholder ?? "请输入公告、年报、财务指标或市场状况综合研判问题..."}
              rows={4}
              disabled={isBusy || loading}
            />
            <div className="composer-footer">
              <span className="composer-hint">当前会话内问题会复用同一份记忆。</span>
              <button type="submit" disabled={isBusy || loading || !draft.trim()}>
                <SendHorizonal size={16} aria-hidden="true" />
                {isBusy ? "处理中..." : "发送"}
              </button>
            </div>
          </form>
        </section>

        <div
          className="resize-handle"
          data-testid="resize-handle"
          hidden={!evidenceTraceOpen}
          onMouseDown={handleDrawerResizeMouseDown}
        />

        <EvidenceTracePanel
          isOpen={evidenceTraceOpen}
          selectedReference={selectedReference}
          onClose={() => {
            setSelectedReference(null);
            setEvidenceTraceOpen(false);
          }}
        />
      </main>
    </div>
  );
}
