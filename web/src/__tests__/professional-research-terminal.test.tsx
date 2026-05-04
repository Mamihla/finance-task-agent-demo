import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { ProfessionalResearchTerminal } from "../components/ProfessionalResearchTerminal";
import type { ProfessionalResearchRenderPayload } from "../types";

const payload: ProfessionalResearchRenderPayload = {
  chief_report_card: {
    card_type: "professional_research_chief_card",
    title: "比亚迪研报总览",
    company_name: "比亚迪",
    stock_code: "002594",
    signal_direction: "negative",
    signal_label: "偏空",
    summary: "销量与盈利同步承压，低估值需要经营修复继续验证。",
    key_numbers_strip: [
      {
        metric_key: "net_profit_yoy",
        label: "归母净利同比",
        value: -18.97,
        unit: "%",
        value_display: "-18.97%",
        period: "2025FY",
        comparison: { basis: "yoy", value: -18.97, value_display: "-18.97%", direction: "negative" },
        description: "低于预期",
        takeaway: "盈利规模继续收缩。",
        source_analyst_roles: ["基本面分析师"],
      },
      {
        metric_key: "cash_flow_yoy",
        label: "经营现金流同比",
        value: -55.69,
        unit: "%",
        value_display: "-55.69%",
        period: "2025FY",
        comparison: { basis: "yoy", value: -55.69, value_display: "-55.69%", direction: "negative" },
        description: "现金流承压",
        takeaway: "现金流承压明显。",
        source_analyst_roles: ["基本面分析师"],
      },
      {
        metric_key: "pe_ttm",
        label: "PE(TTM)",
        value: 27.8,
        unit: "倍",
        value_display: "27.8倍",
        period: "最新",
        comparison: { basis: "vs_peer", value: 2, value_display: "2%历史分位", direction: "mixed" },
        description: "历史分位2%",
        takeaway: "估值处于低分位但同业溢价仍需验证。",
        source_analyst_roles: ["估值/同业分析师"],
      },
      {
        metric_key: "sales_yoy",
        label: "销量累计同比",
        value: -30.01,
        unit: "%",
        value_display: "-30.01%",
        period: "2026Q1",
        comparison: { basis: "yoy", value: -30.01, value_display: "-30.01%", direction: "negative" },
        description: "2026Q1",
        takeaway: "前瞻销量低于预期。",
        source_analyst_roles: ["预期差/事件分析师"],
      },
    ],
  },
  chief_report_block: {
    card_type: "professional_research_chief_report",
    title: "总稿",
    sections: [
      {
        section_key: "executive_conclusion",
        display_order: 1,
        title: "核心结论",
        body: "比亚迪当前主要矛盾是销量失速与利润承压是否继续扩散。",
        source_analyst_roles: ["基本面分析师", "预期差/事件分析师"],
        related_conflict_ids: ["C1"],
      },
      {
        section_key: "expectation_gap",
        display_order: 2,
        title: "预期差",
        body: "市场对销量修复的预期被2026Q1销量同比-30.01%挑战。",
        source_analyst_roles: ["预期差/事件分析师"],
        related_conflict_ids: ["C2"],
      },
      {
        section_key: "valuation_positioning",
        display_order: 4,
        title: "估值定位",
        body: "低历史分位不等于低风险，同业溢价需要更强经营兑现支撑。",
        source_analyst_roles: ["估值/同业分析师"],
        related_conflict_ids: ["C2"],
      },
      {
        section_key: "trading_structure",
        display_order: 5,
        title: "交易结构",
        body: "缩量反弹未能确认资金重新定价，交易层面仍偏观望。",
        source_analyst_roles: ["交易面分析师"],
        related_conflict_ids: [],
      },
    ],
    report_text: "核心结论：销量失速与利润承压。",
  },
  analyst_cards: [
    {
      card_type: "professional_research_analyst_card",
      analyst_key: "fundamental",
      display_order: 1,
      analyst_role: "基本面分析师",
      headline: "盈利质量仍需现金流验证",
      title: "基本面分析师",
      thesis: "净利和现金流同步下滑，盈利质量并未完全改善。",
      body_paragraphs: ["基本面正文一。"],
      evidence_items: ["归母净利同比-18.97%。"],
      risk_notes: ["毛利率继续承压。"],
      chief_analyst_memo: "放在盈利分析和核心结论中。",
    },
    {
      card_type: "professional_research_analyst_card",
      analyst_key: "valuation_peer",
      display_order: 2,
      analyst_role: "估值/同业分析师",
      headline: "历史低分位与同业溢价并存",
      title: "估值/同业分析师",
      thesis: "估值低位仍需盈利修复支撑。",
      body_paragraphs: ["估值正文一。"],
      evidence_items: ["PE(TTM) 27.8倍。"],
      risk_notes: ["估值压缩风险。"],
      chief_analyst_memo: "放在估值定位中。",
    },
    {
      card_type: "professional_research_analyst_card",
      analyst_key: "expectation_event",
      display_order: 3,
      analyst_role: "预期差/事件分析师",
      headline: "销量下修挑战反转预期",
      title: "预期差/事件分析师",
      thesis: "2026Q1销量同比-30.01%削弱反转叙事。",
      body_paragraphs: ["预期差正文一。"],
      evidence_items: ["销量累计同比-30.01%。"],
      risk_notes: ["后续销量修复会削弱偏空结论。"],
      chief_analyst_memo: "放在预期差中。",
    },
    {
      card_type: "professional_research_analyst_card",
      analyst_key: "trading",
      display_order: 4,
      analyst_role: "交易面分析师",
      headline: "缩量反弹仍需放量确认",
      title: "交易面分析师",
      thesis: "价格回到均线附近，但量能不足使反弹确认度偏低。",
      body_paragraphs: ["交易面正文一。"],
      evidence_items: ["上涨日成交量未明显高于下跌日。"],
      risk_notes: ["放量突破会削弱偏空交易判断。"],
      chief_analyst_memo: "放在交易结构中。",
    },
  ],
  conflict_adjudication_summary: [
    {
      conflict_id: "C1",
      severity: "high",
      adjudication_status: "resolved",
      decision: "盈利质量改善表述降级为待验证。",
      impacted_analyst_roles: ["基本面分析师"],
      impacted_section_keys: ["executive_conclusion"],
    },
  ],
  cards: [],
  display_blocks: [],
};

