import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AnswerBlocks } from "../components/AnswerBlocks";
import { ChiefReportBlock } from "../components/ChiefReportBlock";
import { ChiefReportCard } from "../components/ChiefReportCard";
import { ConflictSummary } from "../components/ConflictSummary";
import { ProfessionalResearchAnalystCard } from "../components/ProfessionalResearchAnalystCard";
import type { AnswerBlock } from "../types";
import "../styles.css";

const chiefCardBlock: AnswerBlock = {
  block_index: 0,
  text: "BYD 专业研报总览",
  markdown: "BYD 专业研报总览",
  block_type: "professional_research_chief_card",
  group_index: 0,
  markers: ["[1]", "[2]"],
  button_label: "1",
  reference_count: 2,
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
};

const chiefReportBlock: AnswerBlock = {
  block_index: 1,
  text: "BYD 专业研报章节",
  markdown: "BYD 专业研报章节",
  block_type: "professional_research_chief_report",
  group_index: 0,
  markers: ["[3]"],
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
        section_key: "valuation_positioning",
        display_order: 1,
        title: "同业比较",
        body: "横向比较显示 BYD 的规模优势继续扩大。",
        source_analyst_roles: ["估值/同业分析师"],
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
    report_text: "同业比较：横向比较显示 BYD 的规模优势继续扩大。\n\n预期差：市场对利润弹性仍然偏保守。",
  },
};

const analystBlock: AnswerBlock = {
  block_index: 2,
  text: "BYD 专业研报分析师卡",
  markdown: "BYD 专业研报分析师卡",
  block_type: "professional_research_analyst_card",
  group_index: 0,
  markers: ["[4]"],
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
    evidence_items: ["海外销量增长快于同业。"],
    risk_notes: ["原材料价格波动仍可能压制毛利。"],
    chief_analyst_memo: "建议继续跟踪高端车型放量节奏。",
  },
};

const secondAnalystBlock: AnswerBlock = {
  block_index: 3,
  text: "BYD 专业研报估值分析师卡",
  markdown: "BYD 专业研报估值分析师卡",
  block_type: "professional_research_analyst_card",
  group_index: 0,
  markers: ["[4]"],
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
    title: "BYD 专业研报估值分析师卡",
    thesis: "历史分位偏低与同业溢价并存，市场仍在押注利润修复。",
    body_paragraphs: ["估值段落一。", "估值段落二。"],
    evidence_items: ["PE(TTM) 仍高于同业中位数。"],
    risk_notes: ["若销量验证继续走弱，低估值叙事可能失效。"],
    chief_analyst_memo: "估值部分需要补充口径校准。",
  },
};

const conflictSummaryBlock: AnswerBlock = {
  block_index: 4,
  text: "冲突裁决",
  markdown: "冲突裁决",
  block_type: "professional_research_conflict_summary",
  group_index: 0,
  markers: ["[5]"],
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
};

const paragraphBlock: AnswerBlock = {
  block_index: 5,
  text: "这是一段应被隐藏的旧版纯文本。",
  markdown: "这是一段应被隐藏的旧版纯文本。",
  block_type: "paragraph",
  group_index: 0,
  markers: [],
  button_label: "",
  reference_count: 0,
  reference_items: [],
  tool_names: ["professional_research"],
  key_facts: [],
  is_heading: false,
};

const listItemBlock: AnswerBlock = {
  block_index: 6,
  text: "旧版列表项也应被隐藏。",
  markdown: "1. 旧版列表项也应被隐藏。",
  block_type: "list_item",
  group_index: 0,
  markers: [],
  button_label: "",
  reference_count: 0,
  reference_items: [],
  tool_names: ["professional_research"],
  key_facts: [],
  is_heading: false,
};

