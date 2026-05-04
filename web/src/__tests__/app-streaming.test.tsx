import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";

class FakeEventSource {
  static instances: FakeEventSource[] = [];

  url: string;
  readyState = 0;
  onerror: ((event: Event) => void) | null = null;
  private listeners = new Map<string, Array<(event: MessageEvent) => void>>();

  constructor(url: string) {
    this.url = url;
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: (event: MessageEvent) => void) {
    const existing = this.listeners.get(type) ?? [];
    existing.push(listener);
    this.listeners.set(type, existing);
  }

  removeEventListener(type: string, listener: (event: MessageEvent) => void) {
    const existing = this.listeners.get(type) ?? [];
    this.listeners.set(
      type,
      existing.filter((candidate) => candidate !== listener),
    );
  }

  close() {
    this.readyState = 2;
  }

  emit(type: string, payload: unknown) {
    const event = new MessageEvent(type, {
      data: JSON.stringify(payload),
    });
    for (const listener of this.listeners.get(type) ?? []) {
      listener(event);
    }
  }
}

const metaResponse = {
  page_title: "Finance Agent",
  demo_notice: "Testing notice",
  supported_companies: ["BYD"],
  supported_types: ["Announcement QA"],
  known_limits: ["Testing only"],
  demo_questions: ["Demo question"],
};

const timelineResponse = {
  company_name: "BYD",
  data_available: true,
  empty_reason: null,
  items: [],
};

const createSessionResponse = {
  session_id: "session-1",
  messages: [],
  active_job_id: null,
};

const submitResponse = {
  session_id: "session-1",
  job_id: "job-1",
  user_message_id: 1,
  assistant_message_id: 2,
  user_message: {
    message_id: 1,
    role: "user",
    content: "Summarize this",
  },
};

const bydMarketStatePrompt = "帮我看下BYD当前市场状况，从基本面、公告和技术面综合研判。";

const appMarkdownReport = `# 高杠杆拐点确认：比亚迪2026Q1盈利质量与现金回收双杀

## 核心结论

比亚迪当前处于**风险确认与定价完成之间的过渡阶段**。营收、利润与现金流同步承压。

## 预期锚的崩塌：从利润韧性到盈利弹性塌陷

利润韧性叙事被一季报打破，半年报成为关键验证窗口。

## 高杠杆的致命转换：从引擎到放大器

经营现金流/净利润降至0.70倍，杠杆从ROE放大器转为风险放大器。

## 估值定价的悬空状态：为未验证的修复支付预付款

PE与PB溢价仍在定价利润修复，但隐含利润与年化利润存在缺口。

## 交易结构的临界状态：方向选择待触发

量能脉冲失败，价格仍在103元多空分水岭附近。

## 风险验证与投资策略

| 验证维度 | 确认条件 | 证伪条件 |
| --- | --- | --- |
| 盈利修复 | 半年报降幅收窄 | 降幅维持高位 |
| 现金流恢复 | CFO/NP回升至1倍以上 | CFO/NP低于0.8倍 |`;

const appMarkdownOverview = `# 高杠杆拐点确认：比亚迪2026Q1盈利质量与现金回收双杀

## 核心结论

概述版：盈利、销量、现金流三线承压。

## 预期锚的崩塌：从利润韧性到盈利弹性塌陷

概述版：一季报打破利润韧性叙事。

## 高杠杆的致命转换：从引擎到放大器

概述版：高杠杆正在放大利润质量风险。

## 估值定价的悬空状态：为未验证的修复支付预付款

概述版：估值仍在预付修复预期。

## 交易结构的临界状态：方向选择待触发

概述版：交易结构尚未确认反转。

## 风险验证与投资策略

概述版：后续验证聚焦盈利修复与现金流恢复。`;

function installScrollMetrics(
  element: HTMLElement,
  options?: { scrollTop?: number; scrollHeight?: number; clientHeight?: number },
) {
  const scrollState = {
    top: options?.scrollTop ?? 0,
    height: options?.scrollHeight ?? 960,
    client: options?.clientHeight ?? 360,
  };

  Object.defineProperty(element, "scrollTop", {
    configurable: true,
    get: () => scrollState.top,
    set: (value: number) => {
      scrollState.top = value;
    },
  });
  Object.defineProperty(element, "scrollHeight", {
    configurable: true,
    get: () => scrollState.height,
  });
  Object.defineProperty(element, "clientHeight", {
    configurable: true,
    get: () => scrollState.client,
  });

  const scrollTo = vi.fn((options?: ScrollToOptions | number, y?: number) => {
    if (typeof options === "object" && options) {
      scrollState.top = Number(options.top ?? scrollState.top);
      return;
    }
    if (typeof options === "number" && typeof y === "number") {
      scrollState.top = y;
    }
  });

  Object.defineProperty(element, "scrollTo", {
    configurable: true,
    value: scrollTo,
  });

  return {
    scrollTo,
    setScrollTop(nextTop: number) {
      scrollState.top = nextTop;
    },
  };
}

