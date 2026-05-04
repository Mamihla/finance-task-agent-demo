import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AssistantMessage } from "../components/AssistantMessage";
import { TechnicalChartCard } from "../components/TechnicalChartCard";
import type { ChatMessage } from "../types";

const marketStateMessage: ChatMessage = {
  message_id: 9,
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
      reference_items: [
        {
          marker: "[资料1]",
          markers: ["[资料1]"],
          dom_id: "reference-card-1",
          company_name: "比亚迪",
          document_title: "比亚迪:2025年年度报告",
          announcement_date: "2026-03-28",
          page_text: "第 11 页",
          preview_text: "营业收入同比增长，经营活动现金流有所波动。",
          unit_id: "u1",
          snippet_source: "tool_payload",
          snippet_is_fallback: false,
        },
      ],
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
          { dimension: "技术面", status: "中性", summary: "技术面判断为中性。", data_gap: "行情短期波动较大。" },
        ],
        consistency_note: "公告/事件更强，其余两维中性。",
        key_risks: ["需继续跟踪后续公告。"],
        missing_data: ["技术面：行情短期波动较大。"],
        mcp_enhanced: true,
        enhancement_source: "a-share-mcp / Baostock",
        latest_trading_date: "2026-04-13",
        analysis_timeframe: "2026-03-01 至 2026-04-13",
        mcp_analysis_summary: "比亚迪近阶段基本面与技术面均偏稳。",
      },
    },
    {
      block_index: 1,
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
};

afterEach(() => {
  cleanup();
});

describe("market state summary card", () => {
  it("renders summary content and keeps citation interaction", () => {
    const handleSelectReference = vi.fn();
    const { container } = render(
      <AssistantMessage
        message={marketStateMessage}
        selectedReference={null}
        onSelectReference={handleSelectReference}
      />,
    );

    expect(screen.getByTestId("market-state-summary-card")).toBeInTheDocument();
    expect(screen.getByText("比亚迪 市场状况综合研判")).toBeInTheDocument();
    expect(screen.getAllByText("偏强").length).toBeGreaterThan(0);
    expect(screen.getByText("基本面")).toBeInTheDocument();
    expect(screen.getByText("公告/事件")).toBeInTheDocument();
    expect(screen.getByText("技术面")).toBeInTheDocument();
    expect(screen.getByText("需继续跟踪后续公告。")).toBeInTheDocument();
    expect(screen.getByText("技术面：行情短期波动较大。")).toBeInTheDocument();
    expect(screen.getByText("a-share-mcp / Baostock")).toBeInTheDocument();
    expect(screen.getByText("最新交易日：2026-04-13")).toBeInTheDocument();
    expect(screen.getByText("分析窗口：2026-03-01 至 2026-04-13")).toBeInTheDocument();

    const citationButton = container.querySelector(".answer-block-market-state .citation-pill");
    expect(citationButton).not.toBeNull();
    fireEvent.click(citationButton as HTMLButtonElement);

    expect(handleSelectReference).toHaveBeenCalledWith(marketStateMessage.answer_blocks![0]);
  });
});

describe("technical chart card", () => {
  it("renders normalized snapshot metrics instead of placeholder dashes", () => {
    render(
      <TechnicalChartCard
        payload={{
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
        }}
      />,
    );

    expect(screen.getByTestId("technical-chart-card")).toBeInTheDocument();
    expect(screen.getByText("230.20")).toBeInTheDocument();
    expect(screen.getByText("+1.37%")).toBeInTheDocument();
    expect(screen.getByText("2230.0万")).toBeInTheDocument();
    expect(screen.getByText("MACD / RSI")).toBeInTheDocument();
    expect(screen.queryAllByText("--")).toHaveLength(0);
  });
});
