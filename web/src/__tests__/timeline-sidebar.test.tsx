import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";

const metaResponse = {
  page_title: "Finance Agent",
  demo_notice: "Testing notice",
  supported_companies: ["BYD", "CATL"],
  supported_types: ["Announcement QA"],
  known_limits: ["Testing only"],
  demo_questions: ["Demo question"],
};

const createSessionResponse = {
  session_id: "session-1",
  messages: [],
  active_job_id: null,
};

const timelineByCompany = {
  BYD: {
    company_name: "BYD",
    data_available: true,
    empty_reason: null,
    items: [
      {
        announcement_id: "byd-1",
        announcement_title: "BYD 2025 annual report",
        announcement_date: "2026-03-28",
        announcement_type: "Annual report",
        event_type: null,
        type_label: "Annual report",
        summary: "Battery and overseas businesses continued to grow.",
        detail_text: "Battery and overseas businesses continued to grow while operating cash flow improved.",
        evidence: {
          unit_id: "byd-u1",
          page_number: 11,
          quote_text: "Battery and overseas businesses continued to grow while operating cash flow improved.",
        },
      },
    ],
  },
  CATL: {
    company_name: "CATL",
    data_available: true,
    empty_reason: null,
    items: [
      {
        announcement_id: "catl-1",
        announcement_title: "CATL related-party announcement",
        announcement_date: "2026-01-09",
        announcement_type: "Related-party announcement",
        event_type: "Related party",
        type_label: "Related party",
        summary: "The company disclosed a related-party investment.",
        detail_text: "The company disclosed a related-party investment into AutoFlight and detailed the transaction amount.",
        evidence: {
          unit_id: "catl-u1",
          page_number: 3,
          quote_text: "The related-party investment amount was 1 billion yuan.",
        },
      },
    ],
  },
} as const;

function installClientWidth(element: HTMLElement, width: number) {
  let currentWidth = width;
  Object.defineProperty(element, "clientWidth", {
    configurable: true,
    get: () => currentWidth,
  });
  return {
    setWidth(nextWidth: number) {
      currentWidth = nextWidth;
    },
  };
}