describe("App streaming", () => {
  beforeEach(() => {
    FakeEventSource.instances = [];
    window.localStorage.clear();
    Object.defineProperty(window, "innerWidth", {
      configurable: true,
      writable: true,
      value: 1440,
    });

    vi.stubGlobal("EventSource", FakeEventSource);
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
        const path = new URL(rawUrl, "http://localhost").pathname;

        if (path === "/api/meta") {
          return {
            ok: true,
            json: async () => metaResponse,
          } as Response;
        }

        if (path === "/api/company-timeline") {
          return {
            ok: true,
            json: async () => timelineResponse,
          } as Response;
        }

        if (path === "/api/sessions" && init?.method === "POST") {
          return {
            ok: true,
            json: async () => createSessionResponse,
          } as Response;
        }

        if (path === "/api/sessions/session-1/messages" && init?.method === "POST") {
          const body = init.body ? JSON.parse(String(init.body)) : {};
          return {
            ok: true,
            json: async () => ({
              ...submitResponse,
              user_message: {
                ...submitResponse.user_message,
                content: body.content ?? submitResponse.user_message.content,
              },
            }),
          } as Response;
        }

        throw new Error(`Unexpected fetch: ${path}`);
      }),
    );
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("renders a demo-first showcase without creating a fake assistant message", async () => {
    render(<App />);

    await screen.findByText("Finance Agent");

    expect(screen.getByText("Finance Agent Workbench")).toBeInTheDocument();
    expect(screen.getByText("实时公告与财务研究终端")).toBeInTheDocument();
    expect(screen.queryByText("React MVP")).not.toBeInTheDocument();
    expect(screen.queryByText("最小 API + React")).not.toBeInTheDocument();

    const showcase = screen.getByTestId("demo-showcase");
    expect(showcase).toHaveTextContent("推荐演示");
    expect(showcase).toHaveTextContent(bydMarketStatePrompt);
    expect(showcase).toHaveTextContent("基本面");
    expect(showcase).toHaveTextContent("公告事件");
    expect(showcase).toHaveTextContent("技术面");
    expect(showcase).toHaveTextContent("待实时分析");
    expect(showcase).toHaveTextContent("运行后生成");
    const runButton = screen.getByRole("button", { name: "运行推荐演示" });
    expect(runButton).toBeEnabled();
    expect(runButton.querySelector("svg")).toHaveAttribute("aria-hidden", "true");

    const messageList = screen.getByTestId("message-list");
    expect(messageList.querySelector(".assistant-bubble")).toBeNull();
    expect(messageList.querySelector(".assistant-answer")).toBeNull();
    expect(screen.queryByTestId("streaming-assistant")).not.toBeInTheDocument();
    expect(screen.queryByTestId("market-state-summary-card")).not.toBeInTheDocument();
    expect(screen.queryByTestId("technical-chart-card")).not.toBeInTheDocument();
  });

  it("runs the showcase through the real submit and streaming path", async () => {
    render(<App />);

    await screen.findByText("Finance Agent");

    fireEvent.click(screen.getByRole("button", { name: "运行推荐演示" }));

    await waitFor(() => expect(FakeEventSource.instances).toHaveLength(1));
    const submitCall = vi.mocked(fetch).mock.calls.find(([input, init]) => {
      const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      return new URL(rawUrl, "http://localhost").pathname === "/api/sessions/session-1/messages" && init?.method === "POST";
    });
    expect(submitCall).toBeDefined();
    expect(JSON.parse(String(submitCall![1]?.body))).toEqual({
      content: bydMarketStatePrompt,
    });
    expect(document.querySelectorAll(".user-bubble")).toHaveLength(1);
    expect(screen.getByTestId("streaming-assistant")).toBeInTheDocument();
  });

  it("runs the professional research shortcut through the real submit and streaming path", async () => {
    render(<App />);

    await screen.findByText("Finance Agent");

    fireEvent.click(screen.getByRole("button", { name: "对BYD做专业研报分析" }));

    await waitFor(() => expect(FakeEventSource.instances).toHaveLength(1));
    const submitCall = vi.mocked(fetch).mock.calls.find(([input, init]) => {
      const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      return new URL(rawUrl, "http://localhost").pathname === "/api/sessions/session-1/messages" && init?.method === "POST";
    });
    expect(submitCall).toBeDefined();
    expect(JSON.parse(String(submitCall![1]?.body))).toEqual({
      content: "请给我做一份BYD专业研报分析，重点做同业比较、预期差和核心驱动拆解。",
    });
    expect(document.querySelectorAll(".user-bubble")).toHaveLength(1);
    expect(screen.getByTestId("streaming-assistant")).toBeInTheDocument();
    expect(screen.queryByTestId("research-report-layout")).not.toBeInTheDocument();
    expect(screen.queryByText("盈利收缩、销量失速和分红收缩构成同向压力；历史估值低位尚不足以证明反转已经成立。")).not.toBeInTheDocument();
  });

  it("keeps the evidence and trace panel collapsed until the user expands it", async () => {
    render(<App />);

    await screen.findByText("Finance Agent");

    expect(screen.getByTestId("chat-stage")).toHaveClass("evidence-trace-collapsed");
    expect(screen.getByTestId("resize-handle")).toHaveAttribute("hidden");
    const toggle = screen.getByRole("button", { name: "证据与轨迹" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    expect(screen.queryByTestId("reference-drawer")).not.toBeInTheDocument();

    fireEvent.click(toggle);

    expect(screen.getByTestId("chat-stage")).toHaveClass("evidence-trace-expanded");
    expect(screen.getByTestId("resize-handle")).not.toHaveAttribute("hidden");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("reference-drawer")).toBeInTheDocument();
    expect(screen.getByTestId("reference-drawer-empty")).toBeInTheDocument();
  });

  it("opens populated evidence details from a citation on a completed assistant message", async () => {
    render(<App />);

    await screen.findByText("Finance Agent");
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Summarize cited evidence" },
    });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));

    await waitFor(() => expect(FakeEventSource.instances).toHaveLength(1));
    const source = FakeEventSource.instances[0];

    source.emit("answer_complete", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message: {
        message_id: 2,
        role: "assistant",
        content: "BYD citation-backed summary.",
        answer_blocks: [
          {
            block_index: 0,
            text: "BYD citation-backed summary.",
            markdown: "BYD citation-backed summary.",
            block_type: "paragraph",
            group_index: 0,
            markers: ["[资料1]"],
            button_label: "1",
            reference_count: 1,
            tool_names: ["search_announcements"],
            key_facts: ["Quarterly delivery growth hit a new high."],
            is_heading: false,
            reference_items: [
              {
                marker: "[资料1]",
                markers: ["[资料1]"],
                dom_id: "reference-card-1",
                company_name: "BYD",
                document_title: "BYD 2025 Q1 Earnings Preview",
                announcement_date: "2025-04-08",
                page_text: "Page 1",
                preview_text: "Quarterly delivery growth hit a new high.",
                unit_id: "notice-1_p1_paragraph_1",
                snippet_source: "tool_payload",
                snippet_is_fallback: false,
              },
            ],
          },
        ],
        trace_summary: {
          summary_text: "Executed 1 tool and produced the final answer.",
          rows: ["Step 1 - completed - search_announcements"],
          tool_count: 1,
        },
        reference_items: [],
        error_text: null,
      },
    });

    await waitFor(() => expect(screen.queryByTestId("streaming-assistant")).not.toBeInTheDocument());
    const toggle = screen.getByRole("button", { name: "证据与轨迹" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByTestId("chat-stage")).toHaveClass("evidence-trace-collapsed");
    expect(screen.queryByTestId("reference-drawer")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "查看 1 条资料" }));

    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("chat-stage")).toHaveClass("evidence-trace-expanded");
    expect(screen.getByTestId("reference-drawer-body")).toBeInTheDocument();
    expect(screen.getByText("BYD 2025 Q1 Earnings Preview")).toBeInTheDocument();
    expect(screen.getAllByText("Quarterly delivery growth hit a new high.")).toHaveLength(2);
  });

  it("renders a streaming draft and shows the chart only after answer completion", async () => {
    render(<App />);

    await screen.findByText("Finance Agent");
    const messageList = screen.getByTestId("message-list");
    const scrollController = installScrollMetrics(messageList, {
      scrollTop: 580,
      scrollHeight: 960,
      clientHeight: 320,
    });

    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Summarize this" },
    });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));

    await waitFor(() => expect(scrollController.scrollTo).toHaveBeenCalled());
    scrollController.scrollTo.mockClear();

    await waitFor(() => expect(FakeEventSource.instances).toHaveLength(1));
    const source = FakeEventSource.instances[0];

    source.emit("job_status", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
      status: "running",
      error_text: null,
      elapsed_seconds: 0.2,
      current_phase: "Analyzing",
      trace_summary_rows: ["Step 0 - running - analyzing"],
      trace_summary: {
        summary_text: "Preparing the response.",
        rows: ["Step 0 - running - analyzing"],
        tool_count: 0,
      },
      assistant_message: null,
      stream_phase: "thinking",
      partial_answer_text: "",
      preview_blocks: [],
      streaming: true,
    });

    expect(await screen.findByTestId("streaming-assistant")).toHaveTextContent(/preparing|准备回答|准备执行/iu);

    source.emit("job_status", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
      status: "running",
      error_text: null,
      elapsed_seconds: 0.3,
      current_phase: "Fetching data",
      trace_summary_rows: ["Step 1 - completed - retrieval"],
      trace_summary: {
        summary_text: "Finished retrieval.",
        rows: ["Step 1 - completed - retrieval"],
        tool_count: 1,
      },
      assistant_message: null,
      stream_phase: "tool_call",
      partial_answer_text: "",
      preview_blocks: [],
      streaming: true,
    });

    source.emit("answer_start", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
    });
    source.emit("answer_delta", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
      delta: "First paragraph",
      full_text: "First paragraph",
    });
    source.emit("job_status", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
      status: "running",
      error_text: null,
      elapsed_seconds: 0.4,
      current_phase: "Writing answer",
      trace_summary_rows: ["Step 2 - running - answer synthesis"],
      trace_summary: {
        summary_text: "Writing the answer.",
        rows: ["Step 2 - running - answer synthesis"],
        tool_count: 0,
      },
      assistant_message: null,
      stream_phase: "answering",
      partial_answer_text: "First paragraph",
      preview_blocks: [
        {
          block_index: 0,
          text: "First paragraph",
          markdown: "First paragraph",
          block_type: "paragraph",
          is_heading: false,
        },
      ],
      streaming: true,
    });

    expect(await screen.findByText("First paragraph", { exact: false })).toBeInTheDocument();
    expect(screen.getByTestId("streaming-assistant").querySelectorAll(".answer-block")).toHaveLength(1);
    expect(screen.queryByTestId("financial-trend-card")).not.toBeInTheDocument();
    await waitFor(() => expect(scrollController.scrollTo).toHaveBeenCalled());

    scrollController.scrollTo.mockClear();
    scrollController.setScrollTop(0);
    fireEvent.scroll(messageList);

    source.emit("answer_delta", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
      delta: " second paragraph",
      full_text: "First paragraph second paragraph",
    });
    source.emit("job_status", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
      status: "running",
      error_text: null,
      elapsed_seconds: 0.6,
      current_phase: "Writing answer",
      trace_summary_rows: ["Step 2 - running - answer synthesis"],
      trace_summary: {
        summary_text: "Writing the answer.",
        rows: ["Step 2 - running - answer synthesis"],
        tool_count: 0,
      },
      assistant_message: null,
      stream_phase: "answering",
      partial_answer_text: "First paragraph second paragraph",
      preview_blocks: [
        {
          block_index: 0,
          text: "First paragraph second paragraph",
          markdown: "First paragraph second paragraph",
          block_type: "paragraph",
          is_heading: false,
        },
      ],
      streaming: true,
    });

    expect(await screen.findByText("First paragraph second paragraph", { exact: false })).toBeInTheDocument();
    expect(scrollController.scrollTo).not.toHaveBeenCalled();

    source.emit("answer_complete", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message: {
        message_id: 2,
        role: "assistant",
        content: "First paragraph second paragraph.",
        answer_blocks: [
          {
            block_index: 0,
            text: "BYD Financial Trend",
            markdown: "BYD Financial Trend",
            block_type: "chart",
            group_index: 0,
            markers: ["[Source1]"],
            button_label: "1",
            reference_count: 1,
            reference_items: [],
            tool_names: ["metric_trend_lookup"],
            key_facts: ["Revenue continued to grow"],
            is_heading: false,
            chart_payload: {
              card_type: "financial_trend",
              title: "BYD Financial Trend",
              subtitle: "Multi-year core metrics extracted from annual reports",
              company_name: "BYD",
              query: "BYD 2025 annual report trend",
              start_year: 2023,
              end_year: 2025,
              default_metric: "Revenue",
              metrics: [
                {
                  metric_name: "Revenue",
                  label: "Revenue",
                  unit: "CNY",
                  default_enabled: true,
                  points: [
                    { year: "2023", value: 1000000, value_display: "1000000", unit: "CNY", source_ref_id: "revenue::2023" },
                    { year: "2024", value: 1200000, value_display: "1200000", unit: "CNY", source_ref_id: "revenue::2024" },
                    { year: "2025", value: 1500000, value_display: "1500000", unit: "CNY", source_ref_id: "revenue::2025" },
                  ],
                  source_refs: [],
                },
              ],
              source_refs: [],
            },
          },
          {
            block_index: 1,
            text: "First paragraph second paragraph.",
            markdown: "First paragraph second paragraph.",
            block_type: "paragraph",
            group_index: null,
            markers: [],
            button_label: "",
            reference_count: 0,
            reference_items: [],
            tool_names: [],
            key_facts: [],
            is_heading: false,
            chart_payload: null,
          },
        ],
        trace_summary: {
          summary_text: "Executed 1 tool and produced the final answer.",
          rows: ["Step 1 - completed - metric_trend_lookup"],
          tool_count: 1,
        },
        reference_items: [],
        error_text: null,
      },
    });

    await waitFor(() => {
      expect(screen.queryByTestId("streaming-assistant")).not.toBeInTheDocument();
    });
    expect(screen.getByTestId("financial-trend-card")).toBeInTheDocument();
    expect(screen.getByText("First paragraph second paragraph.")).toBeInTheDocument();
    expect(document.querySelectorAll(".answer-block")).toHaveLength(2);
  });

  it("resizes the reference drawer width while dragging on desktop", async () => {
    render(<App />);

    await waitFor(() => expect(screen.getAllByTestId("chat-stage")).toHaveLength(1));

    const chatStage = screen.getByTestId("chat-stage");
    Object.defineProperty(chatStage, "clientWidth", {
      configurable: true,
      get: () => 1320,
    });

    const resizeHandle = screen.getByTestId("resize-handle");
    fireEvent.click(screen.getByRole("button", { name: "证据与轨迹" }));
    expect(resizeHandle).not.toHaveAttribute("hidden");

    expect(chatStage.style.getPropertyValue("--drawer-width")).toBe("360px");

    fireEvent.mouseDown(resizeHandle, { clientX: 1000 });
    fireEvent.mouseMove(window, { clientX: 860 });
    expect(chatStage.style.getPropertyValue("--drawer-width")).toBe("500px");

    fireEvent.mouseMove(window, { clientX: 200 });
    expect(chatStage.style.getPropertyValue("--drawer-width")).toBe("648px");

    fireEvent.mouseUp(window);
  });

  it("submits the market-state quick action and only renders summary and technical cards after completion", async () => {
    render(<App />);

    await screen.findByText("Finance Agent");
    const quickActionButton = screen.getByTestId("market-state-quick-action-button");
    expect(quickActionButton).toHaveTextContent("分析BYD当前市场状况");

    fireEvent.click(quickActionButton);

    await waitFor(() => expect(document.querySelectorAll(".user-bubble")).toHaveLength(1));
    expect(document.querySelector(".user-bubble")).toHaveTextContent(bydMarketStatePrompt);
    await waitFor(() => expect(quickActionButton).toBeDisabled());

    await waitFor(() => expect(FakeEventSource.instances).toHaveLength(1));
    const source = FakeEventSource.instances[0];

    source.emit("answer_start", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
    });
    source.emit("answer_delta", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
      delta: "1. 总体判断",
      full_text: "1. 总体判断",
    });
    source.emit("job_status", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
      status: "running",
      error_text: null,
      elapsed_seconds: 0.4,
      current_phase: "Writing answer",
      trace_summary_rows: ["Step 1 - completed - market_state_research"],
      trace_summary: {
        summary_text: "Writing the answer.",
        rows: ["Step 1 - completed - market_state_research"],
        tool_count: 1,
      },
      assistant_message: null,
      stream_phase: "answering",
      partial_answer_text: "1. 总体判断",
      preview_blocks: [
        {
          block_index: 0,
          text: "1. 总体判断",
          markdown: "1. 总体判断",
          block_type: "list_item",
          is_heading: false,
        },
      ],
      streaming: true,
    });

    expect(await screen.findByTestId("streaming-assistant")).toBeInTheDocument();
    expect(screen.queryByTestId("market-state-summary-card")).not.toBeInTheDocument();
    expect(screen.queryByTestId("technical-chart-card")).not.toBeInTheDocument();

    source.emit("answer_complete", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message: {
        message_id: 2,
        role: "assistant",
        content: "比亚迪当前市场状况整体偏强。",
        answer_blocks: [
          {
            block_index: 0,
            text: "比亚迪 市场状况综合研判",
            markdown: "比亚迪 市场状况综合研判",
            block_type: "market_state",
            group_index: 0,
            markers: ["[资料1]"],
            button_label: "1",
            reference_count: 1,
            reference_items: [],
            tool_names: ["market_state_research"],
            key_facts: ["比亚迪当前市场状况整体偏强。"],
            is_heading: false,
            market_state_payload: {
              card_type: "market_state_summary",
              title: "比亚迪 市场状况综合研判",
              subtitle: "固定覆盖基本面、公告/事件和技术面三维信号。",
              company_name: "比亚迪",
              analysis_date: "2026-04-13",
              overall_state: "偏强",
              planner_observation: "比亚迪当前市场状况整体偏强；基本面中性、公告/事件偏强、技术面中性。",
              dimensions: [
                { dimension: "基本面", status: "中性", summary: "基本面判断为中性。", data_gap: "" },
                { dimension: "公告/事件", status: "偏强", summary: "公告/事件判断为偏强。", data_gap: "" },
                { dimension: "技术面", status: "中性", summary: "技术面判断为中性。", data_gap: "" },
              ],
              consistency_note: "公告/事件更强，其余两维中性。",
              key_risks: ["需继续跟踪后续公告。"],
              missing_data: ["暂无额外信息缺口。"],
              mcp_enhanced: true,
              enhancement_source: "a-share-mcp / Baostock",
              latest_trading_date: "2026-04-13",
              analysis_timeframe: "2026-03-01 至 2026-04-13",
              mcp_analysis_summary: "比亚迪近阶段基本面与技术面均偏稳。",
            },
          },
          {
            block_index: 1,
            text: "比亚迪 技术面图卡",
            markdown: "比亚迪 技术面图卡",
            block_type: "technical_chart",
            group_index: 0,
            markers: ["[资料1]"],
            button_label: "1",
            reference_count: 1,
            reference_items: [],
            tool_names: ["market_state_research"],
            key_facts: ["价格位于 MA20 与 MA60 上方，MACD 红柱扩张。"],
            is_heading: false,
            technical_chart_payload: {
              card_type: "technical_market_chart",
              title: "比亚迪 技术面图卡",
              subtitle: "近阶段价格、量能与指标快照",
              company_name: "比亚迪",
              window_start: "2026-03-01",
              window_end: "2026-04-13",
              candles: [
                { date: "2026-04-09", open: 220.1, high: 225.0, low: 218.8, close: 223.5 },
                { date: "2026-04-10", open: 223.8, high: 228.2, low: 222.4, close: 227.1 },
                { date: "2026-04-13", open: 227.0, high: 231.5, low: 226.1, close: 230.2 },
              ],
              moving_averages: [
                { date: "2026-04-09", ma20: 219.5, ma60: 214.3 },
                { date: "2026-04-10", ma20: 220.4, ma60: 214.9 },
                { date: "2026-04-13", ma20: 221.8, ma60: 215.6 },
              ],
              volume_series: [
                { date: "2026-04-09", volume: 18200000, turnover: 4050000000 },
                { date: "2026-04-10", volume: 19500000, turnover: 4420000000 },
                { date: "2026-04-13", volume: 22300000, turnover: 5110000000 },
              ],
              indicator_series: [
                { date: "2026-04-09", macd_dif: 1.12, macd_dea: 0.98, macd_hist: 0.28, rsi14: 61.2 },
                { date: "2026-04-10", macd_dif: 1.35, macd_dea: 1.08, macd_hist: 0.54, rsi14: 64.9 },
                { date: "2026-04-13", macd_dif: 1.62, macd_dea: 1.21, macd_hist: 0.82, rsi14: 68.4 },
              ],
              latest_snapshot: {
                close: 230.2,
                change_pct: 1.37,
                ma20: 221.8,
                ma60: 215.6,
                volume: 22300000,
                turnover: 5110000000,
                macd_hist: 0.82,
                rsi14: 68.4,
              },
            },
          },
          {
            block_index: 2,
            text: "比亚迪当前市场状况整体偏强。",
            markdown: "比亚迪当前市场状况整体偏强。",
            block_type: "paragraph",
            group_index: null,
            markers: [],
            button_label: "",
            reference_count: 0,
            reference_items: [],
            tool_names: [],
            key_facts: [],
            is_heading: false,
            market_state_payload: null,
          },
        ],
        trace_summary: {
          summary_text: "Executed 1 tool and produced the final answer.",
          rows: ["Step 1 - completed - market_state_research"],
          tool_count: 1,
        },
        reference_items: [],
        error_text: null,
      },
    });

    await waitFor(() => expect(screen.queryByTestId("streaming-assistant")).not.toBeInTheDocument());
    expect(screen.getByTestId("market-state-summary-card")).toBeInTheDocument();
    expect(screen.getByTestId("technical-chart-card")).toBeInTheDocument();
    expect(screen.getByText("比亚迪当前市场状况整体偏强。")).toBeInTheDocument();
    expect(screen.getByText("需继续跟踪后续公告。")).toBeInTheDocument();
    expect(screen.getByText("a-share-mcp / Baostock")).toBeInTheDocument();
    expect(screen.getByText("MACD / RSI")).toBeInTheDocument();
    expect(Array.from(document.querySelectorAll(".assistant-answer .answer-block")).map((node) => node.getAttribute("data-block-type"))).toEqual([
      "market_state",
      "technical_chart",
      "paragraph",
    ]);
  });

  it("only renders the professional research layout after the final assistant message arrives", async () => {
    render(<App />);

    await screen.findByText("Finance Agent");
    const messageList = screen.getByTestId("message-list");
    const scrollController = installScrollMetrics(messageList, {
      scrollTop: 580,
      scrollHeight: 960,
      clientHeight: 320,
    });
    const rectSpy = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      if (this === messageList) {
        return {
          x: 0,
          y: 100,
          top: 100,
          right: 1000,
          bottom: 420,
          left: 0,
          width: 1000,
          height: 320,
          toJSON: () => ({}),
        } as DOMRect;
      }

      if (this.getAttribute("data-testid") === "research-report-layout") {
        return {
          x: 0,
          y: 180,
          top: 180,
          right: 1000,
          bottom: 620,
          left: 0,
          width: 1000,
          height: 440,
          toJSON: () => ({}),
        } as DOMRect;
      }

      return {
        x: 0,
        y: 0,
        top: 0,
        right: 0,
        bottom: 0,
        left: 0,
        width: 0,
        height: 0,
        toJSON: () => ({}),
      } as DOMRect;
    });

    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Do professional research" },
    });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));

    await waitFor(() => expect(FakeEventSource.instances).toHaveLength(1));
    const source = FakeEventSource.instances[0];

    source.emit("answer_start", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
    });
    source.emit("answer_delta", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
      delta: "Streaming thesis",
      full_text: "Streaming thesis",
    });
    source.emit("job_status", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message_id: 2,
      status: "running",
      error_text: null,
      elapsed_seconds: 0.5,
      current_phase: "Writing answer",
      trace_summary_rows: ["Step 1 - running - professional research"],
      trace_summary: {
        summary_text: "Writing the answer.",
        rows: ["Step 1 - running - professional research"],
        tool_count: 1,
      },
      assistant_message: null,
      stream_phase: "answering",
      partial_answer_text: "Streaming thesis",
      preview_blocks: [
        {
          block_index: 0,
          text: "BYD 专业研报总览",
          markdown: "BYD 专业研报总览",
          block_type: "professional_research_chief_card",
          group_index: 0,
          markers: ["[资料1]"],
          button_label: "1",
          reference_count: 1,
          reference_items: [],
          tool_names: ["professional_research"],
          key_facts: ["同业比较显示估值分化收敛。"],
          is_heading: false,
          professional_research_chief_card_payload: {
            card_type: "professional_research_chief_card",
            title: "BYD 专业研报总览",
            company_name: "BYD",
            stock_code: "002594",
            signal_direction: "positive",
            signal_label: "偏多",
            summary: "同业比较显示预期差正在收敛，但核心驱动仍然来自海外和高端化。",
            key_numbers_strip: [
              {
                metric_key: "pe_ttm",
                label: "PE",
                value: 29.01,
                unit: "倍",
                value_display: "29.01倍",
                period: "TTM",
                comparison: {
                  basis: "vs_peer",
                  value: 37.2,
                  value_display: "+37.2%",
                  direction: "negative",
                },
                takeaway: "同业溢价仍然存在。",
                source_analyst_roles: ["估值/同业分析师"],
              },
            ],
          },
        },
        {
          block_index: 1,
          text: "BYD 专业研报分析师卡",
          markdown: "BYD 专业研报分析师卡",
          block_type: "professional_research_analyst_card",
          group_index: 0,
          markers: ["[资料2]"],
          button_label: "2",
          reference_count: 1,
          reference_items: [],
          tool_names: ["professional_research"],
          key_facts: ["核心驱动来自海外与高端化。"],
          is_heading: false,
          professional_research_analyst_card_payload: {
            card_type: "professional_research_analyst_card",
            analyst_key: "fundamental",
            display_order: 1,
            analyst_role: "基本面分析师",
            headline: "预期差仍在收敛，但驱动项更清晰",
            title: "BYD 专业研报分析师卡",
            thesis: "高端化与海外扩张仍是最重要的利润弹性来源。",
            body_paragraphs: ["行业比较显示 BYD 在海外扩张上领先。"],
            evidence_items: ["海外销量增长快于同业。"],
            risk_notes: ["原材料价格波动仍可能压制毛利。"],
            chief_analyst_memo: "建议继续跟踪高端车型放量节奏。",
          },
        },
        {
          block_index: 2,
          text: "Streaming thesis",
          markdown: "Streaming thesis",
          block_type: "paragraph",
          is_heading: false,
        },
      ],
      streaming: true,
    });

    expect(await screen.findByTestId("streaming-assistant")).toBeInTheDocument();
    expect(screen.queryByTestId("research-report-layout")).not.toBeInTheDocument();
    expect(screen.queryByTestId("professional-research-terminal")).not.toBeInTheDocument();
    expect(screen.queryByText("BYD 专业研报总览")).not.toBeInTheDocument();
    expect(screen.queryByText("BYD 专业研报分析师卡")).not.toBeInTheDocument();

    scrollController.scrollTo.mockClear();
    scrollController.setScrollTop(600);

    source.emit("answer_complete", {
      job_id: "job-1",
      session_id: "session-1",
      assistant_message: {
        message_id: 2,
        role: "assistant",
        content: "Professional research completed.",
        answer_blocks: [
          {
            block_index: 0,
            text: "BYD 专业研报总览",
            markdown: "BYD 专业研报总览",
            block_type: "professional_research_chief_card",
            group_index: 0,
            markers: ["[资料1]"],
            button_label: "1",
            reference_count: 1,
            reference_items: [],
            tool_names: ["professional_research"],
            key_facts: ["同业比较显示估值分化收敛。"],
            is_heading: false,
            professional_research_chief_card_payload: {
              card_type: "professional_research_chief_card",
              title: "BYD 专业研报总览",
              company_name: "BYD",
              stock_code: "002594",
              signal_direction: "positive",
              signal_label: "偏多",
              summary: "同业比较显示预期差正在收敛，但核心驱动仍然来自海外和高端化。",
              key_numbers_strip: [
                {
                  metric_key: "pe_ttm",
                  label: "PE",
                  value: 29.01,
                  unit: "倍",
                  value_display: "29.01倍",
                  period: "TTM",
                  comparison: {
                    basis: "vs_peer",
                    value: 37.2,
                    value_display: "+37.2%",
                    direction: "negative",
                  },
                  takeaway: "同业溢价仍然存在。",
                  source_analyst_roles: ["估值/同业分析师"],
                },
              ],
            },
          },
          {
            block_index: 1,
            text: "BYD 专业研报章节",
            markdown: "BYD 专业研报章节",
            block_type: "professional_research_chief_report",
            group_index: 0,
            markers: ["[资料2]"],
            button_label: "2",
            reference_count: 1,
            reference_items: [],
            tool_names: ["professional_research"],
            key_facts: ["章节结构完整。"],
            is_heading: false,
            professional_research_chief_report_payload: {
              card_type: "professional_research_chief_report",
              title: "BYD 专业研报章节",
              sections: [
                {
                  section_key: "executive_conclusion",
                  display_order: 1,
                  title: "核心结论",
                  body: "盈利承压与销量失速构成主线判断。",
                  source_analyst_roles: ["基本面分析师", "预期差/事件分析师"],
                  related_conflict_ids: [],
                },
                {
                  section_key: "expectation_gap",
                  display_order: 2,
                  title: "预期差",
                  body: "市场对利润弹性仍然偏保守。",
                  source_analyst_roles: ["预期差/事件分析师"],
                  related_conflict_ids: [],
                },
              ],
              report_markdown: appMarkdownOverview,
              report_text: appMarkdownOverview,
              source_report_markdown: appMarkdownReport,
            },
          },
          {
            block_index: 2,
            text: "BYD 专业研报分析师卡 1",
            markdown: "BYD 专业研报分析师卡 1",
            block_type: "professional_research_analyst_card",
            group_index: 0,
            markers: ["[资料3]"],
            button_label: "3",
            reference_count: 1,
            reference_items: [],
            tool_names: ["professional_research"],
            key_facts: ["核心驱动来自海外与高端化。"],
            is_heading: false,
            professional_research_analyst_card_payload: {
              card_type: "professional_research_analyst_card",
              analyst_key: "fundamental",
              display_order: 2,
              analyst_role: "基本面分析师",
              headline: "预期差仍在收敛，但驱动项更清晰",
              title: "BYD 专业研报分析师卡",
              thesis: "高端化与海外扩张仍是最重要的利润弹性来源。",
              body_paragraphs: ["行业比较显示 BYD 在海外扩张上领先。"],
              evidence_items: ["经营现金流同比-55.69%。", "ROE高杠杆放大盈利压力。"],
              risk_notes: ["原材料价格波动仍可能压制毛利。"],
              chief_analyst_memo: "建议继续跟踪高端车型放量节奏。",
            },
          },
          {
            block_index: 3,
            text: "BYD 专业研报分析师卡 2",
            markdown: "BYD 专业研报分析师卡 2",
            block_type: "professional_research_analyst_card",
            group_index: 0,
            markers: ["[资料3]"],
            button_label: "3",
            reference_count: 1,
            reference_items: [],
            tool_names: ["professional_research"],
            key_facts: ["估值低位与同业溢价并存。"],
            is_heading: false,
            professional_research_analyst_card_payload: {
              card_type: "professional_research_analyst_card",
              analyst_key: "valuation_peer",
              display_order: 1,
              analyst_role: "估值/同业分析师",
              headline: "估值低位成立，但仍需处理同业溢价",
              title: "BYD 专业研报估值卡",
              thesis: "历史分位偏低与同业溢价并存，市场仍在押注利润修复。",
              body_paragraphs: ["估值段落一。"],
              evidence_items: ["PE(TTM) 仍高于同业中位数。"],
              risk_notes: ["若销量验证继续走弱，低估值叙事可能失效。"],
              chief_analyst_memo: "估值部分需要补充口径校准。",
            },
          },
          {
            block_index: 4,
            text: "冲突裁决",
            markdown: "冲突裁决",
            block_type: "professional_research_conflict_summary",
            group_index: 0,
            markers: ["[资料4]"],
            button_label: "4",
            reference_count: 1,
            reference_items: [],
            tool_names: ["professional_research"],
            key_facts: ["冲突已裁决。"],
            is_heading: false,
            professional_research_conflict_summary_payload: {
              card_type: "professional_research_conflict_summary",
              title: "冲突裁决",
              items: [
                {
                  conflict_id: "C1",
                  severity: "high",
                  adjudication_status: "resolved",
                  decision: "盈利质量改善信号被降级处理。",
                  impacted_analyst_roles: ["基本面分析师", "预期差/事件分析师"],
                  impacted_section_keys: ["executive_conclusion", "earnings_analysis"],
                },
              ],
            },
          },
        ],
        trace_summary: {
          summary_text: "Executed 1 tool and produced the final answer.",
          rows: ["Step 1 - completed - professional_research"],
          tool_count: 1,
        },
        reference_items: [],
        error_text: null,
      },
    });

    await waitFor(() => expect(screen.queryByTestId("streaming-assistant")).not.toBeInTheDocument());
    const researchReportLayout = screen.getByTestId("research-report-layout");
    expect(researchReportLayout).toBeInTheDocument();
    expect(screen.queryByTestId("professional-research-terminal")).not.toBeInTheDocument();
    expect(screen.queryByText("ResearchReportLayout v1 已加载")).not.toBeInTheDocument();
    expect(screen.queryByTestId("chief-report-card")).not.toBeInTheDocument();
    expect(screen.queryByTestId("chief-report-block")).not.toBeInTheDocument();
    expect(screen.queryByTestId("analyst-card-list")).not.toBeInTheDocument();
    expect(screen.queryByTestId("conflict-summary")).not.toBeInTheDocument();
    expect(within(researchReportLayout).getByText("BYD")).toBeInTheDocument();
    expect(within(researchReportLayout).getByText("002594")).toBeInTheDocument();
    expect(within(researchReportLayout).getByText("29.01倍")).toBeInTheDocument();
    expect(within(researchReportLayout).queryByRole("tab", { name: "完整终稿" })).not.toBeInTheDocument();
    expect(within(researchReportLayout).queryByRole("tab", { name: "盈利分析" })).not.toBeInTheDocument();
    expect(within(researchReportLayout).getAllByRole("tab").map((node) => node.textContent)).toEqual([
      "主稿概览",
      "核心结论",
      "预期锚的崩塌：从利润韧性到盈利弹性塌陷",
      "高杠杆的致命转换：从引擎到放大器",
      "估值定价的悬空状态：为未验证的修复支付预付款",
      "交易结构的临界状态：方向选择待触发",
      "风险验证与投资策略",
    ]);
    expect(within(researchReportLayout).getByRole("tab", { name: "主稿概览" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTestId("research-report-full-markdown")).toHaveTextContent(
      "概述版：盈利、销量、现金流三线承压。",
    );
    expect(screen.getByRole("tabpanel")).not.toHaveTextContent("营收、利润与现金流同步承压。");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("高杠杆的致命转换：从引擎到放大器");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("风险验证与投资策略");

    fireEvent.click(within(researchReportLayout).getByRole("tab", { name: "高杠杆的致命转换：从引擎到放大器" }));
    expect(within(researchReportLayout).getByRole("tab", { name: "高杠杆的致命转换：从引擎到放大器" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    const leveragePanel = screen.getByRole("tabpanel");
    expect(within(leveragePanel).getByRole("heading", { name: "高杠杆的致命转换：从引擎到放大器" })).toHaveAttribute(
      "data-active",
      "true",
    );
    expect(leveragePanel).toHaveTextContent("经营现金流/净利润降至0.70倍，杠杆从ROE放大器转为风险放大器。");
    expect(leveragePanel).not.toHaveTextContent("比亚迪当前处于");
    expect(leveragePanel).not.toHaveTextContent("核心结论");
    expect(leveragePanel).not.toHaveTextContent("风险验证与投资策略");
    expect(within(leveragePanel).queryByRole("table")).not.toBeInTheDocument();
    expect(screen.getByTestId("research-report-evidence-sidebar")).toHaveTextContent("经营现金流同比-55.69%");

    fireEvent.click(within(researchReportLayout).getByRole("tab", { name: "风险验证与投资策略" }));
    const riskPanel = screen.getByRole("tabpanel");
    expect(within(riskPanel).getByRole("table")).toBeInTheDocument();
    expect(within(riskPanel).getByText("验证维度")).toBeInTheDocument();
    expect(within(riskPanel).queryByText("| --- | --- | --- |")).not.toBeInTheDocument();
    expect(riskPanel).not.toHaveTextContent("比亚迪当前处于");
    expect(riskPanel).not.toHaveTextContent("经营现金流/净利润降至0.70倍");

    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: {
        writeText: vi.fn().mockResolvedValue(undefined),
      },
    });
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: vi.fn().mockReturnValue("blob:professional-report"),
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: vi.fn(),
    });
    const exportedBlobParts: BlobPart[][] = [];
    const NativeBlob = Blob;
    vi.stubGlobal(
      "Blob",
      vi.fn(function MockBlob(parts?: BlobPart[], options?: BlobPropertyBag) {
        exportedBlobParts.push(parts ?? []);
        return new NativeBlob(parts, options);
      }),
    );
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    fireEvent.click(within(researchReportLayout).getByRole("button", { name: "复制终稿" }));
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(appMarkdownReport);
    expect(navigator.clipboard.writeText).not.toHaveBeenCalledWith(appMarkdownOverview);
    fireEvent.click(within(researchReportLayout).getByRole("button", { name: "导出 Markdown" }));
    const exportedMarkdown = exportedBlobParts.flat().join("");
    expect(exportedMarkdown).toBe(appMarkdownReport);
    expect(screen.getByTestId("research-report-conflict-summary")).toHaveTextContent(
      "盈利质量改善信号被降级处理。",
    );
    await waitFor(() => expect(scrollController.scrollTo).toHaveBeenCalled());
    const layoutScrollTops = scrollController.scrollTo.mock.calls
      .map(([options]) => (typeof options === "object" && options ? Number(options.top) : Number.NaN))
      .filter((top) => Number.isFinite(top));
    expect(layoutScrollTops.some((top) => top === 680 || top === 1040)).toBe(true);
    rectSpy.mockRestore();
  });
});