describe("ProfessionalResearchTerminal", () => {
  afterEach(() => {
    cleanup();
  });

  it("renders a terminal-style report shell with summary, metrics, analyst signals, active chapter, and side rail", () => {
    render(<ProfessionalResearchTerminal renderPayload={payload} />);

    expect(screen.getByTestId("professional-research-terminal")).toBeInTheDocument();
    expect(screen.getByText("比亚迪")).toBeInTheDocument();
    expect(screen.getByText("002594")).toBeInTheDocument();
    expect(screen.getByText("偏空")).toBeInTheDocument();
    expect(screen.getByText("销量与盈利同步承压，低估值需要经营修复继续验证。")).toBeInTheDocument();

    expect(screen.getAllByTestId("professional-terminal-metric")).toHaveLength(4);
    expect(screen.getByText("PE(TTM)")).toBeInTheDocument();
    expect(screen.getByText("27.8倍")).toBeInTheDocument();
    expect(screen.getByText("低于预期")).toBeInTheDocument();
    expect(screen.getByText("历史分位2%")).toBeInTheDocument();
    expect(screen.getByText("2026Q1")).toBeInTheDocument();

    expect(screen.getAllByTestId("professional-terminal-analyst-signal")).toHaveLength(4);
    expect(screen.getByText("盈利质量仍需现金流验证")).toBeInTheDocument();

    expect(screen.getAllByTestId("professional-terminal-tab").map((node) => node.textContent)).toEqual([
      "核心结论",
      "预期差",
      "估值定位",
      "交易结构",
    ]);
    expect(screen.getByTestId("professional-terminal-active-section")).toHaveTextContent(
      "比亚迪当前主要矛盾是销量失速与利润承压是否继续扩散。",
    );

    expect(screen.getByTestId("professional-terminal-side-rail")).toHaveTextContent("关键指标");
    expect(screen.getByTestId("professional-terminal-conflicts")).toHaveTextContent("C1");
    expect(screen.getByTestId("professional-terminal-conflicts")).toHaveTextContent("盈利质量改善表述降级为待验证。");
  });

  it("omits metric and conflict panels when optional data is absent", () => {
    render(
      <ProfessionalResearchTerminal
        renderPayload={{
          ...payload,
          chief_report_card: {
            ...payload.chief_report_card,
            key_numbers_strip: [],
          },
          conflict_adjudication_summary: [],
        }}
      />,
    );

    expect(screen.getByTestId("professional-research-terminal")).toBeInTheDocument();
    expect(screen.queryByTestId("professional-terminal-metric")).not.toBeInTheDocument();
    expect(screen.queryByTestId("professional-terminal-conflicts")).not.toBeInTheDocument();
    expect(screen.getByTestId("professional-terminal-active-section")).toHaveTextContent(
      "比亚迪当前主要矛盾是销量失速与利润承压是否继续扩散。",
    );
  });

  it("switches chapters through tabs and maps analyst signal clicks to related chapters", () => {
    render(<ProfessionalResearchTerminal renderPayload={payload} />);

    fireEvent.click(screen.getByRole("tab", { name: "估值定位" }));
    expect(screen.getByTestId("professional-terminal-active-section")).toHaveTextContent(
      "低历史分位不等于低风险，同业溢价需要更强经营兑现支撑。",
    );

    fireEvent.click(screen.getByRole("button", { name: /预期差\/事件分析师\s+销量下修挑战反转预期/ }));
    expect(screen.getByTestId("professional-terminal-active-section")).toHaveTextContent(
      "市场对销量修复的预期被2026Q1销量同比-30.01%挑战。",
    );
  });

  it("expands full analyst reports and conflict rows without showing long-form text by default", () => {
    render(<ProfessionalResearchTerminal renderPayload={payload} />);

    expect(screen.queryByText("归母净利同比-18.97%。")).not.toBeInTheDocument();
    expect(screen.queryByText("基本面正文一。")).not.toBeInTheDocument();
    expect(screen.queryByText("放在盈利分析和核心结论中。")).not.toBeInTheDocument();

    const analystButton = screen.getByRole("button", { name: /基本面分析师\s+盈利质量仍需现金流验证/ });
    expect(analystButton).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(analystButton);
    expect(analystButton).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("核心观点")).toBeInTheDocument();
    expect(screen.getByText("分析正文")).toBeInTheDocument();
    expect(screen.getByText("基本面正文一。")).toBeInTheDocument();
    expect(screen.getByText("关键证据")).toBeInTheDocument();
    expect(screen.getByText("归母净利同比-18.97%。")).toBeInTheDocument();
    expect(screen.getByText("风险提示")).toBeInTheDocument();
    expect(screen.getByText("毛利率继续承压。")).toBeInTheDocument();
    expect(screen.getByText("主笔备忘")).toBeInTheDocument();
    expect(screen.getByText("放在盈利分析和核心结论中。")).toBeInTheDocument();

    const valuationButton = screen.getByRole("button", { name: /估值\/同业分析师\s+历史低分位与同业溢价并存/ });
    fireEvent.click(valuationButton);
    expect(analystButton).toHaveAttribute("aria-expanded", "true");
    expect(valuationButton).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("估值正文一。")).toBeInTheDocument();

    expect(screen.queryByText("基本面分析师")).toBeInTheDocument();
    const conflictButton = screen.getByRole("button", { name: /C1 high/ });
    expect(conflictButton).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(conflictButton);
    expect(conflictButton).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("影响分析师：基本面分析师")).toBeInTheDocument();
    expect(screen.getByText("影响章节：executive_conclusion")).toBeInTheDocument();

    fireEvent.click(analystButton);
    expect(analystButton).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("归母净利同比-18.97%。")).not.toBeInTheDocument();
    expect(screen.getByText("估值正文一。")).toBeInTheDocument();
  });

  it("can keep all four complete analyst reports open together", () => {
    render(<ProfessionalResearchTerminal renderPayload={payload} />);

    const expectedReports = [
      {
        buttonName: /基本面分析师\s+盈利质量仍需现金流验证/,
        paragraph: "基本面正文一。",
        memo: "放在盈利分析和核心结论中。",
      },
      {
        buttonName: /估值\/同业分析师\s+历史低分位与同业溢价并存/,
        paragraph: "估值正文一。",
        memo: "放在估值定位中。",
      },
      {
        buttonName: /预期差\/事件分析师\s+销量下修挑战反转预期/,
        paragraph: "预期差正文一。",
        memo: "放在预期差中。",
      },
      {
        buttonName: /交易面分析师\s+缩量反弹仍需放量确认/,
        paragraph: "交易面正文一。",
        memo: "放在交易结构中。",
      },
    ];

    for (const expectedReport of expectedReports) {
      const button = screen.getByRole("button", { name: expectedReport.buttonName });
      fireEvent.click(button);

      expect(button).toHaveAttribute("aria-expanded", "true");
      expect(screen.getByText(expectedReport.paragraph)).toBeInTheDocument();
      expect(screen.getByText(expectedReport.memo)).toBeInTheDocument();
    }

    for (const expectedReport of expectedReports) {
      expect(screen.getByRole("button", { name: expectedReport.buttonName })).toHaveAttribute("aria-expanded", "true");
    }
  });

  it("renders expanded analyst detail outside of the clickable button", () => {
    render(<ProfessionalResearchTerminal renderPayload={payload} />);

    const analystButton = screen.getByRole("button", { name: /基本面分析师\s+盈利质量仍需现金流验证/ });
    fireEvent.click(analystButton);

    const detail = screen.getByText("归母净利同比-18.97%。").closest(".professional-terminal-analyst-detail");
    expect(detail).not.toBeNull();
    expect(detail?.closest("button")).toBeNull();
    expect(analystButton).toHaveAttribute("aria-controls", detail?.id);
    expect(detail).toHaveAttribute("aria-labelledby", analystButton.id);
  });

  it("uses instance-safe tab and panel IDs when multiple terminals render", () => {
    const { container } = render(
      <>
        <ProfessionalResearchTerminal renderPayload={payload} />
        <ProfessionalResearchTerminal renderPayload={payload} />
      </>,
    );

    const ids = Array.from(container.querySelectorAll<HTMLElement>("[id]")).map((element) => element.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("keeps every tab aria-controls target mounted", () => {
    render(<ProfessionalResearchTerminal renderPayload={payload} />);

    for (const tab of screen.getAllByRole("tab")) {
      const controlledPanelId = tab.getAttribute("aria-controls");
      expect(controlledPanelId).toBeTruthy();
      expect(document.getElementById(controlledPanelId ?? "")).toBeInTheDocument();
    }
  });

  it("resets interaction state to visible valid items when the payload changes", () => {
    const { rerender } = render(<ProfessionalResearchTerminal renderPayload={payload} />);

    fireEvent.click(screen.getByRole("tab", { name: "估值定位" }));
    fireEvent.click(screen.getByRole("button", { name: /基本面分析师\s+盈利质量仍需现金流验证/ }));
    fireEvent.click(screen.getByRole("button", { name: /C1 high/ }));

    const reducedPayload: ProfessionalResearchRenderPayload = {
      ...payload,
      chief_report_block: {
        ...payload.chief_report_block,
        sections: [payload.chief_report_block.sections[0]],
      },
      analyst_cards: [payload.analyst_cards[2]],
      conflict_adjudication_summary: [
        {
          ...payload.conflict_adjudication_summary[0],
          conflict_id: "C2",
          impacted_analyst_roles: ["预期差/事件分析师"],
          impacted_section_keys: ["expectation_gap"],
        },
      ],
    };

    rerender(<ProfessionalResearchTerminal renderPayload={reducedPayload} />);

    expect(screen.getByRole("tab", { name: "核心结论" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTestId("professional-terminal-active-section")).toHaveTextContent(
      "比亚迪当前主要矛盾是销量失速与利润承压是否继续扩散。",
    );
    expect(screen.queryByText("归母净利同比-18.97%。")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /预期差\/事件分析师\s+销量下修挑战反转预期/ })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(screen.getByRole("button", { name: /C2 high/ })).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("影响分析师：基本面分析师")).not.toBeInTheDocument();
  });
});