describe("timeline sidebar", () => {
  beforeEach(() => {
    window.localStorage.clear();
    Object.defineProperty(window, "innerWidth", {
      configurable: true,
      writable: true,
      value: 1440,
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
        const url = new URL(rawUrl, "http://localhost");
        const path = url.pathname;

        if (path === "/api/meta") {
          return {
            ok: true,
            json: async () => metaResponse,
          } as Response;
        }

        if (path === "/api/sessions" && init?.method === "POST") {
          return {
            ok: true,
            json: async () => createSessionResponse,
          } as Response;
        }

        if (path === "/api/company-timeline") {
          const companyName = url.searchParams.get("company_name") as keyof typeof timelineByCompany;
          return {
            ok: true,
            json: async () => timelineByCompany[companyName],
          } as Response;
        }

        if (path === "/api/sessions/session-1/messages" && init?.method === "POST") {
          const body = init.body ? JSON.parse(String(init.body)) : {};
          return {
            ok: true,
            json: async () => ({
              session_id: "session-1",
              job_id: "job-1",
              user_message_id: 1,
              assistant_message_id: 2,
              user_message: {
                message_id: 1,
                role: "user",
                content: body.content ?? "",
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
    vi.unstubAllGlobals();
  });

  it("loads the default company timeline and refreshes after switching companies", async () => {
    render(<App />);

    expect(await screen.findByText("BYD 2025 annual report")).toBeInTheDocument();
    const select = screen.getByTestId("timeline-company-select");
    expect(screen.getByTestId("market-state-quick-action-button")).toHaveTextContent("分析BYD当前市场状况");
    expect(select).toHaveValue("BYD");

    fireEvent.change(select, { target: { value: "CATL" } });

    await waitFor(() => expect(screen.getByText("CATL related-party announcement")).toBeInTheDocument());
    expect(screen.getByTestId("market-state-quick-action-button")).toHaveTextContent("分析CATL当前市场状况");
    expect(screen.queryByText("BYD 2025 annual report")).not.toBeInTheDocument();
  });

  it("expands a timeline item and appends a follow-up prompt into the composer", async () => {
    render(<App />);

    expect(await screen.findByText("BYD 2025 annual report")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /BYD 2025 annual report/i }));
    const detail = await screen.findByTestId("timeline-detail-byd-1");
    expect(within(detail).getByText(/operating cash flow improved/i, { selector: "p" })).toBeInTheDocument();
    expect(within(detail).getByText(/operating cash flow improved/i, { selector: "blockquote" })).toBeInTheDocument();
    expect(within(detail).getByText(/第 11 页/i)).toBeInTheDocument();

    const textbox = screen.getByRole("textbox");
    fireEvent.click(screen.getByRole("button", { name: "追问此公告" }));
    expect(textbox).toHaveValue("请结合《BYD 2025 annual report》解读BYD最近这则公告的核心内容，并引用原文说明。");

    fireEvent.change(textbox, { target: { value: "Existing question" } });
    fireEvent.click(screen.getByRole("button", { name: "追问此公告" }));
    expect(textbox).toHaveValue(
      "Existing question\n\n请结合《BYD 2025 annual report》解读BYD最近这则公告的核心内容，并引用原文说明。",
    );
  });

  it("resizes the sidebar width on desktop and keeps timeline interactions working", async () => {
    render(<App />);

    expect(await screen.findByText("BYD 2025 annual report")).toBeInTheDocument();

    const appShell = screen.getByTestId("app-shell");
    installClientWidth(appShell, 1600);

    const resizeHandle = screen.getByTestId("sidebar-resize-handle");
    expect(appShell.style.getPropertyValue("--sidebar-width")).toBe("320px");

    fireEvent.mouseDown(resizeHandle, { clientX: 320 });
    fireEvent.mouseMove(window, { clientX: 420 });
    expect(appShell.style.getPropertyValue("--sidebar-width")).toBe("420px");
    fireEvent.mouseUp(window);

    fireEvent.click(screen.getByRole("button", { name: /BYD 2025 annual report/i }));
    expect(await screen.findByTestId("timeline-detail-byd-1")).toBeInTheDocument();
  });

  it("does not resize the sidebar on smaller layouts", async () => {
    Object.defineProperty(window, "innerWidth", {
      configurable: true,
      writable: true,
      value: 1000,
    });

    render(<App />);

    expect(await screen.findByText("BYD 2025 annual report")).toBeInTheDocument();

    const appShell = screen.getByTestId("app-shell");
    installClientWidth(appShell, 1000);

    const resizeHandle = screen.getByTestId("sidebar-resize-handle");
    expect(appShell.style.getPropertyValue("--sidebar-width")).toBe("320px");

    fireEvent.mouseDown(resizeHandle, { clientX: 320 });
    fireEvent.mouseMove(window, { clientX: 460 });
    fireEvent.mouseUp(window);

    expect(appShell.style.getPropertyValue("--sidebar-width")).toBe("320px");
  });

  it("renders the no-runtime-data empty state without breaking chat bootstrap", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
        const url = new URL(rawUrl, "http://localhost");
        const path = url.pathname;

        if (path === "/api/meta") {
          return {
            ok: true,
            json: async () => metaResponse,
          } as Response;
        }

        if (path === "/api/sessions" && init?.method === "POST") {
          return {
            ok: true,
            json: async () => createSessionResponse,
          } as Response;
        }

        if (path === "/api/company-timeline") {
          return {
            ok: true,
            json: async () => ({
              company_name: "BYD",
              data_available: false,
              empty_reason: "no_runtime_data",
              items: [],
            }),
          } as Response;
        }

        throw new Error(`Unexpected fetch: ${path}`);
      }),
    );

    render(<App />);

    expect(await screen.findByTestId("timeline-empty-state")).toHaveTextContent(/no.*runtime data|当前环境没有可用/iu);
    expect(screen.getByRole("textbox")).toBeInTheDocument();
  });

  it("disables the market-state quick action when no company is available", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
        const url = new URL(rawUrl, "http://localhost");
        const path = url.pathname;

        if (path === "/api/meta") {
          return {
            ok: true,
            json: async () => ({
              ...metaResponse,
              supported_companies: [],
            }),
          } as Response;
        }

        if (path === "/api/sessions" && init?.method === "POST") {
          return {
            ok: true,
            json: async () => createSessionResponse,
          } as Response;
        }

        throw new Error(`Unexpected fetch: ${path}`);
      }),
    );

    render(<App />);

    expect(await screen.findByText("Finance Agent")).toBeInTheDocument();
    expect(screen.getByTestId("market-state-quick-action-button")).toBeDisabled();
  });

  it("updates the professional research quick action label and submits the selected company to the formal backend path", async () => {
    render(<App />);

    expect(await screen.findByText("BYD 2025 annual report")).toBeInTheDocument();
    const select = screen.getByTestId("timeline-company-select");
    const professionalButton = screen.getByTestId("professional-research-quick-action-button");

    expect(professionalButton).toHaveTextContent("对BYD做专业研报分析");

    fireEvent.change(select, { target: { value: "CATL" } });
    await waitFor(() => expect(professionalButton).toHaveTextContent("对CATL做专业研报分析"));

    fireEvent.click(professionalButton);
    expect(await screen.findByText("请给我做一份CATL专业研报分析，重点做同业比较、预期差和核心驱动拆解。")).toBeInTheDocument();
    expect(screen.queryByTestId("research-report-layout")).not.toBeInTheDocument();
    expect(screen.queryByText("盈利收缩、销量失速和分红收缩构成同向压力；历史估值低位尚不足以证明反转已经成立。")).not.toBeInTheDocument();
    expect(professionalButton).toBeDisabled();
    const submitCall = vi.mocked(fetch).mock.calls.find(([input, init]) => {
      const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      return new URL(rawUrl, "http://localhost").pathname === "/api/sessions/session-1/messages" && init?.method === "POST";
    });
    expect(submitCall).toBeDefined();
    expect(JSON.parse(String(submitCall![1]?.body))).toEqual({
      content: "请给我做一份CATL专业研报分析，重点做同业比较、预期差和核心驱动拆解。",
    });
  });
});
