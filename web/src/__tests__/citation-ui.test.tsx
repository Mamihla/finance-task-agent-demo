import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AssistantMessage } from "../components/AssistantMessage";
import { ReferenceDrawer } from "../components/ReferenceDrawer";
import type { ChatMessage, SelectedReference } from "../types";

const assistantMessage: ChatMessage = {
  message_id: 2,
  role: "assistant",
  content: "Topic 1: earnings preview.",
  answer_blocks: [
    {
      block_index: 0,
      text: "Topic 1: earnings preview.",
      markdown: "## Topic 1: earnings preview.",
      block_type: "heading",
      group_index: 0,
      markers: ["[Source1]", "[Source2]", "[Source3]"],
      button_label: "+3",
      reference_count: 3,
      tool_names: ["search_announcements"],
      key_facts: ["Quarterly delivery growth hit a new high."],
      is_heading: true,
      reference_items: [
        {
          marker: "[Source1]",
          markers: ["[Source1]"],
          dom_id: "reference-card-1",
          company_name: "BYD",
          document_title: "BYD 2025 Q1 Earnings Preview",
          announcement_date: "2025-04-08",
          page_text: "Page 1",
          preview_text: "Quarterly delivery growth hit a new high.",
          unit_id: "",
          snippet_source: "",
          snippet_is_fallback: false,
        },
      ],
    },
  ],
  trace_summary: {
    summary_text: "Executed 2 steps and finished retrieval plus answer generation.",
    rows: [
      "Step 1 - completed - search_announcements",
      "Step 2 - completed - generate_answer",
    ],
    tool_count: 1,
  },
};

afterEach(() => {
  cleanup();
});

