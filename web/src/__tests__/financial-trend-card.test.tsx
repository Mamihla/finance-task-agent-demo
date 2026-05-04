import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AssistantMessage } from "../components/AssistantMessage";
import type { ChatMessage } from "../types";

const trendMessage: ChatMessage = {
  message_id: 8,
  role: "assistant",
  content: "BYD core metrics are trending upward.",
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
      reference_items: [
        {
          marker: "[Source1]",
          markers: ["[Source1]"],
          dom_id: "reference-card-1",
          company_name: "BYD",
          document_title: "BYD 2025 Annual Report",
          announcement_date: "2026-03-28",
          page_text: "Page 11",
          preview_text: "Revenue 2025: 1500000",
          unit_id: "u1",
          snippet_source: "tool_payload",
          snippet_is_fallback: false,
        },
      ],
      tool_names: ["metric_trend_lookup"],
      key_facts: ["Revenue increased from 1000000 to 1500000"],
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
            source_refs: [
              {
                source_ref_id: "revenue::2023",
                company_name: "BYD",
                metric_name: "Revenue",
                year: "2023",
                value_display: "1000000",
                announcement_id: "annual-2023",
                announcement_title: "BYD 2023 Annual Report",
                announcement_date: "2024-03-28",
                page_number: 11,
                source_text: "BYD | BYD 2023 Annual Report | 2024-03-28 | Page 11",
                content_preview: "Revenue 1000000",
                evidence_unit_id: "u1",
              },
              {
                source_ref_id: "revenue::2024",
                company_name: "BYD",
                metric_name: "Revenue",
                year: "2024",
                value_display: "1200000",
                announcement_id: "annual-2024",
                announcement_title: "BYD 2024 Annual Report",
                announcement_date: "2025-03-28",
                page_number: 11,
                source_text: "BYD | BYD 2024 Annual Report | 2025-03-28 | Page 11",
                content_preview: "Revenue 1200000",
                evidence_unit_id: "u2",
              },
              {
                source_ref_id: "revenue::2025",
                company_name: "BYD",
                metric_name: "Revenue",
                year: "2025",
                value_display: "1500000",
                announcement_id: "annual-2025",
                announcement_title: "BYD 2025 Annual Report",
                announcement_date: "2026-03-28",
                page_number: 11,
                source_text: "BYD | BYD 2025 Annual Report | 2026-03-28 | Page 11",
                content_preview: "Revenue 1500000",
                evidence_unit_id: "u3",
              },
            ],
          },
          {
            metric_name: "Parent Net Profit",
            label: "Parent Net Profit",
            unit: "CNY",
            default_enabled: true,
            points: [
              { year: "2023", value: 200000, value_display: "200000", unit: "CNY", source_ref_id: "profit::2023" },
              { year: "2024", value: 260000, value_display: "260000", unit: "CNY", source_ref_id: "profit::2024" },
              { year: "2025", value: 320000, value_display: "320000", unit: "CNY", source_ref_id: "profit::2025" },
            ],
            source_refs: [
              {
                source_ref_id: "profit::2023",
                company_name: "BYD",
                metric_name: "Parent Net Profit",
                year: "2023",
                value_display: "200000",
                announcement_id: "profit-2023",
                announcement_title: "BYD 2023 Annual Report",
                announcement_date: "2024-03-28",
                page_number: 15,
                source_text: "BYD | BYD 2023 Annual Report | 2024-03-28 | Page 15",
                content_preview: "Parent Net Profit 200000",
                evidence_unit_id: "u4",
              },
              {
                source_ref_id: "profit::2024",
                company_name: "BYD",
                metric_name: "Parent Net Profit",
                year: "2024",
                value_display: "260000",
                announcement_id: "profit-2024",
                announcement_title: "BYD 2024 Annual Report",
                announcement_date: "2025-03-28",
                page_number: 15,
                source_text: "BYD | BYD 2024 Annual Report | 2025-03-28 | Page 15",
                content_preview: "Parent Net Profit 260000",
                evidence_unit_id: "u5",
              },
              {
                source_ref_id: "profit::2025",
                company_name: "BYD",
                metric_name: "Parent Net Profit",
                year: "2025",
                value_display: "320000",
                announcement_id: "profit-2025",
                announcement_title: "BYD 2025 Annual Report",
                announcement_date: "2026-03-28",
                page_number: 15,
                source_text: "BYD | BYD 2025 Annual Report | 2026-03-28 | Page 15",
                content_preview: "Parent Net Profit 320000",
                evidence_unit_id: "u6",
              },
            ],
          },
        ],
        source_refs: [],
      },
    },
    {
      block_index: 1,
      text: "BYD core metrics are trending upward.",
      markdown: "BYD core metrics are trending upward.",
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
};

afterEach(() => {
  cleanup();
});

describe("financial trend card", () => {
  it("renders the chart card, switches metrics, and keeps citation interaction", () => {
    const handleSelectReference = vi.fn();

    const { container } = render(
      <AssistantMessage
        message={trendMessage}
        selectedReference={null}
        onSelectReference={handleSelectReference}
      />,
    );

    expect(screen.getByTestId("financial-trend-card")).toBeInTheDocument();
    expect(screen.getByText("BYD Financial Trend")).toBeInTheDocument();
    expect(screen.getAllByText("1500000").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Parent Net Profit" }));
    expect(screen.getAllByText("320000").length).toBeGreaterThan(0);

    const citationButton = container.querySelector(".answer-block-chart .citation-pill");
    expect(citationButton).not.toBeNull();
    fireEvent.click(citationButton as HTMLButtonElement);

    expect(handleSelectReference).toHaveBeenCalledWith(trendMessage.answer_blocks![0]);
  });
});