function expectDarkSurface(element: Element) {
  expect(getComputedStyle(element).backgroundColor).not.toMatch(/rgba?\(255,\s*25[0-9],\s*24[0-9]/);
  expect(getComputedStyle(element).backgroundColor).not.toMatch(/rgba?\(255,\s*255,\s*255/);
  expect(getComputedStyle(element).color).not.toMatch(/rgb\(34,\s*24,\s*14\)/);
}

describe("professional research cards", () => {
  afterEach(() => {
    cleanup();
  });

  it("renders the unified research report layout for a complete schema v1 payload and hides trailing plain text", () => {
    const onSelectReference = vi.fn();

    render(
      <AnswerBlocks
        blocks={[chiefCardBlock, chiefReportBlock, analystBlock, secondAnalystBlock, conflictSummaryBlock, paragraphBlock, listItemBlock]}
        currentMessageId={42}
        selectedReference={null}
        onSelectReference={onSelectReference}
      />,
    );

    expect(screen.getByTestId("research-report-layout")).toBeInTheDocument();
    expect(screen.queryByTestId("professional-research-terminal")).not.toBeInTheDocument();
    expect(screen.getByText("29.01倍")).toBeInTheDocument();
    expect(screen.getByText("冲突裁决摘要")).toBeInTheDocument();
    expect(screen.getByText("预期差仍在收敛，但驱动项更清晰")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "完整终稿" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTestId("research-report-full-markdown")).toHaveTextContent(
      "横向比较显示 BYD 的规模优势继续扩大。",
    );
    fireEvent.click(screen.getByRole("tab", { name: "同业比较" }));
    expect(screen.getByTestId("research-report-section-body")).toHaveTextContent(
      "横向比较显示 BYD 的规模优势继续扩大。",
    );
    expect(screen.getByTestId("research-report-conflict-summary")).toHaveTextContent(
      "盈利质量改善信号被降级处理。",
    );
    expect(screen.queryByTestId("chief-report-card")).not.toBeInTheDocument();
    expect(screen.queryByTestId("chief-report-block")).not.toBeInTheDocument();
    expect(screen.queryByTestId("analyst-card-list")).not.toBeInTheDocument();
    expect(screen.queryByTestId("conflict-summary")).not.toBeInTheDocument();
    expect(screen.queryByText("这是一段应被隐藏的旧版纯文本。")).not.toBeInTheDocument();
    expect(screen.queryByText("旧版列表项也应被隐藏。")).not.toBeInTheDocument();
    expect(onSelectReference).not.toHaveBeenCalled();
  });

  it("falls back to the previous block rendering path when the schema v1 set is incomplete", () => {
    render(
      <AnswerBlocks
        blocks={[chiefCardBlock, paragraphBlock, listItemBlock]}
        currentMessageId={42}
        selectedReference={null}
      />,
    );

    expect(screen.queryByTestId("research-report-layout")).not.toBeInTheDocument();
    expect(screen.getByTestId("chief-report-card")).toBeInTheDocument();
    expect(screen.getByText("这是一段应被隐藏的旧版纯文本。")).toBeInTheDocument();
    expect(screen.getByText("旧版列表项也应被隐藏。")).toBeInTheDocument();
  });

  it("keeps fallback professional research nested surfaces dark under the terminal theme", () => {
    render(
      <div>
        <ChiefReportCard payload={chiefCardBlock.professional_research_chief_card_payload!} />
        <ChiefReportBlock payload={chiefReportBlock.professional_research_chief_report_payload!} />
        <ProfessionalResearchAnalystCard payload={analystBlock.professional_research_analyst_card_payload!} />
        <ConflictSummary items={conflictSummaryBlock.professional_research_conflict_summary_payload!.items} />
      </div>,
    );

    fireEvent.click(screen.getByTestId("conflict-summary").querySelector(".conflict-summary-toggle")!);

    const darkSurfaceSelectors = [
      ".chief-report-metric-card",
      ".chief-report-block-section",
      ".professional-research-thesis-panel",
      ".professional-research-mini-panel",
      ".professional-research-memo-panel",
      ".conflict-summary-item",
      ".conflict-summary-detail-panel",
      ".conflict-summary-toggle",
    ];

    for (const selector of darkSurfaceSelectors) {
      const element = document.querySelector(selector);
      expect(element, `${selector} should render`).not.toBeNull();
      expectDarkSurface(element!);
    }
  });
});