describe("citation ui", () => {
  it("renders aggregated Gemini-style citation pills inline with the sentence", () => {
    const handleSelectReference = vi.fn();

    render(
      <AssistantMessage
        message={assistantMessage}
        selectedReference={null}
        onSelectReference={handleSelectReference}
      />,
    );

    const button = screen.getByRole("button");
    expect(button).toHaveTextContent("+2");

    expect(screen.getByRole("heading", { name: "Topic 1: earnings preview." })).toBeInTheDocument();
    const answerBlock = button.closest(".answer-block-inline");
    expect(answerBlock).not.toBeNull();

    fireEvent.click(button);
    expect(handleSelectReference).toHaveBeenCalledWith(assistantMessage.answer_blocks![0]);
  });

  it("renders the drawer details for the selected reference", () => {
    const selectedReference: SelectedReference = {
      messageId: 2,
      block: assistantMessage.answer_blocks![0],
    };

    render(<ReferenceDrawer selectedReference={selectedReference} onClose={() => undefined} />);

    expect(screen.getByText("内容块对应证据")).toBeInTheDocument();
    expect(screen.getAllByText("Topic 1: earnings preview.")).toHaveLength(1);
    expect(screen.getByText("BYD 2025 Q1 Earnings Preview")).toBeInTheDocument();
    expect(screen.getAllByText("Quarterly delivery growth hit a new high.")).toHaveLength(2);
    expect(screen.getByTestId("reference-drawer")).toBeInTheDocument();
    expect(screen.getByTestId("reference-drawer-body")).toBeInTheDocument();
  });

  it("renders gfm table blocks instead of raw markdown text", () => {
    render(
      <AssistantMessage
        message={{
          ...assistantMessage,
          answer_blocks: [
            {
              ...assistantMessage.answer_blocks![0],
              block_index: 1,
              text: "指标 | 数值",
              markdown: "| 指标 | 数值 |\n| --- | --- |\n| 营收 | 10 |",
              block_type: "table",
            },
          ],
        }}
        selectedReference={null}
        onSelectReference={() => undefined}
      />,
    );

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("营收")).toBeInTheDocument();
    expect(screen.queryByText("| --- | --- |")).not.toBeInTheDocument();
  });

  it("keeps citation interaction for structured event card blocks", () => {
    const handleSelectReference = vi.fn();

    render(
      <AssistantMessage
        message={{
          ...assistantMessage,
          answer_blocks: [
            {
              ...assistantMessage.answer_blocks![0],
              block_index: 3,
              text: "宁德时代 关联交易公告",
              markdown: "宁德时代 关联交易公告",
              block_type: "event_cards",
              reference_items: [
                {
                  marker: "[Source1]",
                  markers: ["[Source1]"],
                  dom_id: "reference-card-1",
                  company_name: "宁德时代",
                  document_title: "宁德时代关于关联交易的公告",
                  announcement_date: "2026-04-08",
                  page_text: "Page 5",
                  preview_text: "公司与关联方签署采购框架协议。",
                  unit_id: "notice-1_p5_paragraph_2",
                  snippet_source: "tool_payload",
                  snippet_is_fallback: false,
                },
              ],
              event_cards_payload: {
                card_type: "event_card_list",
                title: "宁德时代 关联交易公告",
                subtitle: "默认展示最近 1 条关联交易公告",
                company_name: "宁德时代",
                event_type: "关联交易",
                query: "宁德时代最近有没有关联交易公告？",
                total_hits: 1,
                display_count: 1,
                cards: [
                  {
                    event_id: "notice-1_related_party",
                    event_type: "关联交易",
                    announcement_title: "宁德时代关于关联交易的公告",
                    announcement_date: "2026-04-08",
                    summary: "公司与关联方签署采购框架协议。",
                    risk_tips: ["关注交易定价公允性。"],
                    source_ref: {
                      announcement_title: "宁德时代关于关联交易的公告",
                      announcement_date: "2026-04-08",
                      page_number: 5,
                      unit_id: "notice-1_p5_paragraph_2",
                      content_preview: "公司与关联方签署采购框架协议。",
                    },
                    detail_items: [
                      { field_key: "counterparty", label: "交易方", value: "香港瑞华投资有限公司", is_missing: false },
                      { field_key: "amount", label: "金额", value: "1亿元", is_missing: false },
                    ],
                  },
                ],
              },
            },
          ],
        }}
        selectedReference={null}
        onSelectReference={handleSelectReference}
      />,
    );

    expect(screen.getByTestId("event-card-list")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button"));
    expect(handleSelectReference).toHaveBeenCalled();
  });

  it("shows a partial success status when metadata indicates degraded execution", () => {
    render(
      <AssistantMessage
        message={{
          ...assistantMessage,
          trace_summary: {
            ...assistantMessage.trace_summary!,
            failure_details: {
              provider: "moonshot",
              stage: "agent_final_synthesis_kimi",
              model: "moonshot-v1-8k",
              timeout_seconds: 30,
              error_kind: "timeout",
              error_text: "upstream timeout",
              retry_count: 2,
              latency_seconds: 34.4,
            },
          },
          metadata: {
            citations: [],
            evidence_groups: [],
            trace: [],
            tool_count: 1,
            parse_error_count: 0,
            memory_message_count: 0,
            partial_success: true,
            degraded_answer: true,
            failed_tool_count: 1,
            error_kind: "timeout",
            retry_count: 2,
            failure_details: {
              provider: "moonshot",
              stage: "agent_final_synthesis_kimi",
              model: "moonshot-v1-8k",
              timeout_seconds: 30,
              error_kind: "timeout",
              error_text: "upstream timeout",
              retry_count: 2,
              latency_seconds: 34.4,
            },
          },
        }}
        selectedReference={null}
        onSelectReference={() => undefined}
      />,
    );

    expect(screen.getByText("部分成功")).toBeInTheDocument();
    expect(screen.getByTestId("assistant-failure-details")).toHaveTextContent("agent_final_synthesis_kimi");
    expect(screen.getByTestId("assistant-failure-details")).toHaveTextContent("upstream timeout");

    fireEvent.click(screen.getByText(assistantMessage.trace_summary!.summary_text));
    expect(screen.getByTestId("trace-failure-details")).toHaveTextContent("moonshot");
    expect(screen.getByTestId("trace-failure-details")).toHaveTextContent("upstream timeout");
  });
  it("does not render the degraded diagnostic card when the whole message failed", () => {
    render(
      <AssistantMessage
        message={{
          ...assistantMessage,
          error_text: "whole request failed",
          trace_summary: {
            ...assistantMessage.trace_summary!,
            failure_details: {
              provider: "moonshot",
              stage: "agent_final_synthesis_kimi",
              model: "moonshot-v1-8k",
              timeout_seconds: 30,
              error_kind: "timeout",
              error_text: "whole request failed",
              retry_count: 2,
              latency_seconds: 34.4,
            },
          },
          metadata: {
            citations: [],
            evidence_groups: [],
            trace: [],
            tool_count: 1,
            parse_error_count: 0,
            memory_message_count: 0,
            failure_details: {
              provider: "moonshot",
              stage: "agent_final_synthesis_kimi",
              model: "moonshot-v1-8k",
              timeout_seconds: 30,
              error_kind: "timeout",
              error_text: "whole request failed",
              retry_count: 2,
              latency_seconds: 34.4,
            },
          },
        }}
        selectedReference={null}
        onSelectReference={() => undefined}
      />,
    );

    expect(screen.queryByTestId("assistant-failure-details")).not.toBeInTheDocument();
    expect(screen.getByTestId("trace-failure-details")).toHaveTextContent("whole request failed");
  });
});
